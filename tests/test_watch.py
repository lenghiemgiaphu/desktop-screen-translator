"""Watch mode: frame gate, stability wait, text gate, what may be grabbed, where the card goes, and the X4 simulation."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

import config
from core import i18n, watch
from experiments import x4_watch
from tests.test_capture_profile import controller_method


def picture(level=255, box=None, ink=0, size=(320, 48)):
    image = Image.new("RGB", size, (level,) * 3)
    if box:
        ImageDraw.Draw(image).rectangle(box, fill=(ink,) * 3)
    return watch.signature(image)


A, B, C = picture(), picture(box=(40, 10, 90, 30)), picture(box=(140, 10, 190, 30))


class FrameGateTests(unittest.TestCase):
    def setUp(self):
        self.session, self.now = watch.WatchSession(), 0.0

    def feed(self, frame):
        read = self.session.should_read(frame, self.now)
        self.now += watch.POLL_S
        return read

    def start(self):
        self.assertTrue(self.feed(A))
        self.assertEqual(self.session.text_read(["one"]), watch.NEW)

    def test_a_small_change_in_a_wide_area_counts(self):
        wide = picture(size=(1600, 96))
        digit = picture(size=(1600, 96), box=(800, 40, 803, 50))
        self.assertTrue(watch.differs(wide, digit))
        self.assertFalse(watch.differs(wide, wide + watch.CELL_CHANGED - 1))
        self.assertTrue(watch.differs(wide, A))                                     # another size is another picture

    def test_the_first_grab_is_read_at_once_and_a_still_picture_never_again(self):
        self.start()
        self.assertFalse(any(self.feed(A) for _ in range(100)))

    def test_a_change_is_read_when_it_stands_still(self):
        self.start()
        self.assertEqual([self.feed(f) for f in (B, C, C)], [False, False, True])

    def test_a_picture_that_never_stands_still_is_read_after_the_longest_wait(self):
        self.start()
        reads = [self.feed(B if i % 2 else C) for i in range(4)]
        self.assertEqual(reads, [False, False, False, True])

    def test_other_looks_of_the_same_text_are_read_once(self):
        self.start()                                                                # A = caret off, B = caret on
        self.assertEqual([self.feed(f) for f in (B, B)], [False, True])
        self.assertEqual(self.session.text_read(["One"]), watch.SAME)
        self.assertFalse(any(self.feed(f) for f in (A, A, B, B) * 20))

    def test_an_earlier_picture_is_read_again_after_the_text_changed(self):
        self.start()
        self.feed(B), self.feed(B)
        self.assertEqual(self.session.text_read(["two"]), watch.NEW)
        self.assertEqual([self.feed(f) for f in (A, A)], [False, True])
        self.assertEqual(self.session.text_read(["one"]), watch.NEW)

    def test_a_caption_that_disappears_and_returns_is_new_again(self):
        self.start()
        self.feed(B), self.feed(B)
        self.assertEqual(self.session.text_read(["  "]), watch.BLANK)
        self.feed(A), self.feed(A)
        self.assertEqual(self.session.text_read(["one"]), watch.NEW)

    def test_a_failure_is_retried_later_not_at_every_tick(self):
        for ocr_failed in (True, False):
            with self.subTest(ocr_failed=ocr_failed):
                self.session, self.now = watch.WatchSession(), 0.0
                self.feed(A)
                if not ocr_failed:
                    self.session.text_read(["one"])
                self.session.failed(self.now)
                ticks = int(watch.RETRY_S / watch.POLL_S)
                self.assertFalse(any(self.feed(A) for _ in range(ticks)))
                self.assertTrue(self.feed(A))
                self.assertEqual(self.session.text_read(["one"]), watch.NEW)        # translated again


class TextGateTests(unittest.TestCase):
    def test_layout_case_and_punctuation_do_not_count(self):
        same = ["Save the file?"], ["save  the", "FILE!"], ["\u201cSave\u201d the_file"]
        self.assertEqual(len({watch.text_key(t) for t in same}), 1)

    def test_small_changes_with_another_meaning_count(self):
        for a, b in (("HP 99", "HP 98"), ("I can do it", "I can't do it"), ("5 apples", "-5 apples"), ("50", "50%"),
                     ("1.5 GB", "15 GB"), ("1 5", "15"), ("10:30", "1030"), ("你好", "您好")):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(watch.text_key([a]), watch.text_key([b]))

    def test_nothing_readable_is_blank(self):
        self.assertEqual(watch.text_key([]), "")
        self.assertEqual(watch.text_key([" ", "..."]), "")


class PrivacyTests(unittest.TestCase):
    app, other, own = watch.SeenWindow("player.exe"), watch.SeenWindow("notes.exe"), watch.SeenWindow("")
    vault = watch.SeenWindow("vault.exe", sensitive=True)

    def test_only_the_chosen_application_may_be_grabbed(self):
        self.assertEqual(watch.may_grab("player.exe", [self.app], self.app), watch.OK)
        self.assertEqual(watch.may_grab("player.exe", [self.app], self.other), watch.OK)     # working elsewhere is fine
        for inside in ([self.app, self.other], [self.app, self.own], [self.other], []):
            self.assertEqual(watch.may_grab("player.exe", inside, self.app), watch.PAUSED_WINDOW)
        self.assertEqual(watch.may_grab("", [self.own], self.app), watch.PAUSED_WINDOW)       # unknown application

    def test_a_sensitive_window_pauses_it_wherever_it_is(self):
        self.assertEqual(watch.may_grab("player.exe", [self.app], self.vault), watch.PAUSED_SENSITIVE)
        self.assertEqual(watch.may_grab("player.exe", [self.app, self.vault], self.app), watch.PAUSED_SENSITIVE)
        tab = watch.SeenWindow("player.exe", sensitive=True)                                  # same process, other title
        self.assertEqual(watch.may_grab("player.exe", [tab], self.app), watch.PAUSED_SENSITIVE)

    def test_sample_points_include_the_corners_and_stay_inside(self):
        points = watch.sample_points((10, 20, 100, 50))
        self.assertLessEqual({(10, 20), (109, 20), (10, 69), (109, 69)}, set(points))
        self.assertTrue(all(10 <= x < 110 and 20 <= y < 70 for x, y in points))


class CardRoomTests(unittest.TestCase):
    screen = (0, 0, 1920, 1040)

    def test_sides_in_order_of_preference(self):
        cases = {"below": (600, 100, 500, 80), "above": (300, 900, 1200, 130), "right": (0, 0, 900, 1040), "left": (900, 0, 1020, 1040)}
        for side, area in cases.items():
            with self.subTest(side):
                place = watch.card_room(area, self.screen)
                self.assertIsNotNone(place)
                self.assertEqual(place[0], side)
                x, y, w, h = place[1]
                self.assertTrue(0 <= x and 0 <= y and x + w <= 1920 and y + h <= 1040)
                ax, ay, aw, ah = area
                self.assertFalse(x < ax + aw and ax < x + w and y < ay + ah and ay < y + h, "covers the watched area")

    def test_the_whole_screen_leaves_no_room(self):
        self.assertIsNone(watch.card_room(self.screen, self.screen))

    def test_a_narrow_area_at_the_edge_and_a_second_monitor(self):
        side, (x, _y, w, _h) = watch.card_room((1890, 10, 30, 30), self.screen)
        self.assertEqual((side, w), ("below", watch.MIN_CARD_W))
        self.assertLessEqual(x + w, 1920)
        _side, room = watch.card_room((-1000, 100, 300, 50), (-1280, 0, 1280, 1024))
        self.assertEqual(room[0], -1000)


class PollTests(unittest.TestCase):
    def test_slow_grabs_lower_the_rate(self):
        self.assertEqual(watch.next_poll(0.002), watch.POLL_S)
        self.assertAlmostEqual(watch.next_poll(0.05), 0.5)
        self.assertEqual(watch.next_poll(3.0), watch.MAX_POLL_S)


MODES = SimpleNamespace(AREA="area", WATCH="watch", GUIDE="guide", LENS="lens", SELECTION="selection")   # ui/capture_bar.py needs Qt


class WiringTests(unittest.TestCase):
    """The real methods of ``AppController``, run against a stub."""

    def setUp(self):
        self.log = []
        self.watch = SimpleNamespace(active=False, stop=lambda: self.log.append("stop"), start=lambda r: self.log.append(("watch", r)))
        self.ctl = SimpleNamespace(overlay=None, _area_for=None, _lens_next=False, _picked_lang=None, _in_place_target=None, services=None,
                                   extras=SimpleNamespace(watch=self.watch, hide_lens=lambda: None, apply_profile=lambda _c: {}, profile_for=lambda _c: {},
                                                          detect_context=lambda: "ctx", prepare_capture=lambda _c: None),
                                   snipper=SimpleNamespace(start=lambda _c, **_k: self.log.append("snip"), isVisible=lambda: False),
                                   _pinned_overlay=lambda: None, _show_overlay=lambda o: self.log.append("popup"))
        request = controller_method("request_snip", MultiLineOverlay=SimpleNamespace, capture_bar=MODES)
        self.ctl.request_snip = lambda **k: request(self.ctl, **k)
        choose = controller_method("choose_area", capture_bar=MODES)
        self.ctl.choose_area = lambda c: choose(self.ctl, c)
        self.toggle = controller_method("toggle_watch")
        self.captured = controller_method("on_captured", MultiLineOverlay=lambda *a, **k: None)

    def test_choose_an_area_then_stop(self):
        self.toggle(self.ctl)
        self.captured(self.ctl, "image", "rect", "ctx")
        self.assertEqual(self.log, ["snip", ("watch", "rect")])
        self.watch.active = True
        self.toggle(self.ctl)
        self.assertEqual(self.log[-1], "stop")

    def test_a_cancelled_choice_does_not_turn_the_next_capture_into_a_watch(self):
        self.toggle(self.ctl)                                                       # Esc: nothing is captured
        self.ctl.request_snip()
        self.captured(self.ctl, "image", "rect", "ctx")
        self.assertEqual(self.log, ["snip", "snip", "popup"])

    def test_the_bar_decides_what_the_next_area_is_for(self):
        set_mode = controller_method("_set_snip_mode", capture_bar=MODES)
        self.ctl._show_lens_when_ready = lambda _o: self.log.append("lens")
        for modes, expected in ((["watch"], [("watch", "rect")]), (["watch", "area"], ["popup"]), (["lens"], ["popup", "lens"]),
                                (["lens", "area"], ["popup"])):
            self.ctl.request_snip()
            self.log.clear()
            for mode in modes:
                set_mode(self.ctl, mode)
            self.captured(self.ctl, "image", "rect", "ctx")
            self.assertEqual(self.log, expected, modes)

    def test_hotkey_setting(self):
        self.assertEqual(config.sanitize({})["watch_hotkey"], "ctrl+shift+f11")
        self.assertEqual(config.sanitize({"watch_hotkey": ""})["watch_hotkey"], "")
        self.assertEqual(config.sanitize({"lens_hotkey": "ctrl+shift+f11"})["watch_hotkey"], "")      # taken: disabled
        self.assertTrue(config.hotkey_conflicts("f8", watch_hotkey="f8"))

    def test_every_text_exists_in_both_languages(self):
        root = Path(__file__).resolve().parent.parent
        keys = {n.value for n in ast.walk(ast.parse((root / "ui" / "watch.py").read_text(encoding="utf-8")))
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("watch.")}
        self.assertGreaterEqual(len(keys), 6)
        for key in keys | {"tray.watch"}:
            self.assertIn(key, i18n.EN)
            self.assertIn(key, i18n.VI)


class X4Tests(unittest.TestCase):
    def test_streams_are_deterministic_and_seeds_are_separate(self):
        a, b = (x4_watch.make_stream("video", 5, 4) for _ in range(2))
        self.assertEqual([f.tobytes() for f in a.frames], [f.tobytes() for f in b.frames])
        self.assertFalse(set(x4_watch.DEV_SEEDS) & set(x4_watch.TEST_SEEDS))

    def test_the_gate_saves_reads_on_a_still_picture_and_naive_reads_everything(self):
        stream = x4_watch.make_stream("idle", 1, 10)
        rows = {p: x4_watch.replay(stream, p, x4_watch.oracle(stream)) for p in x4_watch.POLICIES}
        self.assertEqual(rows["naive"]["ocr_calls"], len(stream.frames))
        self.assertLessEqual(rows["gate"]["ocr_calls"], 2)                          # caret on, caret off
        self.assertEqual(rows["gate"]["recall"], 1.0)

    def test_verdict_rule(self):
        def row(kind, saved, recall):
            return {"kind": kind, "saved_ci95_lo": saved, "recall_diff_ci95_lo": recall}
        good = [row(k, 0.9, -0.01) for k in x4_watch.KINDS]
        self.assertEqual(x4_watch.h4_verdict(good), ("supported", []))
        self.assertEqual(x4_watch.h4_verdict(good[:-1] + [row("video", 0.9, -0.05)]), ("not supported", ["video"]))
        self.assertEqual(x4_watch.h4_verdict([row("idle", 0.6, 0.0)] + good[1:]), ("not supported", ["idle"]))

    def test_results_are_stamped_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = x4_watch.execute(quick=True, out_dir=Path(tmp))
            doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("SYNTHETIC", doc["banner"])
        self.assertTrue(doc["not_for_reporting"])
        self.assertEqual(doc["h4_verdict"], "not evaluated on this run")            # invented OCR on development seeds


if __name__ == "__main__":
    unittest.main()
