"""In-place Lens: translated text painted over the original region (click-through, excluded from captures)
and the small hover-translate card. Geometry / colour / fitting live in :mod:`core.lens_layout` (tested)."""
from __future__ import annotations

from typing import List, Sequence, Tuple

from PyQt5.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter
from PyQt5.QtWidgets import QApplication, QLabel, QWidget

from core.i18n import tr
from core.lens_layout import LAST_LINE, LINE_HEIGHT, LensItem, build_lens_items, hover_region, text_height
from ui import zorder


def font_measure(family_font: QFont):
    """``measure(text, size_px) -> width`` backed by real font metrics (used by the fitting algorithm)."""
    def measure(text: str, size: float) -> float:
        font = QFont(family_font)
        font.setPixelSize(max(1, int(round(size))))
        return QFontMetricsF(font).horizontalAdvance(text)
    return measure


class LensOverlay(QWidget):
    """Frameless, translucent, always-on-top, mouse-transparent overlay covering the captured screen area."""

    dismissed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: List[LensItem] = []
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint |
                            Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAccessibleName(tr("ui.lens"))
        self.excluded_from_capture = False
        self.hint = QLabel(tr("lens.esc"), self)
        self.hint.setObjectName("Toast")
        self.hint.hide()

    def show_items(self, blocks: Sequence[Tuple[Tuple[int, int, int, int], str]], image, screen_rect: QRect) -> int:
        """``blocks`` = ``[(OCR box in image pixels, translated text)]``; ``screen_rect`` = the captured area
        in logical screen coordinates. Returns the number of regions painted."""
        screen = QGuiApplication.screenAt(screen_rect.center()) or QGuiApplication.primaryScreen()
        dpr = float(screen.devicePixelRatio()) if screen else 1.0
        if image is None:                                    # no snapshot kept: assume a light page
            from PIL import Image
            image = Image.new("RGB", (max(1, int(screen_rect.width() * dpr)), max(1, int(screen_rect.height() * dpr))),
                              (255, 255, 255))
        base = QFont(QApplication.font())
        self.items = build_lens_items(blocks, image, (screen_rect.x(), screen_rect.y()), dpr, font_measure(base))
        self._font = base
        self.setGeometry(screen_rect)
        self.show()
        self.raise_()
        zorder.set_topmost(self, True)
        self.excluded_from_capture = zorder.exclude_from_capture(self, True)     # re-scans never read the lens
        self.update()
        return len(self.items)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        origin = self.geometry().topLeft()
        placed = [(it, QRect(*it.box).translated(-origin)) for it in self.items]
        for it, rect in placed:                              # every background first: close lines may overlap a little
            p.fillRect(rect, QColor(*it.background))
        for it, rect in placed:
            font = QFont(self._font)
            font.setPixelSize(max(1, int(round(it.size))))
            p.setFont(font)
            p.setPen(QColor(*it.foreground))
            line_h = it.size * LINE_HEIGHT
            spare = max(0, rect.height() - text_height(len(it.lines), it.size))
            top = rect.top() + (spare - (LINE_HEIGHT - LAST_LINE) * it.size) / 2
            for i, line in enumerate(it.lines):
                p.drawText(QRect(rect.left() + 2, int(top + i * line_h), max(1, rect.width() - 4), int(line_h) + 2),
                           Qt.AlignLeft | Qt.AlignVCenter, line)
        p.end()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.dismiss()

    def dismiss(self) -> None:
        self.hide()
        self.items = []
        self.dismissed.emit()


class HoverCard(QLabel):
    """Tooltip-style card near the cursor for hover translate. Never takes focus or mouse input."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setWordWrap(True)
        self.setMaximumWidth(420)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_near(self, cursor: QPoint, text: str, ms: int = 4000) -> None:
        self.setText(text)
        self.adjustSize()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = min(cursor.x() + 16, avail.right() - self.width() - 4)
        y = cursor.y() + 20
        if y + self.height() > avail.bottom():
            y = cursor.y() - self.height() - 12
        self.move(max(avail.left(), x), max(avail.top(), y))
        self.show()
        zorder.exclude_from_capture(self, True)              # it may lie over an area that is being watched
        self._timer.start(ms)


def hover_capture_rect(cursor: QPoint) -> QRect:
    """The only region hover translate ever grabs: a thin strip around the cursor on its own screen."""
    screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
    g = screen.geometry()
    x, y, w, h = hover_region((cursor.x(), cursor.y()), (g.x(), g.y(), g.width(), g.height()))
    return QRect(x, y, w, h)


def modifier_down(name: str) -> bool:
    mods = QGuiApplication.queryKeyboardModifiers()
    flag = {"alt": Qt.AltModifier, "ctrl": Qt.ControlModifier, "shift": Qt.ShiftModifier}.get(name, Qt.AltModifier)
    return bool(mods & flag)
