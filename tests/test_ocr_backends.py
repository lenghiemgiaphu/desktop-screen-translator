"""OCR backend layer: selection plans, fallback on empty / weak results, parsers, graceful absence."""
import sys
import unittest
from unittest import mock

from PIL import Image, ImageDraw, ImageFont

from core.ocr.base import OcrBackend, has_cjk, result_from_words, result_quality
from core.ocr.onnx_ocr import OnnxBackend, parse_rapidocr_output
from core.ocr.selector import AutoOcr, plan_backends, sanitize_mode
from core.ocr.uia import UiaNode, select_texts, texts_for_region, walk_foreground
from core.ocr.windows_ocr import WindowsOcrBackend
from core.ocr_engine import OcrBlock, OcrLine, OcrResult, OcrWord


def make_result(text, conf, backend="x"):
    w = OcrWord(text, 0, 0, 10 * len(text), 12, conf)
    return OcrResult(blocks=[OcrBlock(text, [OcrLine([w])], "item")], mean_conf=conf, backend=backend) if text else OcrResult(backend=backend)


class FakeBackend(OcrBackend):
    def __init__(self, bid, result=None, available=True, error=None):
        self.id, self.label = bid, bid
        self._result, self._available, self._error = result, available, error
        self.calls = 0

    def is_available(self):
        return self._available

    def recognize(self, image):
        self.calls += 1
        if self._error:
            raise self._error
        return self._result


IMG = Image.new("RGB", (40, 20), "white")


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.b = {k: FakeBackend(k) for k in ("tesseract", "onnx", "windows")}

    def ids(self, mode, langs=()):
        return [x.id for x in plan_backends(mode, self.b, langs)]

    def test_modes(self):
        self.assertEqual(self.ids("tesseract"), ["tesseract"])
        self.assertEqual(self.ids("windows"), ["windows", "tesseract"])
        self.assertEqual(self.ids("onnx"), ["onnx", "tesseract"])
        self.assertEqual(self.ids("auto"), ["tesseract", "onnx", "windows"])

    def test_auto_prefers_onnx_for_cjk_packs(self):
        self.assertEqual(self.ids("auto", ["eng", "chi_sim"])[0], "onnx")
        self.assertEqual(self.ids("auto", ["eng", "vie"])[0], "tesseract")

    def test_missing_backends_are_skipped(self):
        self.b["onnx"]._available = False
        self.assertEqual(self.ids("onnx"), ["tesseract"])
        self.assertEqual(self.ids("auto"), ["tesseract", "windows"])

    def test_invalid_mode_becomes_auto(self):
        self.assertEqual(sanitize_mode("nonsense"), "auto")
        self.assertEqual(sanitize_mode(None), "auto")

    def test_tesseract_is_kept_as_last_resort_even_if_unavailable(self):
        for b in self.b.values():
            b._available = False
        self.assertEqual(self.ids("auto"), ["tesseract"])


class AutoOcrTests(unittest.TestCase):
    def test_a_confident_first_backend_stops_the_search(self):
        t = FakeBackend("tesseract", make_result("Hello world", 90, "tesseract"))
        o = FakeBackend("onnx", make_result("Hello", 99, "onnx"))
        ocr = AutoOcr({"tesseract": t, "onnx": o}, "auto")
        self.assertEqual(ocr.recognize(IMG).backend, "tesseract")
        self.assertEqual(o.calls, 0)

    def test_empty_result_falls_through(self):
        t = FakeBackend("tesseract", make_result("", 0, "tesseract"))
        o = FakeBackend("onnx", make_result("你好世界", 95, "onnx"))
        ocr = AutoOcr({"tesseract": t, "onnx": o}, "auto")
        self.assertEqual(ocr.recognize(IMG).backend, "onnx")
        self.assertEqual(ocr.last_backend, "onnx")

    def test_weak_result_tries_the_next_and_keeps_the_better_one(self):
        t = FakeBackend("tesseract", make_result("Heilo wor1d", 40, "tesseract"))
        o = FakeBackend("onnx", make_result("Hello world", 92, "onnx"))
        self.assertEqual(AutoOcr({"tesseract": t, "onnx": o}, "auto").recognize(IMG).backend, "onnx")
        o2 = FakeBackend("onnx", make_result("x", 10, "onnx"))
        self.assertEqual(AutoOcr({"tesseract": t, "onnx": o2}, "auto").recognize(IMG).backend, "tesseract")

    def test_a_crashing_backend_is_skipped(self):
        t = FakeBackend("tesseract", error=RuntimeError("boom"))
        o = FakeBackend("onnx", make_result("Hello world", 90, "onnx"))
        self.assertEqual(AutoOcr({"tesseract": t, "onnx": o}, "auto").recognize(IMG).backend, "onnx")

    def test_when_everything_fails_the_first_error_is_raised(self):
        t = FakeBackend("tesseract", error=RuntimeError("tesseract is not installed"))
        with self.assertRaises(RuntimeError) as ctx:
            AutoOcr({"tesseract": t}, "auto").recognize(IMG)
        self.assertIn("tesseract", str(ctx.exception))

    def test_nothing_found_anywhere_returns_an_empty_result(self):
        t = FakeBackend("tesseract", make_result("", 0, "tesseract"))
        res = AutoOcr({"tesseract": t}, "auto").recognize(IMG)
        self.assertEqual(res.texts, [])

    def test_forced_mode_uses_the_backend_first_and_tesseract_as_fallback(self):
        t = FakeBackend("tesseract", make_result("From tesseract", 90, "tesseract"))
        w = FakeBackend("windows", available=False)
        self.assertEqual(AutoOcr({"tesseract": t, "windows": w}, "windows").recognize(IMG).backend, "tesseract")

    def test_lang_property_is_forwarded_to_tesseract(self):
        class T(FakeBackend):
            lang = "eng"
        t = T("tesseract", make_result("x", 90))
        ocr = AutoOcr({"tesseract": t}, "auto")
        ocr.lang = "eng+vie"
        self.assertEqual((t.lang, ocr.lang), ("eng+vie", "eng+vie"))


class QualityTests(unittest.TestCase):
    def test_quality(self):
        self.assertEqual(result_quality(None), 0.0)
        self.assertEqual(result_quality(OcrResult()), 0.0)
        self.assertAlmostEqual(result_quality(make_result("abcd", 80)), 80.0)
        self.assertAlmostEqual(result_quality(make_result("a", 80)), 20.0)

    def test_cjk_detection(self):
        self.assertTrue(has_cjk("設定"))
        self.assertTrue(has_cjk("설정"))
        self.assertFalse(has_cjk("Settings"))


class RapidOcrParserTests(unittest.TestCase):
    def test_tuple_shape(self):
        out = ([[[[10, 5], [60, 5], [60, 25], [10, 25]], "设置", 0.97],
                [[[10, 40], [90, 40], [90, 60], [10, 60]], "Open file", 0.5]], 0.1)
        words = parse_rapidocr_output(out)
        self.assertEqual([(w.text, w.left, w.top, w.width, w.height) for w in words],
                         [("设置", 10, 5, 50, 20), ("Open file", 10, 40, 80, 20)])
        self.assertAlmostEqual(words[0].conf, 97.0)

    def test_object_shape(self):
        class R:
            boxes = [[[0, 0], [20, 0], [20, 10], [0, 10]]]
            txts = ["Hi"]
            scores = [0.8]
        self.assertEqual(parse_rapidocr_output(R())[0].text, "Hi")

    def test_empty_and_malformed(self):
        self.assertEqual(parse_rapidocr_output(None), [])
        self.assertEqual(parse_rapidocr_output((None, 0.1)), [])
        self.assertEqual(parse_rapidocr_output(([[None, "x", 0.5], [[[1, 2]], "  ", 0.5], ["bad"]], 0)), [])


class AbsentBackendTests(unittest.TestCase):
    def test_onnx_without_the_package_is_unavailable_not_a_crash(self):
        backend = OnnxBackend(factory=None)
        backend._factory = None
        self.assertFalse(backend.is_available())
        with self.assertRaises(RuntimeError):
            backend.recognize(IMG)

    def test_onnx_with_a_fake_engine_builds_blocks_with_boxes(self):
        def factory():
            return lambda arr: ([[[[5, 5], [105, 5], [105, 25], [5, 25]], "Hello world", 0.9]], 0.01)
        result = OnnxBackend(factory=factory).recognize(Image.new("RGB", (120, 40), "white"))
        self.assertEqual(result.texts, ["Hello world"])
        self.assertEqual(result.backend, "onnx")
        self.assertEqual(result.blocks[0].bbox[0], 5)

    def test_windows_backend_is_unavailable_when_the_winrt_modules_cannot_be_loaded(self):
        # The old test asserted "unavailable" for WindowsOcrBackend() itself, which is only true off Windows: on a
        # Windows machine with winrt-* installed (the owner's) the backend is rightly available. What must hold on
        # every platform is: no modules -> unavailable, and recognise() refuses with a clear error.
        with mock.patch("core.ocr.windows_ocr._load_modules", return_value=None):
            backend = WindowsOcrBackend()
        self.assertFalse(backend.is_available())
        with self.assertRaises(RuntimeError):
            backend.recognize(IMG)

    @unittest.skipIf(sys.platform.startswith("win"), "the platform guard is only observable off Windows")
    def test_winrt_modules_are_never_loaded_off_windows(self):
        from core.ocr.windows_ocr import _load_modules
        self.assertIsNone(_load_modules())
        self.assertFalse(WindowsOcrBackend().is_available())

    def test_the_platform_guard_returns_none_for_a_non_windows_platform(self):
        from core.ocr.windows_ocr import _load_modules
        with mock.patch("core.ocr.windows_ocr.sys.platform", "linux"):
            self.assertIsNone(_load_modules())

    def test_windows_backend_with_fake_winrt_modules(self):
        class Lang:
            def __init__(self, tag):
                self.tag = tag

        class Engine:
            @staticmethod
            def is_language_supported(lang):
                return lang.tag == "en-US"

            @staticmethod
            def try_create_from_language(lang):
                return object()

            @staticmethod
            def try_create_from_user_profile_languages():
                return object()
        mods = {"ocr": type("O", (), {"OcrEngine": Engine}), "globalization": type("G", (), {"Language": Lang}),
                "imaging": None, "streams": None}
        self.assertTrue(WindowsOcrBackend(mods, "en-US").is_available())
        self.assertFalse(WindowsOcrBackend(mods, "xx-YY").is_available())
        self.assertTrue(WindowsOcrBackend(mods).is_available())


class UiaTests(unittest.TestCase):
    NODES = [UiaNode("Save", (10, 10, 60, 30)), UiaNode("Open", (10, 40, 60, 60)), UiaNode("Far away", (500, 500, 560, 520)),
             UiaNode("  ", (10, 10, 20, 20)), UiaNode("Save", (12, 12, 58, 28)), UiaNode("Half", (50, 70, 150, 90)),
             UiaNode("Bad", (5, 5, 5, 5))]

    def test_selects_nodes_inside_in_reading_order_without_duplicates(self):
        out = select_texts(reversed(self.NODES), (0, 0, 120, 100), min_overlap=0.8)
        self.assertEqual(out, ["Save", "Open"])

    def test_partial_overlap_threshold(self):
        self.assertIn("Half", select_texts(self.NODES, (0, 0, 120, 100), min_overlap=0.3))

    def test_unavailable_uia_returns_nothing_and_never_raises(self):
        self.assertIsNone(walk_foreground(module_name="definitely_not_installed_pkg"))
        self.assertEqual(texts_for_region((0, 0, 10, 10), walker=lambda: None), [])
        self.assertEqual(texts_for_region((0, 0, 120, 100), walker=lambda: self.NODES), ["Save", "Open", "Half"])


class RealTesseractIntegration(unittest.TestCase):
    def test_tesseract_backend_end_to_end_if_installed(self):
        from core.ocr.tesseract import TesseractBackend
        from core.ocr_engine import OcrEngine
        if not OcrEngine.is_available():
            self.skipTest("tesseract not installed")
        img = Image.new("RGB", (260, 50), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 24)
        except OSError:
            self.skipTest("no test font")
        draw.text((10, 8), "Open file", fill="black", font=font)
        backend = TesseractBackend(OcrEngine())
        result = AutoOcr({"tesseract": backend}, "auto").recognize(img)
        self.assertEqual(result.backend, "tesseract")
        self.assertIn("Open", result.full_text)


if __name__ == "__main__":
    unittest.main()
