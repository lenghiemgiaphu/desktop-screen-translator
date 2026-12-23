"""Tray > "What's new" shows the notes of the running version, from source and from the packaged .exe."""
import importlib.util
import unittest
from pathlib import Path

import config as cfg
from core.updates import notes_for_version

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("release_notes", ROOT / "scripts" / "release_notes.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)
SAMPLE = """# Changelog
## [Unreleased]
- next
## [4.0.10] - "ten"
- ten
## [4.0.1] - "one" (2026-12-13)
### Fixed
- one
## v3.1.0 - "old style"
- old
"""


class NotesForVersionTests(unittest.TestCase):
    def test_returns_exactly_one_section(self):
        notes = notes_for_version(SAMPLE, "4.0.1")
        self.assertTrue(notes.startswith("## [4.0.1]"))
        self.assertIn("### Fixed\n- one", notes)
        self.assertNotIn("old", notes)
        self.assertNotIn("ten", notes)

    def test_old_heading_style_and_last_section(self):
        self.assertEqual(notes_for_version(SAMPLE, "3.1.0"), '## v3.1.0 - "old style"\n- old')

    def test_an_unknown_version_gives_nothing_instead_of_other_notes(self):
        for version in ("4.0", "9.9.9", ""):
            self.assertEqual(notes_for_version(SAMPLE, version), "", version)

    def test_the_changelog_describes_the_running_version(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(cfg.APP_VERSION, notes_for_version(text, cfg.APP_VERSION).splitlines()[0])

    def test_the_release_workflow_refuses_a_tag_that_is_not_the_app_version(self):
        notes = release.release_notes("v4.0.1", SAMPLE, "4.0.1")
        self.assertTrue(notes.startswith("### Fixed\n- one") and "SHA256SUMS.txt" in notes, notes)
        short = release.release_notes("v4.0.1", SAMPLE.replace("### Fixed", "Summary\n### Fixed"), "4.0.1")
        self.assertTrue(short.startswith("Summary\n") and "- one" not in short and "/blob/v4.0.1/CHANGELOG.md" in short, short)
        for tag, version in (("v4.0.2", "4.0.1"), ("4.0.1", "4.0.1"), ("v9.9.9", "9.9.9")):       # other version, no "v", no notes
            with self.assertRaises(ValueError):
                release.release_notes(tag, SAMPLE, version)
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertLess(workflow.index("release_notes.py"), workflow.index("build_exe.py"))        # stops before the build

    def test_the_packaged_app_contains_the_changelog(self):
        self.assertIn('(str(ROOT / "CHANGELOG.md"), ".")', (ROOT / "build.spec").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
