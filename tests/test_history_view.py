"""Search without accents, the history list model, and deleting / restoring one capture."""
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from core.history import HistoryStore
from core.history_view import build_entries, group_by_day, target_languages
from core.text_search import fold, matches


def item(raw, translated):
    return {"raw": raw, "translated": translated, "pinyin": "", "source": "Google"}


class TextSearchTests(unittest.TestCase):
    def test_vietnamese_is_found_without_accents_and_with_d_stroke(self):
        self.assertEqual(fold("Đường dẫn"), "duong dan")
        self.assertTrue(matches("duong dan", "Đường dẫn chương trình"))
        self.assertTrue(matches("cai dat", "Cài đặt", "Settings"))

    def test_a_typed_accent_is_respected(self):
        self.assertTrue(matches("cài", "Cài đặt"))
        self.assertFalse(matches("cái", "Cài đặt"))

    def test_every_word_must_be_found_in_any_text(self):
        self.assertTrue(matches("open mở", "Open file", "Mở tệp"))
        self.assertFalse(matches("open close", "Open file", "Mở tệp"))
        self.assertTrue(matches("  ", "anything"))


class HistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = HistoryStore(Path(folder.name) / "history.json", 10)
        self.store.add("Vietnamese", [item("Save", "Lưu")], "Word", datetime(2026, 12, 20, 9, 0))
        self.store.add("English", [item("Cảm ơn", "Thank you")], "General", datetime(2026, 12, 21, 9, 0))
        self.store.add("Vietnamese", [item("Open", "Mở"), item("Close", "Đóng")], "Chrome", datetime(2026, 12, 21, 10, 0))

    def entries(self, search="", language=""):
        return build_entries(self.store.load(), search, language, date(2026, 12, 21))

    def test_newest_first_and_grouped_by_day(self):
        days = group_by_day(self.entries())
        self.assertEqual([day for day, _group in days], [date(2026, 12, 21), date(2026, 12, 20)])
        self.assertEqual(days[0][1][0].app, "Chrome")

    def test_search_and_language_filter(self):
        self.assertEqual([e.app for e in self.entries("dong")], ["Chrome"])
        self.assertEqual([e.app for e in self.entries("word")], ["Word"])
        self.assertEqual([e.app for e in self.entries(language="English")], ["General"])
        self.assertEqual(set(target_languages(self.store.load())), {"Vietnamese", "English"})

    def test_damaged_records_are_skipped(self):
        self.assertEqual(build_entries([None, 3, {}, {"items": "x"}]), [])

    def test_remove_one_and_put_it_back_in_its_place(self):
        before = self.store.load()
        place = self.store.remove(before[1])
        self.assertEqual(len(self.store.load()), 2)
        self.assertTrue(self.store.put_back(place, before[1]))
        self.assertEqual(self.store.load(), before)

    def test_remove_an_unknown_record_changes_nothing(self):
        before = self.store.load()
        self.assertIsNone(self.store.remove({"items": []}))
        self.assertEqual(self.store.load(), before)

    def test_a_failed_write_is_reported_and_keeps_the_file(self):
        before = self.store.load()
        with mock.patch.object(HistoryStore, "_write", return_value=False):
            self.assertIsNone(self.store.remove(before[0]))
        self.assertEqual(self.store.load(), before)


if __name__ == "__main__":
    unittest.main()
