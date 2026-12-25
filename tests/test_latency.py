"""What makes a translation appear sooner: Tesseract started early, one connection for several requests, no thread fights."""
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

import core.ocr_engine as oe
import core.ocr_warm as warm
from core.engines.google import KEEP_ALIVE_S, _TimedRequests
from core.ocr.selector import AutoOcr
from core.ocr.tesseract import TesseractBackend
from core.ocr_packs import damaged_packs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import measure_latency as ml  # noqa: E402

TABLE = "level\tconf\ttext\n5\t96\tSettings\n"
IMAGE = Image.new("L", (40, 20), 255)
real_popen = subprocess.Popen


def program(code):
    """``Popen`` that runs Python code instead of Tesseract; keeps the command it was asked for and the processes."""
    def popen(command, **options):
        process = real_popen([sys.executable, "-c", code], **options)
        popen.commands.append(command)
        popen.processes.append(process)
        return process
    popen.commands, popen.processes = [], []
    return popen


ANSWER = f"import sys; assert sys.stdin.buffer.read()[:4] == b'\\x89PNG'; sys.stdout.write({TABLE!r})"


class WarmStartTests(unittest.TestCase):
    def setUp(self):
        self.starts = warm.WarmStart()
        self.addCleanup(self.starts.clear)

    def use(self, code):
        fake = program(code)
        patcher = mock.patch.object(warm.subprocess, "Popen", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def test_a_waiting_process_reads_the_image_once(self):
        fake = self.use(ANSWER)
        self.starts.start("tess", "eng+vie", (6,))
        self.assertEqual(fake.commands, [["tess", "stdin", "stdout", "-l", "eng+vie", "--psm", "6", "-c", "tessedit_create_tsv=1"]])
        data = self.starts.read("tess", "eng+vie", 6, IMAGE, 20)
        self.assertEqual((data["text"], data["conf"]), (["Settings"], [96]))
        self.assertIsNone(self.starts.read("tess", "eng+vie", 6, IMAGE, 20))

    def test_a_process_with_other_languages_mode_or_program_is_not_used(self):
        self.use(ANSWER)
        self.starts.start("tess", "eng", (6,))
        for key in (("tess", "vie", 6), ("tess", "eng", 7), ("other", "eng", 6)):
            self.assertIsNone(self.starts.read(*key, IMAGE, 20))

    def test_a_second_hotkey_keeps_the_waiting_process_and_a_new_language_replaces_it(self):
        fake = self.use(ANSWER)
        self.starts.start("tess", "eng", (6,))
        self.starts.start("tess", "eng", (6,))
        self.assertEqual(len(fake.processes), 1)
        self.starts.start("tess", "vie", (6,))
        self.assertIsNotNone(fake.processes[0].poll())
        self.assertIsNone(fake.processes[1].poll())

    def test_a_failure_falls_back_and_is_given_up_at_the_third_or_at_a_time_out(self):
        for code, tries in (("import sys; sys.exit(1)", 3), ("print('no table')", 3), ("import time; time.sleep(60)", 1)):
            with self.subTest(code):
                starts, fake = warm.WarmStart(), self.use(code)
                for _ in range(5):
                    starts.start("tess", "eng", (6,))
                    self.assertIsNone(starts.read("tess", "eng", 6, IMAGE, 20 if tries > 1 else 0.5))
                self.assertEqual(len(fake.processes), tries)
                self.assertTrue(all(p.poll() is not None for p in fake.processes))

    def test_only_failures_in_a_row_count(self):
        for code in ("import sys; sys.exit(1)", "import sys; sys.exit(1)", ANSWER) * 3:
            fake = self.use(code)
            self.starts.start("tess", "eng", (6,))
            self.assertEqual(len(fake.processes), 1)
            self.starts.read("tess", "eng", 6, IMAGE, 20)

    def test_a_used_process_is_replaced_and_there_are_never_more_than_asked_for(self):
        fake = self.use(ANSWER)
        self.starts.keep = True
        self.starts.start("tess", "eng", (6, 7))
        self.assertEqual(self.starts.read("tess", "eng", 6, IMAGE, 20)["text"], ["Settings"])
        self.assertIsNone(self.starts.read("tess", "eng", 11, IMAGE, 20))          # a second pass: takes the ordinary way
        self.starts._renew()
        self.assertEqual([c[6] for c in fake.commands], ["6", "7", "6"])
        self.starts.start("tess", "eng", (6, 7))                                   # the next hotkey: everything is there
        self.assertEqual(len(fake.commands), 3)
        self.starts.start("tess", "vie", (6, 7))                                   # other languages in Settings
        self.assertTrue(all(p.poll() is not None for p in fake.processes[:3]))
        self.assertEqual([c[6] for c in fake.commands[3:]], ["6", "7"])

    def test_nothing_starts_again_after_the_application_has_closed_it(self):
        fake = self.use(ANSWER)
        self.starts.keep = True
        self.starts.start("tess", "eng", (6,))
        self.starts.clear()
        self.starts._renew()                                                       # a scan that ends during the exit
        self.assertEqual(len(fake.processes), 1)
        self.assertIsNotNone(fake.processes[0].poll())

    def test_kept_processes_are_stopped_after_a_long_pause(self):
        fake = self.use(ANSWER)
        starts = warm.WarmStart(idle=0.05)
        starts.keep = True
        starts.start("tess", "eng", (6,))
        fake.processes[0].wait(20)

    def test_a_cancelled_capture_leaves_no_process(self):
        fake = self.use(ANSWER)
        starts = warm.WarmStart(max_wait=0.05)
        starts.start("tess", "eng", (6,))
        fake.processes[0].wait(20)                       # stopped by the timer, nobody sent it an image
        self.assertIsNone(starts.read("tess", "eng", 6, IMAGE, 1))

    def test_a_missing_program_is_no_error(self):
        with mock.patch.object(warm.subprocess, "Popen", side_effect=FileNotFoundError):
            self.starts.start("nowhere", "eng", (6,))
        self.assertIsNone(self.starts.read("nowhere", "eng", 6, IMAGE, 1))

    def test_windows_line_ends_do_not_change_the_table(self):
        self.use(f"import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({TABLE!r}.replace('\\n', '\\r\\n').encode())")
        self.starts.start("tess", "eng", (6,))
        self.assertEqual(self.starts.read("tess", "eng", 6, IMAGE, 20)["text"], ["Settings"])


class EngineTests(unittest.TestCase):
    def test_only_the_first_engine_of_the_plan_is_prepared(self):
        first, second = mock.Mock(), mock.Mock()
        AutoOcr({"tesseract": first, "windows": second}).warm_up()
        first.warm_up.assert_called_once_with()
        second.warm_up.assert_not_called()

    def test_a_program_that_answered_is_not_asked_again_until_the_path_changes(self):
        with mock.patch.object(oe, "pytesseract") as fake:
            fake.pytesseract.tesseract_cmd = "one"
            backend = TesseractBackend(oe.OcrEngine())
            self.assertTrue(backend.is_available() and backend.is_available())
            self.assertEqual(fake.get_tesseract_version.call_count, 1)
            fake.pytesseract.tesseract_cmd = "two"
            fake.get_tesseract_version.side_effect = OSError
            self.assertFalse(backend.is_available() or backend.is_available())
            self.assertEqual(fake.get_tesseract_version.call_count, 3)         # missing: look again, it may be installed now

    def test_tesseract_gets_one_thread_unless_the_user_chose_another_number(self):
        for given, expected in (({}, "1"), ({"OMP_THREAD_LIMIT": "3"}, "3")):
            with mock.patch.object(oe, "pytesseract") as fake, mock.patch.dict(oe.os.environ, given):
                if not given:
                    oe.os.environ.pop("OMP_THREAD_LIMIT", None)
                oe.limit_threads()
                self.assertEqual(fake.pytesseract.environ["OMP_THREAD_LIMIT"], expected)
                self.assertEqual("OMP_THREAD_LIMIT" in oe.os.environ, bool(given))     # nobody else is limited

    @unittest.skipUnless(oe.OcrEngine.is_available(), "needs Tesseract")
    def test_real_tesseract_reads_the_same_with_and_without_the_head_start(self):
        image = Image.new("RGB", (300, 120), "white")
        for i, line in enumerate(("New window", "Open settings", "Close the tab")):
            ImageDraw.Draw(image).text((10, 10 + 36 * i), line, fill="black", font_size=18)
        backend = TesseractBackend(oe.OcrEngine())
        cold = backend.recognize(image)
        with mock.patch.object(oe.pytesseract, "image_to_data", side_effect=AssertionError("the ordinary way was used")):
            backend.warm_up()
            early = backend.recognize(image)
        self.assertTrue(cold.blocks)
        self.assertEqual(early.blocks, cold.blocks)


class DamagedPackTests(unittest.TestCase):
    def test_a_pack_saved_as_text_or_cut_off_is_found_and_a_good_one_is_not(self):
        head = struct.pack("<i4q", 4, -1, 36, 200, -1)
        good = head + bytes(range(256)) * 2
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict("os.environ", {"TESSDATA_PREFIX": folder}):
            files = {"good": good, "text": good.decode("utf-8", "replace").encode("utf-8"), "cut": good[:100], "empty": b"",
                     "web": b"<!DOCTYPE html><html>not found</html>" * 20}
            for name, data in files.items():
                (Path(folder) / f"{name}.traineddata").write_bytes(data)
            self.assertEqual(damaged_packs("tess", [*files, "missing"]), ["text", "cut", "empty", "web"])

    def test_an_unknown_folder_gives_no_warning(self):
        with mock.patch.dict("os.environ"):
            os.environ.pop("TESSDATA_PREFIX", None)
            self.assertEqual(damaged_packs("", ["eng"]), [])
            self.assertEqual(damaged_packs("/nowhere/tesseract", ["eng"]), [])


class ConnectionTests(unittest.TestCase):
    """``_TimedRequests`` against a local server that counts connections."""

    def setUp(self):
        try:
            import requests
        except ImportError:
            self.skipTest("requests is not installed")
        test = self
        self.connections, self.cookies, self.hang_up = [], [], False

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                test.connections.append(self.client_address)

            def do_GET(self):
                test.cookies.append(self.headers.get("Cookie"))
                self.send_response(200)
                self.send_header("Set-Cookie", "id=1")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")
                self.close_connection = test.hang_up       # without telling the client

            def log_message(self, *_args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.now = 1000.0
        self.web = _TimedRequests(requests, clock=lambda: self.now)
        self.addCleanup(lambda: self.web._idle and self.web._idle.close())
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"

    def test_requests_share_a_connection_but_no_cookie(self):
        self.assertEqual([self.web.get(self.url).text for _ in range(3)], ["ok"] * 3)
        self.assertEqual(len(self.connections), 1)
        self.assertEqual(self.cookies, [None] * 3)

    def test_an_old_connection_is_not_trusted(self):
        self.web.get(self.url)
        self.now += KEEP_ALIVE_S + 1
        self.web.get(self.url)
        self.assertEqual(len(self.connections), 2)

    def test_a_connection_closed_by_the_service_is_replaced(self):
        self.hang_up = True
        self.web.get(self.url)
        time.sleep(0.05)
        self.assertEqual(self.web.get(self.url).text, "ok")
        self.assertEqual(len(self.connections), 2)

    def test_a_broken_reused_connection_is_tried_once_more_but_a_new_one_is_not(self):
        import requests
        broken = mock.Mock()
        broken.get.side_effect = requests.exceptions.ConnectionError
        self.web._idle, self.web._idle_since = broken, self.now
        self.assertEqual(self.web.get(self.url).text, "ok")
        broken.close.assert_called_once_with()
        self.web._idle.close()
        self.web._idle = None
        with mock.patch.object(requests, "Session", return_value=broken), self.assertRaises(requests.exceptions.ConnectionError):
            self.web.get(self.url)
        self.assertEqual(broken.get.call_count, 2)

    def test_a_time_out_is_not_repeated(self):
        import requests
        slow = mock.Mock()
        slow.get.side_effect = requests.exceptions.ReadTimeout
        self.web._idle, self.web._idle_since = slow, self.now
        with self.assertRaises(requests.exceptions.ReadTimeout):
            self.web.get(self.url)
        self.assertEqual(self.connections, [])


class ComparisonTests(unittest.TestCase):
    @staticmethod
    def run_of(ms, output="x", cpu=100.0):
        return {"meta": {}, "scans": {name: [{"total": ms * k + i, "cpu": cpu, "output": output} for i in range(5)]
                                      for k, name in ((1, "a"), (2, "b"))}}

    def test_rule(self):
        base = self.run_of(200)
        faster = ml.compare(base, self.run_of(100), reps=200)
        self.assertTrue(faster["gain"] and faster["same_output"] and not faster["victims"])
        self.assertAlmostEqual(faster["ratio"], 0.5, places=1)
        self.assertFalse(ml.compare(base, base, reps=200)["gain"])
        self.assertEqual(ml.compare(base, self.run_of(260), reps=200)["victims"], ["a", "b"])
        self.assertFalse(ml.compare(base, self.run_of(100, output="y"), reps=200)["same_output"])
        self.assertEqual(ml.compare(base, self.run_of(100, cpu=150.0), reps=200)["cpu_ratio"], 1.5)
        json.dumps(faster)


if __name__ == "__main__":
    unittest.main()
