"""Qt-free logic behind the manager window, undo stack, re-scan planning and new config keys."""
import unittest

from PIL import Image, ImageDraw

import config as cfg
from core.glossary import KIND_GLOSSARY, Glossary
from core.glossary_view import VIEW_AUTO, available_pairs, build_rows, chip_text, context_label
from core.rescan import (CHANGED_THRESHOLD, MODE_LIVE, MODE_SNAPSHOT, difference, is_blank, plan_smart,
                         thumbnail_hash)
from core.undo import UndoStack


def make_glossary():
    g = Glossary(data={}, kind=KIND_GLOSSARY)
    g.save_translation("历史记录", "zh", "en", "History", pinyin="lì shǐ jì lù", context="browser")
    g.save_translation("Settings", "en", "vi", "Cài đặt")
    g.save_translation("Settings", "en", "zh", "设置", pinyin="shè zhì")
    g.save_translation("Mystery", "und", "vi", "Bí ẩn", context=["browser", "ide"])
    return g


class ViewRowTests(unittest.TestCase):
    def setUp(self):
        self.entries = make_glossary().entries()

    def test_auto_view_uses_each_entrys_own_pair(self):
        rows = {r.entry_id: r for r in build_rows(self.entries)}
        self.assertEqual((rows["GL_0001"].src_text, rows["GL_0001"].tgt_text), ("历史记录", "History"))   # zh -> en, not "vi"
        self.assertEqual((rows["GL_0002"].src_text, rows["GL_0002"].tgt_text), ("Settings", "Cài đặt"))  # prefers vi
        self.assertEqual(rows["GL_0001"].pair, "ZH \u2192 EN")

    def test_translation_column_is_never_empty_for_a_two_language_entry(self):
        for row in build_rows(self.entries):
            self.assertTrue(row.src_text and row.tgt_text, row.entry_id)

    def test_view_as_one_pair_keeps_only_entries_with_both_languages(self):
        rows = build_rows(self.entries, view="en>zh")
        self.assertEqual([(r.entry_id, r.src_text, r.tgt_text) for r in rows], [("GL_0001", "History", "历史记录"), ("GL_0002", "Settings", "设置")])
        reverse = build_rows(self.entries, view="zh>en")
        self.assertEqual({r.entry_id for r in reverse}, {"GL_0001", "GL_0002"})

    def test_pairs_list_every_direction_that_exists(self):
        pairs = {(s, t) for s, t, _n in available_pairs(self.entries)}
        self.assertIn(("zh", "en"), pairs)
        self.assertIn(("en", "zh"), pairs)
        self.assertIn(("en", "vi"), pairs)
        self.assertIn(("und", "vi"), pairs)

    def test_search_matches_every_language_pinyin_and_id(self):
        for needle, expect in (("history", "GL_0001"), ("历史", "GL_0001"), ("lì shǐ", "GL_0001"), ("cài", "GL_0002"),
                               ("shè zhì", "GL_0002"), ("gl_0003", "GL_0003"), ("bí ẩn", "GL_0003")):
            self.assertIn(expect, [r.entry_id for r in build_rows(self.entries, search=needle)], needle)
        self.assertEqual(build_rows(self.entries, search="zzz"), [])

    def test_context_filter_and_multi_context(self):
        self.assertEqual([r.entry_id for r in build_rows(self.entries, context_filter="global")], ["GL_0002"])
        self.assertEqual({r.entry_id for r in build_rows(self.entries, context_filter="ide")}, {"GL_0003"})
        self.assertEqual(context_label(["browser", "ide"]), "Browser, IDE")
        self.assertEqual(context_label(None), "Global")

    def test_undetermined_language_gets_a_question_mark_chip(self):
        self.assertEqual(chip_text("und"), "?")
        self.assertEqual(chip_text("zh"), "ZH")
        self.assertEqual({r.entry_id: r.pair for r in build_rows(self.entries)}["GL_0003"], "? \u2192 VI")

    def test_metadata_columns(self):
        row = {r.entry_id: r for r in build_rows(self.entries)}["GL_0001"]
        self.assertRegex(row.created, r"^\d{4}-\d\d-\d\d$")
        self.assertEqual((row.uses, row.starred), (1, False))

    def test_legacy_database_entries_have_no_metadata(self):
        db = Glossary(data={"UI_001": {"en": "Settings", "zh": "设置", "vi": "Cài đặt"}})
        row = build_rows(db.entries())[0]
        self.assertEqual((row.created, row.uses, row.starred), ("", None, False))


class UndoTests(unittest.TestCase):
    def test_undo_redo_roundtrip_with_a_glossary(self):
        g = Glossary(data={}, kind=KIND_GLOSSARY)
        stack = UndoStack()
        for word in ("aa", "bb", "cc"):
            stack.push(g.snapshot())
            g.save_translation(word + "x", "en", "vi", word.upper())
        self.assertEqual(len(g), 3)
        g.restore(stack.undo(g.snapshot()))
        self.assertEqual(len(g), 2)
        g.restore(stack.redo(g.snapshot()))
        self.assertEqual(len(g), 3)
        self.assertFalse(stack.can_redo)

    def test_limit_and_redo_cleared_by_a_new_edit(self):
        stack = UndoStack(limit=20)
        for i in range(30):
            stack.push(i)
        self.assertEqual(len(stack._undo), 20)
        stack.undo(99)
        self.assertTrue(stack.can_redo)
        stack.push(5)
        self.assertFalse(stack.can_redo)
        self.assertIsNone(UndoStack().undo(1))


def page(draw_text=True):
    img = Image.new("RGB", (200, 100), "white")
    if draw_text:
        d = ImageDraw.Draw(img)
        d.rectangle((10, 10, 150, 40), fill="black")
        d.text((20, 60), "hello", fill="black")
    return img


class RescanPlanTests(unittest.TestCase):
    def test_unchanged_live_grab_is_used(self):
        self.assertEqual(plan_smart(page(), page(), True)[0], MODE_LIVE)

    def test_blank_live_grab_falls_back_to_the_snapshot(self):
        self.assertEqual(plan_smart(page(), page(draw_text=False), True), (MODE_SNAPSHOT, "live grab is blank"))
        self.assertTrue(is_blank(page(draw_text=False)))
        self.assertFalse(is_blank(page()))

    def test_a_different_page_behind_a_closed_menu_falls_back(self):
        other = Image.new("RGB", (200, 100), "white")
        d = ImageDraw.Draw(other)
        for y in range(0, 100, 6):
            d.line((0, y, 200, y), fill=(30, 30, 30))                 # busy page: not blank, but different
        self.assertGreaterEqual(difference(page(), other), CHANGED_THRESHOLD)
        self.assertEqual(plan_smart(page(), other, True), (MODE_SNAPSHOT, "the area changed"))
        self.assertEqual(plan_smart(page(), other, False)[0], MODE_LIVE)    # nothing to lose: no text before

    def test_edge_cases(self):
        self.assertEqual(plan_smart(None, page(), True)[0], MODE_LIVE)
        self.assertEqual(plan_smart(page(), None, True)[0], MODE_SNAPSHOT)
        self.assertEqual(thumbnail_hash(page()), thumbnail_hash(page()))
        self.assertNotEqual(thumbnail_hash(page()), thumbnail_hash(page(draw_text=False)))


class ConfigKeyTests(unittest.TestCase):
    def test_defaults(self):
        d = cfg.sanitize({})
        self.assertEqual((d["unpinned_behavior"], d["keep_rescan_snapshot"]), ("behind", True))
        self.assertEqual((d["overlay_geometry"], d["glossary_header_state"]), ({}, ""))

    def test_geometry_is_validated(self):
        good = {"DISPLAY1": [10, 20, 445, 300]}
        self.assertEqual(cfg.sanitize({"overlay_geometry": good})["overlay_geometry"], good)
        for bad in ("x", {"d": [1, 2]}, {"d": [1, 2, 3, "x"]}, {"d": [1, 2, 10, 10]}, {5: [1, 2, 300, 300]}, {"d": [True, 2, 300, 300]}):
            self.assertEqual(cfg.sanitize({"glossary_geometry": bad})["glossary_geometry"], {}, bad)

    def test_header_state_and_behaviour_are_validated(self):
        self.assertEqual(cfg.sanitize({"glossary_header_state": "QUJD+/=="})["glossary_header_state"], "QUJD+/==")
        self.assertEqual(cfg.sanitize({"glossary_header_state": "not base64!"})["glossary_header_state"], "")
        self.assertEqual(cfg.sanitize({"database_header_state": "A" * 30000})["database_header_state"], "")
        self.assertEqual(cfg.sanitize({"unpinned_behavior": "ontop"})["unpinned_behavior"], "ontop")
        self.assertEqual(cfg.sanitize({"unpinned_behavior": "sideways"})["unpinned_behavior"], "behind")
        self.assertIs(cfg.sanitize({"keep_rescan_snapshot": False})["keep_rescan_snapshot"], False)
        self.assertIs(cfg.sanitize({"keep_rescan_snapshot": "no"})["keep_rescan_snapshot"], True)


if __name__ == "__main__":
    unittest.main()
