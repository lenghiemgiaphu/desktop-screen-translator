"""Windows implementation of :class:`core.selection.Platform` (ctypes; every call is a harmless no-op elsewhere).

UNVERIFIED on a real Windows desktop (the v3.1 build was written without one): the orchestration in
``core/selection.py`` is unit-tested with fakes, this file is not. See docs/MANUAL_QA.md "v3.1".
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import time
from typing import FrozenSet, Optional

from core.selection import ClipboardBackup, Foreground, UiaSelection, MAX_CLIPBOARD_BYTES

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B}
VK_C = 0x43
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
CF_UNICODETEXT = 13
GDI_FORMATS = {2, 3, 9, 14, 0x82, 0x83, 0x8E}             # bitmap, metafile, palette, enhanced metafile, DSP* ...
GMEM_MOVEABLE = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20                                       # TOKEN_INFORMATION_CLASS.TokenElevation
HISTORY_OFF_FORMATS = (("ExcludeClipboardContentFromMonitorProcessing", b"\x01\x00\x00\x00"),
                       ("CanIncludeInClipboardHistory", b"\x00\x00\x00\x00"),
                       ("CanUploadToCloudClipboard", b"\x00\x00\x00\x00"))


def _is_elevated(pid: int) -> bool:  # pragma: no cover - Windows only
    """True when process ``pid`` runs elevated (the token's TokenElevation flag); False when it cannot be told."""
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return True                                        # cannot even open it: treat as higher privilege
    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
            return True
        elevation = wintypes.DWORD(0)
        size = wintypes.DWORD(0)
        ok = advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(elevation), ctypes.sizeof(elevation),
                                          ctypes.byref(size))
        return bool(ok and elevation.value)
    finally:
        if token:
            kernel32.CloseHandle(token)
        kernel32.CloseHandle(handle)


class _KeyInput(ctypes.Structure):  # pragma: no cover
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]


class _InputUnion(ctypes.Union):  # pragma: no cover
    # the union must be as large as MOUSEINPUT (32 bytes on x64) or SendInput rejects the structure size
    _fields_ = [("ki", _KeyInput), ("_pad", ctypes.c_byte * 32)]


class _Input(ctypes.Structure):  # pragma: no cover
    _fields_ = [("type", ctypes.c_ulong), ("u", _InputUnion)]


class WindowsPlatform:
    """The Win32 side of the selection grab. Safe to construct anywhere; methods degrade to "nothing"."""

    def __init__(self) -> None:
        self.own_elevated = _is_elevated(os.getpid()) if IS_WINDOWS else False
        self._user32 = ctypes.WinDLL("user32", use_last_error=True) if IS_WINDOWS else None
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if IS_WINDOWS else None

    # -------------------------------------------------------------------------------- basics
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def foreground(self) -> Foreground:  # pragma: no cover - Windows only
        if not IS_WINDOWS:
            return Foreground()
        from ctypes import wintypes
        from core.context_detector import get_foreground_context
        u = self._user32
        u.GetForegroundWindow.restype = wintypes.HWND
        hwnd = u.GetForegroundWindow()
        pid = wintypes.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        ctx = get_foreground_context()
        return Foreground(int(hwnd or 0), ctx.process_name, ctx.window_title, _is_elevated(pid.value) if pid.value else False)

    # ----------------------------------------------------------------------- UI Automation
    def uia_selection(self) -> Optional[UiaSelection]:  # pragma: no cover - needs Windows + `uiautomation`
        """Selection of the focused control through TextPattern (no clipboard). ``None`` = cannot tell."""
        if not IS_WINDOWS:
            return None
        try:
            import uiautomation as auto
        except Exception:  # noqa: BLE001 - optional dependency
            return None
        try:
            control = auto.GetFocusedControl()
            if control is None:
                return None
            if getattr(control, "IsPassword", False):
                return UiaSelection("", True)
            pattern = control.GetTextPattern()
            if pattern is None:
                return None
            ranges = pattern.GetSelection()
            text = "".join(r.GetText(-1) for r in ranges) if ranges else ""
            return UiaSelection(text, False)
        except Exception:  # noqa: BLE001 - many controls do not support TextPattern
            return None

    # ---------------------------------------------------------------------------- keyboard
    def modifiers_down(self, keys: FrozenSet[str]) -> FrozenSet[str]:  # pragma: no cover
        if not IS_WINDOWS:
            return frozenset()
        return frozenset(k for k in keys if k in VK and self._user32.GetAsyncKeyState(VK[k]) & 0x8000)

    def _send(self, *events) -> None:  # pragma: no cover
        items = (_Input * len(events))()
        for i, (vk, flags) in enumerate(events):
            items[i].type = INPUT_KEYBOARD
            items[i].u.ki = _KeyInput(vk, 0, flags, 0, None)
        self._user32.SendInput(len(events), items, ctypes.sizeof(_Input))

    def release_modifiers(self, keys: FrozenSet[str]) -> None:  # pragma: no cover
        if IS_WINDOWS and keys:
            self._send(*[(VK[k], KEYEVENTF_KEYUP) for k in keys if k in VK])

    def send_copy(self) -> None:  # pragma: no cover
        if IS_WINDOWS:
            self._send((VK["ctrl"], 0), (VK_C, 0), (VK_C, KEYEVENTF_KEYUP), (VK["ctrl"], KEYEVENTF_KEYUP))

    # ---------------------------------------------------------------------------- clipboard
    def clipboard_sequence(self) -> int:  # pragma: no cover
        return int(self._user32.GetClipboardSequenceNumber()) if IS_WINDOWS else 0

    def _open_clipboard(self) -> bool:  # pragma: no cover
        for _ in range(10):                                # another process may hold it for a moment
            if self._user32.OpenClipboard(None):
                return True
            time.sleep(0.01)
        return False

    def clipboard_backup(self) -> Optional[ClipboardBackup]:  # pragma: no cover
        """Every byte-copyable format, or ``too_big`` for huge / GDI-handle / delay-rendered clipboards."""
        if not IS_WINDOWS:
            return ClipboardBackup()
        from ctypes import wintypes
        u, k = self._user32, self._kernel32
        u.GetClipboardData.restype = wintypes.HANDLE
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalSize.restype = ctypes.c_size_t
        if not self._open_clipboard():
            return ClipboardBackup((), too_big=True)
        try:
            formats, total, fmt = [], 0, 0
            while True:
                fmt = u.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                if fmt in GDI_FORMATS:
                    return ClipboardBackup((), too_big=True)
                handle = u.GetClipboardData(fmt)
                if not handle:
                    return ClipboardBackup((), too_big=True)       # delay-rendered and not available: do not touch it
                size = k.GlobalSize(handle)
                total += int(size)
                if total > MAX_CLIPBOARD_BYTES:
                    return ClipboardBackup((), too_big=True)
                ptr = k.GlobalLock(handle)
                if not ptr:
                    return ClipboardBackup((), too_big=True)
                try:
                    formats.append((int(fmt), ctypes.string_at(ptr, size)))
                finally:
                    k.GlobalUnlock(handle)
            return ClipboardBackup(tuple(formats))
        finally:
            u.CloseClipboard()

    def _set_format(self, fmt: int, data: bytes) -> None:  # pragma: no cover
        k, u = self._kernel32, self._user32
        k.GlobalAlloc.restype = ctypes.c_void_p
        k.GlobalLock.restype = ctypes.c_void_p
        handle = k.GlobalAlloc(GMEM_MOVEABLE, len(data) or 1)
        if not handle:
            return
        ptr = k.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        k.GlobalUnlock(handle)
        if not u.SetClipboardData(fmt, handle):
            k.GlobalFree(handle)

    def clipboard_restore(self, backup: ClipboardBackup) -> None:  # pragma: no cover
        """Put the old clipboard back, marked so it stays out of clipboard history / cloud clipboard."""
        if not IS_WINDOWS or not self._open_clipboard():
            return
        try:
            self._user32.EmptyClipboard()
            for fmt, data in backup.formats:
                self._set_format(fmt, data)
            for name, data in HISTORY_OFF_FORMATS:
                fmt = self._user32.RegisterClipboardFormatW(name)
                if fmt:
                    self._set_format(fmt, data)
        finally:
            self._user32.CloseClipboard()

    def clipboard_text(self) -> str:  # pragma: no cover
        if not IS_WINDOWS or not self._open_clipboard():
            return ""
        try:
            from ctypes import wintypes
            self._user32.GetClipboardData.restype = wintypes.HANDLE
            self._kernel32.GlobalLock.restype = ctypes.c_void_p
            handle = self._user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = self._kernel32.GlobalLock(handle)
            try:
                return ctypes.wstring_at(ptr) if ptr else ""
            finally:
                self._kernel32.GlobalUnlock(handle)
        finally:
            self._user32.CloseClipboard()
