"""scripts/make_screenshots.py: Qt-free checks always, one real offscreen render when PyQt5 is installed."""
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_screenshots as ms  # noqa: E402


class StaticTests(unittest.TestCase):
    def test_shot_names_and_builders_agree(self):
        self.assertEqual(set(ms.SHOTS), set(ms.builders()))
        self.assertEqual(len(ms.SHOTS), len(set(ms.SHOTS)))

    def test_themes_exist_in_the_app(self):
        from ui import styles
        self.assertTrue(set(ms.THEMES) <= set(styles.THEMES))

    def test_generated_pictures_never_overwrite_the_owners_windows_captures(self):
        self.assertEqual(ms.OUT, ROOT / "assets" / "generated")
        text = (ROOT / "scripts" / "make_screenshots.py").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"#[0-9a-fA-F]{6}\b")                      # no colours: the widgets draw themselves
        self.assertNotIn("ImageDraw", text)                                   # nothing is painted by the script
        self.assertNotIn("Image.new", text)

    def test_list_works_without_qt(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(ms.main(["--list"]), 0)
        self.assertEqual(buf.getvalue().split(), ms.SHOTS)

    def test_without_qt_it_says_so_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ms, "qt_available", return_value=False):
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(ms.main(["--out", d]), 2)
            self.assertIn("PyQt5 is not installed", err.getvalue())
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_unknown_shot_is_rejected(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ms.main(["--only", "nonsense"])


@unittest.skipUnless(ms.qt_available(), "PyQt5 not installed: the offscreen render is UNVERIFIED here")
class RenderTests(unittest.TestCase):
    def test_one_real_overlay_is_rendered_to_a_png_and_recorded_in_the_manifest(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ms.main(["--only", "overlay-academic_light", "--out", d]), 0)
            png = Path(d) / "overlay-academic_light.png"
            self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            manifest = json.loads((Path(d) / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertIn("NOT Windows desktop captures", manifest["note"])
            self.assertEqual(manifest["shots"][0]["widget"], "MultiLineOverlay")
            self.assertTrue(re.match(r"\d+\.\d+\.\d+", manifest["qt"]))


if __name__ == "__main__":
    unittest.main()
