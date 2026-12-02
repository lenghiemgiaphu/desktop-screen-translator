"""Crash detection without any crash reporter: a tiny lock file.

``begin()`` writes ``{"pid": ..}`` when the app starts and ``end()`` removes it
on a clean exit. If the file is still there on the next start *and* the process
that wrote it is gone, the previous session did not exit cleanly. The result is
reported as the boolean ``last_session_clean`` (no stack, no text).
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


def pid_alive(pid: int) -> bool:
    """Best-effort liveness check (Windows via ``OpenProcess``, POSIX via signal 0)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":  # pragma: no cover - Windows only
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD(0)
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259            # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class SessionGuard:
    def __init__(self, path: os.PathLike):
        self.path = Path(path)
        self._pid = os.getpid()

    def begin(self) -> Optional[bool]:
        """``True`` = previous session ended cleanly (or first run), ``False`` = it crashed,
        ``None`` = unknown (another instance is still running, or the file is unusable)."""
        verdict: Optional[bool] = True
        if self.path.exists():
            try:
                previous = int(json.loads(self.path.read_text(encoding="utf-8")).get("pid", 0))
            except (OSError, ValueError, AttributeError, TypeError):
                previous = None
            if previous is None:
                verdict = None
            elif previous == self._pid:
                verdict = True
            elif pid_alive(previous):
                verdict = None            # a replaced instance is still shutting down
            else:
                verdict = False
        try:
            self.path.write_text(json.dumps({"pid": self._pid}), encoding="utf-8")
        except OSError as exc:
            log.warning("could not write session lock: %s", exc)
            return None
        return verdict

    def end(self) -> None:
        """Remove the lock, but only if it is still ours (a newer instance may own it)."""
        try:
            if int(json.loads(self.path.read_text(encoding="utf-8")).get("pid", 0)) == self._pid:
                self.path.unlink()
        except (OSError, ValueError, AttributeError, TypeError):
            pass
