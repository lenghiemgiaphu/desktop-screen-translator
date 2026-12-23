"""v2.4 (part 2): clean_for_glossary, language guess, bulk save, scan export. Qt-free."""
import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from core.exporter import (export_glossary_csv, export_scan_json, glossary_pairs, import_glossary_file,
                           rows_to_tsv, scan_file_name, scan_records, scan_rows)
from core.glossary import KIND_GLOSSARY, Glossary
from core.langguess import UNDETERMINED, detect_source_lang, guess_latin, script_guess
from core.save_service import context_for, is_saved, pending_count, prepare_pair, save_results, saved_note
from core.text_utils import clean_for_glossary
from core.translator import Source, TranslationResult


def res(src, tr, source=Source.GOOGLE, **kw):
    return TranslationResult(src, tr, source, **kw)


class CleanForGlossaryTests(unittest.TestCase):
    def test_label_decoration_is_removed(self):
        self.assertEqual(clean_for_glossary("Print...   Ctrl+P"), "Print")
        self.assertEqual(clean_for_glossary("Open\u2026  (Ctrl+O)"), "Open")
        self.assertEqual(clean_for_glossary("Save As..."), "Save As")

    def test_period_is_stripped_up_to_three_words_only(self):
        self.assertEqual(clean_for_glossary("Print."), "Print")
        self.assertEqual(clean_for_glossary("Hello big world."), "Hello big world")
        self.assertEqual(clean_for_glossary("This is a sentence."), "This is a sentence.")
        self.assertEqual(clean_for_glossary("See you later, friend."), "See you later, friend.")

    def test_sentence_period_survives_a_shortcut_and_translation_results(self):
        r = res("Click here to continue.", "Nhấn vào đây để tiếp tục.")
        self.assertEqual((r.clean_source, r.clean_translated), ("Click here to continue.", "Nhấn vào đây để tiếp tục."))


class LangGuessTests(unittest.TestCase):
    def test_scripts(self):
        for text, code in (("设置", "zh"), ("こんにちは", "ja"), ("설정", "ko"), ("ตั้งค่า", "th"),
                           ("Настройки", "ru"), ("Cài đặt", "vi"), ("Tải về", "vi")):
            self.assertEqual(script_guess(text), code, text)
        self.assertIsNone(script_guess("Settings"))
        self.assertIsNone(script_guess("Café"))             # é alone is not Vietnamese

    def test_latin_languages_by_function_words(self):
        for text, code in (("Open file", "en"), ("This is a sentence", "en"), ("Ouvrir le fichier", "fr"),
                           ("Ceci est une phrase", "fr"), ("Das ist eine Datei", "de"),
                           ("Abrir archivo", "es"), ("cai dat", "vi")):
            self.assertEqual(guess_latin(text)[0], code, text)

    def test_unsure_stays_undetermined(self):
        for text in ("hello world", "Menu", "Extensions", "Cache", "", "12345"):
            self.assertEqual(guess_latin(text)[0], UNDETERMINED, text)

    def test_detect_applies_the_three_rules(self):
        self.assertEqual(detect_source_lang("Settings", known="de").how, "entry")       # 1 entry knows
        self.assertEqual(detect_source_lang("Settings", known="de").code, "de")
        self.assertEqual(detect_source_lang("设置").how, "script")                         # 2 script
        self.assertEqual(detect_source_lang("Open file").how, "heuristic")              # 3 confident
        self.assertEqual(detect_source_lang("hello world").code, UNDETERMINED)          # 3 unsure
        self.assertEqual(detect_source_lang("x", known="und").code, UNDETERMINED)


class PreparePairTests(unittest.TestCase):
    def test_errors_and_empty_results_cannot_be_saved(self):
        self.assertIsInstance(prepare_pair(TranslationResult("x", "", Source.ERROR, error="e"), "vi"), str)
        self.assertIsInstance(prepare_pair(TranslationResult("", "", Source.EMPTY), "vi"), str)

    def test_identical_text_is_not_saved_but_a_wrong_guess_is_kept_as_und(self):
        self.assertIsInstance(prepare_pair(res("Menu", "menu"), "en"), str)               # same text
        # "Settings" is guessed English; target English with a DIFFERENT translation => wrong guess
        pair = prepare_pair(res("Settings", "Paramètres"), "en")
        self.assertEqual((pair.source_lang, pair.translated), (UNDETERMINED, "Paramètres"))

    def test_entry_language_wins_and_pinyin_is_kept(self):
        pair = prepare_pair(res("设置", "Settings", Source.GLOSSARY, src_lang="zh", pinyin="shè zhì"), "en")
        self.assertEqual((pair.source_lang, pair.pinyin), ("zh", "shè zhì"))

    def test_latin_text_that_is_not_recognised_is_und(self):
        self.assertEqual(prepare_pair(res("hello world", "xin chào thế giới"), "vi").source_lang, UNDETERMINED)


class SaveResultsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.g = Glossary(self.dir / "glossary.json", kind=KIND_GLOSSARY)
        self.results = [
            res("Open...  Ctrl+O", "Mở\u2026  (Ctrl+O)", Source.GLOSSARY, src_lang="en", origin="database"),
            res("Download", "Tải về"),
            res("Settings", "Cài đặt", Source.CACHE),
            TranslationResult("boom", "", Source.ERROR, error="offline"),
            TranslationResult("", "", Source.EMPTY),
        ]

    def test_saves_every_successful_result_with_one_write(self):
        report = save_results(self.g, self.results, "vi", "browser", app="chrome.exe")
        self.assertEqual((report.added, report.skipped, report.failed, report.label), (3, 0, 0, "Saved 3"))
        stored = json.loads((self.dir / "glossary.json").read_text(encoding="utf-8"))
        self.assertEqual([e["en"] for e in stored.values()], ["Open", "Download", "Settings"])
        self.assertEqual({e["context"] for e in stored.values()}, {"browser"})
        self.assertEqual({e["app"] for e in stored.values()}, {"chrome.exe"})
        self.assertFalse((self.dir / "glossary.json.bak1").exists())       # a single write: no backup yet

    def test_pressing_save_again_reports_already_saved_and_adds_nothing(self):
        save_results(self.g, self.results, "vi", "browser")
        before = (self.dir / "glossary.json").read_bytes()
        again = save_results(self.g, self.results, "vi", "browser")
        self.assertEqual((again.added, again.skipped, again.label), (0, 3, "Already saved"))
        self.assertEqual((self.dir / "glossary.json").read_bytes(), before)
        self.assertEqual(len(self.g), 3)

    def test_local_db_results_are_saved_too(self):
        report = save_results(self.g, self.results[:1], "vi", "general")
        self.assertEqual(report.saved, 1)
        self.assertEqual(self.g.get_entry("GL_0001")["context"], "global")
        self.assertEqual(context_for("general"), "global")

    def test_pending_count_and_is_saved(self):
        self.assertEqual(pending_count(self.g, self.results, "vi", "browser"), 3)
        save_results(self.g, self.results[:2], "vi", "browser")
        self.assertEqual(pending_count(self.g, self.results, "vi", "browser"), 1)
        self.assertTrue(is_saved(self.g, self.results[1], "vi", "browser"))
        self.assertFalse(is_saved(self.g, self.results[1], "vi", "ide"))        # other context
        self.assertFalse(is_saved(self.g, self.results[3], "vi", "browser"))

    def test_und_and_concrete_language_do_not_duplicate_each_other(self):
        save_results(self.g, [res("hello world", "xin chào")], "vi", "general")        # stored as und
        self.assertEqual(self.g.get_entry("GL_0001")["src_lang"], "und")
        self.assertEqual(save_results(self.g, [res("hello world", "xin chào", src_lang="en")], "vi",
                                      "general").skipped, 1)
        self.assertEqual(len(self.g), 1)

    def test_invalid_rows_fail_without_stopping_the_others(self):
        bad = [res("Ctrl+S", "Ctrl+S dịch"), res("Download", "Tải về")]
        report = save_results(self.g, bad, "vi", "general")
        self.assertEqual((report.added, report.failed), (1, 1))
        self.assertEqual(report.label, "Saved 1 - 1 failed")
        self.assertTrue(report.tooltip)

    def test_write_failure_is_reported_and_nothing_is_kept(self):
        from unittest import mock
        with mock.patch.object(Glossary, "save", side_effect=OSError("disk full")):
            report = save_results(self.g, self.results, "vi", "general")
        self.assertEqual((report.saved, report.failed, report.label), (0, 3, "Not saved - 3 failed"))
        self.assertIn("disk full", report.tooltip)
        self.assertEqual(len(self.g), 0)


class ScanExportTests(unittest.TestCase):
    NOW = datetime(2026, 11, 30, 9, 5)

    def setUp(self):
        self.results = [
            res("Open...  Ctrl+O", "Mở\u2026  (Ctrl+O)", Source.GLOSSARY, pinyin=""),
            TranslationResult("x", "", Source.ERROR, error="offline"),
            res("设置", "Settings", pinyin="shè zhì"),
            TranslationResult("", "", Source.EMPTY),
        ]

    def test_rows_are_exactly_the_successful_results_in_order(self):
        rows = scan_rows(self.results, "Vietnamese", "Chrome (Browser)", self.NOW)
        self.assertEqual([(r.front, r.back, r.pinyin, r.context_tag, r.date) for r in rows],
                         [("Open", "Mở", "", "Chrome (Browser)", "2026-11-30 09:05"),
                          ("设置", "Settings", "shè zhì", "Chrome (Browser)", "2026-11-30 09:05")])

    def test_file_name(self):
        self.assertEqual(scan_file_name("csv", self.NOW), "scan_20261130_0905.csv")
        self.assertEqual(scan_file_name(".md", self.NOW), "scan_20261130_0905.md")

    def test_tsv_is_flat_and_formula_safe(self):
        rows = scan_rows([res("=SUM(A1)", "a\tb\nc")], "", "", self.NOW)
        lines = rows_to_tsv(rows).split("\n")
        self.assertEqual(lines[0], "Front\tBack\tPinyin\tContext_Tag")
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines[1].split("\t")), 4)
        self.assertTrue(lines[1].startswith("'=") or lines[1].startswith("\u2019=") or not lines[1].startswith("="))

    def test_json_records_have_the_full_fields(self):
        records = scan_records(self.results, "Vietnamese", "Chrome", self.NOW)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["clean_source"], "Open")
        self.assertEqual(records[0]["source"], "glossary")
        with tempfile.TemporaryDirectory() as tmp:
            path = export_scan_json(records, Path(tmp) / "a.json")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))[1]["pinyin"], "shè zhì")

    def test_anki_header_contract_is_unchanged(self):
        from core.exporter import ANKI_HEADER, export_anki_csv
        with tempfile.TemporaryDirectory() as tmp:
            path = export_anki_csv(scan_rows(self.results, "", "Chrome", self.NOW), Path(tmp) / "a.csv")
            with open(path, encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.reader(fh))
        self.assertEqual(rows[0], ANKI_HEADER)
        self.assertEqual(len(rows), 3)


class GlossaryExportTests(unittest.TestCase):
    def setUp(self):
        self.g = Glossary(data={}, kind=KIND_GLOSSARY)
        self.g.save_translation("历史记录", "zh", "en", "History", pinyin="lì shǐ jì lù")
        self.g.save_translation("Settings", "en", "vi", "Cài đặt")
        self.g.save_translation("Mystery", "und", "vi", "Bí ẩn")

    def test_only_existing_pairs_are_listed(self):
        self.assertEqual({(a, b) for a, b, _n in glossary_pairs(self.g)},
                         {("zh", "en"), ("en", "vi"), ("und", "vi")})

    def test_all_pairs_csv_roundtrips_through_the_importer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = export_glossary_csv(self.g, Path(tmp) / "all.csv")
            with open(path, encoding="utf-8-sig", newline="") as fh:
                header = next(csv.reader(fh))
            self.assertEqual(header[:2], ["Source_Lang", "Target_Lang"])
            other = Glossary(data={}, kind=KIND_GLOSSARY)
            report = import_glossary_file(other, path)
        self.assertEqual((report.added, len(other)), (3, 3))
        self.assertEqual(other.lookup("历史记录", "en").translated, "History")

    def test_single_pair_export_uses_the_chosen_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = export_glossary_csv(self.g, Path(tmp) / "zh_en.csv", pair=("zh", "en"))
            with open(path, encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.reader(fh))
        self.assertEqual(rows[1][:2], ["历史记录", "History"])
        self.assertEqual(len(rows), 2)


class ListenerTests(unittest.TestCase):
    def test_listener_fires_after_successful_changes_only(self):
        from unittest import mock
        g = Glossary(data={}, kind=KIND_GLOSSARY)
        calls = []
        g.add_listener(lambda: calls.append(1))
        g.save_translation("Open file", "en", "vi", "Mở tệp")
        g.save_translation("Open file", "en", "vi", "Mở tệp")           # skipped: no change, no event
        self.assertEqual(len(calls), 1)
        g.update_entry("GL_0001", note="x")
        g.delete_entry("GL_0001")
        self.assertEqual(len(calls), 3)

    def test_broken_listener_does_not_break_saving(self):
        g = Glossary(data={}, kind=KIND_GLOSSARY)
        g.add_listener(lambda: 1 / 0)
        self.assertEqual(g.save_translation("Open file", "en", "vi", "Mở tệp").action, "added")

    def test_snapshot_and_restore_are_undoable(self):
        g = Glossary(data={}, kind=KIND_GLOSSARY)
        g.save_translation("Open file", "en", "vi", "Mở tệp")
        snap = g.snapshot()
        g.delete_entry("GL_0001")
        g.restore(snap)
        self.assertEqual(g.lookup("Open file", "vi").translated, "Mở tệp")


class NoteAndTagTests(unittest.TestCase):
    def setUp(self):
        self.g = Glossary(data={}, kind=KIND_GLOSSARY)
        self.results = [TranslationResult("Open file", "Mở tệp", Source.GOOGLE)]

    def save(self, **meta):
        report = save_results(self.g, self.results, "vi", "browser", app="chrome.exe", **meta)
        return (report.added, report.updated, report.skipped, report.failed)

    def entry(self):
        return self.g.get_entry("GL_0001")

    def test_new_entry_stores_note_and_tags(self):
        self.assertEqual(self.save(note="  File menu ", tags=["ui", " menu ", "", "UI"]), (1, 0, 0, 0))
        self.assertEqual((self.entry()["note"], self.entry()["tags"]), ("File menu", ["ui", "menu"]))

    def test_plain_save_adds_no_tags(self):
        self.save()
        self.assertEqual(self.entry()["note"], "")
        self.assertNotIn("tags", self.entry())

    def test_saved_entry_gets_note_and_merged_tags(self):
        self.save(tags=["ui"])
        self.assertEqual(self.save(note="shortcut", tags=["UI", "menu"]), (0, 1, 0, 0))
        self.assertEqual((self.entry()["note"], self.entry()["tags"]), ("shortcut", ["ui", "menu"]))
        self.assertEqual(len(self.g), 1)

    def test_nothing_new_is_skipped_and_empty_values_remove_nothing(self):
        self.save(note="keep", tags=["ui"])
        self.assertEqual(self.save(note="keep", tags=["Ui"]), (0, 0, 1, 0))
        self.assertEqual(self.save(note="", tags=[]), (0, 0, 1, 0))
        self.assertEqual((self.entry()["note"], self.entry()["tags"]), ("keep", ["ui"]))

    def test_save_many_accepts_eight_and_ten_item_rows(self):
        self.g.save_many([("Open", "en", "vi", "Mở", "global", "", "", "scan"),
                          ("Close", "en", "vi", "Đóng", "global", "", "", "scan", "n", "a, b;c")])
        self.assertNotIn("tags", self.g.get_entry("GL_0001"))
        self.assertEqual(self.g.get_entry("GL_0002")["tags"], ["a", "b", "c"])

    def test_saved_note_reads_the_entry_of_the_same_context(self):
        self.save(note="browser note")
        self.assertEqual(saved_note(self.g, self.results[0], "vi", "browser"), "browser note")
        self.assertEqual(saved_note(self.g, self.results[0], "vi", "ide"), "")

    def test_a_failed_write_leaves_the_entry_unchanged(self):
        from unittest import mock
        self.save(note="old", tags=["a"])
        with mock.patch.object(Glossary, "save", side_effect=OSError("disk full")):
            self.assertEqual(self.save(note="new", tags=["b"]), (0, 0, 0, 1))
        self.assertEqual((self.entry()["note"], self.entry()["tags"]), ("old", ["a"]))


if __name__ == "__main__":
    unittest.main()
