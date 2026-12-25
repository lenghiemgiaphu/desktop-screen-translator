"""Lens geometry (alignment at every DPI scale), colours, wrapping, hover throttle, icons, DWM feature detection."""
import re
import unittest
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw

from core import lens_layout as L
from core import winsys
from ui import dwm
from ui.icon_data import ICONS, svg_for


class MappingTests(unittest.TestCase):
    def test_mapping_error_is_below_two_pixels_at_every_scale(self):
        origin = (137, 211)
        for dpr in (1.0, 1.25, 1.5, 1.75, 2.0, 3.0):
            for box in ((10, 20, 200, 30), (333, 77, 41, 19), (0, 0, 1, 1), (1599, 899, 7, 13)):
                x, y, w, h = L.map_box_to_screen(box, origin, dpr)
                exact = (origin[0] + box[0] / dpr, origin[1] + box[1] / dpr,
                         origin[0] + (box[0] + box[2]) / dpr, origin[1] + (box[1] + box[3]) / dpr)
                self.assertLessEqual(abs(x - exact[0]), 1.0, (dpr, box))
                self.assertLessEqual(abs(y - exact[1]), 1.0, (dpr, box))
                self.assertLessEqual(abs(x + w - exact[2]), 1.0, (dpr, box))
                self.assertLessEqual(abs(y + h - exact[3]), 1.0, (dpr, box))
                self.assertLessEqual((x, y), (exact[0], exact[1]), "rounds outward: never clips the source glyphs")

    def test_zero_dpr_falls_back_to_one(self):
        self.assertEqual(L.map_box_to_screen((5, 6, 7, 8), (0, 0), 0), (5, 6, 7, 8))


class ColourTests(unittest.TestCase):
    def test_background_is_the_dominant_colour_not_the_text(self):
        pixels = [(250, 250, 250)] * 90 + [(10, 10, 10)] * 10
        self.assertEqual(L.estimate_background(pixels), (250, 250, 250))
        self.assertEqual(L.estimate_background([]), (255, 255, 255))

    def test_border_sampling_ignores_the_glyphs_inside(self):
        img = Image.new("RGB", (60, 30), (30, 60, 200))
        ImageDraw.Draw(img).rectangle((20, 10, 40, 20), fill=(255, 255, 255))
        self.assertEqual(L.estimate_background(L.border_pixels(img, (15, 5, 30, 20))), (30, 60, 200))

    def test_text_colour_is_always_readable(self):
        for r in range(0, 256, 17):
            for g in range(0, 256, 51):
                for b in range(0, 256, 51):
                    bg = (r, g, b)
                    self.assertGreaterEqual(L.contrast(L.readable_text_colour(bg), bg), 4.5, bg)


def measure(text, size):
    return sum(size * (1.0 if L.is_cjk(c) else 0.55) for c in text)


class WrapAndFitTests(unittest.TestCase):
    def test_latin_wraps_at_spaces(self):
        lines = L.wrap_text("one two three four", 40, lambda s: len(s) * 5)
        self.assertEqual(lines, ["one two", "three", "four"])
        self.assertTrue(all(len(l) * 5 <= 40 for l in lines))

    def test_cjk_breaks_anywhere_but_not_before_closing_punctuation(self):
        lines = L.wrap_text("设置选项，高级设置。", 40, lambda s: len(s) * 10)
        self.assertTrue(all(len(l) <= 4 or l.endswith(("，", "。")) for l in lines))
        for line in lines[1:]:
            self.assertNotIn(line[0], "，。")

    def test_explicit_newlines_and_empty(self):
        self.assertEqual(L.wrap_text("a\nb", 100, lambda s: len(s)), ["a", "b"])
        self.assertEqual(L.wrap_text("", 100, lambda s: 0), [""])

    def test_fit_returns_the_largest_size_that_fits(self):
        size, lines = L.fit_font_size("Open the file", 120, 30, measure)
        self.assertLessEqual(L.text_height(len(lines), size), 30)
        bigger, _ = L.fit_font_size("Open the file", 120, 30, lambda s, sz: measure(s, sz))
        too_big = size + 0.5
        lines_big = L.wrap_text("Open the file", 120, lambda s: measure(s, too_big))
        self.assertTrue(L.text_height(len(lines_big), too_big) > 30 or max(measure(l, too_big) for l in lines_big) > 120.5)

    def test_tiny_box_falls_back_to_the_minimum_size(self):
        size, lines = L.fit_font_size("Something long here", 10, 8, measure)
        self.assertEqual(size, 6.0)

    def test_build_items_end_to_end(self):
        img = Image.new("RGB", (400, 100), (20, 20, 20))
        items = L.build_lens_items([((10, 10, 200, 30), "Xin chào"), ((10, 50, 100, 30), "  ")], img, (100, 50), 1.5, measure)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it.background, (20, 20, 20))
        self.assertEqual(it.foreground, (255, 255, 255))
        self.assertEqual(it.box[:2], (100 + 6 - 2, 50 + 6 - 2))     # 2 px larger than the OCR box on every side
        self.assertGreater(it.size, 6)

    def test_one_line_is_about_as_tall_as_the_text_it_replaces(self):
        img = Image.new("RGB", (400, 100), "white")
        # A line at 16 px: the OCR box holds only the letters, 12 px for "Settings" without the g, 15 px with it.
        for height in (12, 15):
            it = L.build_lens_items([((10, 10, 300, height), "Cài đặt")], img, (0, 0), 1.0, measure)[0]
            self.assertGreaterEqual(it.size, 0.8 * 16)
            self.assertLessEqual(it.size, 1.1 * 16)


class HoverTests(unittest.TestCase):
    def test_region_is_small_and_clamped_to_the_screen(self):
        screen = (0, 0, 1920, 1080)
        self.assertEqual(L.hover_region((960, 540), screen), (800, 512, 320, 56))
        x, y, w, h = L.hover_region((5, 5), screen)
        self.assertEqual((x, y), (0, 0))
        x, y, w, h = L.hover_region((1915, 1075), screen)
        self.assertEqual((x + w, y + h), (1920, 1080))
        self.assertLessEqual(w * h, 320 * 56)

    def test_throttle_needs_the_cursor_to_settle_and_limits_the_rate(self):
        t = {"now": 0.0}
        th = L.Throttle(interval=0.35, settle=0.25, clock=lambda: t["now"])
        self.assertFalse(th.ready())
        th.moved((10, 10))
        t["now"] = 0.1
        self.assertFalse(th.ready())
        t["now"] = 0.3
        self.assertTrue(th.ready())
        th.consumed()
        th.moved((100, 100))
        t["now"] = 0.6
        self.assertFalse(th.ready(), "interval since the last capture not over")
        t["now"] = 0.7
        self.assertTrue(th.ready())
        th.moved((101, 101))
        self.assertTrue(th.ready(), "a 2 px jitter must not restart the settle timer")


class IconTests(unittest.TestCase):
    def test_every_icon_is_well_formed_xml_and_uses_the_given_colour_only(self):
        for name in ICONS:
            svg = svg_for(name, "#123456")
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"), name)
            self.assertNotIn("{c}", svg, name)
            self.assertEqual(set(re.findall(r"#[0-9a-fA-F]{6}", svg)), {"#123456"}, name)

    def test_the_names_the_ui_needs_exist(self):
        for name in ("pin", "pin_filled", "speaker", "copy", "save", "check", "more", "close", "history", "swap", "rescan",
                     "export", "book", "compact", "search", "star", "star_filled", "settings", "trash", "edit",
                     "undo", "redo", "lens", "command", "study", "import", "alert", "wifi_off"):
            self.assertIn(name, ICONS)


class DwmTests(unittest.TestCase):
    def run_with(self, build, **kw):
        calls = []

        def setter(hwnd, attr, value):
            calls.append((attr, value))
            return True
        return dwm.apply_window_attributes(1234, build=build, setter=setter, **kw), calls

    def test_windows_11_gets_everything(self):
        done, calls = self.run_with(22631, dark=True, backdrop=True, rounded=True)
        self.assertEqual(done, {"dark": True, "backdrop": True, "rounded": True})
        self.assertIn((dwm.DWMWA_SYSTEMBACKDROP_TYPE, dwm.DWMSBT_MAINWINDOW), calls)
        self.assertIn((dwm.DWMWA_USE_IMMERSIVE_DARK_MODE, 1), calls)

    def test_popup_uses_the_transient_backdrop(self):
        _done, calls = self.run_with(22631, dark=False, backdrop=True, popup=True)
        self.assertIn((dwm.DWMWA_SYSTEMBACKDROP_TYPE, dwm.DWMSBT_TRANSIENTWINDOW), calls)

    def test_windows_10_gets_only_the_dark_title_bar(self):
        done, calls = self.run_with(19045, dark=True, backdrop=True, rounded=True)
        self.assertEqual(done, {"dark": True, "backdrop": False, "rounded": False})
        self.assertEqual([a for a, _v in calls], [dwm.DWMWA_USE_IMMERSIVE_DARK_MODE])

    def test_old_builds_use_the_legacy_dark_attribute_and_ancient_builds_nothing(self):
        _d, calls = self.run_with(18363, dark=True)
        self.assertEqual(calls[0][0], dwm.DWMWA_USE_IMMERSIVE_DARK_MODE_OLD)
        done, calls = self.run_with(10240, dark=True, backdrop=True)
        self.assertEqual((done["dark"], calls), (False, []))

    def test_failures_never_raise(self):
        def boom(*a):
            raise OSError("dwm gone")
        done = dwm.apply_window_attributes(1, dark=True, backdrop=True, build=22631, setter=boom)
        self.assertEqual(done, {"dark": False, "backdrop": False, "rounded": False})
        self.assertEqual(dwm.apply_window_attributes(0, dark=True, build=22631, setter=lambda *a: True)["dark"], False)

    def test_off_windows_is_a_no_op(self):
        import sys
        if sys.platform != "win32":
            self.assertEqual(dwm.apply_window_attributes(1, dark=True, backdrop=True)["backdrop"], False)


class EffectsPolicyTests(unittest.TestCase):
    def test_effective_level(self):
        self.assertEqual(winsys.effective_effects("full", True), "full")
        self.assertEqual(winsys.effective_effects("reduced", True), "reduced")
        self.assertEqual(winsys.effective_effects("full", False), "off", "Windows animations disabled -> off")
        self.assertEqual(winsys.effective_effects("off", True), "off")
        self.assertEqual(winsys.effective_effects("bogus", True), "full")


if __name__ == "__main__":
    unittest.main()
