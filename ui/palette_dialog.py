"""Command palette (Ctrl+K): fuzzy, keyboard-only, themed, 120 ms fade. Used by the popup and the managers."""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QDialog, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout)

from core.command_palette import Command, rank
from core.i18n import tr
from ui.effects import fade_in
from ui.styles import components_qss


class CommandPalette(QDialog):
    """``provider`` returns the current commands each time it is opened (entries may change)."""

    def __init__(self, provider: Callable[[], Sequence[Command]], theme: str, effects: str = "full", parent=None,
                 extra_provider: Optional[Callable[[str], Sequence[Command]]] = None):
        super().__init__(parent)
        self.provider, self.extra_provider, self.effects = provider, extra_provider, effects
        self.chosen: Optional[Command] = None
        self._shown: List[Command] = []
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(components_qss(theme))
        self.setAccessibleName(tr("ui.command_palette"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        box = QFrame()
        box.setObjectName("PaletteBox")
        outer.addWidget(box)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.input = QLineEdit()
        self.input.setObjectName("PaletteInput")
        self.input.setPlaceholderText(tr("palette.placeholder"))
        self.input.setAccessibleName(tr("palette.placeholder"))
        self.input.textChanged.connect(self._refresh)
        self.input.installEventFilter(self)
        lay.addWidget(self.input)
        self.list = QListWidget()
        self.list.setObjectName("PaletteList")
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.itemActivated.connect(lambda _i: self._run())
        self.list.itemClicked.connect(lambda _i: self._run())
        lay.addWidget(self.list)
        hint = QLabel(tr("palette.hint"))
        hint.setObjectName("PaletteHint")
        lay.addWidget(hint)
        self.resize(520, 380)

    def eventFilter(self, obj, event) -> bool:
        from PyQt5.QtCore import QEvent
        if obj is self.input and event.type() == QEvent.KeyPress:
            key = event.key()
            if key in (Qt.Key_Down, Qt.Key_Up):
                step = 1 if key == Qt.Key_Down else -1
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self._run()
                return True
        return super().eventFilter(obj, event)

    def open_centered(self, anchor=None) -> None:
        self.chosen = None
        self.input.clear()
        self._refresh()
        if anchor is not None:
            geo = anchor.frameGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.top() + 40)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        fade_in(self, self.effects, 120)

    def _refresh(self, _text: str = "") -> None:
        query = self.input.text()
        commands = list(self.provider())
        if self.extra_provider is not None and query.strip():
            commands += list(self.extra_provider(query))
        self._shown = rank(commands, query, limit=12)
        self.list.clear()
        for c in self._shown:
            label = c.title + (f"    {c.shortcut}" if c.shortcut else "")
            item = QListWidgetItem(label)
            if not c.enabled:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.list.addItem(item)
        if not self._shown:
            self.list.addItem(QListWidgetItem(tr("palette.none")))
            self.list.item(0).setFlags(Qt.NoItemFlags)
        else:
            self.list.setCurrentRow(0)

    def _run(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._shown) and self._shown[row].enabled:
            self.chosen = self._shown[row]
            self.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)
