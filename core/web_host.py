"""Optional: read the browser's address-bar HOST through UI Automation (EXPERIMENTAL, off by default).

Why: the window title alone often does not tell the site (a PDF tab, a page titled just "Home"). The address bar
does. Privacy rules, enforced here:

* only for known browser processes, only when the user switched ``web_context_uia`` on;
* the raw address-bar text is reduced to a bare hostname *inside* :func:`read_host` (the URL, path and query never
  leave this function, are never logged and never cached);
* the hostname of a window is cached for :data:`CACHE_SECONDS` seconds per window handle, so a burst of captures
  does not poke the accessibility tree again;
* a hard timeout (:data:`TIMEOUT_SECONDS`) protects the hotkey path: on timeout the answer is "unknown" and the
  title rules take over silently.

Control names are locale dependent ("Address and search bar" is translated), so the default reader looks for the
Chromium class name / Firefox automation id first. UNVERIFIED on a real Windows desktop: see docs/MANUAL_QA.md v3.1.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from .web_context import BROWSER_PROCESSES, hostname_only

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 0.15
CACHE_SECONDS = 2.0

# A reader maps a window handle to the raw address-bar text ("" / None when it cannot tell).
Reader = Callable[[int], Optional[str]]


def uia_reader(hwnd: int) -> Optional[str]:  # pragma: no cover - needs Windows + the `uiautomation` package
    """Default reader. Chromium browsers: the omnibox (class ``OmniboxViewViews``); Firefox: ``urlbar-input``."""
    try:
        import uiautomation as auto  # optional dependency, imported lazily
    except Exception:  # noqa: BLE001
        return None
    top = auto.ControlFromHandle(hwnd)
    if top is None:
        return None
    for finder in (lambda: top.EditControl(ClassName="OmniboxViewViews", searchDepth=12),
                   lambda: top.EditControl(AutomationId="urlbar-input", searchDepth=12)):
        try:
            edit = finder()
            if edit is not None and edit.Exists(0, 0):
                return str(edit.GetValuePattern().Value)
        except Exception:  # noqa: BLE001
            continue
    return None


class HostReader:
    """Timeout + cache wrapper around a reader. ``reader`` and ``clock`` are injectable (tests use fakes)."""

    def __init__(self, reader: Reader = uia_reader, clock: Callable[[], float] = time.monotonic,
                 timeout: float = TIMEOUT_SECONDS, cache_seconds: float = CACHE_SECONDS):
        self.reader, self.clock, self.timeout, self.cache_seconds = reader, clock, timeout, cache_seconds
        self._cache: Dict[int, Tuple[float, str]] = {}
        self._thread: Optional[threading.Thread] = None

    def read_host(self, process_name: str, hwnd: int) -> str:
        """Bare hostname of the browser window ``hwnd``, or ``""`` (not a browser / timeout / unreadable)."""
        if not hwnd or (process_name or "").lower() not in BROWSER_PROCESSES:
            return ""
        now = self.clock()
        cached = self._cache.get(hwnd)
        if cached and now - cached[0] < self.cache_seconds:
            return cached[1]
        if self._thread is not None and self._thread.is_alive():
            return ""                              # the browser still has not answered: do not pile up threads, do not wait again
        box: Dict[str, str] = {}

        def work() -> None:
            try:
                box["host"] = hostname_only(self.reader(hwnd) or "")      # reduced to a hostname immediately
            except Exception:  # noqa: BLE001 - never raise into the capture path (and never log the text)
                box["host"] = ""

        thread = self._thread = threading.Thread(target=work, name="web-host-uia", daemon=True)
        thread.start()
        thread.join(self.timeout)
        host = box.get("host", "") if not thread.is_alive() else ""
        if len(self._cache) > 32:
            self._cache.clear()
        self._cache[hwnd] = (now, host)
        return host
