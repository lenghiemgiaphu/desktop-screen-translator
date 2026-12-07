"""Translate the text selected at the cursor, without OCR (pure orchestration; the Win32 parts are injected).

Order of attempts (see ``ui/selection_grab.py`` for the Windows implementation of :class:`Platform`):

1. **UI Automation TextPattern** - reads the selection from the focused control; no clipboard involved.
2. **Copy fallback** - only when UI Automation gave nothing and the user allows it:

   * wait until the modifier keys of OUR hotkey are released (polling, up to ~400 ms, then synthesise key-ups):
     sending Ctrl+C while Ctrl+Shift is still held would send Ctrl+Shift+C, which opens DevTools in Chrome;
   * remember the clipboard sequence number and back up the clipboard (skipped, with a warning, when it is huge or
     holds delay-rendered / GDI data);
   * send Ctrl+C and wait up to ~300 ms for the sequence number to CHANGE (so stale clipboard text is never
     translated as if it were the selection);
   * read the text and restore the clipboard (the restore write is marked so it stays out of Windows clipboard
     history; the target application's own copy may still appear there - stated plainly in Settings).

Refusals (each with a reason the UI shows): a password field, an elevated foreground window while we are not
(UIPI blocks SendInput), and the sensitive-application list.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Callable, FrozenSet, Optional, Protocol, Sequence, Tuple

MODIFIER_WAIT_S = 0.4
COPY_WAIT_S = 0.3
POLL_S = 0.01
MAX_CHARS = 5000
MAX_CLIPBOARD_BYTES = 4 * 1024 * 1024


class Status(str, enum.Enum):
    OK = "ok"
    EMPTY = "empty"                      # nothing selected (or the application did not copy)
    PASSWORD = "password"
    ELEVATED = "elevated"
    SENSITIVE = "sensitive"
    CLIPBOARD_SKIPPED = "clipboard_skipped"   # copy fallback refused: huge / delay-rendered clipboard
    UNAVAILABLE = "unavailable"


MESSAGES = {
    Status.EMPTY: "Nothing is selected",
    Status.PASSWORD: "Not translated: the selection is in a password field",
    Status.ELEVATED: "Not translated: the foreground window runs as administrator and this app does not",
    Status.SENSITIVE: "Not translated: this application is on the sensitive list",
    Status.CLIPBOARD_SKIPPED: "Not copied: the clipboard holds large or delayed data that could not be restored safely",
    Status.UNAVAILABLE: "Selection capture is not available here",
}


@dataclass(frozen=True)
class Foreground:
    hwnd: int = 0
    process: str = ""
    title: str = ""
    elevated: bool = False


@dataclass(frozen=True)
class UiaSelection:
    text: str
    is_password: bool = False


@dataclass(frozen=True)
class ClipboardBackup:
    formats: Tuple[Tuple[int, bytes], ...] = ()
    too_big: bool = False                # huge or not representable as plain bytes (GDI handles, delay-rendered)


@dataclass(frozen=True)
class SelectionResult:
    status: Status
    text: str = ""
    via: str = ""                        # "uia" | "copy"

    @property
    def ok(self) -> bool:
        return self.status is Status.OK

    @property
    def message(self) -> str:
        return MESSAGES.get(self.status, "")


class Platform(Protocol):
    own_elevated: bool

    def foreground(self) -> Foreground: ...
    def uia_selection(self) -> Optional[UiaSelection]: ...
    def modifiers_down(self, keys: FrozenSet[str]) -> FrozenSet[str]: ...
    def release_modifiers(self, keys: FrozenSet[str]) -> None: ...
    def clipboard_sequence(self) -> int: ...
    def clipboard_backup(self) -> Optional[ClipboardBackup]: ...
    def clipboard_restore(self, backup: ClipboardBackup) -> None: ...
    def send_copy(self) -> None: ...
    def clipboard_text(self) -> str: ...
    def sleep(self, seconds: float) -> None: ...
    def now(self) -> float: ...


def _wait_until(platform: Platform, predicate: Callable[[], bool], timeout: float) -> bool:
    started = platform.now()
    while True:
        if predicate():
            return True
        if platform.now() - started >= timeout:
            return False
        platform.sleep(POLL_S)


def grab_selection(platform: Platform, *, hotkey_modifiers: Sequence[str] = ("ctrl", "shift"),
                   allow_copy: bool = True, is_sensitive: Optional[Callable[[Foreground], bool]] = None) -> SelectionResult:
    """Return the selected text (or why there is none). Never raises for an ordinary failure."""
    fg = platform.foreground()
    if is_sensitive is not None and is_sensitive(fg):
        return SelectionResult(Status.SENSITIVE)

    # 1. UI Automation: no clipboard, no key presses
    sel = platform.uia_selection()
    if sel is not None:
        if sel.is_password:
            return SelectionResult(Status.PASSWORD)
        if sel.text.strip():
            return SelectionResult(Status.OK, sel.text.strip()[:MAX_CHARS], "uia")
    if not allow_copy:
        return SelectionResult(Status.EMPTY)

    # 2. copy fallback
    if fg.elevated and not platform.own_elevated:
        return SelectionResult(Status.ELEVATED)
    mods = frozenset(hotkey_modifiers)
    if not _wait_until(platform, lambda: not platform.modifiers_down(mods), MODIFIER_WAIT_S):
        platform.release_modifiers(platform.modifiers_down(mods))
    backup = platform.clipboard_backup()
    if backup is not None and backup.too_big:
        return SelectionResult(Status.CLIPBOARD_SKIPPED)
    before = platform.clipboard_sequence()
    platform.send_copy()
    changed = _wait_until(platform, lambda: platform.clipboard_sequence() != before, COPY_WAIT_S)
    try:
        if not changed:
            return SelectionResult(Status.EMPTY)           # the application did not copy anything
        text = platform.clipboard_text().strip()
    finally:
        if backup is not None and platform.clipboard_sequence() != before:
            platform.clipboard_restore(backup)
    if not text:
        return SelectionResult(Status.EMPTY)
    return SelectionResult(Status.OK, text[:MAX_CHARS], "copy")


# ------------------------------------------------------------------------------------ placement
Rect = Tuple[int, int, int, int]          # x, y, width, height


def place_near_cursor(cursor: Tuple[int, int], size: Tuple[int, int], screens: Sequence[Rect],
                      offset: Tuple[int, int] = (12, 18)) -> Tuple[int, int]:
    """Top-left corner for a popup of ``size`` next to ``cursor``, clamped inside the screen holding the cursor.

    Preferred spot: right of and below the cursor; it flips to the left / above when it would leave the screen
    and is finally clamped, so the whole popup stays visible (also at screen edges and on multiple monitors).
    """
    cx, cy = cursor
    w, h = size
    screen = next((s for s in screens if s[0] <= cx < s[0] + s[2] and s[1] <= cy < s[1] + s[3]),
                  screens[0] if screens else (0, 0, 1920, 1080))
    sx, sy, sw, sh = screen
    x, y = cx + offset[0], cy + offset[1]
    if x + w > sx + sw:
        x = cx - offset[0] - w
    if y + h > sy + sh:
        y = cy - offset[1] - h
    x = max(sx, min(x, sx + sw - w))
    y = max(sy, min(y, sy + sh - h))
    return x, y
