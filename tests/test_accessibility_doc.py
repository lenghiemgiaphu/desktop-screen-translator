"""docs/ACCESSIBILITY.md states the numbers the audit script measures today, and keeps its "not tested" promise."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import audit_accessibility as audit  # noqa: E402


class AccessibilityDocTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit.run()
        text = (ROOT / "docs" / "ACCESSIBILITY.md").read_text(encoding="utf-8")
        cls.text = text
        cls.block = text.split("<!-- audit:start -->")[1].split("<!-- audit:end -->")[0]

    def test_contrast_numbers_match(self):
        c = self.report["contrast"]
        self.assertEqual(c["failures"], [])
        self.assertIn(f"{c['pairs_checked']} (text, background)", self.block)
        self.assertIn(f"over {len(c['themes'])} themes", self.block)
        self.assertIn(f"lowest text ratio is {c['lowest_text_ratio']}", self.block)

    def test_control_and_name_counts_match(self):
        t = self.report["totals"]
        self.assertIn(f"{t['controls']} controls", self.block)
        self.assertIn(f"in {t['files']} `ui/` files", self.block)
        self.assertIn(f"{t['controls_with_accessible_name']} of them get an accessible name", self.block)
        self.assertIn(f"{t['input_controls_without_accessible_name']} line edits", self.block)
        self.assertIn(f"{len(t['icon_only_buttons_without_accessible_name'])} icon-only buttons", self.block)

    def test_keyboard_and_high_contrast_claims_match(self):
        t = self.report["totals"]
        self.assertIn(f"{t['shortcut_definitions']} shortcut definitions", self.block)
        self.assertIn(f"**{t['tab_order_calls']}** `setTabOrder` calls", self.block)
        responds = self.report["high_contrast"]["responds_to_system_high_contrast"]
        self.assertEqual("does not react" in self.block, not responds)

    def test_the_page_never_claims_to_be_accessible_and_lists_what_was_not_tested(self):
        self.assertIn("must not be described as \"accessible\"", self.text)
        section = self.text.split("## Not tested")[1]
        self.assertGreaterEqual(len(re.findall(r"(?m)^\d+\. ", section)), 6)
        self.assertIn("Narrator", section)

    def test_every_named_shortcut_exists_in_the_source(self):
        found = {s for f in self.report["per_file"].values() for s in f["shortcuts"]}
        for key in ("Ctrl+S", "Ctrl+K", "Ctrl+R", "Ctrl+E", "Ctrl+M", "Ctrl+A"):
            self.assertTrue(any(key in s for s in found), key)


if __name__ == "__main__":
    unittest.main()
