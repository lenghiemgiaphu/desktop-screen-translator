"""Vector icons rendered from :mod:`ui.icon_data`, recoloured from theme tokens, sharp at any DPI scale."""
from __future__ import annotations

from functools import lru_cache
from typing import List

from PyQt5.QtCore import QByteArray, Qt
from PyQt5.QtGui import QIcon, QImage, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QApplication

from ui.icon_data import svg_for
from ui.styles import palette


def _dprs() -> List[float]:
    """The scale of every monitor: a window on the second one must not stretch a picture made for the first."""
    app = QApplication.instance()
    return sorted({float(screen.devicePixelRatio()) for screen in app.screens()}) if app else [1.0]


@lru_cache(maxsize=512)
def _pixmap(name: str, color: str, size: int, dpr: float) -> QPixmap:
    px = max(1, int(round(size * dpr)))
    image = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg_for(name, color).encode("utf-8"))).render(painter)
    painter.end()
    pm = QPixmap.fromImage(image)
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, theme: str, size: int = 16, on_name: str = "") -> QIcon:
    """Icon with Normal (meta), Active/hover (strong text), Disabled and On (accent) states from the theme."""
    pal = palette(theme)
    result = QIcon()
    for dpr in _dprs():
        result.addPixmap(_pixmap(name, pal.text_meta, size, dpr), QIcon.Normal, QIcon.Off)
        result.addPixmap(_pixmap(name, pal.text_translation, size, dpr), QIcon.Active, QIcon.Off)
        result.addPixmap(_pixmap(name, pal.text_translation, size, dpr), QIcon.Selected, QIcon.Off)     # else Qt tints it blue
        result.addPixmap(_pixmap(name, pal.copy_trans_off_text, size, dpr), QIcon.Disabled, QIcon.Off)
        result.addPixmap(_pixmap(on_name or name, pal.accent, size, dpr), QIcon.Normal, QIcon.On)
        result.addPixmap(_pixmap(on_name or name, pal.accent, size, dpr), QIcon.Active, QIcon.On)
    return result


def tinted(name: str, color: str, size: int = 16) -> QIcon:
    """Icon in one fixed colour, for a button whose text colour is not the usual one (also while it is disabled)."""
    result = QIcon()
    for dpr in _dprs():
        for mode in (QIcon.Normal, QIcon.Active, QIcon.Disabled):
            result.addPixmap(_pixmap(name, color, size, dpr), mode)
    return result


def blank_icon(size: int = 16) -> QIcon:
    """An invisible icon that takes the same room as a real one."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    return QIcon(pm)


def clear_cache() -> None:
    _pixmap.cache_clear()
