"""Windows integration: autostart (HKCU Run key) and portable mode. ``winreg`` is injectable for tests."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "ContextualUITranslator"
PORTABLE_MARKER = "portable.flag"


def _winreg(module=None):
    if module is not None:
        return module
    if sys.platform != "win32":
        return None
    import winreg
    return winreg


def autostart_command(exe: Optional[str] = None, script: Optional[str] = None) -> str:
    """Quoted command line for the Run key: the frozen exe, or ``pythonw main.py`` when run from source."""
    if getattr(sys, "frozen", False) or exe:
        return f'"{exe or sys.executable}" --autostart'
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe")
    return f'"{pyw if pyw.exists() else py}" "{script or Path(__file__).resolve().parent.parent / "main.py"}" --autostart'


def is_autostart_enabled(module=None) -> bool:
    reg = _winreg(module)
    if reg is None:
        return False
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_READ) as key:
            value, _kind = reg.QueryValueEx(key, RUN_VALUE)
            return bool(value)
    except OSError:
        return False


def set_autostart(enabled: bool, command: Optional[str] = None, module=None) -> bool:
    """Create / delete the Run value. Returns True when the registry now matches ``enabled``."""
    reg = _winreg(module)
    if reg is None:
        return False
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE) as key:
            if enabled:
                reg.SetValueEx(key, RUN_VALUE, 0, reg.REG_SZ, command or autostart_command())
            else:
                try:
                    reg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def is_portable(exe_dir: Path) -> bool:
    return (exe_dir / PORTABLE_MARKER).is_file()


def portable_data_dir(exe_dir: Path) -> Path:
    return exe_dir / "data"
