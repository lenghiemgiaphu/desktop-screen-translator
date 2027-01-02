"""python main.py --demo: the whole flow offline on bundled SYNTHETIC images, glossary + memory only."""
import json
import socket
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import config
from core import demo
from core.translator import Source

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_demo_images  # noqa: E402


def no_network(*args, **kwargs):
    raise AssertionError("the demo must not open a network connection")


class DemoTests(unittest.TestCase):
    def run_it(self, **kw):
        with mock.patch.object(socket, "socket", no_network), mock.patch.object(socket, "create_connection", no_network):
            return demo.run_demo(**kw)

    def test_the_demo_never_touches_the_network(self):
        text = self.run_it(use_ocr=False)
        self.assertIn("offline demo", text)

    def test_context_changes_the_answer_for_the_same_word(self):
        translator = demo.build_translator()
        scenes, _ = demo.load_scenes()
        by_id = {s.id: s for s in scenes}
        ide = demo.run_scene(by_id["vscode_git"], translator, "Vietnamese")
        office = demo.run_scene(by_id["excel_sheet"], translator, "Vietnamese")
        self.assertEqual((ide.domain, office.domain), ("ide", "office"))
        branch_ide = next(r for r in ide.rows if r[0] == "Branch")
        branch_office = next(r for r in office.rows if r[0] == "Branch")
        self.assertEqual(branch_ide[1], "Nhánh mã nguồn")
        self.assertEqual(branch_office[1], "Chi nhánh")
        self.assertNotEqual(branch_ide[1], branch_office[1])

    def test_memory_answers_a_templated_line_and_an_unknown_line_gets_no_invented_answer(self):
        text = self.run_it(use_ocr=False)
        self.assertRegex(text, r"9 files changed\s+=> Đã thay đổi 9 tệp\s+\[translation memory\]")
        self.assertRegex(text, r"Quokka sync\s+=> -\s+\[no offline answer\]")

    def test_the_online_backend_is_refused_and_nothing_is_cached_as_an_answer(self):
        translator = demo.build_translator()
        result = translator.translate_texts(["Quokka sync"], "Vietnamese")[0]
        self.assertIs(result.source, Source.ERROR)

    def test_without_ocr_the_text_is_labelled_as_known_text_not_ocr(self):
        text = self.run_it(use_ocr=False)
        self.assertIn("this is NOT OCR", text)
        self.assertIn("known text (not OCR)", text)
        self.assertNotIn("ocr:", text)

    def test_with_an_ocr_backend_its_lines_are_what_gets_translated(self):
        scenes, _ = demo.load_scenes()
        scene = next(s for s in scenes if s.id == "excel_sheet")
        translator = demo.build_translator()
        fake = ("fake", lambda image: ["Merge Cells", "Branch"])            # reads two of the four lines, in another order
        rep = demo.run_scene(scene, translator, "Vietnamese", fake)
        self.assertEqual(rep.text_source, "ocr:fake")
        self.assertEqual([r[0] for r in rep.rows], ["Merge Cells", "Branch"])
        self.assertEqual(rep.rows[1][1], "Chi nhánh")

    def test_a_broken_ocr_detection_degrades_to_the_known_text(self):
        with mock.patch("core.ocr_engine.OcrEngine", side_effect=RuntimeError("boom")), \
                mock.patch("config.find_tesseract", return_value="/nonexistent/tesseract"):
            self.assertIsNone(demo.detect_ocr())

    def test_another_target_language_is_supported(self):
        text = self.run_it(target="Chinese (Simplified)", use_ocr=False)
        self.assertIn("Target language: Chinese (Simplified)", text)

    def test_demo_images_are_real_png_files_that_match_demo_json_and_the_generator(self):
        scenes, doc = demo.load_scenes()
        self.assertTrue(doc["synthetic"])
        self.assertIn("SYNTHETIC", doc["caption"])
        self.assertEqual([s.id for s in scenes], [s["id"] for s in make_demo_images.SCENES])
        for scene, source in zip(scenes, make_demo_images.SCENES):
            self.assertEqual(scene.lines, source["lines"])
            with Image.open(scene.image) as im:
                self.assertEqual(im.format, "PNG")
                self.assertGreaterEqual(min(im.size), 100)

    def test_generator_is_reproducible_in_a_temp_folder(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(make_demo_images.main(Path(d)), 0)
            self.assertEqual(json.loads((Path(d) / "demo.json").read_text(encoding="utf-8"))["scenes"][0]["id"], "vscode_git")
            self.assertTrue((Path(d) / "vscode_git.png").is_file())

    def test_main_demo_flag_prints_and_exits_zero_without_qt(self):
        proc = subprocess.run([sys.executable, str(ROOT / "main.py"), "--demo"], cwd=str(ROOT), capture_output=True,
                              text=True,  encoding="utf-8", timeout=120, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(proc.returncode, 0, proc.stderr[-400:])
        self.assertIn(f"Contextual UI Screen Translator {config.APP_VERSION} - offline demo", proc.stdout)
        self.assertIn("Chi nhánh", proc.stdout)
        self.assertNotIn("PyQt5", proc.stderr)


if __name__ == "__main__":
    unittest.main()
