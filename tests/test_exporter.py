"""Exporter/importer: Anki CSV, Markdown notes, and glossary file import."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from core.exporter import (ImportReport, VocabRow, export_anki_csv,
                           export_markdown_notes, glossary_rows, history_rows,
                           import_glossary_file)
from core.glossary import Glossary
from core.history import HistoryStore

GLOSSARY_DATA = {
    "UI_001": {"en": "Settings", "zh": "设置", "vi": "Cài đặt",
               "pinyin": "shè zhì", "context": "browser"},
    "UI_002": {"en": "Task manager", "vi": "Trình quản lý tác vụ",
               "pinyin": "rèn wu guǎn lǐ qì", "context": "browser"},
    "UI_003": {"en": "File", "vi": "Tệp tin", "context": "global"},
    "UI_004": {"zh": "密码", "vi": "Mật khẩu", "pinyin": "mì mǎ"},   # no en -> fallback
    "UI_005": {"en": "Only English", "ja": "英語のみ"},              # no vi -> skipped
}

HISTORY = [
    {"time": "26/11 13:53", "target_lang": "Vietnamese", "context": "Chrome (Design)",
     "items": [{"raw": "密码和自动填充", "translated": "Mật khẩu và tự động điền",
                "pinyin": "mì mǎ hé zì dòng tián chōng", "source": "zh"}]},
    {"time": "25/11 09:12", "target_lang": "Vietnamese", "context": "VS Code",
     "items": [{"raw": "Run", "translated": "Chạy", "pinyin": "", "source": "en"}]},
]


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)


class GlossaryRowsTests(unittest.TestCase):
    def setUp(self):
        self.g = Glossary(data=GLOSSARY_DATA)

    def test_rows_extracted_with_pinyin_and_context(self):
        rows = glossary_rows(self.g)
        by_front = {r.front: r for r in rows}
        self.assertEqual(by_front["Settings"].back, "Cài đặt")
        self.assertEqual(by_front["Settings"].pinyin, "shè zhì")
        self.assertEqual(by_front["Settings"].context_tag, "Browser")
        self.assertEqual(by_front["File"].context_tag, "General")

    def test_falls_back_to_non_source_language(self):
        rows = glossary_rows(self.g)
        by_front = {r.front: r for r in rows}
        self.assertEqual(by_front["密码"].back, "Mật khẩu")
        self.assertEqual(by_front["密码"].pinyin, "mì mǎ")

    def test_entries_without_target_are_skipped(self):
        rows = glossary_rows(self.g)
        self.assertNotIn("Only English", {r.front for r in rows})
        self.assertEqual(len(rows), 4)

    def test_same_language_raises(self):
        with self.assertRaises(ValueError):
            glossary_rows(self.g, source_lang="vi", target_lang="vi")


class HistoryRowsTests(unittest.TestCase):
    def test_rows_extracted_with_date_and_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text(json.dumps(HISTORY, ensure_ascii=False), encoding="utf-8")
            rows = history_rows(HistoryStore(path))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].front, "密码和自动填充")
        self.assertEqual(rows[0].back, "Mật khẩu và tự động điền")
        self.assertEqual(rows[0].date, "26/11 13:53")
        self.assertEqual(rows[0].context_tag, "Chrome (Design)")
        self.assertEqual(rows[1].front, "Run")
        self.assertEqual(rows[1].date, "25/11 09:12")

    def test_empty_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(history_rows(HistoryStore(Path(tmp) / "none.json")), [])


class AnkiCsvTests(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.g = Glossary(data=GLOSSARY_DATA)

    def test_csv_has_bom_and_header(self):
        out = export_anki_csv(self.g, self.dir / "anki.csv")
        self.assertTrue(out.read_bytes().startswith(b"\xef\xbb\xbf"))
        with open(out, "r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], ["Front", "Back", "Pinyin", "Context_Tag"])
        self.assertEqual(rows[1], ["Settings", "Cài đặt", "shè zhì", "Browser"])

    def test_round_trip_import(self):
        out = export_anki_csv(self.g, self.dir / "anki.csv")
        g2 = Glossary(data={})
        report = import_glossary_file(g2, out)
        self.assertEqual(report.added, 4)
        self.assertEqual(len(g2), 4)
        self.assertEqual(g2.lookup("Settings", "vi").translated, "Cài đặt")

    def test_history_export(self):
        hist_path = self.dir / "history.json"
        hist_path.write_text(json.dumps(HISTORY, ensure_ascii=False), encoding="utf-8")
        out = export_anki_csv(HistoryStore(hist_path), self.dir / "hist.csv")
        with open(out, "r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[1], ["密码和自动填充", "Mật khẩu và tự động điền",
                                   "mì mǎ hé zì dòng tián chōng", "Chrome (Design)"])


class MarkdownTests(TempDirTestCase):
    def test_glossary_grouped_by_context(self):
        out = export_markdown_notes(Glossary(data=GLOSSARY_DATA), self.dir / "notes.md")
        text = out.read_text(encoding="utf-8")
        self.assertIn("# Vocabulary sheet", text)
        self.assertIn("## Browser", text)
        self.assertIn("## General", text)
        self.assertIn("| Settings | Cài đặt | shè zhì | Browser |", text)

    def test_history_grouped_by_date(self):
        hist_path = self.dir / "history.json"
        hist_path.write_text(json.dumps(HISTORY, ensure_ascii=False), encoding="utf-8")
        out = export_markdown_notes(HistoryStore(hist_path), self.dir / "notes.md")
        text = out.read_text(encoding="utf-8")
        self.assertIn("## 26/11 13:53", text)
        self.assertIn("## 25/11 09:12", text)
        self.assertIn("| Run | Chạy |  | VS Code |", text)

    def test_pipes_are_escaped(self):
        rows = [VocabRow(front="a|b", back="c", pinyin="", context_tag="General")]
        out = export_markdown_notes(rows, self.dir / "notes.md")
        self.assertIn("| a\\|b | c |  | General |", out.read_text(encoding="utf-8"))

    def test_empty_rows(self):
        out = export_markdown_notes([], self.dir / "notes.md")
        self.assertEqual(out.read_text(encoding="utf-8"), "# Vocabulary sheet\n")


class ImportTests(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.g = Glossary(data={"UI_001": {"en": "Settings", "vi": "Cài đặt",
                                           "context": "browser"}})

    def _write_csv(self, text):
        path = self.dir / "import.csv"
        path.write_text(text, encoding="utf-8-sig")
        return path

    def test_csv_new_entries_added(self):
        path = self._write_csv("Front,Back,Pinyin,Context_Tag\n"
                               "Settings,Cài đặt,,Browser\n"
                               "Downloads,Tải xuống,,Browser\n")
        report = import_glossary_file(self.g, path)
        self.assertEqual((report.added, report.skipped), (1, 1))
        self.assertEqual(len(self.g), 2)

    def test_existing_translation_not_overwritten(self):
        path = self._write_csv("Front,Back,Pinyin,Context_Tag\n"
                               "Settings,Thiết lập mới,,Browser\n")
        report = import_glossary_file(self.g, path)
        self.assertEqual(report.skipped, 1)
        self.assertEqual(self.g.lookup("Settings", "vi").translated, "Cài đặt")

    def test_overwrite_replaces_translation(self):
        path = self._write_csv("Front,Back,Pinyin,Context_Tag\n"
                               "Settings,Thiết lập mới,,Browser\n")
        report = import_glossary_file(self.g, path, overwrite=True)
        self.assertEqual(report.overwritten, 1)
        self.assertEqual(self.g.lookup("Settings", "vi").translated, "Thiết lập mới")

    def test_existing_entry_extended_with_new_language(self):
        path = self._write_csv("Front,Back,Pinyin,Context_Tag,Source_Lang,Target_Lang\n"
                               "Settings,設定,,Browser,en,ja\n")
        report = import_glossary_file(self.g, path)
        self.assertEqual(report.updated, 1)
        self.assertEqual(self.g.lookup("Settings", "ja").translated, "設定")

    def test_json_list_format(self):
        path = self.dir / "import.json"
        path.write_text(json.dumps([
            {"front": "Settings", "back": "Cài đặt", "context": "browser",
             "source_lang": "en", "target_lang": "vi"},
            {"front": "Print", "back": "In",
             "source_lang": "English", "target_lang": "Vietnamese"},
        ], ensure_ascii=False), encoding="utf-8")
        report = import_glossary_file(self.g, path)
        self.assertEqual((report.added, report.skipped), (1, 1))
        self.assertEqual(self.g.lookup("Print", "vi").translated, "In")

    def test_same_text_in_another_context_is_a_new_entry(self):
        """v2.4: the merge matches on text *and* context (global != browser)."""
        path = self.dir / "import.json"
        path.write_text(json.dumps([{"front": "Settings", "back": "Thiết lập",
                                     "source_lang": "en", "target_lang": "vi"}],
                                   ensure_ascii=False), encoding="utf-8")
        report = import_glossary_file(self.g, path)
        self.assertEqual((report.added, report.skipped), (1, 0))
        self.assertEqual(len(self.g), 2)
        self.assertEqual(self.g.lookup("Settings", "vi", "browser").translated, "Cài đặt")

    def test_json_database_format(self):
        path = self.dir / "import.json"
        path.write_text(json.dumps({
            "X1": {"en": "Zoom", "vi": "Thu phóng", "pinyin": "", "context": "browser"},
            "X2": {"zh": "文件", "vi": "Tệp", "pinyin": "wén jiàn"},
        }, ensure_ascii=False), encoding="utf-8")
        report = import_glossary_file(self.g, path)
        self.assertEqual(report.added, 2)
        self.assertEqual(self.g.lookup("Zoom", "vi").translated, "Thu phóng")
        self.assertEqual(self.g.lookup("文件", "vi").translated, "Tệp")

    def test_invalid_rows_collected(self):
        path = self.dir / "import.json"
        path.write_text(json.dumps([
            {"front": "Same", "back": "y", "source_lang": "en", "target_lang": "en"},
            {"front": "Good", "back": "Tốt"},
        ], ensure_ascii=False), encoding="utf-8")
        report = import_glossary_file(self.g, path)
        self.assertEqual(report.added, 1)
        self.assertEqual(len(report.errors), 1)
        self.assertIn("row 1", report.errors[0])

    def test_unsupported_extension(self):
        (self.dir / "import.txt").write_text("Front,Back\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            import_glossary_file(self.g, self.dir / "import.txt")

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            import_glossary_file(self.g, self.dir / "nope.json")


class ImportReportTests(unittest.TestCase):
    def test_total(self):
        report = ImportReport(added=1, updated=2, overwritten=3, skipped=4)
        self.assertEqual(report.total, 10)


if __name__ == "__main__":
    unittest.main()
