"""Small buttons shared by the popup, the result rows and the capture bar.

Icons come from ``ui/icons.py`` and are recoloured from the theme. An icon-only button always carries a tooltip and
an accessible name, because its picture is the only other label it has.
"""
from __future__ import annotations

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import QFrame, QPushButton, QStyle, QStyleOption, QStyleOptionButton, QStylePainter

from ui.icons import icon

ICON_SIZE = 16


def icon_button(name: str, theme: str, tip: str, object_name: str = "GhostBtn", text: str = "", height: int = 28) -> QPushButton:
    """A flat button with a theme-coloured icon. Without ``text`` it is square."""
    btn = QPushButton(text)
    btn.setObjectName(object_name)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setAutoDefault(False)
    btn.setIcon(icon(name, theme, ICON_SIZE))
    btn.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
    btn.setToolTip(tip)
    btn.setAccessibleName(text or tip)
    btn.setFixedHeight(height)
    if not text:
        btn.setProperty("iconOnly", True)
        btn.setFixedWidth(height)
    return btn


class RoundCard(QFrame):
    """A window of its own with the round corners of its style sheet. Qt does not draw the style sheet's background of a
    translucent top-level widget, so it is painted here."""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_AlwaysShowToolTips, True)       # these cards are never the active window, where Qt shows none

    def paintEvent(self, _event) -> None:
        option = QStyleOption()
        option.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, option, painter, self)
        painter.end()


class ElidedButton(QPushButton):
    """A flat text button that shortens its label with "…" when there is no room. ``text()`` stays complete, so tooltips,
    screen readers and tests see the whole label."""

    def minimumSizeHint(self) -> QSize:
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, _event) -> None:
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        room = self.style().subElementRect(QStyle.SE_PushButtonContents, option, self).width()
        option.text = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, max(room, 0))
        painter.drawControl(QStyle.CE_PushButton, option)
