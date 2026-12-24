"""Run a function on the thread pool and get its result back on the GUI thread."""
from __future__ import annotations

from typing import Callable

from PyQt5.QtCore import QObject, QRunnable, pyqtSignal


class JobSignals(QObject):
    done = pyqtSignal(str, object)          # job name, result (or Exception)


class FuncJob(QRunnable):
    def __init__(self, name: str, fn: Callable[[], object], signals: JobSignals):
        super().__init__()
        self.name, self.fn, self.signals = name, fn, signals

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - reported to the GUI thread
            result = exc
        try:
            self.signals.done.emit(self.name, result)
        except RuntimeError:                 # the receiver is gone: the application is closing
            pass
