"""The annotation page: what it lists, what it saves, and who may talk to it. The pictures are generated, they are not data."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import annotate_page as page  # noqa: E402
import screens_tools as st  # noqa: E402

FORM = {"name": "a.png", "category": "dark_mode", "app": "Demo", "theme": "dark", "scale_percent": "150", "lang": "en",
        "annotator": "ann1", "text": "File\n\n  Save as...  \n", "no_personal_data": True}


class PageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.inbox = Path(tmp.name) / "screens", Path(tmp.name) / "inbox"
        self.inbox.mkdir()
        Image.new("RGB", (120, 60), "navy").save(self.inbox / "a.png", dpi=(144, 144))
        Image.new("RGB", (120, 60), "gray").save(self.inbox / "b.png")
        (self.inbox / "notes.txt").write_text("private", encoding="utf-8")
        (self.inbox / "broken.png").write_bytes(b"not a picture")
        server, self.address = page.make_server(self.inbox, self.root)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def ask(self, path, data=None, host=None, address=None):
        request = urllib.request.Request((address or self.address) + path, None if data is None else json.dumps(data).encode())
        if host:
            request.add_header("Host", host)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=10) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, exc.read()

    def state(self):
        return json.loads(self.ask("state")[1])

    def test_a_picture_goes_from_the_inbox_to_the_second_person(self):
        self.assertEqual({w["name"]: w["scale_percent"] for w in self.state()["waiting"]}, {"a.png": 150, "b.png": None})
        status, body = self.ask("add", FORM)
        self.assertEqual(status, 200, body)
        after = self.state()
        self.assertEqual([w["name"] for w in after["waiting"]], ["b.png"])
        row = after["rows"][0]
        self.assertEqual((row["lines"], row["theme"], row["scale_percent"], row["status"]), (["File", "Save as..."], "dark", 150, "annotated"))
        self.assertTrue((self.inbox / "a.png").is_file())                           # the inbox is only read
        self.assertEqual(self.ask("picture/saved/" + row["id"])[0], 200)
        self.assertEqual(self.ask("check", {"id": row["id"], "text": "File", "checker": "ann1"})[0], 400)
        self.assertEqual(self.ask("check", {"id": row["id"], "text": "File\nSave as…", "checker": "ann2"})[0], 200)
        self.assertEqual(self.state()["rows"][0]["status"], "checked")

    def test_the_rules_of_the_set_apply(self):
        for change in ({"no_personal_data": False}, {"text": ""}, {"category": "small_font"}, {"scale_percent": "big"}, {"name": "c.png"}):
            with self.subTest(change):
                status, body = self.ask("add", {**FORM, **change})
                self.assertEqual(status, 400)
                self.assertTrue(json.loads(body)["error"])
        self.assertEqual(st.read_annotations(self.root), [])

    def test_other_websites_and_other_files_get_nothing(self):
        base = self.address.rsplit("/", 2)[0]
        self.assertEqual(self.ask("/state", address=base)[0], 403)                 # without the key
        self.assertEqual(self.ask("state", host="evil.example")[0], 403)            # a foreign name that points to 127.0.0.1
        for name in ("notes.txt", "..%2Finbox%2Fnotes.txt", "..%2F..%2Fa.png"):
            with self.subTest(name):
                self.assertEqual(self.ask("picture/inbox/" + name)[0], 404)


class RealScreensLatencyTests(unittest.TestCase):
    def test_the_annotated_pictures_become_the_cases_and_the_report_groups_them(self):
        with mock.patch.dict(os.environ):
            import measure_latency as ml
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(st, "DATA", Path(tmp)), \
                mock.patch.object(st.read_annotations, "__defaults__", (Path(tmp),)), \
                mock.patch.object(st.check_rows, "__defaults__", (Path(tmp), True, True)):
            with self.assertRaisesRegex(SystemExit, "NOT RUN"):
                ml.real_screens()
            source = Path(tmp) / "x.png"
            picture = Image.new("RGB", (120, 60), "white")
            ImageDraw.Draw(picture).text((5, 5), "File", fill="black")
            picture.save(source)
            page.an.add(source, "menu", "en", "Demo", "ann1", ["File"], Path(tmp), confirm_no_personal_data=True)
            images, categories = ml.real_screens()
        self.assertEqual([i.size for i in images.values()], [(120, 60)])
        scans = {n: [{"total": 100.0, "cpu": 0, "stages": {"ocr": 80.0}, "passes": 1, "lines": 1}] for n in images}
        meta = {"system": "x", "python": "3", "cores": 1, "ocr_languages": "eng", "engine": "instant", "rounds": 1, "drag_ms": 300,
                "first_scan_ms": 1.0, "data": "REAL screenshots", "categories": categories}
        text = ml.report({"meta": meta, "scans": scans})
        self.assertIn("menu (1 images)", text)
        self.assertIn("REAL screenshots", text)
        self.assertNotIn("SYNTHETIC", text)
        self.assertEqual(ml.p95([float(i) for i in range(1, 21)]), 19.0)

    def test_the_offline_engine_is_loaded_before_the_first_scan_or_refuses(self):
        import measure_latency as ml
        from core import offline_models
        from core.engines import local_model
        with mock.patch.object(offline_models.ModelStore, "is_installed", return_value=False), self.assertRaisesRegex(SystemExit, "NOT RUN"):
            ml.offline_engine()
        loaded = mock.Mock()
        loaded.translate.side_effect = lambda texts: [x.upper() for x in texts]
        with mock.patch.object(offline_models.ModelStore, "is_installed", return_value=True), \
                mock.patch.object(local_model, "runtime_available", return_value=True), mock.patch.object(local_model, "load", return_value=loaded):
            engine = ml.offline_engine()
            loaded.translate.assert_called_once()
            self.assertEqual(engine("a\nb", "en", "vi"), "A\nB")


if __name__ == "__main__":
    unittest.main()
