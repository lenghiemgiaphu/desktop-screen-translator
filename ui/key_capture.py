"""Hotkey field that records the shortcut the user presses (replaces typing "ctrl+shift+f8") and shows
conflicts immediately."""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QLineEdit

from core.i18n import tr
from core.winhotkey import format_combo, is_safe_global_combo

_NAMED = {Qt.Key_Space: "space", Qt.Key_Return: "enter", Qt.Key_Enter: "enter", Qt.Key_Tab: "tab",
          Qt.Key_Home: "home", Qt.Key_End: "end", Qt.Key_PageUp: "pageup", Qt.Key_PageDown: "pagedown",
          Qt.Key_Insert: "insert", Qt.Key_Left: "left", Qt.Key_Right: "right", Qt.Key_Up: "up", Qt.Key_Down: "down",
          Qt.Key_Print: "printscreen", Qt.Key_Pause: "pause", Qt.Key_ScrollLock: "scrolllock"}
_MODIFIER_KEYS = (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr, Qt.Key_CapsLock)


def key_name(key: int) -> Optional[str]:
    """Qt key code -> the name ``config.normalize_hotkey`` accepts (letters, digits, F1-F24, a few named keys)."""
    if Qt.Key_F1 <= key <= Qt.Key_F24:
        return f"f{key - Qt.Key_F1 + 1}"
    if Qt.Key_A <= key <= Qt.Key_Z:
        return chr(ord("a") + key - Qt.Key_A)
    if Qt.Key_0 <= key <= Qt.Key_9:
        return chr(ord("0") + key - Qt.Key_0)
    return _NAMED.get(key)


def hotkey_label(key: str) -> str:
    """Name of a hotkey setting (``config.HOTKEY_KEYS``) in the UI language."""
    return tr(f"hk.{key}")


class KeyCapture(QLineEdit):
    """Click, press the combination. Backspace / Delete clears it (= disabled), Esc leaves the field."""

    combo_changed = pyqtSignal(str)

    def __init__(self, combo: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("KeyCapture")
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignCenter)
        self.setPlaceholderText(tr("set.press_keys"))
        self.setAccessibleName(tr("wiz.step3"))
        self._combo = ""
        self.set_combo(combo)

    def combo(self) -> str:
        return self._combo

    def set_combo(self, combo: str) -> None:
        self._combo = (combo or "").strip().lower()
        self.setText(self._combo.upper() if self._combo else "")
        self.setProperty("filled", bool(self._combo))            # drawn like a key of the keyboard
        self.style().unpolish(self)
        self.style().polish(self)
        self.combo_changed.emit(self._combo)

    def set_conflict(self, message: str = "") -> None:
        self.setProperty("conflict", bool(message))
        self.setToolTip(message)
        self.style().unpolish(self)
        self.style().polish(self)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if key in _MODIFIER_KEYS:
            return
        if not (mods & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier)):
            if key in (Qt.Key_Backspace, Qt.Key_Delete):
                self.set_combo("")
                return
            if key == Qt.Key_Escape:
                self.clearFocus()
                return
        name = key_name(key)
        if name is None:
            return
        combo = format_combo(bool(mods & Qt.ControlModifier), bool(mods & Qt.AltModifier),
                             bool(mods & Qt.ShiftModifier), bool(mods & Qt.MetaModifier), name)
        if is_safe_global_combo(combo):
            self.set_combo(combo)
        else:
            self.setToolTip(tr("set.press_keys"))
