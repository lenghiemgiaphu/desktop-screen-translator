"""One version number: config.APP_VERSION is the source of truth; the other places must agree with it."""
import re
import unittest
from pathlib import Path

import config

ROOT = Path(__file__).resolve().parent.parent


class VersionConsistencyTests(unittest.TestCase):
    def test_citation_cff_version_matches_app_version(self):
        text = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        match = re.search(r'^version:\s*"?([^"\n]+)"?\s*$', text, re.MULTILINE)
        self.assertIsNotNone(match, "CITATION.cff has no version field")
        self.assertEqual(match.group(1).strip(), config.APP_VERSION)

    def test_installer_default_version_matches_app_version(self):
        text = (ROOT / "installer" / "ContextualUITranslator.iss").read_text(encoding="utf-8")
        match = re.search(r'#define AppVersion "([^"]+)"', text)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), config.APP_VERSION)

    def test_changelog_has_a_section_for_this_version(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## [{config.APP_VERSION}]", text)

    def test_citation_points_at_files_that_exist(self):
        text = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        self.assertNotIn("README section 0", text)          # section 0 lives in DESCRIPTION.md
        self.assertTrue((ROOT / "DESCRIPTION.md").exists())
        self.assertRegex((ROOT / "DESCRIPTION.md").read_text(encoding="utf-8"), r"(?m)^## 0\. ")


if __name__ == "__main__":
    unittest.main()
