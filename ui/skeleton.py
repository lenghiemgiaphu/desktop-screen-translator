"""Skeleton "shimmer" placeholders shaped like result cards, with a staged status line."""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget

from ui.styles import RADIUS, palette

FRAME_MS = 33                     # ~30 fps is plenty for a soft shimmer; the timer only runs while visible


class SkeletonCard(QWidget):
    def __init__(self, theme: str, lines: int = 3, animate: bool = True, parent=None):
        super().__init__(parent)
        self.theme, self.lines, self.animate = theme, lines, animate
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self.setMinimumHeight(18 * lines + 24)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def showEvent(self, event) -> None:
        if self.animate:
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()                      # idle CPU stays ~0 when nothing is loading
        super().hideEvent(event)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.03) % 1.4
        self.update()

    def paintEvent(self, event) -> None:
        pal = palette(self.theme)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(pal.card_border)))
        p.setBrush(QBrush(QColor(pal.card_bg)))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), RADIUS["card"], RADIUS["card"])
        widths = (0.55, 0.9, 0.7, 0.4)
        for i in range(self.lines):
            w = (self.width() - 32) * widths[i % len(widths)]
            rect = QRectF(16, 14 + i * 18, w, 10)
            grad = QLinearGradient(QPointF(rect.left(), 0), QPointF(rect.right(), 0))
            shine = self._phase - 0.2
            base, light = QColor(pal.skeleton_base), QColor(pal.skeleton_shine)
            grad.setColorAt(0.0, base)
            grad.setColorAt(max(0.0, min(1.0, shine)), base)
            grad.setColorAt(max(0.0, min(1.0, shine + 0.2)), light)
            grad.setColorAt(max(0.0, min(1.0, shine + 0.4)), base)
            grad.setColorAt(1.0, base)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(rect, 4, 4)
        p.end()


class SkeletonList(QWidget):
    """``count`` skeleton cards plus a stage label ("Recognizing text..." -> "Translating...")."""

    def __init__(self, theme: str, count: int = 3, animate: bool = True, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.stage = QLabel("")
        self.stage.setObjectName("Status")
        lay.addWidget(self.stage)
        self.cards = [SkeletonCard(theme, 3 if i == 0 else 2, animate) for i in range(count)]
        for c in self.cards:
            lay.addWidget(c)

    def set_stage(self, text: str) -> None:
        self.stage.setText(text)
