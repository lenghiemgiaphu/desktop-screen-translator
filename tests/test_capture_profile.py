"""The profile of the application being captured is applied on every capture path of ``main.py``.

``AppController`` is defined inside ``main.build_app`` (it needs Qt), so its methods are compiled from the source and
run against a stub: the real code is executed, without a display.
"""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent


def controller_method(name: str, **namespace):
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "AppController")
    func = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    func.returns = None
    exec(compile(ast.Module(body=[func], type_ignores=[]), "main.py", "exec"), namespace)      # the project's own source
    return namespace[name]


class FakeOverlay:
    pinned = True

    def __init__(self, log):
        self.log = log

    def isVisible(self):
        return True

    def close(self):
        self.log.append("close")

    def update_capture(self, image, context, rect=None, profile=None, target_lang=None):
        self.log.append(("update", context, profile))
        self.target_lang = target_lang


class CaptureProfileTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.profile = {"engines": ["offline"]}

        def apply_profile(context):
            self.log.append(("apply", context))
            return self.profile
        self.overlay = FakeOverlay(self.log)
        self.ctl = SimpleNamespace(overlay=self.overlay, _in_place_target=None, _area_for=None, _lens_next=False, _picked_lang=None,
                                   services=None,
                                   extras=SimpleNamespace(apply_profile=apply_profile, hide_lens=lambda: None),
                                   _pinned_overlay=lambda: self.overlay if self.overlay.pinned else None,
                                   _show_overlay=lambda overlay: self.log.append(("show", overlay)))

    def capture(self):
        on_captured = controller_method("on_captured", MultiLineOverlay=lambda *a, **k: k["profile"])
        on_captured(self.ctl, "image", "rect", "app-b")

    def test_a_pinned_popup_gets_the_profile_of_the_new_application(self):
        self.capture()
        self.assertEqual(self.log, [("apply", "app-b"), ("update", "app-b", self.profile)])

    def test_select_a_new_area_gets_the_profile_of_the_new_application(self):
        self.overlay.pinned = False
        self.ctl._in_place_target = self.overlay
        self.capture()
        self.assertEqual(self.log, [("apply", "app-b"), ("update", "app-b", self.profile)])

    def test_a_new_popup_still_gets_the_profile(self):
        self.overlay.pinned = False
        self.capture()
        self.assertEqual(self.log, ["close", ("apply", "app-b"), ("show", self.profile)])

    def test_the_language_picked_in_the_bar_wins_for_one_capture(self):
        self.profile["target_lang"] = "English"
        self.ctl._picked_lang = "Japanese"
        self.capture()                                                    # pinned popup: it would keep its own language
        self.assertEqual(self.overlay.target_lang, "Japanese")
        self.capture()
        self.assertIsNone(self.overlay.target_lang)
        self.overlay.pinned, self.ctl._picked_lang = False, "Japanese"
        self.capture()                                                    # new popup: the profile would decide
        self.assertEqual(self.log[-1], ("show", {"engines": ["offline"], "target_lang": "Japanese"}))
        self.assertEqual(self.profile["target_lang"], "English")

    def test_the_bar_names_the_language_of_the_next_capture(self):
        started = []
        self.profile["target_lang"], self.overlay.target_lang = "English", "Korean"
        self.ctl.extras.detect_context = lambda: "app-b"
        prepared = []
        self.ctl.extras.prepare_capture = prepared.append
        self.ctl.extras.profile_for = lambda _context: self.profile
        self.ctl.snipper = SimpleNamespace(start=lambda _context, **options: started.append(options["target_lang"]), isVisible=lambda: False)
        request_snip = controller_method("request_snip", capture_bar=SimpleNamespace(AREA="area"), MultiLineOverlay=FakeOverlay)
        self.ctl._picked_lang = "Japanese"                                # left over from a cancelled capture
        request_snip(self.ctl)
        self.overlay.pinned = False
        request_snip(self.ctl)
        self.profile.pop("target_lang")
        request_snip(self.ctl)
        self.assertEqual(started, ["Korean", "English", None])            # None = the language used last
        self.assertEqual(prepared, ["app-b"] * 3)                         # the OCR of that application loads during the selection
        self.assertIsNone(self.ctl._picked_lang)
        self.ctl._picked_lang, self.ctl.snipper.isVisible = "Japanese", lambda: True
        request_snip(self.ctl)                                            # the hotkey again while the bar shows the choice
        self.assertEqual(self.ctl._picked_lang, "Japanese")

    def test_retranslate_without_a_popup_uses_the_profile_of_the_last_capture(self):
        self.ctl.overlay = None
        self.ctl.last_capture_rect, self.ctl.last_capture_context = "rect", "app-a"
        controller_method("do_retranslate", MODE_SMART="smart", capture_rect=lambda _r: "grab", qimage_to_pil=lambda q: q,
                          MultiLineOverlay=lambda *a, **k: k["profile"])(self.ctl)
        self.assertEqual(self.log, [("apply", "app-a"), ("show", self.profile)])


class PopupLifetimeTests(unittest.TestCase):
    def test_the_previous_popup_is_retired_when_a_new_one_opens(self):
        log = []
        old = SimpleNamespace(retire=lambda: log.append("retired"))
        new = SimpleNamespace(restore_geometry=lambda size_only: None, bring_to_front=lambda: log.append("shown"))
        ctl = SimpleNamespace(overlay=old, _wire_overlay=lambda _o: None)
        controller_method("_show_overlay")(ctl, new)
        self.assertEqual(log, ["retired", "shown"])
        self.assertIs(ctl.overlay, new)


class ShutdownTests(unittest.TestCase):
    def test_a_failing_step_does_not_leave_the_mark_of_a_crash(self):
        import logging
        import time
        calls = []

        def step(name, fail=False):
            def run(*_args, **_kwargs):
                calls.append(name)
                if fail:
                    raise OSError(name)
            return run
        ctl = SimpleNamespace(
            unregister_hotkey=step("hotkey", fail=True), extras=SimpleNamespace(shutdown=step("extras", fail=True)),
            tray=SimpleNamespace(hide=step("tray")), session_guard=SimpleNamespace(end=step("clean exit")), _session_start=0.0,
            services=SimpleNamespace(speech=SimpleNamespace(stop=step("speech")),
                                     pool=SimpleNamespace(clear=step("clear"), waitForDone=step("wait"))),
            telemetry=SimpleNamespace(emit=step("event"), stop=step("telemetry", fail=True)))
        log = logging.getLogger("test.shutdown")
        with self.assertLogs(log, "ERROR"):
            controller_method("shutdown", time=time, log=log)(ctl)
        self.assertEqual(calls, ["hotkey", "speech", "extras", "tray", "clear", "wait", "event", "telemetry", "clean exit"])


if __name__ == "__main__":
    unittest.main()
