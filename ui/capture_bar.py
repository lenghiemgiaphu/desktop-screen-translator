"""The bar shown over the frozen screenshot after the capture hotkey: five modes, the target language, a small menu.

It never adds a step: "translate an area" is always the chosen mode when the hotkey is pressed, so press-and-drag works
as it did without the bar. The bar hides while the user drags. It cannot end up in a capture, because the screenshot was
taken before it appeared.

The buttons take no keyboard focus. ``SnippingWidget`` keeps it and handles Tab, the arrow keys, Enter and Esc.
"""
from __future__ import annotations

from typing import Sequence, Tuple

from PyQt5.QtCore import QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import QActionGroup, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QWidget

from core.i18n import tr
from core.languages import LANG_MAP, display_name
from ui.controls import icon_button
from ui.icons import icon
from ui.styles import capture_bar_qss, menu_label

AREA, WATCH, GUIDE, LENS, SELECTION = "area", "watch", "guide", "lens", "selection"
MODES = ((AREA, "area"), (WATCH, "watch"), (GUIDE, "guide"), (LENS, "lens"), (SELECTION, "text"))       # (mode, icon)
# The user drags an area in these modes. The other two need no area yet: a click (or Enter) starts them at once.
DRAG_MODES = (AREA, WATCH, LENS)
EDGE_GAP = 24
MENU_COMMANDS = ("retranslate", "clipboard", "history", "settings")


class CaptureBar(QFrame):
    mode_picked = pyqtSignal(str)
    language_picked = pyqtSignal(str)
    command_picked = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(self, theme: str, target_lang: str, mode: str = AREA, parent: QWidget = None):
        super().__init__(parent)
        self.setObjectName("CaptureBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(capture_bar_qss(theme))
        self.setCursor(Qt.ArrowCursor)
        self.mode = mode
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(2)
        self.buttons = {}
        for key, picture in MODES:
            btn = QToolButton()
            btn.setObjectName("ModeBtn")
            btn.setText(tr(f"bar.{key}"))
            btn.setIcon(icon(picture, theme, 20))
            btn.setIconSize(QSize(20, 20))
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setToolTip(tr(f"bar.{key}_hint"))
            btn.setAccessibleName(tr(f"bar.{key}"))
            btn.clicked.connect(lambda _checked=False, k=key: self.mode_picked.emit(k))
            row.addWidget(btn)
            self.buttons[key] = btn
        line = QFrame()
        line.setObjectName("BarLine")
        line.setFixedWidth(1)
        row.addSpacing(4)
        row.addWidget(line)
        row.addSpacing(4)
        self.language_btn = QPushButton(self._target_label(target_lang))
        self.language_btn.setObjectName("BarBtn")
        self.language_btn.setFixedHeight(32)
        self.language_btn.setToolTip(tr("ov.translate_to"))
        self.language_btn.setAccessibleName(f"{tr('ov.translate_to')} {display_name(target_lang)}")
        self.language_menu = QMenu(self)
        group = QActionGroup(self.language_menu)
        for name in LANG_MAP:
            action = self.language_menu.addAction(display_name(name), lambda n=name: self._pick_language(n))
            action.setCheckable(True)
            action.setChecked(name == target_lang)
            group.addAction(action)
        self.menu = QMenu(self)
        for command in MENU_COMMANDS:
            self.menu.addAction(tr(f"bar.{command}"), lambda c=command: self.command_picked.emit(c))
        self.more_btn = icon_button("more", theme, tr("popup.more"), "BarBtn", height=32)
        self.close_btn = icon_button("close", theme, tr("ov.close_esc"), "BarBtn", height=32)
        self.language_btn.clicked.connect(lambda: self._open(self.language_menu, self.language_btn))
        self.more_btn.clicked.connect(lambda: self._open(self.menu, self.more_btn))
        self.close_btn.clicked.connect(lambda: self.cancelled.emit())
        for btn in (self.language_btn, self.more_btn, self.close_btn):
            btn.setFocusPolicy(Qt.NoFocus)
            row.addWidget(btn)
        self.set_mode(mode)

    @staticmethod
    def _target_label(name: str) -> str:
        """The arrow says that this is the language of the result. The source is not shown: it is recognised line by line."""
        return "\u2192 " + menu_label(display_name(name))

    @staticmethod
    def _open(menu: QMenu, button: QPushButton) -> None:
        menu.popup(button.mapToGlobal(QPoint(0, button.height() + 8)))

    def _pick_language(self, name: str) -> None:
        self.language_btn.setText(self._target_label(name))
        self.language_btn.setAccessibleName(f"{tr('ov.translate_to')} {display_name(name)}")
        self.adjustSize()
        self.language_picked.emit(name)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for key, btn in self.buttons.items():
            btn.setChecked(key == mode)

    def neighbour(self, step: int) -> str:
        """The mode ``step`` places to the right, round the end."""
        order = [key for key, _icon in MODES]
        return order[(order.index(self.mode) + step) % len(order)]

    def drop_labels(self) -> None:
        for btn in self.buttons.values():
            btn.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.layout().invalidate()

    def place(self, screen: QRect) -> None:
        """Top centre of ``screen`` (parent coordinates). Labels are dropped where the bar would not fit."""
        for style in (Qt.ToolButtonTextUnderIcon, Qt.ToolButtonIconOnly):
            for btn in self.buttons.values():
                btn.setToolButtonStyle(style)
            self.layout().invalidate()
            self.adjustSize()
            if self.width() <= screen.width() - 2 * EDGE_GAP:
                break
        self.move(screen.center().x() - self.width() // 2, screen.top() + EDGE_GAP)

    def mousePressEvent(self, event) -> None:
        event.accept()                                   # a press between two buttons must not start a selection


class CaptureHint(QFrame):
    """One line at the bottom of the screen: what to do in the chosen mode, and the keys that work."""

    def __init__(self, theme: str, parent: QWidget = None):
        super().__init__(parent)
        self.setObjectName("CaptureHint")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(capture_bar_qss(theme))
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._text = QLabel()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(14, 7, 14, 7)
        self._row.setSpacing(6)
        self._row.addWidget(self._text)

    def text(self) -> str:
        return self._text.text()

    def set_keys(self, keys: Sequence[Tuple[str, str]]) -> None:
        """``(key, what it does)`` pairs, shown after the sentence. Called once, before the first :meth:`say`."""
        for key, action in keys:
            cap = QLabel(key)
            cap.setObjectName("KeyCap")
            self._row.addSpacing(12)
            self._row.addWidget(cap)
            self._row.addWidget(QLabel(action))

    def say(self, text: str, screen: QRect) -> None:
        self._text.setText(text)
        self._row.invalidate()
        self.adjustSize()
        self.move(screen.center().x() - self.width() // 2, screen.bottom() - self.height() - 2 * EDGE_GAP)
