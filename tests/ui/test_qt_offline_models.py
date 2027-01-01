"""Settings > Translation engines > Offline: download, stop and delete a model (the network is replaced)."""
import hashlib
import io

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QMessageBox

from core import offline_models
from core.engines import local_model
from core.offline_models import ModelFile, OfflineModel

DATA = b"weights" * 100
MODEL = OfflineModel("en", "vi", "someone/model", "a" * 40, (ModelFile("model.bin", len(DATA), hashlib.sha256(DATA).hexdigest()),), "x")


@pytest.fixture
def dialog(qtbot, config, tmp_path, monkeypatch):
    from ui import offline_models_panel
    from ui.settings_dialog import SettingsDialog
    monkeypatch.setenv("CUT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(offline_models, "CATALOGUE", (MODEL,))
    monkeypatch.setattr(offline_models_panel, "CATALOGUE", (MODEL,))
    monkeypatch.setattr(local_model, "runtime_available", lambda: True)
    monkeypatch.setattr(offline_models, "_open", lambda _url: io.BytesIO(DATA))
    window = SettingsDialog(config, ["eng"])
    qtbot.addWidget(window)
    window.engine_list.setCurrentRow(next(i for i in range(window.engine_list.count())
                                          if window.engine_list.item(i).data(Qt.UserRole) == "offline"))
    return window


def enabled(dialog):
    return {e["id"]: e["enabled"] for e in dialog.values()["translation_engines"]}["offline"]


def test_a_download_ticks_the_engine_and_delete_removes_the_model(qtbot, dialog, monkeypatch):
    panel = dialog.offline_panel
    assert not panel.isHidden() and not enabled(dialog)
    with qtbot.waitSignal(panel.installed, timeout=5000):
        panel.buttons["en-vi"].click()
    assert panel.store.is_installed(MODEL) and enabled(dialog) and dialog.test_result.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    panel.buttons["en-vi"].click()
    assert panel.store.is_installed(MODEL)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    panel.buttons["en-vi"].click()
    assert not panel.store.is_installed(MODEL)


def test_a_damaged_download_is_explained_and_can_be_repeated(qtbot, dialog, monkeypatch):
    panel = dialog.offline_panel
    monkeypatch.setattr(offline_models, "_open", lambda _url: io.BytesIO(b"something else"))
    panel.buttons["en-vi"].click()
    before = panel.buttons["en-vi"].text()
    qtbot.waitUntil(lambda: "en-vi" not in panel._stops, timeout=5000)
    assert panel.buttons["en-vi"].text() != before and not enabled(dialog)
    assert panel.status["en-vi"].text() == offline_text("off.failed_damaged")


def test_closing_the_window_stops_the_download(qtbot, dialog, monkeypatch):
    import threading
    panel, go = dialog.offline_panel, threading.Event()

    class Slow(io.BytesIO):
        def read(self, size=-1):
            go.wait(5)
            return super().read(7)
    monkeypatch.setattr(offline_models, "_open", lambda _url: Slow(DATA))
    panel.buttons["en-vi"].click()
    dialog.reject()
    go.set()
    qtbot.waitUntil(lambda: not panel._stops, timeout=5000)
    assert not panel.store.is_installed(MODEL)


def test_other_engines_do_not_show_the_models(dialog):
    dialog.engine_list.setCurrentRow(0)
    assert dialog.offline_panel.isHidden()


def offline_text(key):
    from core.i18n import tr
    return tr(key)
