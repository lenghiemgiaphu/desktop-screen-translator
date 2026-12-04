"""Read Windows personalisation (light / dark apps, accent colour, animation setting). Qt-free; the registry
module is injectable, every function degrades to ``None`` / a default off Windows or on any error."""
from __future__ import annotations

import sys
from typing import Optional

PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
DWM = r"Software\Microsoft\Windows\DWM"
DESKTOP = r"Control Panel\Desktop\WindowMetrics"


def _reg(module=None):
    if module is not None:
        return module
    if sys.platform != "win32":
        return None
    import winreg
    return winreg


def _dword(path: str, name: str, module=None) -> Optional[int]:
    reg = _reg(module)
    if reg is None:
        return None
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, path, 0, reg.KEY_READ) as key:
            value, _kind = reg.QueryValueEx(key, name)
            return int(value)
    except (OSError, ValueError, TypeError):
        return None


def apps_use_light_theme(module=None) -> Optional[bool]:
    """``True`` light, ``False`` dark, ``None`` unknown."""
    value = _dword(PERSONALIZE, "AppsUseLightTheme", module)
    return None if value is None else bool(value)


def accent_hex(module=None) -> Optional[str]:
    """The DWM accent colour as ``#RRGGBB`` (the registry stores ``0xAABBGGRR``), or ``None``."""
    value = _dword(DWM, "AccentColor", module)
    if value is None:
        value = _dword(DWM, "ColorizationColor", module)
    if value is None:
        return None
    r, g, b = value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF
    return f"#{r:02X}{g:02X}{b:02X}"


def animations_enabled(module=None) -> bool:
    """Windows "Animation effects" switch (``MinAnimate``); unknown = enabled."""
    reg = _reg(module)
    if reg is None:
        return True
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, DESKTOP, 0, reg.KEY_READ) as key:
            value, _kind = reg.QueryValueEx(key, "MinAnimate")
            return str(value).strip() != "0"
    except (OSError, ValueError):
        return True


def windows_build() -> int:
    """Windows build number (22621+ supports the Mica system backdrop); 0 elsewhere."""
    if sys.platform != "win32":
        return 0
    try:
        return int(sys.getwindowsversion().build)          # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return 0


def effective_effects(setting: str, animations_enabled_flag: bool = True) -> str:
    """The effect level to use: ``off`` when the user chose it OR Windows "Animation effects" is disabled."""
    if setting not in ("full", "reduced", "off"):
        setting = "full"
    return "off" if (setting == "off" or not animations_enabled_flag) else setting
