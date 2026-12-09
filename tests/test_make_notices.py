import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_notices as mn  # noqa: E402


class NoticesTests(unittest.TestCase):
    def test_requirement_parsing(self):
        text = "PyQt5>=5.15.9,<6\n# comment\n\n-r other.txt\nrapidfuzz>=3.0,<4  # inline\nkeyring; sys_platform=='win32'\npytesseract==0.3.10\n"
        self.assertEqual(mn.requirement_names(text), ["PyQt5", "rapidfuzz", "keyring", "pytesseract"])

    def test_missing_package_is_reported_not_invented(self):
        row = mn.describe("definitely-not-a-real-package-xyz")
        self.assertIn("NOT INSTALLED", row["license"])
        self.assertEqual(row["version"], "-")

    def test_installed_package_uses_metadata(self):
        row = mn.describe("pip")
        self.assertNotEqual(row["version"], "-")
        self.assertTrue(row["license"])

    def test_render_has_disclaimer_and_pyqt_section(self):
        text = mn.render([mn.describe("pip")], "3.12")
        self.assertIn("not legal advice", text)
        self.assertIn("PyQt5", text)


if __name__ == "__main__":
    unittest.main()
