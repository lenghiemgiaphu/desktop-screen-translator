"""Qt side of native hotkeys: forwards ``WM_HOTKEY`` thread messages to :class:`core.winhotkey.HotkeyRegistry`.

``RegisterHotKey(NULL, ...)`` posts WM_HOTKEY to the registering thread's queue - the GUI thread, which is where
the callbacks must run - so no hook thread and no administrator rights are involved.
"""
from __future__ import annotations

import sys
from typing import Callable, Optional

from PyQt5.QtCore import QAbstractNativeEventFilter

from core.shutdown import guard_native_filter
from core.winhotkey import WM_HOTKEY, HotkeyRegistry, ctypes_user32


class NativeHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, registry: HotkeyRegistry, on_interrupt: Optional[Callable[[], None]] = None):
        super().__init__()
        self.registry = registry
        # Never raise into Qt: a KeyboardInterrupt from Ctrl+C (or any bug) is contained here (core/shutdown.py).
        self._guarded = guard_native_filter(self._filter, on_interrupt)

    def nativeEventFilter(self, event_type, message):
        return self._guarded(event_type, message)

    def _filter(self, event_type, message):
        if sys.platform != "win32" or event_type not in ("windows_generic_MSG", b"windows_generic_MSG"):
            return False, 0
        import ctypes
        from ctypes import wintypes
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_HOTKEY and self.registry.dispatch(int(msg.wParam)):
            return True, 0
        return False, 0


def install_native_hotkeys(app, on_interrupt: Optional[Callable[[], None]] = None) -> Optional[NativeHotkeyFilter]:
    """The registry + installed filter, or ``None`` when native hotkeys are unavailable (non-Windows)."""
    pair = ctypes_user32()
    if pair is None:
        return None
    user32, last_error = pair
    flt = NativeHotkeyFilter(HotkeyRegistry(user32, last_error), on_interrupt)
    app.installNativeEventFilter(flt)
    return flt
