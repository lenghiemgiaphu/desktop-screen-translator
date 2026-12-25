"""An invented desktop for scripts/make_screenshots.py: a wallpaper and one drawn program window, never a real application.

Everything in this file is a SYNTHETIC drawing. It exists because the capture bar, watch mode and the guide only make sense
on top of another program. The application's own windows are never drawn here: they are the real widgets, put on top by the caller.

``DemoScreen`` stands in for ``QScreen``, so the real capture code (``ui.snipper``) grabs this drawing instead of a monitor.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence

from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPixmap

CAPTION = "Synthetic demo screen"
WALLPAPER = "#C9D3E0"
LIGHT = {"body": "#FFFFFF", "bar": "#E9EDF3", "text": "#111827", "dim": "#55606F", "line": "#DDE3EC", "mark": "#E8EEF7"}
DARK = {"body": "#1F2126", "bar": "#2C2F36", "text": "#ECEEF2", "dim": "#A3A9B5", "line": "#383C45", "mark": "#343945"}
ROW_H = 58


@dataclass
class Program:
    """One drawn window: a title, a sidebar and a column of labels."""
    title: str
    heading: str
    rows: Sequence[str]
    sidebar: Sequence[str] = ()
    current: int = 0                    # the marked entry of the sidebar
    dark: bool = False
    window: QRect = field(default_factory=lambda: QRect(36, 100, 600, 470))
    row_rects: List[QRect] = field(default_factory=list)          # filled by paint(): where each label was drawn

    def labels_area(self) -> QRect:
        """The area a user would drag over the labels."""
        area = QRect(self.row_rects[0])
        for rect in self.row_rects[1:]:
            area = area.united(rect)
        return area.adjusted(-14, -12, 40, 12)


def _text(p: QPainter, x: int, y: int, text: str, px: int, colour: str, bold: bool = False) -> QRect:
    font = QFont("Segoe UI")
    font.setPixelSize(px)
    font.setBold(bold)
    p.setFont(font)
    p.setPen(QColor(colour))
    box = p.fontMetrics().boundingRect(text)
    p.drawText(x, y, text)
    return box.translated(x, y)


def paint(program: Program, width: int, height: int, dpr: float) -> QPixmap:
    pixmap = QPixmap(round(width * dpr), round(height * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(QColor(WALLPAPER))
    c: Dict[str, str] = DARK if program.dark else LIGHT
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    w = program.window
    p.setPen(QPen(QColor(c["line"]), 1))
    p.setBrush(QColor(c["body"]))
    p.drawRoundedRect(w, 9, 9)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(c["bar"]))
    p.drawRoundedRect(QRect(w.x() + 1, w.y() + 1, w.width() - 2, 36), 8, 8)
    p.drawRect(w.x() + 1, w.y() + 20, w.width() - 2, 18)
    _text(p, w.x() + 16, w.y() + 25, program.title, 13, c["dim"])
    left = w.x() + 28
    for i, entry in enumerate(program.sidebar):
        y = w.y() + 64 + i * 40
        if i == program.current:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["mark"]))
            p.drawRoundedRect(QRect(w.x() + 14, y, 168, 32), 6, 6)
        _text(p, w.x() + 28, y + 21, entry, 13, c["text"] if i == program.current else c["dim"], i == program.current)
        left = w.x() + 214
    _text(p, left, w.y() + 86, program.heading, 20, c["text"], True)
    program.row_rects = []
    top = w.y() + 110
    for i, label in enumerate(program.rows):
        y = top + i * ROW_H
        p.setPen(QPen(QColor(c["line"]), 1))
        p.drawLine(left, y, w.right() - 28, y)
        program.row_rects.append(_text(p, left, y + 36, label, 17, c["text"]))
    _text(p, w.x() + 16, w.bottom() - 14, CAPTION, 11, c["dim"])
    p.end()
    return pixmap


class DemoScreen:
    """The few methods of ``QScreen`` and ``QGuiApplication`` that the application's capture code uses."""

    def __init__(self, program: Program, width: int, height: int, dpr: float):
        self.picture = paint(program, width, height, dpr)
        self._rect, self._dpr = QRect(0, 0, width, height), dpr

    def geometry(self) -> QRect:
        return QRect(self._rect)

    availableGeometry = virtualGeometry = geometry

    def devicePixelRatio(self) -> float:
        return self._dpr

    def grabWindow(self, _window: int) -> QPixmap:
        return self.picture

    # QGuiApplication
    def screens(self) -> list:
        return [self]

    def primaryScreen(self) -> "DemoScreen":
        return self

    def screenAt(self, _point: QPoint) -> "DemoScreen":
        return self

    def with_windows(self, widgets: Sequence) -> QPixmap:
        """The desktop with the application's own windows on it, each one its real ``grab()`` at its real position."""
        out = QPixmap(self.picture)
        p = QPainter(out)
        for widget in widgets:
            p.drawPixmap(widget.pos(), widget.grab())
        p.end()
        return out
