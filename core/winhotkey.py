"""Native global hotkeys through ``RegisterHotKey`` (no keyboard hook, no admin rights, fewer AV false positives).

This module is Qt-free and takes the ``user32`` object as a parameter, so parsing, registration, conflicts and
re-registration are unit-tested with a fake. The Qt side (``ui/hotkeys_native.py``) only forwards ``WM_HOTKEY``
messages to :meth:`HotkeyRegistry.dispatch`.
"""
from __future__ import annotations

import logging
from typing import Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
ERROR_INVALID_PARAMETER = 87

_MODIFIERS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT,
              "win": MOD_WIN, "windows": MOD_WIN, "super": MOD_WIN, "cmd": MOD_WIN}
_NAMED = {"space": 0x20, "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09,
          "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "ins": 0x2D, "home": 0x24,
          "end": 0x23, "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdn": 0x22, "left": 0x25, "up": 0x26,
          "right": 0x27, "down": 0x28, "printscreen": 0x2C, "prtsc": 0x2C, "pause": 0x13, "scrolllock": 0x91,
          "capslock": 0x14, "numlock": 0x90}
# punctuation keys of a US layout (documented OEM codes)
_PUNCT = {";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB,
          "\\": 0xDC, "]": 0xDD, "'": 0xDE}


def parse_hotkey(combo: str) -> Tuple[int, int]:
    """``'ctrl+shift+f8'`` -> ``(modifier mask, virtual-key code)``. Raises ``ValueError`` when unusable."""
    parts = [p.strip().lower() for p in (combo or "").split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    mods, key = 0, None
    for part in parts:
        if part in _MODIFIERS:
            mods |= _MODIFIERS[part]
            continue
        if key is not None:
            raise ValueError(f"more than one non-modifier key in {combo!r}")
        if len(part) == 1 and part.isalpha():
            key = ord(part.upper())
        elif len(part) == 1 and part.isdigit():
            key = ord(part)
        elif part in _PUNCT:
            key = _PUNCT[part]
        elif part in _NAMED:
            key = _NAMED[part]
        elif part[0] == "f" and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            key = 0x70 + int(part[1:]) - 1
        else:
            raise ValueError(f"unknown key {part!r}")
    if key is None:
        raise ValueError("a hotkey needs a key besides the modifiers")
    return mods, key


class HotkeyRegistry:
    """Registers named hotkeys and maps ``WM_HOTKEY`` ids back to callbacks.

    ``user32`` needs ``RegisterHotKey(hwnd, id, mods, vk) -> bool``, ``UnregisterHotKey(hwnd, id)`` and the
    registry asks ``last_error()`` for the Win32 error after a failure.
    """

    def __init__(self, user32, last_error: Callable[[], int], hwnd=None):
        self.user32, self.last_error, self.hwnd = user32, last_error, hwnd
        self._by_id: Dict[int, Tuple[str, Callable[[], None]]] = {}
        self._combos: Dict[str, str] = {}
        self._next_id = 0xB000                       # app-specific range (0xC000..0xFFFF is for DLLs)

    @property
    def registered(self) -> Dict[str, str]:
        return dict(self._combos)

    def register(self, name: str, combo: str, callback: Callable[[], None]) -> Optional[str]:
        """Register ``combo``. Returns ``None`` on success or a human-readable reason."""
        if name in self._combos:
            self.unregister(name)
        try:
            mods, vk = parse_hotkey(combo)
        except ValueError as exc:
            return str(exc)
        hid = self._next_id
        self._next_id += 1
        ok = self.user32.RegisterHotKey(self.hwnd, hid, mods | MOD_NOREPEAT, vk)
        if not ok:
            code = self.last_error()
            if code == ERROR_HOTKEY_ALREADY_REGISTERED:
                return f"{combo} is already used by another application"
            return f"Windows refused {combo} (error {code})"
        self._by_id[hid] = (name, callback)
        self._combos[name] = combo
        return None

    def unregister(self, name: str) -> None:
        for hid, (n, _cb) in list(self._by_id.items()):
            if n == name:
                self.user32.UnregisterHotKey(self.hwnd, hid)
                del self._by_id[hid]
        self._combos.pop(name, None)

    def unregister_all(self) -> None:
        for name in list(self._combos):
            self.unregister(name)

    def replace_all(self, wanted: Dict[str, Tuple[str, Callable[[], None]]]) -> Dict[str, str]:
        """Re-register after a settings change. Returns ``{name: reason}`` for the ones that failed."""
        self.unregister_all()
        failures: Dict[str, str] = {}
        for name, (combo, cb) in wanted.items():
            if not combo:
                continue
            reason = self.register(name, combo, cb)
            if reason:
                failures[name] = reason
        return failures

    def dispatch(self, hotkey_id: int) -> bool:
        item = self._by_id.get(int(hotkey_id))
        if item is None:
            return False
        try:
            item[1]()
        except Exception:  # noqa: BLE001 - a callback must never break the message loop
            log.exception("hotkey callback %s failed", item[0])
        return True


def ctypes_user32():
    """The real ``(user32, last_error)`` pair on Windows; ``None`` elsewhere."""
    import sys
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    return user32, ctypes.get_last_error


_SAFE_BARE = frozenset({"printscreen", "prtsc", "pause", "scrolllock"} | {f"f{i}" for i in range(1, 25)})


def format_combo(ctrl: bool, alt: bool, shift: bool, win: bool, key: str) -> str:
    """``(True, False, True, False, "f8")`` -> ``"ctrl+shift+f8"`` (the order ``normalize_hotkey`` produces)."""
    parts = [n for flag, n in ((ctrl, "ctrl"), (alt, "alt"), (shift, "shift"), (win, "win")) if flag]
    return "+".join(parts + [key.lower()])


def is_safe_global_combo(combo: str) -> bool:
    """A bare letter / digit as a *global* hotkey would hijack typing: require a modifier unless it is an F-key."""
    try:
        mods, _vk = parse_hotkey(combo)
    except ValueError:
        return False
    if mods:
        return True
    return combo.strip().lower() in _SAFE_BARE
