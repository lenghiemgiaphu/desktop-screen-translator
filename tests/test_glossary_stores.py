"""v2.4 two-store model: Database (seed) vs Glossary (saved), context-aware merge, clean text.

Qt-free. Covers the acceptance list of the hand-over (WP1) plus the schema helper contract.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.glossary import (KIND_DATABASE, KIND_GLOSSARY, NON_LANGUAGE_KEYS, Glossary, SaveOutcome,
                           dedupe_key, entry_languages, entry_pair, is_language_key)
from core.pipeline_events import translation_event
from core.translator import HybridTranslator, Source, TranslationResult

ROOT = Path(__file__).resolve().parent.parent

OLD_DATABASE = {
    "UI_001": {"en": "Settings", "zh": "设置", "pinyin": "shè zhì", "vi": "Cài đặt", "context": "global"},
    "UI_015": {"en": "Branch", "vi": "Nhánh mã nguồn", "context": "ide"},
    "UI_016": {"en": "Branch", "vi": "Chi nhánh", "context": "office"},
    "UI_031": {"en": "Open", "vi": "Mở", "context": "global"},
}


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def database(self, data=None):
        path = self.dir / "database.json"
        path.write_text(json.dumps(OLD_DATABASE if data is None else data, ensure_ascii=False,
                                   indent=2), encoding="utf-8")
        return Glossary(path, kind=KIND_DATABASE)

    def glossary(self):
        return Glossary(self.dir / "glossary.json", kind=KIND_GLOSSARY)


# ----------------------------------------------------------------- schema helpers
class SchemaTests(unittest.TestCase):
    def test_metadata_keys_are_never_languages(self):
        entry = {"zh": "历史记录", "en": "History", "pinyin": "lì shǐ jì lù", "context": "browser",
                 "src_lang": "zh", "created": "2026-11-29T21:17:03", "updated": "2026-11-29T21:17:03",
                 "origin": "scan", "app": "chrome.exe", "uses": 1, "note": "x", "starred": False,
                 "tags": ["a"]}
        self.assertEqual(entry_languages(entry), {"zh": "历史记录", "en": "History"})

    def test_language_key_shape(self):
        for ok in ("en", "zh", "vi", "zh-CN", "yue", "pt-BR"):
            self.assertTrue(is_language_key(ok), ok)
        for bad in ("pinyin", "context", "created", "app", "note", "custom", "EN", "e", "", 5, None):
            self.assertFalse(is_language_key(bad), bad)
        self.assertTrue({"app", "uses", "tags", "starred"} <= NON_LANGUAGE_KEYS)

    def test_blank_and_non_string_values_are_not_languages(self):
        self.assertEqual(entry_languages({"en": "A", "vi": "  ", "ja": 5, "zh": None}), {"en": "A"})
        self.assertEqual(entry_languages("not a dict"), {})

    def test_pair_uses_src_lang_then_first_key(self):
        self.assertEqual(entry_pair({"zh": "你", "en": "you", "src_lang": "en"}), ("en", "you", "zh", "你"))
        self.assertEqual(entry_pair({"zh": "你", "en": "you"}), ("zh", "你", "en", "you"))
        self.assertEqual(entry_pair({"en": "A"}), ("en", "A", "", ""))
        self.assertEqual(entry_pair({"pinyin": "x"}), ("", "", "", ""))

    def test_pair_prefers_the_requested_target(self):
        db = {"en": "History", "zh": "历史记录", "vi": "Lịch sử"}
        self.assertEqual(entry_pair(db, prefer_target="vi"), ("en", "History", "vi", "Lịch sử"))
        self.assertEqual(entry_pair(db, prefer_target="zh"), ("en", "History", "zh", "历史记录"))
        # the entry starts with the preferred target and has no explicit source: next language is the source
        self.assertEqual(entry_pair({"vi": "Mở", "en": "Open"}, prefer_target="vi"), ("en", "Open", "vi", "Mở"))

    def test_no_other_module_defines_its_own_reserved_set(self):
        pattern = re.compile(r"_RESERVED|RESERVED_KEYS|NON_LANGUAGE_KEYS\s*=|\{\s*[\"']pinyin[\"']\s*,\s*[\"']context[\"']\s*\}"
                             r"|\(\s*[\"']pinyin[\"']\s*,\s*[\"']context[\"']\s*\)")
        offenders = []
        for path in list((ROOT / "core").glob("*.py")) + list((ROOT / "ui").glob("*.py")) + [ROOT / "main.py", ROOT / "config.py"]:
            if path.name == "glossary.py" and path.parent.name == "core":
                continue
            if pattern.search(path.read_text(encoding="utf-8")):
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])

    def test_dedupe_key_is_normalised(self):
        self.assertEqual(dedupe_key("en", "Print...  Ctrl+P", "vi", "global"), dedupe_key("en", "print", "vi", None))
        self.assertNotEqual(dedupe_key("en", "Branch", "vi", "ide"), dedupe_key("en", "Branch", "vi", "office"))


# ------------------------------------------------------------ two files, one save
class SaveGoesToTheGlossaryOnlyTests(TempDirCase):
    def test_save_writes_glossary_json_and_leaves_database_byte_identical(self):
        db = self.database()
        before = db.path.read_bytes()
        glossary = self.glossary()
        self.assertFalse(glossary.path.exists())                       # not created at startup
        outcome = glossary.save_translation("历史记录", "zh", "en", "History", pinyin="lì shǐ jì lù",
                                            context="browser", app="chrome.exe")
        self.assertEqual(outcome, SaveOutcome("GL_0001", "added"))
        self.assertEqual(db.path.read_bytes(), before)
        saved = json.loads(glossary.path.read_text(encoding="utf-8"))
        entry = saved["GL_0001"]
        self.assertEqual((entry["zh"], entry["en"], entry["context"], entry["src_lang"]),
                         ("历史记录", "History", "browser", "zh"))
        self.assertEqual((entry["origin"], entry["app"], entry["uses"], entry["note"], entry["starred"]),
                         ("scan", "chrome.exe", 1, "", False))
        self.assertTrue(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", entry["created"]))
        self.assertEqual(list(entry)[:2], ["zh", "en"])                  # source language first

    def test_old_database_and_missing_glossary_start_cleanly(self):
        db = self.database()
        glossary = self.glossary()
        self.assertEqual((len(db), len(glossary)), (4, 0))
        self.assertFalse(glossary.path.exists())
        translator = HybridTranslator([glossary, db], backend=lambda t, s, g: "unused")
        self.assertEqual(translator.translate_one("Settings", "Vietnamese").translated, "Cài đặt")
        self.assertFalse(glossary.path.exists())                       # lookups never create the file

    def test_legacy_database_entries_without_metadata_stay_untouched_when_loaded(self):
        db = self.database()
        self.assertEqual(db.get_entry("UI_001")["context"], "global")
        self.assertNotIn("created", db.get_entry("UI_001"))

    def test_database_kind_keeps_ui_ids_and_no_metadata(self):
        db = self.database()
        entry_id = db.add_entry("Dark mode", "en", "vi", "Chế độ tối")
        self.assertEqual(entry_id, "UI_032")
        self.assertEqual(set(db.get_entry(entry_id)), {"en", "vi", "context"})

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            Glossary(kind="cloud")


class ContextAwareMergeTests(TempDirCase):
    def test_same_word_two_contexts_makes_two_entries(self):
        glossary = self.glossary()
        a = glossary.save_translation("Branch", "en", "vi", "Nhánh mã nguồn", context="ide")
        b = glossary.save_translation("Branch", "en", "vi", "Chi nhánh", context="office")
        self.assertEqual((a.action, b.action), ("added", "added"))
        self.assertNotEqual(a.entry_id, b.entry_id)
        self.assertEqual(len(glossary), 2)

    def test_same_word_same_context_is_skipped_without_duplicate_or_rewrite(self):
        glossary = self.glossary()
        first = glossary.save_translation("Branch", "en", "vi", "Chi nhánh", context="office")
        bak = glossary.path.with_name("glossary.json.bak1")
        before = glossary.path.read_bytes()
        again = glossary.save_translation("branch...", "en", "vi", "Chi nhánh", context="office")
        self.assertEqual(again, SaveOutcome(first.entry_id, "skipped"))
        self.assertEqual(len(glossary), 1)
        self.assertEqual(glossary.path.read_bytes(), before)           # idempotent: nothing written
        self.assertFalse(bak.exists())                                  # and no backup churn

    def test_database_branch_is_not_merged_into_the_wrong_entry(self):
        """v2.3 bug: saving Branch (Office) merged into / was skipped by the IDE entry."""
        db = self.database()
        self.assertEqual(db.save_translation("Branch", "en", "vi", "Chi nhánh", context="office"),
                         SaveOutcome("UI_016", "skipped"))
        added = db.save_translation("Branch", "en", "vi", "Nhánh", context="browser")
        self.assertEqual(added.action, "added")
        self.assertEqual(db.get_entry("UI_015")["vi"], "Nhánh mã nguồn")

    def test_global_and_empty_context_are_the_same_context(self):
        glossary = self.glossary()
        glossary.save_translation("Print", "en", "vi", "In", context="global")
        self.assertEqual(glossary.save_translation("Print", "en", "vi", "In", context="").action, "skipped")
        self.assertEqual(glossary.save_translation("Print", "en", "vi", "In", context="general").action, "skipped")

    def test_context_list_order_does_not_matter(self):
        glossary = self.glossary()
        glossary.save_translation("Extensions", "en", "vi", "Tiện ích", context=["ide", "browser"])
        self.assertEqual(glossary.save_translation("Extensions", "en", "vi", "Tiện ích",
                                                   context=["browser", "ide"]).action, "skipped")

    def test_reverse_direction_does_not_duplicate(self):
        glossary = self.glossary()
        glossary.save_translation("历史记录", "zh", "en", "History")
        self.assertEqual(glossary.save_translation("History", "en", "zh", "历史记录").action, "skipped")
        self.assertEqual(len(glossary), 1)

    def test_new_target_language_extends_the_entry(self):
        glossary = self.glossary()
        first = glossary.save_translation("Settings", "en", "vi", "Cài đặt")
        second = glossary.save_translation("Settings", "en", "ja", "設定")
        self.assertEqual(second, SaveOutcome(first.entry_id, "updated"))
        self.assertEqual(entry_languages(glossary.get_entry(first.entry_id)),
                         {"en": "Settings", "vi": "Cài đặt", "ja": "設定"})

    def test_overwrite_replaces_only_when_asked(self):
        glossary = self.glossary()
        glossary.save_translation("Settings", "en", "vi", "Cài đặt")
        self.assertEqual(glossary.save_translation("Settings", "en", "vi", "Thiết lập").action, "skipped")
        self.assertEqual(glossary.save_translation("Settings", "en", "vi", "Thiết lập", overwrite=True).action,
                         "overwritten")
        self.assertEqual(glossary.lookup("Settings", "vi").translated, "Thiết lập")

    def test_contains(self):
        glossary = self.glossary()
        glossary.save_translation("Branch", "en", "vi", "Chi nhánh", context="office")
        self.assertTrue(glossary.contains("en", "Branch", "vi", "office"))
        self.assertFalse(glossary.contains("en", "Branch", "vi", "ide"))
        self.assertFalse(glossary.contains("en", "Branch", "ja", "office"))
        self.assertFalse(glossary.contains("en", "", "vi"))

    def test_invalid_input_raises(self):
        glossary = self.glossary()
        for args in (("", "en", "vi", "x"), ("a", "en", "vi", ""), ("a", "en", "en", "b"), ("Ctrl+S", "en", "vi", "x")):
            with self.assertRaises(ValueError, msg=args):
                glossary.save_translation(*args)
        self.assertFalse(glossary.path.exists())


# ------------------------------------------------------------------ lookup order
class LookupOrderTests(TempDirCase):
    def test_glossary_beats_an_equal_score_database_entry_and_the_badge_says_so(self):
        db = self.database()
        glossary = self.glossary()
        glossary.save_translation("Settings", "en", "vi", "Thiết lập của tôi")
        for stores in ([glossary, db], [db, glossary]):              # the order passed in does not matter
            tr = HybridTranslator(stores, backend=lambda t, s, g: "unused")
            r = tr.translate_one("Settings", "Vietnamese")
            self.assertEqual((r.source, r.translated, r.origin), (Source.GLOSSARY, "Thiết lập của tôi", "glossary"))
            self.assertEqual(r.badge, "Glossary \u2022 100%")

    def test_database_still_answers_when_the_glossary_has_nothing(self):
        db = self.database()
        tr = HybridTranslator([self.glossary(), db], backend=lambda t, s, g: "unused")
        r = tr.translate_one("Settings", "Vietnamese")
        self.assertEqual((r.translated, r.origin, r.badge), ("Cài đặt", "database", "Local DB \u2022 100%"))

    def test_a_better_database_score_still_wins(self):
        db = self.database({"UI_1": {"en": "Settings", "vi": "Cài đặt"}})
        glossary = self.glossary()
        glossary.save_translation("Setting", "en", "vi", "Cài đặt (1)")
        r = HybridTranslator([glossary, db], backend=lambda t, s, g: "x").translate_one("Settings", "Vietnamese")
        self.assertEqual((r.translated, r.origin), ("Cài đặt", "database"))   # 100 beats 93

    def test_context_still_decides_between_stores(self):
        db = self.database()
        glossary = self.glossary()
        glossary.save_translation("Branch", "en", "vi", "Nhánh của tôi", context="browser")
        from core.context_detector import AppContext
        tr = HybridTranslator([glossary, db], backend=lambda t, s, g: "x")
        ide = tr.translate_one("Branch", "Vietnamese", AppContext(domain="ide"))
        self.assertEqual((ide.translated, ide.origin), ("Nhánh mã nguồn", "database"))
        browser = tr.translate_one("Branch", "Vietnamese", AppContext(domain="browser"))
        self.assertEqual((browser.translated, browser.origin), ("Nhánh của tôi", "glossary"))

    def test_single_glossary_argument_still_works(self):
        tr = HybridTranslator(self.database(), backend=lambda t, s, g: "x")
        self.assertEqual(tr.translate_one("Open", "Vietnamese").translated, "Mở")
        self.assertIs(tr.glossary, tr.glossaries[0])

    def test_telemetry_glossary_hit_stays_one_boolean_for_either_store(self):
        for origin in ("glossary", "database"):
            r = TranslationResult("Open", "Mở", Source.GLOSSARY, score=100, origin=origin)
            event = translation_event([r], None, target_lang_name="Vietnamese", context_domain="general",
                                      ocr_ms=0, api_ms=0, latency_ms=1)
            self.assertIs(event["glossary_hit"], True)
            self.assertEqual(event["source"], "glossary")

    def test_usage_counter_is_kept_for_glossary_entries_only(self):
        db = self.database()
        glossary = self.glossary()
        entry_id = glossary.save_translation("Settings", "en", "vi", "Thiết lập").entry_id
        tr = HybridTranslator([glossary, db], backend=lambda t, s, g: "x")
        tr.translate_one("Settings", "Vietnamese")
        tr.translate_one("Settings", "Vietnamese")
        self.assertEqual(Glossary(glossary.path, kind=KIND_GLOSSARY).get_entry(entry_id)["uses"], 3)
        self.assertEqual(db.touch("UI_001"), 0)

    def test_failing_usage_counter_never_breaks_a_translation(self):
        glossary = self.glossary()
        glossary.save_translation("Settings", "en", "vi", "Thiết lập")
        tr = HybridTranslator([glossary], backend=lambda t, s, g: "x")
        with mock.patch.object(Glossary, "touch", side_effect=OSError("locked")):
            self.assertEqual(tr.translate_one("Settings", "Vietnamese").translated, "Thiết lập")


# ------------------------------------------------------------------- clean text
class CleanTextTests(TempDirCase):
    def test_database_result_keeps_the_decoration_for_display_but_not_for_saving(self):
        tr = HybridTranslator([self.database()], backend=lambda t, s, g: "unused")
        r = tr.translate_one("Open...   Ctrl+O", "Vietnamese")
        self.assertEqual(r.translated, "Mở\u2026  (Ctrl+O)")             # what the card shows
        self.assertEqual((r.clean_source, r.clean_translated), ("Open", "Mở"))

    def test_google_result_is_cleaned_too(self):
        tr = HybridTranslator([self.database()], backend=lambda t, s, g: "Tải về... Ctrl+D")
        r = tr.translate_one("Download... Ctrl+D", "Vietnamese")
        self.assertEqual((r.source, r.clean_source, r.clean_translated), (Source.GOOGLE, "Download", "Tải về"))

    def test_saved_entry_contains_no_ellipsis_or_shortcut(self):
        tr = HybridTranslator([self.database()], backend=lambda t, s, g: "Tải về\u2026 (Ctrl+D)")
        glossary = self.glossary()
        for text in ("Open...   Ctrl+O", "Download... Ctrl+D"):
            r = tr.translate_one(text, "Vietnamese")
            glossary.save_translation(r.clean_source, "en", "vi", r.clean_translated)
        stored = json.dumps(json.loads(glossary.path.read_text(encoding="utf-8")), ensure_ascii=False)
        for junk in ("\u2026", "...", "Ctrl", "(C"):
            self.assertNotIn(junk, stored)
        self.assertEqual(glossary.lookup("Download", "vi").translated, "Tải về")

    def test_hand_built_results_get_clean_text_and_errors_get_none(self):
        r = TranslationResult("Print...  Ctrl+P", "In\u2026  (Ctrl+P)", Source.GOOGLE)
        self.assertEqual((r.clean_source, r.clean_translated), ("Print", "In"))
        e = TranslationResult("x", "", Source.ERROR, error="boom")
        self.assertEqual((e.clean_source, e.clean_translated), ("", ""))

    def test_glossary_hit_reports_the_matched_language(self):
        tr = HybridTranslator([self.database()], backend=lambda t, s, g: "x")
        self.assertEqual(tr.translate_one("设置", "Vietnamese").src_lang, "zh")
        self.assertEqual(tr.translate_one("Settings", "Vietnamese").src_lang, "en")


# ------------------------------------------------------------------------- CRUD
class UpdateEntryTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.g = self.glossary()
        self.id = self.g.save_translation("Hello", "en", "zh", "你好", pinyin="nǐ hǎo", context="browser").entry_id

    def reload(self):
        return Glossary(self.g.path, kind=KIND_GLOSSARY)

    def test_clearing_pinyin_persists(self):
        self.assertTrue(self.g.update_entry(self.id, pinyin=""))
        self.assertNotIn("pinyin", self.reload().get_entry(self.id))
        self.assertEqual(self.reload().lookup("你好", "en").pinyin, "")

    def test_clearing_note_and_setting_typed_metadata(self):
        self.g.update_entry(self.id, note="remember", starred=True, tags=["ui", " "], uses=7)
        entry = self.reload().get_entry(self.id)
        self.assertEqual((entry["note"], entry["starred"], entry["tags"], entry["uses"]), ("remember", True, ["ui"], 7))
        self.g.update_entry(self.id, note="")
        self.assertNotIn("note", self.reload().get_entry(self.id))

    def test_context_list_can_be_set(self):
        self.g.update_entry(self.id, context=["browser", "ide"])
        self.assertEqual(self.reload().get_entry(self.id)["context"], ["browser", "ide"])
        self.g.update_entry(self.id, context="")
        self.assertEqual(self.reload().get_entry(self.id)["context"], "global")

    def test_updated_timestamp_only_moves_on_real_changes(self):
        self.g._raw[self.id]["updated"] = "2000-01-01T00:00:00"
        self.g.update_entry(self.id, context="browser")                 # same value: nothing changes
        self.assertEqual(self.g.get_entry(self.id)["updated"], "2000-01-01T00:00:00")
        self.g.update_entry(self.id, zh="您好")
        self.assertNotEqual(self.g.get_entry(self.id)["updated"], "2000-01-01T00:00:00")

    def test_a_language_is_removed_only_when_two_remain(self):
        self.g.update_entry(self.id, vi="Xin chào")
        self.g.update_entry(self.id, vi="")
        self.assertNotIn("vi", self.g.get_entry(self.id))
        self.g.update_entry(self.id, zh="")                              # would leave a single language
        self.assertEqual(self.g.get_entry(self.id)["zh"], "你好")

    def test_unknown_keys_and_wrong_types_are_ignored(self):
        self.assertTrue(self.g.update_entry(self.id, custom="x", en=5, starred="yes", uses=-1, tags="a"))
        entry = self.g.get_entry(self.id)
        self.assertNotIn("custom", entry)
        self.assertEqual(entry["en"], "Hello")
        self.assertIs(entry["starred"], False)
        self.assertFalse(self.g.update_entry("GL_9999", en="x"))

    def test_delete_many_is_one_save(self):
        ids = [self.g.save_translation(w, "en", "vi", w.upper()).entry_id for w in ("a1", "b2", "c3")]
        self.assertEqual(self.g.delete_many(ids[:2] + ["GL_9999", ids[0]]), 2)
        self.assertEqual(len(self.reload()), 2)
        self.assertEqual(self.g.delete_many([]), 0)

    def test_ids_continue_after_deletions(self):
        second = self.g.save_translation("World", "en", "zh", "世界").entry_id
        self.assertEqual((self.id, second), ("GL_0001", "GL_0002"))
        self.g.delete_entry(self.id)
        self.assertEqual(self.g.save_translation("Moon", "en", "zh", "月").entry_id, "GL_0003")


# ------------------------------------------------------------------ persistence
class PersistenceSafetyTests(TempDirCase):
    def test_rolling_backups_keep_three_generations(self):
        g = self.glossary()
        for word in ("aa", "bb", "cc", "dd", "ee"):
            g.save_translation(word, "en", "vi", word.upper())
        names = sorted(p.name for p in self.dir.iterdir())
        self.assertEqual(names, ["glossary.json", "glossary.json.bak1", "glossary.json.bak2", "glossary.json.bak3"])
        counts = [len(json.loads((self.dir / f"glossary.json.bak{n}").read_text(encoding="utf-8"))) for n in (1, 2, 3)]
        self.assertEqual(counts, [4, 3, 2])                              # newest first
        self.assertEqual(len(json.loads(g.path.read_text(encoding="utf-8"))), 5)

    def test_failed_save_rolls_the_memory_back(self):
        g = self.glossary()
        g.save_translation("keep", "en", "vi", "giữ")
        with mock.patch.object(Glossary, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                g.save_translation("lost", "en", "vi", "mất")
            with self.assertRaises(OSError):
                g.update_entry("GL_0001", vi="x")
            with self.assertRaises(OSError):
                g.delete_entry("GL_0001")
        self.assertEqual(len(g), 1)
        self.assertEqual(g.lookup("keep", "vi").translated, "giữ")
        self.assertIsNone(g.lookup("lost", "vi"))

    def test_corrupt_file_is_moved_aside_not_destroyed(self):
        path = self.dir / "glossary.json"
        path.write_text("{not json", encoding="utf-8")
        g = Glossary(path, kind=KIND_GLOSSARY)
        self.assertEqual(len(g), 0)
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")   # reading never rewrites it
        g.save_translation("a1", "en", "vi", "b1")
        self.assertEqual((self.dir / "glossary.json.corrupt").read_text(encoding="utf-8"), "{not json")
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))), 1)

    def test_unreadable_file_at_startup_is_never_overwritten(self):
        g = self.glossary()
        g.save_translation("a1", "en", "vi", "b1")
        before = g.path.read_bytes()
        fresh = Glossary(g.path, kind=KIND_GLOSSARY)
        fresh._raw, fresh._load_state = {}, "unreadable"                   # what a locked file looks like
        with mock.patch.object(Glossary, "reload", lambda self: None):
            with self.assertRaises(OSError):
                fresh.save_translation("zz", "en", "vi", "yy")
        self.assertEqual(g.path.read_bytes(), before)
        self.assertEqual(len(fresh), 0)                                    # and the failed change is rolled back

    def test_failed_reload_keeps_the_in_memory_entries(self):
        g = self.glossary()
        g.save_translation("a1", "en", "vi", "b1")
        g.path.write_text("{broken", encoding="utf-8")
        g.reload()
        self.assertEqual(len(g), 1)
        g.save_translation("c2", "en", "vi", "d2")                          # recovers and keeps both entries
        self.assertEqual(len(json.loads(g.path.read_text(encoding="utf-8"))), 2)

    def test_save_creates_missing_folder_on_first_save_only(self):
        g = Glossary(self.dir / "sub" / "glossary.json", kind=KIND_GLOSSARY)
        self.assertFalse((self.dir / "sub").exists())
        g.save_translation("a1", "en", "vi", "b1")
        self.assertTrue((self.dir / "sub" / "glossary.json").exists())
        self.assertEqual([p.suffix for p in (self.dir / "sub").iterdir() if p.suffix == ".tmp"], [])

    def test_external_edits_to_glossary_json_are_picked_up(self):
        g = self.glossary()
        g.save_translation("a1", "en", "vi", "b1")
        import os, time
        data = json.loads(g.path.read_text(encoding="utf-8"))
        data["GL_0002"] = {"en": "c2", "vi": "d2", "context": "global"}
        g.path.write_text(json.dumps(data), encoding="utf-8")
        os.utime(g.path, (time.time() + 5, time.time() + 5))
        self.assertTrue(g.refresh_if_changed())
        self.assertEqual(g.lookup("c2", "vi").translated, "d2")


class ImportFromDatabaseTests(TempDirCase):
    def test_entries_are_copied_with_their_context_and_database_is_untouched(self):
        db = self.database()
        before = db.path.read_bytes()
        glossary = self.glossary()
        counts = glossary.import_entries(db, ["UI_001", "UI_015", "UI_016"])
        self.assertEqual(db.path.read_bytes(), before)
        # UI_001 (en/zh/vi) -> one entry; both Branch entries stay separate
        self.assertEqual((counts["added"], counts["updated"], counts["errors"]), (3, 1, 0))
        self.assertEqual(len(glossary), 3)
        entry = next(e for _i, e in glossary.entries() if e.get("en") == "Settings")
        self.assertEqual((entry["zh"], entry["vi"], entry["pinyin"]), ("设置", "Cài đặt", "shè zhì"))
        self.assertEqual(entry["origin"], "import")
        self.assertEqual(glossary.lookup("Branch", "vi", "office").translated, "Chi nhánh")

    def test_importing_twice_adds_nothing(self):
        db, glossary = self.database(), self.glossary()
        glossary.import_entries(db)
        before = glossary.path.read_bytes()
        counts = glossary.import_entries(db)
        self.assertEqual((counts["added"], counts["updated"]), (0, 0))
        self.assertEqual(glossary.path.read_bytes(), before)

    def test_shipped_database_has_no_user_additions_and_imports_cleanly(self):
        shipped = Glossary(ROOT / "database.json", kind=KIND_DATABASE)
        self.assertEqual(len(shipped), 31)
        self.assertNotIn("skibiid", (ROOT / "database.json").read_text(encoding="utf-8"))
        glossary = self.glossary()
        counts = glossary.import_entries(shipped)
        self.assertEqual(counts["errors"], 0)
        self.assertEqual(glossary.lookup("Branch", "vi", "ide").translated, "Nhánh mã nguồn")
        self.assertEqual(glossary.lookup("Branch", "vi", "office").translated, "Chi nhánh")


if __name__ == "__main__":
    unittest.main()
