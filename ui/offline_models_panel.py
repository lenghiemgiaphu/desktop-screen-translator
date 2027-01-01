"""The list of offline models on the engines page of Settings: download, progress, stop, delete."""
from __future__ import annotations

import threading
from typing import Dict

from PyQt5.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from core import cpp_runtime
from core.engines import local_model
from core.i18n import tr
from core.languages import display_name
from core.offline_models import CATALOGUE, DownloadCancelled, ModelError, ModelStore, OfflineModel
from .form_kit import button

LANGUAGE_NAMES = {"en": "English", "zh": "Chinese (Simplified)", "vi": "Vietnamese"}


def pair_label(model: OfflineModel) -> str:
    return f"{display_name(LANGUAGE_NAMES[model.source])} \u2192 {display_name(LANGUAGE_NAMES[model.target])}"


class _Signals(QObject):
    progress = pyqtSignal(str, int)              # model id, percent
    done = pyqtSignal(str, str)                  # model id, reason of the failure: "" = installed


class _DownloadJob(QRunnable):
    def __init__(self, store: ModelStore, model: OfflineModel, signals: _Signals, stop: threading.Event):
        super().__init__()
        self.store, self.model, self.signals, self.stop = store, model, signals, stop
        self._percent = -1

    def _progress(self, done: int, total: int) -> None:
        percent = 100 * done // max(total, 1)
        if percent != self._percent:                 # a signal per block would flood the GUI thread
            self._percent = percent
            self.signals.progress.emit(self.model.id, percent)

    def run(self) -> None:
        try:
            self.store.download(self.model, self._progress, self.stop.is_set)
            reason = ""
        except DownloadCancelled:
            reason = "stopped"
        except ModelError as exc:
            reason = exc.reason
        except Exception:  # noqa: BLE001 - the row must never stay at "downloading"
            reason = "network"
        self.signals.done.emit(self.model.id, reason)


class OfflineModelsPanel(QWidget):
    installed = pyqtSignal()                     # a download ended well
    changed = pyqtSignal()                       # a model came or went

    def __init__(self, store: ModelStore, parent=None):
        super().__init__(parent)
        self.setObjectName("Plain")
        self.store = store
        self._stops: Dict[str, threading.Event] = {}
        self._failed: Dict[str, str] = {}
        self._percent: Dict[str, int] = {}
        self._signals = _Signals()              # no parent: a running job must outlive this widget
        self._signals.progress.connect(self._on_progress)
        self._signals.done.connect(self._on_done)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        self.note = QLabel(tr("off.old_cpp" if cpp_runtime.too_old() else "off.note" if local_model.runtime_available() else "off.no_runtime"))
        self.note.setWordWrap(True)
        self.note.setObjectName("RowHint")
        column.addWidget(self.note)
        self.status: Dict[str, QLabel] = {}
        self.buttons: Dict[str, QPushButton] = {}
        for model in CATALOGUE:
            row = QHBoxLayout()
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(QLabel(pair_label(model)))
            self.status[model.id] = QLabel("")
            self.status[model.id].setObjectName("RowHint")
            self.status[model.id].setWordWrap(True)
            text.addWidget(self.status[model.id])
            row.addLayout(text, stretch=1)
            self.buttons[model.id] = button("", lambda m=model: self._pressed(m))
            row.addWidget(self.buttons[model.id])
            column.addLayout(row)
            self._refresh(model)

    def _refresh(self, model: OfflineModel) -> None:
        facts = f"{round(model.size / 1e6)} MB \u00b7 {model.licence}" + (f" \u00b7 {tr('off.weak')}" if model.weak_labels else "")
        if model.id in self._stops:
            status, action = tr("off.downloading", percent=self._percent.get(model.id, 0)), tr("off.stop")
        elif self.store.is_installed(model):
            status, action = f"{tr('off.ready')} \u00b7 {facts}", tr("off.delete")
        else:
            reason = self._failed.get(model.id, "")
            status, action = (tr(f"off.failed_{reason}") if reason else facts), tr("off.download")
        self.status[model.id].setText(status)
        self.buttons[model.id].setText(action)
        self.buttons[model.id].setAccessibleName(f"{action}: {pair_label(model)}")
        self.buttons[model.id].setEnabled(local_model.runtime_available() or self.store.is_installed(model))

    def _pressed(self, model: OfflineModel) -> None:
        if model.id in self._stops:
            self._stops[model.id].set()
            return
        self._failed.pop(model.id, None)
        if self.store.is_installed(model):
            self._delete(model)
        else:
            self._stops[model.id] = threading.Event()
            self._percent[model.id] = 0
            QThreadPool.globalInstance().start(_DownloadJob(self.store, model, self._signals, self._stops[model.id]))
        self._refresh(model)

    def _delete(self, model: OfflineModel) -> None:
        if QMessageBox.question(self, tr("off.delete"), tr("off.delete_ask", pair=pair_label(model))) != QMessageBox.Yes:
            return
        local_model.unload(self.store.path(model))
        try:
            self.store.delete(model)
        except OSError:
            self._failed[model.id] = "disk"
        self.changed.emit()

    def _model(self, model_id: str) -> OfflineModel:
        return next(m for m in CATALOGUE if m.id == model_id)

    def _on_progress(self, model_id: str, percent: int) -> None:
        self._percent[model_id] = percent
        self._refresh(self._model(model_id))

    def _on_done(self, model_id: str, reason: str) -> None:
        self._stops.pop(model_id, None)
        if reason:
            self._failed[model_id] = reason
        self._refresh(self._model(model_id))
        if not reason:
            self.installed.emit()
            self.changed.emit()

    def stop_all(self) -> None:
        """The window closes: a download that nobody sees must not go on."""
        for stop in self._stops.values():
            stop.set()
