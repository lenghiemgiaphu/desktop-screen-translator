"""scripts/make_screenshots.py: Qt-free checks always, one real offscreen render when PyQt5 is installed."""
import io
import json
import os
import re
import subprocess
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

    def test_the_committed_pictures_are_the_ones_the_script_makes(self):
        manifest = json.loads((ms.OUT / "MANIFEST.json").read_text(encoding="utf-8"))
        expected = {ms.file_name(name) for name in ms.SHOTS}
        self.assertEqual({shot["file"] for shot in manifest["shots"]}, expected)
        self.assertEqual({p.name for p in ms.OUT.iterdir()} - {"MANIFEST.json"}, expected)

    def test_every_picture_of_the_readme_exists_and_has_a_description(self):
        """The link test of the repository reads Markdown links only; the README shows its pictures with <img>."""
        images = re.findall(r"<img ([^>]*)>", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertGreater(len(images), 10)
        for image in images:
            source = re.search(r'src="([^"]+)"', image)
            self.assertTrue(source and (ROOT / source.group(1)).is_file(), image)
            self.assertRegex(image, r'alt="[^"]{10,}"')

    def test_no_picture_shows_a_label_of_the_user_study(self):
        """A participant may open the README before the session: the pictures must not translate a task card."""
        cards = re.findall(r"^\| T\d+ \| \d \| [^|]+ \| ([^|]+) \|", (ROOT / "study" / "task_cards.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(len(cards), 12)
        text = (ROOT / "scripts" / "make_screenshots.py").read_text(encoding="utf-8")
        for label in [*cards, "Staged Changes", "Freeze Panes"]:                 # the last two are close relatives of T1 and T7
            self.assertNotIn(f'"{label}"', text)

    def test_the_script_draws_no_part_of_the_application(self):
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

    def test_importing_the_script_does_not_scale_the_other_qt_tests(self):
        code = "import os, make_screenshots; print(os.environ.get('QT_SCALE_FACTOR'))"
        env = {k: v for k, v in os.environ.items() if k != "QT_SCALE_FACTOR"}
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "scripts", env=env, capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.strip(), "None")

    def test_unknown_shot_is_rejected(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ms.main(["--only", "nonsense"])


@unittest.skipUnless(ms.qt_available(), "PyQt5 not installed: the offscreen render is UNVERIFIED here")
class RenderTests(unittest.TestCase):
    def test_one_real_overlay_is_rendered_to_a_png_and_recorded_in_the_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ms.main(["--only", "overlay-academic_light", "--out", d]), 0)
            png = Path(d) / "overlay-academic_light.png"
            self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            manifest = json.loads((Path(d) / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertIn("NOT Windows desktop captures", manifest["note"])
            self.assertEqual(manifest["shots"][0]["widget"], "MultiLineOverlay")
            self.assertTrue(re.match(r"\d+\.\d+\.\d+", manifest["qt"]))

    def test_the_animated_capture_shows_what_tesseract_read_on_the_drawn_screen(self):
        import config
        from core.ocr_engine import OcrEngine, available_languages
        tesseract = config.find_tesseract()
        if not tesseract:
            self.skipTest("Tesseract is not installed")
        OcrEngine.set_tesseract(tesseract)
        if "vie" not in available_languages(["eng", "vie"]):
            self.skipTest("the Vietnamese pack of Tesseract is not installed")
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        shot = ms.shoot_flow(app)
        try:
            self.assertEqual([r.source_text for r in shot.widgets[0].results], ms.OVERLAY_LINES)
            self.assertTrue(all(r.ok for r in shot.widgets[0].results))
        finally:
            shot.close()


if __name__ == "__main__":
    unittest.main()
