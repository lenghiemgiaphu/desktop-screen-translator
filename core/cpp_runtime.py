"""Load a current Microsoft C++ runtime before Qt loads its own.

PyQt5 ships ``msvcp140.dll`` 14.26. Windows keeps one DLL of a name per process, so every library loaded later gets the
copy of Qt. Libraries built with Visual Studio 2022 17.10 or newer, such as ctranslate2, then crash the whole program
without a message (seen on Windows on 2027-01-01). A newer runtime serves both. Does nothing on other systems.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from pathlib import Path
from typing import List, Optional, Tuple

log = logging.getLogger(__name__)

DLL = "msvcp140.dll"
NEEDED = (14, 40)                        # the first version whose mutexes work with libraries built for it
Version = Tuple[int, int]


def file_version(path: Path) -> Optional[Version]:
    if sys.platform != "win32":
        return None
    api = ctypes.WinDLL("version")
    size = api.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    block, length = ctypes.c_void_p(), ctypes.c_uint()
    if not api.GetFileVersionInfoW(str(path), 0, size, data) or \
            not api.VerQueryValueW(data, "\\", ctypes.byref(block), ctypes.byref(length)) or not block.value:
        return None
    high = ctypes.cast(block.value, ctypes.POINTER(ctypes.c_uint32))[2]          # VS_FIXEDFILEINFO.dwFileVersionMS
    return high >> 16, high & 0xFFFF


def loaded_path() -> Optional[Path]:
    """The copy this process uses, ``None`` when there is none yet."""
    if sys.platform != "win32":
        return None
    api = ctypes.WinDLL("kernel32")
    api.GetModuleHandleW.restype = ctypes.c_void_p
    api.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]
    handle = api.GetModuleHandleW(DLL)
    if not handle:
        return None
    name = ctypes.create_unicode_buffer(1024)
    api.GetModuleFileNameW(handle, name, len(name))
    return Path(name.value)


def candidates() -> List[Path]:
    """Windows' own copy, and the one inside the .exe."""
    places = [Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        places.append(Path(bundle))
    return [p / DLL for p in places if (p / DLL).is_file()]


def prefer_current() -> None:
    """Call before the first import of PyQt5."""
    if sys.platform != "win32":
        return
    try:
        versions = [(file_version(p) or (0, 0), p) for p in candidates()]
        if versions:
            ctypes.WinDLL(str(max(versions)[1]))
    except OSError:                                          # Qt then loads its own copy, and ``too_old`` reports it
        log.warning("the C++ runtime could not be loaded", exc_info=True)


def too_old() -> bool:
    """True when loading ctranslate2 now would crash the program."""
    path = loaded_path()
    if path is None:
        return False
    version = file_version(path)
    return version is not None and version < NEEDED
