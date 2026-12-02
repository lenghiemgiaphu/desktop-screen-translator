"""WP7: the bundled database.json keeps curated, consistent Pinyin."""
import json
import re
import unittest
from pathlib import Path

from core.pronunciation import pinyin_available, to_pinyin

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "database.json").read_text(encoding="utf-8"))
# curated values that are allowed to differ from pypinyin's default reading (heteronyms etc.)
PINYIN_WHITELIST = {}


class DatabasePinyinTests(unittest.TestCase):
    def test_ids_are_not_renumbered(self):
        self.assertIn("UI_031", DATA)
        self.assertNotIn("UI_030", DATA)                      # simply missing, never reused
        self.assertEqual(len(DATA), 31)

    def test_known_corrections(self):
        self.assertEqual(DATA["UI_001"]["pinyin"], "rèn wù guǎn lǐ qì")      # 任务 = rèn wù
        self.assertEqual(DATA["UI_007"]["pinyin"], "xià zài nèi róng")
        self.assertEqual(DATA["UI_002"]["pinyin"], "dǎ kāi xīn de biāo qiān yè")

    def test_style_is_consistent_without_pypinyin(self):
        """lower case, one space between syllables, one syllable per Chinese character."""
        for entry_id, entry in DATA.items():
            pinyin, zh = entry.get("pinyin"), entry.get("zh")
            if not pinyin:
                continue
            self.assertEqual(pinyin, pinyin.lower(), entry_id)
            self.assertNotRegex(pinyin, r"\s{2,}|^\s|\s$", entry_id)
            syllables = pinyin.split(" ")
            self.assertEqual(len(syllables), len(re.findall(r"[\u4e00-\u9fff]", zh)), f"{entry_id} {zh} / {pinyin}")

    @unittest.skipUnless(pinyin_available(), "pypinyin is not installed")
    def test_every_curated_pinyin_matches_pypinyin(self):
        for entry_id, entry in DATA.items():
            if entry.get("pinyin") and entry.get("zh"):
                expected = PINYIN_WHITELIST.get(entry_id, to_pinyin(entry["zh"]))
                self.assertEqual(entry["pinyin"], expected, f"{entry_id} {entry['zh']}")


if __name__ == "__main__":
    unittest.main()
