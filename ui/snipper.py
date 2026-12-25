"""Full-desktop region selector: multi-monitor and High-DPI aware."""
from __future__ import annotations

import logging
from typing import List, Optional, Tuple

from PIL import Image
from PyQt5.QtCore import QEvent, QPoint, QRect, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QWidget

from config import DEFAULT_TARGET_LANG, DEFAULT_THEME
from core.i18n import tr
from ui.capture_bar import AREA, DRAG_MODES, CaptureBar, CaptureHint

log = logging.getLogger(__name__)
MIN_SELECTION = 10


def qimage_to_pil(qimg: QImage) -> Image.Image:
    """Convert a QImage to a PIL RGB image without touching the disk."""
    qimg = qimg.convertToFormat(QImage.Format_RGBA8888)
    width, height = qimg.width(), qimg.height()
    size = qimg.sizeInBytes() if hasattr(qimg, "sizeInBytes") else qimg.byteCount()
    data = qimg.constBits().asstring(size)
    return Image.frombuffer("RGBA", (width, height), data, "raw", "RGBA",
                            qimg.bytesPerLine(), 1).convert("RGB")


def capture_rect(rect: QRect) -> Optional[QImage]:
    """Grab the screen region *rect* (global logical coordinates) at device resolution.

    Picks the monitor whose geometry overlaps *rect* the most, grabs that screen,
    scales the crop to device pixels, and returns the resulting ``QImage``.
    Returns ``None`` if no screen intersects the rect.
    """
    screens = QGuiApplication.screens()
    if not screens:
        return None
    best = None
    best_area = 0
    for screen in screens:
        geo = screen.geometry()
        inter = rect.intersected(geo)
        area = max(0, inter.width()) * max(0, inter.height())
        if area > best_area:
            best, best_area = (screen, geo, inter), area
    if best is None:
        return None
    screen, geo, inter = best
    pixmap = screen.grabWindow(0)
    sx = pixmap.width() / max(geo.width(), 1)
    sy = pixmap.height() / max(geo.height(), 1)
    image = pixmap.toImage()
    device = QRect(int(round((inter.x() - geo.x()) * sx)), int(round((inter.y() - geo.y()) * sy)),
                   max(1, int(round(inter.width() * sx))), max(1, int(round(inter.height() * sy))))
    device = device.intersected(image.rect())
    if device.isEmpty():
        return None
    return image.copy(device)


class SnippingWidget(QWidget):
    """Shows a frozen screenshot of *every* monitor and lets the user drag a rectangle.

    The crop is taken from the physical-resolution grab of the monitor holding
    most of the selection, so text stays sharp at 100 %, 125 % or 150 % scaling.
    """

    captured = pyqtSignal(object, object, object)   # PIL image, QRect (global), AppContext
    mode_changed = pyqtSignal(str)                  # another drag mode was chosen: what the next area is for
    mode_started = pyqtSignal(str)                  # a mode without an area was chosen; the selector is already closed
    language_picked = pyqtSignal(str)
    command_picked = pyqtSignal(str)                # an entry of the bar's menu; the selector is already closed

    def __init__(self, config=None):
        super().__init__()
        self._config = config                       # theme and target language of the bar
        self.bar: Optional[CaptureBar] = None
        self.hint: Optional[CaptureHint] = None
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setCursor(Qt.CrossCursor)
        self._shots: List[Tuple[object, QPixmap]] = []
        self._virtual = QRect()
        self._begin: Optional[QPoint] = None
        self._end: Optional[QPoint] = None
        self._context = None

    # ------------------------------------------------------------------ flow
    def start(self, context, mode: str = AREA, with_bar: bool = True, target_lang: Optional[str] = None) -> None:
        """``with_bar=False``: the area is already meant for something ("Select a new area", the on-screen guide).
        ``target_lang``: the language the bar shows, when it is not the last one used."""
        if self.isVisible():
            if with_bar and self.bar is None:       # the hotkey while the guide waits for its area: show what a drag does now
                self._build_bar(mode, True, target_lang)
            self.pick_mode(mode)                    # the hotkey again: the bar and its listeners stay in step
            return
        screens = QGuiApplication.screens()
        if not screens:
            return
        self._context = context
        self._shots = [(s, s.grabWindow(0)) for s in screens]
        self._virtual = screens[0].virtualGeometry()
        self.setGeometry(self._virtual)
        self._begin = self._end = None
        self._build_bar(mode, with_bar, target_lang)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _build_bar(self, mode: str, with_bar: bool, target_lang: Optional[str] = None) -> None:
        """A new bar for every capture, so it always has the current theme and language."""
        self._drop_bar()
        get = self._config.get if self._config is not None else {}.get
        theme = get("theme") or DEFAULT_THEME
        self.hint = CaptureHint(theme, self)
        if with_bar:
            self.bar = CaptureBar(theme, target_lang or get("last_target_lang") or DEFAULT_TARGET_LANG, mode, self)
            self.bar.mode_picked.connect(lambda m: self.pick_mode(m, start=True))
            self.bar.language_picked.connect(self.language_picked)
            self.bar.command_picked.connect(self._run_command)
            self.bar.cancelled.connect(self._cancel)
            self.bar.place(self._active_screen())
            self.bar.show()
        self._say_hint()
        self.hint.show()

    def _drop_bar(self) -> None:
        for widget in (self.bar, self.hint):
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.bar = self.hint = None

    def _active_screen(self) -> QRect:
        """The monitor with the mouse pointer, in this window's coordinates."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return screen.geometry().translated(-self._virtual.topLeft())

    def _say_hint(self) -> None:
        if self.bar is None:
            text = f"{tr('bar.area_hint')}     {tr('bar.keys_short')}"
        else:
            text = f"{tr(f'bar.{self.bar.mode}_hint')}     {tr('bar.keys')}"
        self.hint.say(text, self._active_screen())

    def pick_mode(self, mode: str, start: bool = False) -> None:
        """Choose a mode. ``start``: a click or Enter, which also starts a mode that needs no area."""
        if self.bar is None:
            return
        self.bar.set_mode(mode)
        if mode in DRAG_MODES:
            self.mode_changed.emit(mode)
        elif start:
            self._cancel()
            self.mode_started.emit(mode)
            return
        else:
            self.mode_changed.emit(AREA)            # a drag never does nothing: here it translates the area
        self._say_hint()

    def _run_command(self, command: str) -> None:
        self._cancel()
        self.command_picked.emit(command)

    def _show_bar(self, visible: bool) -> None:
        for widget in (self.bar, self.hint):
            if widget is not None:
                widget.setVisible(visible)

    def _release_shots(self) -> None:
        """Drop the full-screen pixmaps: they hold everything that was on every monitor."""
        self._shots = []

    def _cancel(self) -> None:
        self._begin = self._end = None
        self.hide()
        self._release_shots()

    def _selection(self) -> Optional[QRect]:
        if self._begin is None or self._end is None:
            return None
        return QRect(self._begin, self._end).normalized()

    def _crop(self, global_rect: QRect) -> Optional[Image.Image]:
        best = None
        best_area = 0
        for screen, pixmap in self._shots:
            geo = screen.geometry()
            inter = global_rect.intersected(geo)
            area = max(0, inter.width()) * max(0, inter.height())
            if area > best_area:
                best, best_area = (screen, pixmap, geo, inter), area
        if best is None:
            return None
        _screen, pixmap, geo, inter = best
        sx = pixmap.width() / max(geo.width(), 1)      # device pixels per logical pixel
        sy = pixmap.height() / max(geo.height(), 1)
        image = pixmap.toImage()
        device = QRect(int(round((inter.x() - geo.x()) * sx)), int(round((inter.y() - geo.y()) * sy)),
                       max(1, int(round(inter.width() * sx))), max(1, int(round(inter.height() * sy))))
        device = device.intersected(image.rect())
        if device.isEmpty():
            return None
        return qimage_to_pil(image.copy(device))

    # ---------------------------------------------------------------- painting
    def _draw_shots(self, painter: QPainter) -> None:
        for screen, pixmap in self._shots:
            painter.drawPixmap(screen.geometry().topLeft() - self._virtual.topLeft(), pixmap)

    def paintEvent(self, event):
        painter = QPainter(self)
        self._draw_shots(painter)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 115))
        sel = self._selection()
        if sel is not None:
            painter.save()
            painter.setClipRect(sel)
            self._draw_shots(painter)
            painter.restore()
            painter.setPen(QPen(QColor(59, 130, 246), 2))
            painter.drawRect(sel)
            label = f"{sel.width()} \u00d7 {sel.height()}"
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(QColor(255, 255, 255))
            painter.fillRect(QRect(sel.left(), max(0, sel.top() - 20), 78, 18), QColor(37, 99, 235, 220))
            painter.drawText(QRect(sel.left() + 6, max(0, sel.top() - 20), 72, 18),
                             Qt.AlignVCenter | Qt.AlignLeft, label)

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._cancel()
        elif event.button() == Qt.LeftButton:
            self._begin = event.pos()
            self._end = self._begin
            self._show_bar(False)
            self.update()

    def mouseMoveEvent(self, event):
        if self._begin is not None:
            self._end = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._begin is None:
            return
        sel = self._selection()
        self._begin = self._end = None
        self.hide()
        if sel is None or sel.width() < MIN_SELECTION or sel.height() < MIN_SELECTION:
            self._release_shots()
            return
        global_rect = sel.translated(self._virtual.topLeft())
        image = self._crop(global_rect)
        self._release_shots()
        if image is None:
            log.warning("selection %s did not intersect any screen", global_rect)
            return
        self.captured.emit(image, global_rect, self._context)

    def event(self, event) -> bool:
        if event.type() == QEvent.WindowBlocked:    # a dialog opened (an update, say): no click and no Esc would arrive here any more
            self._cancel()
        return super().event(event)

    def focusNextPrevChild(self, _next: bool) -> bool:
        return False                                # Tab belongs to keyPressEvent: it changes the mode

    def keyPressEvent(self, event):
        key = event.key()
        if self.bar is not None and self._begin is None:
            if key in (Qt.Key_Tab, Qt.Key_Right, Qt.Key_Backtab, Qt.Key_Left):
                self.pick_mode(self.bar.neighbour(1 if key in (Qt.Key_Tab, Qt.Key_Right) else -1))
                return
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.pick_mode(self.bar.mode, start=True)
                return
        if key == Qt.Key_Escape:
            self._cancel()
