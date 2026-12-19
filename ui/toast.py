"""One reusable in-window toast (replaces tray balloons for feedback; balloons stay for background events)."""
from __future__ import annotations

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QLabel, QWidget

from core.i18n import tr
from ui.effects import fade_in


class Toast(QLabel):
    def __init__(self, parent: QWidget, effects: str = "full"):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAlignment(Qt.AlignCenter)
        self.setAccessibleName(tr("ui.notification"))
        self.effects = effects
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, kind: str = "info", ms: int = 2500) -> None:
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setText(text)
        self.setMaximumWidth(max(120, self.parentWidget().width() - 32))
        self.setWordWrap(True)
        self.adjustSize()
        parent = self.parentWidget()
        self.move(max(8, (parent.width() - self.width()) // 2), max(8, parent.height() - self.height() - 16))
        self.show()
        self.raise_()
        fade_in(self, self.effects)
        self._timer.start(ms)
