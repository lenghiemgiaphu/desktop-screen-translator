"""Windows z-order helpers (ctypes). Harmless no-ops on every other OS.

Never toggle ``Qt.WindowStaysOnTopHint`` at runtime: ``setWindowFlag`` recreates the native
window (flicker, lost focus, reset geometry). ``SetWindowPos`` with ``HWND_TOPMOST`` /
``HWND_NOTOPMOST`` changes only the z-order band.

This module has no Qt import; widgets are used through ``winId()`` only. The decision of what to
do when the popup loses focus is the pure function :func:`plan_deactivation`.
"""
from __future__ import annotations

import contextlib
import logging
import os
import sys
from dataclasses import dataclass
from typing import Iterator, Optional

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
SWP_KEEP = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11

ACTION_IGNORE = "ignore"            # the new foreground window is ours: do nothing
ACTION_CLEAR = "clear_topmost"      # only clear the topmost flag
ACTION_BEHIND = "behind"            # clear topmost AND sit directly behind the foreground window


@dataclass(frozen=True)
class ForegroundInfo:
    hwnd: int
    pid: int
    topmost: bool


def plan_deactivation(fg: Optional[ForegroundInfo], own_pid: int) -> str:
    """What an unpinned popup does when it stops being the active window.

    * the foreground window belongs to this process (Glossary window, file dialog, menu, language
      popup, snipper) -> ignore;
    * the foreground window is itself topmost -> only clear our topmost flag (we cannot sit behind
      it without becoming topmost-adjacent);
    * otherwise clear topmost and place ourselves directly behind the foreground window.
      ``HWND_NOTOPMOST`` alone would leave the popup above every other non-topmost window, so
      nothing would visibly move backward.
    * unknown foreground (None) -> only clear the flag.
    """
    if fg is None:
        return ACTION_CLEAR
    if fg.pid == own_pid:
        return ACTION_IGNORE
    if fg.topmost:
        return ACTION_CLEAR
    return ACTION_BEHIND


# ----------------------------------------------------------------------- ctypes
def _user32():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    return user32


def _hwnd(widget) -> int:
    return int(widget.winId())


def _set_pos(hwnd: int, insert_after: int) -> bool:
    import ctypes
    return bool(_user32().SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(insert_after), 0, 0, 0, 0, SWP_KEEP))


def set_topmost(widget, on: bool) -> bool:
    """Put the window in / take it out of the topmost band without activating or moving it."""
    if not IS_WINDOWS:
        return False
    try:
        return _set_pos(_hwnd(widget), HWND_TOPMOST if on else HWND_NOTOPMOST)
    except Exception:  # noqa: BLE001 - z-order is cosmetic; never raise into the GUI
        log.debug("set_topmost failed", exc_info=True)
        return False


def foreground_info() -> Optional[ForegroundInfo]:
    if not IS_WINDOWS:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        topmost = bool(user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
        return ForegroundInfo(int(ctypes.cast(hwnd, ctypes.c_void_p).value or 0), int(pid.value), topmost)
    except Exception:  # noqa: BLE001
        log.debug("foreground_info failed", exc_info=True)
        return None


def foreground_hwnd() -> int:
    info = foreground_info()
    return info.hwnd if info else 0


def send_behind_foreground(widget) -> str:
    """Apply :func:`plan_deactivation` to ``widget``; returns the action that was taken."""
    if not IS_WINDOWS:
        return ACTION_IGNORE
    fg = foreground_info()
    action = plan_deactivation(fg, os.getpid())
    if action == ACTION_IGNORE:
        return action
    try:
        hwnd = _hwnd(widget)
        _set_pos(hwnd, HWND_NOTOPMOST)
        if action == ACTION_BEHIND and fg is not None:
            _set_pos(hwnd, fg.hwnd)            # directly behind the window the user clicked
    except Exception:  # noqa: BLE001
        log.debug("send_behind_foreground failed", exc_info=True)
    return action


def dwm_flush() -> None:
    """Wait for the desktop compositor to present the pending frame (after hiding our window)."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.dwmapi.DwmFlush()
    except Exception:  # noqa: BLE001
        log.debug("DwmFlush unavailable", exc_info=True)


def exclude_from_capture(widget, on: bool = True) -> bool:
    """``SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`` (Windows 10 2004+): the window never
    appears in screen captures. Feature-detected: returns False when unsupported."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        func = ctypes.windll.user32.SetWindowDisplayAffinity
        func.argtypes = [wintypes.HWND, wintypes.DWORD]
        func.restype = wintypes.BOOL
        return bool(func(ctypes.c_void_p(_hwnd(widget)), WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE))
    except Exception:  # noqa: BLE001 - older Windows: the function exists but rejects the flag
        return False


@contextlib.contextmanager
def left_out_of_capture(widget) -> Iterator[bool]:
    """Leave ``widget`` out of the pictures taken inside the block, without hiding it. Yields False where that is not possible."""
    excluded = exclude_from_capture(widget, True)
    try:
        if excluded:
            dwm_flush()
        yield excluded
    finally:
        if excluded:
            exclude_from_capture(widget, False)
