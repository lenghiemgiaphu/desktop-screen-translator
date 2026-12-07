"""Small vector illustrations drawn with QPainter in theme colours (no image files, sharp at any DPI)."""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QPainter, QPen, QPainterPath
from PyQt5.QtWidgets import QWidget

from ui.styles import palette

KINDS = ("empty", "error", "offline", "glossary")


class Illustration(QWidget):
    def __init__(self, kind: str, theme: str, parent=None):
        super().__init__(parent)
        self.kind = kind if kind in KINDS else "empty"
        self.theme = theme
        self.setFixedSize(132, 96)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAccessibleName(self.kind)

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        pal = palette(self.theme)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        line, soft, accent, teal = (QColor(pal.card_border), QColor(pal.card_hover_bg), QColor(pal.accent),
                                    QColor(pal.teal))
        card = QColor(pal.card_bg)

        def sheet(x: float, y: float, w: float, h: float, tilt: float = 0.0) -> None:
            p.save()
            p.translate(x + w / 2, y + h / 2)
            p.rotate(tilt)
            p.setPen(QPen(line, 1.6))
            p.setBrush(QBrush(card))
            p.drawRoundedRect(QRectF(-w / 2, -h / 2, w, h), 8, 8)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(soft))
            for i in range(3):
                p.drawRoundedRect(QRectF(-w / 2 + 10, -h / 2 + 12 + i * 12, w - 20 - i * 12, 6), 3, 3)
            p.restore()

        if self.kind == "empty":                                   # a card with a magnifier
            sheet(26, 14, 70, 56, -4)
            p.setPen(QPen(accent, 3, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(86, 60), 15, 15)
            p.drawLine(QPointF(97, 71), QPointF(108, 82))
        elif self.kind == "glossary":                              # a stack of cards with a star
            sheet(30, 20, 72, 52, 6)
            sheet(24, 14, 72, 52, -5)
            star = QPainterPath()
            cx, cy, r1, r2 = 96, 30, 13, 5.5
            import math
            for i in range(10):
                ang = -math.pi / 2 + i * math.pi / 5
                r = r1 if i % 2 == 0 else r2
                pt = QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang))
                star.moveTo(pt) if i == 0 else star.lineTo(pt)
            star.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(teal))
            p.drawPath(star)
        elif self.kind == "error":                                 # cloud with a slash
            path = QPainterPath()
            path.addEllipse(QRectF(30, 34, 36, 32))
            path.addEllipse(QRectF(50, 22, 40, 44))
            path.addEllipse(QRectF(74, 36, 30, 30))
            path.addRoundedRect(QRectF(40, 46, 56, 20), 10, 10)
            p.setPen(QPen(line, 1.6))
            p.setBrush(QBrush(card))
            p.drawPath(path.simplified())
            p.setPen(QPen(accent, 3.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(44, 78), QPointF(92, 18))
        else:                                                      # offline: wifi arcs with a slash
            p.setPen(QPen(line, 4, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            for i, r in enumerate((14, 28, 42)):
                rect = QRectF(66 - r, 68 - r, 2 * r, 2 * r)
                p.drawArc(rect, 45 * 16, 90 * 16)
            p.setBrush(QBrush(line))
            p.drawEllipse(QPointF(66, 68), 3, 3)
            p.setPen(QPen(accent, 3.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(40, 80), QPointF(94, 22))
        p.end()
