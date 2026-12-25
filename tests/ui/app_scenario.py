"""Run by ``test_qt_app.py`` in a process of its own: the real AppController with a stand-in OCR and translation engine.

It covers what the tests of single windows cannot see: the wiring between hotkeys, dialogs, selector, popup and Lens.
"""
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["CUT_DATA_DIR"] = tempfile.mkdtemp(prefix="app-scenario-")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.argv = ["main.py"]
# No key of this computer is taken, and an installed copy of the application is not asked to quit.
sys.modules["keyboard"] = SimpleNamespace(add_hotkey=lambda *_a: object(), remove_hotkey=lambda *_a: None)

import config as cfg_mod  # noqa: E402

cfg_mod.APP_SERVER_NAME += f"-test-{os.getpid()}"
cfg_mod.Config().update(onboarding_done=True, telemetry_prompted=True, engine_hint_shown=True, hotkey_backend="keyboard",
                        ocr_keep_ready=False)

import main  # noqa: E402

app, _server, ctl = main.build_app()

from PIL import Image  # noqa: E402
from PyQt5.QtCore import QRect, Qt, QTimer  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QDialog  # noqa: E402

from core.context_detector import AppContext  # noqa: E402
from core.ocr_engine import OcrBlock, OcrLine, OcrResult, OcrWord  # noqa: E402
from ui import app_extras, capture_bar  # noqa: E402
from ui.settings_dialog import SettingsDialog  # noqa: E402

line = OcrLine([OcrWord("Zebra", 10, 10, 60, 14, 95.0)])
ctl.ocr.recognize = lambda _image: OcrResult(blocks=[OcrBlock("Zebra", [line], "item")])
ctl.extras.prepare_capture = lambda _context: None
ctl.services.translator.active_chain.engines[0]._backend = lambda text, _source, _target: "VI:" + text


def capture() -> None:
    ctl.on_captured(Image.new("RGB", (200, 60), "white"), QRect(50, 50, 200, 60), AppContext())


def wait_for(condition) -> bool:
    for _ in range(500):
        if condition():
            return True
        QTest.qWait(10)
    return False


def during_dialog(dialog: QDialog, action) -> None:
    """``action`` runs while ``dialog`` is open."""
    QTimer.singleShot(50, lambda: (action(), dialog.reject()))
    dialog.exec_()


# ---------------------------------------------------------------- a dialog is open
def hotkey_and_tray_do_nothing_behind_a_dialog() -> None:
    seen = []

    def act() -> None:
        ctl.snip_requested.emit()
        ctl.act_capture.trigger()
        ctl.tray_actions["glossary"].trigger()
        QTest.qWait(50)
        seen.append((ctl.snipper.isVisible(), ctl.glossary_window))
    during_dialog(QDialog(), act)
    assert seen == [(False, None)], seen
    ctl.snip_requested.emit()                                   # afterwards the hotkey works again
    assert wait_for(ctl.snipper.isVisible)
    ctl.snipper._cancel()


def a_dialog_that_opens_during_the_selection_closes_the_selector() -> None:
    ctl.request_snip()
    assert ctl.snipper.isVisible()
    seen = []
    during_dialog(QDialog(), lambda: seen.append(ctl.snipper.isVisible()))
    assert seen == [False] and ctl.snipper._shots == []


def settings_show_what_the_welcome_guide_stored() -> None:
    dialogs = []

    class Wizard:
        def __init__(self, *_args, **_kw):
            pass

        def exec_(self) -> int:
            return 1

        def values(self) -> dict:
            return {"hotkey": "ctrl+alt+z", "theme": "studio_dark", "telemetry_enabled": False, "onboarding_done": True}
    import ui.onboarding
    ui.onboarding.OnboardingWizard = Wizard

    def act() -> None:
        dialog = next(w for w in app.topLevelWidgets() if isinstance(w, SettingsDialog) and w.isVisible())
        dialogs.append(dialog)
        dialog.rerun_wizard_requested.emit()
        dialog.accept()                                         # Save must not write the old key back
    app_extras.AppExtras.probe_tesseract = staticmethod(lambda _path="": (None, "", []))
    QTimer.singleShot(100, act)
    ctl.open_settings()
    assert dialogs and (ctl.config.get("hotkey"), ctl.config.get("theme")) == ("ctrl+alt+z", "studio_dark")


# ---------------------------------------------------------------- Lens
def capture_with_lens() -> None:
    ctl._set_snip_mode(capture_bar.LENS)
    capture()


def the_lens_goes_away_with_its_window_and_with_the_next_capture() -> None:
    def shown() -> bool:
        return ctl.extras.lens is not None and ctl.extras.lens.isVisible()
    capture_with_lens()
    assert wait_for(shown)
    QTest.keyClick(ctl.overlay, Qt.Key_Escape)
    assert not ctl.overlay.isVisible() and not shown()
    capture_with_lens()
    assert wait_for(shown)
    capture()
    assert not shown()
    assert wait_for(lambda: ctl.overlay.results) and not shown()
    capture_with_lens()
    ctl.overlay.close()                                         # before the translation is there
    assert wait_for(lambda: ctl.overlay.results)
    QTest.qWait(50)
    assert not shown()


def free_room_does_not_spread_the_rows_of_the_history() -> None:
    capture()
    assert wait_for(lambda: ctl.overlay.results)
    ctl.open_history()
    QTest.qWait(200)
    rows = ctl.history_window.cards()
    assert rows and all(card.height() <= card.heightForWidth(card.width()) + 2 for card in rows)
    ctl.history_window.close()


def a_new_capture_asks_again_after_a_network_failure() -> None:
    engine = ctl.services.translator.active_chain.engines[0]
    working = engine._backend

    def offline(*_args) -> str:
        raise ConnectionError("no network")
    ctl.services.translator.cache.clear()
    ctl.extras.clear_memory()
    engine._backend = offline
    capture()
    assert wait_for(lambda: ctl.overlay.results) and not ctl.overlay.results[0].ok
    engine._backend = working
    capture()
    assert wait_for(lambda: ctl.overlay.results) and ctl.overlay.results[0].ok


SCENARIOS = (hotkey_and_tray_do_nothing_behind_a_dialog, a_dialog_that_opens_during_the_selection_closes_the_selector,
             settings_show_what_the_welcome_guide_stored, the_lens_goes_away_with_its_window_and_with_the_next_capture,
             free_room_does_not_spread_the_rows_of_the_history, a_new_capture_asks_again_after_a_network_failure)
failed = False
for scenario in SCENARIOS:
    try:
        scenario()
        sys.stdout.write(f"ok {scenario.__name__}\n")
    except Exception:  # noqa: BLE001 - the next scenario still runs
        import traceback
        failed = True
        sys.stdout.write(f"FAILED {scenario.__name__}\n{traceback.format_exc()}\n")
ctl.shutdown()
logging.shutdown()                                              # Windows cannot delete an open log file
shutil.rmtree(os.environ["CUT_DATA_DIR"], ignore_errors=True)
sys.stdout.flush()
os._exit(1 if failed else 0)
