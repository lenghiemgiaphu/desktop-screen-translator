"""Building blocks of the windows (settings, history, glossary, welcome guide).

A settings page is a scrolling column of groups; a group is a card of rows; a row has a title, an optional hint and one
control. Three controls are drawn here because a Qt style sheet cannot draw them without image files: the switch and the
arrows of :class:`Combo` and :class:`Spin`. They look the theme up when they paint, so a live theme change needs no signal.
"""
from __future__ import annotations

import sys
from typing import Callable, Iterable, List, Optional

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from config import DEFAULT_THEME, THEME_SYSTEM
from core import context_detector
from core.context_detector import DOMAIN_LABELS, GLOBAL_CONTEXT
from core.i18n import tr
from core.text_search import matches
from ui.icons import icon
from ui.styles import THEME_LABELS, THEMES, all_qss, palette

PAGE_WIDTH = 640                # longer lines are hard to read, and a control far from its title is hard to match
CONTROL_WIDTH = 250


# -------------------------------------------------------------------- theme
def dress(window: QWidget, theme: str) -> None:
    """Give a top-level window the style sheet, the theme name its painted controls read, and a matching title bar."""
    window.setProperty("uiTheme", theme)
    window.setStyleSheet(all_qss(theme))
    if sys.platform == "win32":
        from ui.dwm import apply_window_attributes
        apply_window_attributes(int(window.winId()), dark=palette(theme).is_dark)


def theme_of(widget: Optional[QWidget]) -> str:
    """The theme of the window ``widget`` is in (dialogs ask their parent, because they are windows of their own)."""
    while widget is not None:
        theme = widget.window().property("uiTheme")
        if theme:
            return str(theme)
        widget = widget.window().parentWidget()
    return DEFAULT_THEME


def domain_label(domain: str, fallback: str = "") -> str:
    """The name of a context domain in the UI language; a domain that the user defined keeps its own label."""
    key = "gl.global" if domain == GLOBAL_CONTEXT else f"dom.{domain}"
    text = tr(key)
    return (fallback or str(all_labels().get(domain, domain))) if text == key else text


def all_labels() -> dict:
    return {**DOMAIN_LABELS, **{name: spec["label"] for name, spec in context_detector.CUSTOM_DOMAINS.items()}}


def theme_label(name: str) -> str:
    return tr("fk.theme_system") if name == THEME_SYSTEM else THEME_LABELS[name]


# ----------------------------------------------------------------- controls
def _chevron(painter: QPainter, x: float, y: float, up: bool = False) -> None:
    tip = -2.0 if up else 2.0
    painter.drawPolyline(QPointF(x - 4, y - tip), QPointF(x, y + tip), QPointF(x + 4, y - tip))


def _arrow_painter(widget: QWidget) -> QPainter:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    pal = palette(theme_of(widget))
    painter.setPen(QPen(QColor(pal.text_meta if widget.isEnabled() else pal.copy_trans_off_text), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    return painter


class Combo(QComboBox):
    """A drop-down list with a visible arrow. The wheel scrolls the page, not the value, until the list has the focus."""

    def __init__(self, items: Iterable[tuple] = (), current: object = None):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        for value, label in items:
            self.addItem(label, value)
        if current is not None:
            self.select(current)

    def select(self, value: object) -> None:
        self.setCurrentIndex(max(self.findData(value), 0))

    def wheelEvent(self, event) -> None:
        super().wheelEvent(event) if self.hasFocus() else event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = _arrow_painter(self)
        _chevron(painter, self.width() - 14, self.height() / 2)
        painter.end()


class Spin(QSpinBox):
    def __init__(self, low: int, high: int, value: int, zero_text: str = ""):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setRange(low, high)
        if zero_text:
            self.setSpecialValueText(zero_text)
        self.setValue(value)

    def wheelEvent(self, event) -> None:
        super().wheelEvent(event) if self.hasFocus() else event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = _arrow_painter(self)
        _chevron(painter, self.width() - 13, self.height() / 2 - 5, up=True)
        _chevron(painter, self.width() - 13, self.height() / 2 + 5)
        painter.end()


class Switch(QCheckBox):
    """A check box drawn as a switch. The position of the knob says on or off, so the colour is not the only sign."""

    def __init__(self, on: bool = False):
        super().__init__()
        self.setChecked(bool(on))
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(42, 26)

    minimumSizeHint = sizeHint

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        pal = palette(theme_of(self))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        track = QRectF(3, 4, 36, 18)
        line = pal.text_meta if self.isEnabled() else pal.copy_trans_off_text
        if self.isChecked():
            fill = pal.accent if self.isEnabled() else pal.copy_trans_off_text
            painter.setPen(QPen(QColor(pal.focus_ring if self.isEnabled() else fill), 1.4))         # the accent alone is too dim on a dark card
            painter.setBrush(QColor(fill))
        else:
            painter.setPen(QPen(QColor(line), 1.4))
            painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(track, 9, 9)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(pal.accent_text if self.isChecked() else line))
        painter.drawEllipse(QPointF(track.right() - 9 if self.isChecked() else track.left() + 9, track.center().y()), 5.5, 5.5)
        if self.hasFocus():
            painter.setPen(QPen(QColor(pal.focus_ring), 1.4))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(track.adjusted(-2.3, -2.3, 2.3, 2.3), 11, 11)
        painter.end()


def button(text: str, slot: Callable[[], object], name: str = "", tip: str = "") -> QPushButton:
    """A push button that Enter in another field never presses."""
    btn = QPushButton(text)
    btn.setObjectName(name)
    btn.setAutoDefault(False)
    btn.setToolTip(tip)
    btn.setCursor(Qt.PointingHandCursor)
    btn.clicked.connect(lambda _checked=False: slot())
    return btn


class SearchBox(QFrame):
    """A search field with an icon. ``edit`` is the line edit."""

    def __init__(self, placeholder: str):
        super().__init__()
        self.setObjectName("SearchBox")
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setAccessibleName(placeholder)
        self.edit.setClearButtonEnabled(False)
        self.edit.installEventFilter(self)
        self._picture = QLabel()
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 0, 6, 0)
        row.setSpacing(4)
        row.addWidget(self._picture)
        row.addWidget(self.edit, stretch=1)
        self.refresh_icon()

    def refresh_icon(self) -> None:
        self._picture.setPixmap(icon("search", theme_of(self), 15).pixmap(15, 15))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh_icon()

    def eventFilter(self, obj, event) -> bool:
        if event.type() in (event.FocusIn, event.FocusOut):
            self.setProperty("focused", event.type() == event.FocusIn)
            self.style().unpolish(self)
            self.style().polish(self)
        return super().eventFilter(obj, event)


# ---------------------------------------------------------- rows, groups, pages
def _wrapped(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class SettingRow(QWidget):
    """Title and hint at the left, control at the right (``below=True``: the control gets the full width under them)."""

    def __init__(self, title: str, control: Optional[QWidget] = None, hint: str = "", below: bool = False, keywords: str = ""):
        super().__init__()
        self.setObjectName("SettingRow")
        self.control = control
        self._words = (title, hint, keywords)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = _wrapped(title, "RowTitle")
        self.hint = _wrapped(hint, "RowHint")
        self.title.setVisible(bool(title))
        self.hint.setVisible(bool(hint))
        text.addWidget(self.title)
        text.addWidget(self.hint)
        if below:
            outer = QVBoxLayout(self)
            outer.setSpacing(8)
            if title or hint:
                outer.addLayout(text)
            if control is not None:
                outer.addWidget(control)
        else:
            line = QHBoxLayout(self)
            line.setSpacing(16)
            text.setAlignment(Qt.AlignVCenter)
            line.addLayout(text, stretch=1)
            if control is not None:
                line.addWidget(control, alignment=Qt.AlignRight | Qt.AlignVCenter)
                if not isinstance(control, (Switch, QPushButton)) and control.objectName() != "Plain":
                    control.setFixedWidth(CONTROL_WIDTH)
        self.layout().setContentsMargins(14, 9, 14, 9)
        if control is not None and title:
            if not control.accessibleName():
                control.setAccessibleName(title)
            if hint and not control.accessibleDescription():
                control.setAccessibleDescription(hint)
        if isinstance(control, Switch):
            self.setCursor(Qt.PointingHandCursor)

    def set_hint(self, text: str) -> None:
        self.hint.setText(text)
        self.hint.setVisible(bool(text))

    def matches(self, query: str) -> bool:
        return matches(query, *self._words)

    def mouseReleaseEvent(self, event) -> None:
        if isinstance(self.control, Switch) and self.control.isEnabled() and event.button() == Qt.LeftButton \
                and self.rect().contains(event.pos()):
            self.control.click()                             # the whole row is the target, not only the small switch
        super().mouseReleaseEvent(event)


class Group(QWidget):
    """A titled card of rows with a thin line between them."""

    def __init__(self, title: str = "", rows: Iterable[SettingRow] = ()):
        super().__init__()
        self.setObjectName("Plain")
        self.group_title = title
        self.rows: List[SettingRow] = []
        self._lines: List[QFrame] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        if title:
            outer.addWidget(_wrapped(title, "GroupTitle"))
        self.card = QFrame()
        self.card.setObjectName("Group")
        self._column = QVBoxLayout(self.card)
        self._column.setContentsMargins(0, 2, 0, 2)
        self._column.setSpacing(0)
        outer.addWidget(self.card)
        for row in rows:
            self.add(row)

    def add(self, row: SettingRow) -> SettingRow:
        line = QFrame()
        line.setObjectName("RowLine")
        line.setFixedHeight(1)
        line.setVisible(bool(self.rows))
        self._column.addWidget(line)
        self._column.addWidget(row)
        self.rows.append(row)
        self._lines.append(line)
        return row

    def filter(self, query: str, whole: bool = False) -> int:
        """Hide the rows that do not match; returns how many are left. The title of a group stands for all its rows."""
        whole = whole or bool(query.strip() and self.group_title and matches(query, self.group_title))
        shown = 0
        for row, line in zip(self.rows, self._lines):
            hit = whole or row.matches(query)
            row.setVisible(hit)
            line.setVisible(hit and shown > 0)
            shown += hit
        self.setVisible(shown > 0)
        return shown


class Page(QScrollArea):
    """A scrolling page: a title and groups, never wider than is comfortable to read."""

    def __init__(self, title: str, groups: Iterable[Group] = ()):
        super().__init__()
        self.setObjectName("Page")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFrameShape(QFrame.NoFrame)
        self.page_title = title
        self.groups: List[Group] = []
        body = QWidget()
        body.setObjectName("PageBody")
        body.setMaximumWidth(PAGE_WIDTH)
        self._column = QVBoxLayout(body)
        self._column.setContentsMargins(4, 4, 14, 12)
        self._column.setSpacing(16)
        self._column.addWidget(_wrapped(title, "PageTitle"))
        self._column.addStretch()
        holder = QWidget()                                    # keeps the narrow column at the left of a wide window
        holder.setObjectName("PageBody")
        across = QHBoxLayout(holder)
        across.setContentsMargins(0, 0, 0, 0)
        across.addWidget(body, stretch=1000)
        across.addStretch(1)
        self.setWidget(holder)
        for group in groups:
            self.add(group)

    def add(self, group: Group) -> Group:
        self.groups.append(group)
        self._column.insertWidget(self._column.count() - 1, group)
        return group

    def filter(self, query: str) -> int:
        whole = bool(query.strip() and matches(query, self.page_title))
        return sum(group.filter(query, whole) for group in self.groups)


# ----------------------------------------------------------------- theme picker
def _theme_picture(name: str, width: int = 92, height: int = 56, scale: int = 3) -> QIcon:
    """A tiny result window in the colours of the theme. "System" shows the light and the dark theme side by side."""
    names = ("academic_light", "studio_dark") if name == THEME_SYSTEM else (name,)
    pixmap = QPixmap(width * scale, height * scale)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(scale, scale)
    for i, part in enumerate(names):
        pal = THEMES[part]
        painter.setClipRect(QRectF(i * width / len(names), 0, width / len(names), height))
        painter.setPen(QPen(QColor(pal.container_border), 1))
        painter.setBrush(QColor(pal.container_bg))
        painter.drawRoundedRect(QRectF(0.5, 0.5, width - 1, height - 1), 6, 6)
        painter.setPen(QPen(QColor(pal.card_border), 1))
        painter.setBrush(QColor(pal.card_bg))
        painter.drawRoundedRect(QRectF(6.5, 9.5, width - 13, 21), 4, 4)
        painter.setPen(Qt.NoPen)
        for x, y, w, colour in ((12, 14, 34, pal.text_translation), (12, 22, 24, pal.text_meta), (12, 38, 30, pal.text_translation),
                                (12, 46, 20, pal.text_meta), (width - 28, 15, 16, pal.copy_trans_bg)):
            painter.setBrush(QColor(colour))
            painter.drawRoundedRect(QRectF(x, y, w, 9 if colour == pal.copy_trans_bg and w == 16 else 4), 2, 2)
    painter.end()
    return QIcon(pixmap)


class ThemePicker(QWidget):
    """One picture per theme instead of a list of names."""
    changed = pyqtSignal(str)

    def __init__(self, current: str, columns: int = 5):
        super().__init__()
        self.setObjectName("Plain")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self._group = QButtonGroup(self)
        self.tiles = {}
        for i, name in enumerate(THEME_LABELS):
            tile = QToolButton()
            tile.setObjectName("ThemeTile")
            tile.setCheckable(True)
            tile.setIcon(_theme_picture(name))
            tile.setIconSize(QSize(92, 56))
            tile.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            tile.setText(theme_label(name))
            tile.setAccessibleName(theme_label(name))
            tile.setCursor(Qt.PointingHandCursor)
            tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self._group.addButton(tile)
            grid.addWidget(tile, i // columns, i % columns)
            self.tiles[name] = tile
        self.select(current)
        self._group.buttonToggled.connect(lambda _b, on: self.changed.emit(self.current()) if on else None)

    def current(self) -> str:
        return next((name for name, tile in self.tiles.items() if tile.isChecked()), DEFAULT_THEME)

    def select(self, name: str) -> None:
        self.tiles.get(name, self.tiles[DEFAULT_THEME]).setChecked(True)
