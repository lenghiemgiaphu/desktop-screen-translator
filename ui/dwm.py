"""Windows 11 window materials through ``DwmSetWindowAttribute`` (ctypes only; harmless no-ops elsewhere).

Feature-detected: the system backdrop needs build 22621+, dark title bars need 18985+ (attribute 20; 19 before).
Every call is wrapped; failure only means "not applied" and the solid token background is kept.
"""
from __future__ import annotations

import sys
from typing import Callable, Dict, Optional

DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_MAINWINDOW = 2          # Mica
DWMSBT_TRANSIENTWINDOW = 3     # Acrylic (popups)
DWMWCP_ROUND = 2
BACKDROP_MIN_BUILD = 22621
DARK_ATTR_BUILD = 18985
DARK_TITLE_MIN_BUILD = 17763


def _real_setter() -> Optional[Callable[[int, int, int], bool]]:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        return None

    def setter(hwnd: int, attribute: int, value: int) -> bool:
        data = ctypes.c_int(value)
        return dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), ctypes.c_uint(attribute), ctypes.byref(data),
                                         ctypes.sizeof(data)) == 0
    return setter


def apply_window_attributes(hwnd: int, *, dark: bool, backdrop: bool = False, popup: bool = False,
                            rounded: bool = False, build: Optional[int] = None,
                            setter: Optional[Callable[[int, int, int], bool]] = None) -> Dict[str, bool]:
    """Apply what the OS supports; returns ``{"dark": ok, "backdrop": ok, "rounded": ok}`` (False = not applied)."""
    if build is None:
        from core.winsys import windows_build
        build = windows_build()
    setter = setter or _real_setter()
    done = {"dark": False, "backdrop": False, "rounded": False}
    if setter is None or not hwnd or build <= 0:
        return done

    def safe(attr: int, value: int) -> bool:
        try:
            return bool(setter(hwnd, attr, value))
        except Exception:  # noqa: BLE001
            return False
    if build >= DARK_TITLE_MIN_BUILD:
        attr = DWMWA_USE_IMMERSIVE_DARK_MODE if build >= DARK_ATTR_BUILD else DWMWA_USE_IMMERSIVE_DARK_MODE_OLD
        done["dark"] = safe(attr, 1 if dark else 0)
    if rounded and build >= BACKDROP_MIN_BUILD:
        done["rounded"] = safe(DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
    if backdrop and build >= BACKDROP_MIN_BUILD:
        done["backdrop"] = safe(DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_TRANSIENTWINDOW if popup else DWMSBT_MAINWINDOW)
    return done
