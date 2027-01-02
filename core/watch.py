"""Watch mode decisions (Qt-free, unit-tested): when to read a watched screen area again, and when its text is new.

The area is grabbed several times per second, but OCR and translation are expensive, so three gates decide:

1. **Frame gate.** A grab is shrunk to one grey value per 8 x 8 pixels. If no cell moved, nothing is read. The comparison uses the
   LARGEST cell difference, not the mean: one changed digit in a wide area would vanish in a mean.
2. **Stability wait.** Text that is still being typed or faded in would be read half-finished, so the picture must stand still for
   ``SETTLE_S`` first. A film behind subtitles never stands still, so after ``MAX_WAIT_S`` of change it is read anyway.
3. **Text gate.** If the text is the one already shown, nothing is translated, and the picture is remembered as another look of the
   same text (a blinking caret has two looks), so it is not read again.

The text gate compares exactly (ignoring case, spaces and punctuation), never "nearly equal": "HP 99" / "HP 98" or
"can" / "can't" are nearly equal and mean different things. A misread letter costs one more request; a skipped change shows a wrong
translation.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

POLL_S = 0.25                 # time between two grabs
SETTLE_S = 0.2                # the picture must stand still this long: two equal grabs, with room for timer jitter
MAX_WAIT_S = 0.75             # ... but a picture that keeps moving is read after this long: once per second with the poll
CELL_PX = 8                   # side of one signature cell
CELL_CHANGED = 8              # grey levels (0-255) by which a cell must move to count as changed
MAX_KNOWN = 8                 # pictures remembered for the current text (caret, small spinner)
RETRY_S = 30.0                # after a failed translation the unchanged area is read again
MAX_POLL_S = 1.0
MAX_TRANSLATIONS_PER_MIN = 30  # a moving background can give another misreading every second; captions rarely reach 20

Rect = Tuple[int, int, int, int]            # x, y, width, height

NEW, SAME, BLANK = "new", "same", "blank"                                          # what a reading turned out to be
OK, PAUSED_WINDOW, PAUSED_SENSITIVE = "ok", "window", "sensitive"                  # may the area be grabbed now?


# --------------------------------------------------------------------------------------------- frame gate
def signature(image: Image.Image) -> np.ndarray:
    """Mean grey value of every ``CELL_PX`` square."""
    return np.asarray(image.convert("L").reduce(CELL_PX), dtype=np.int16)


def differs(a: np.ndarray, b: np.ndarray) -> bool:
    return a.shape != b.shape or bool(np.abs(a - b).max() >= CELL_CHANGED)


# ---------------------------------------------------------------------------------------------- text gate
# A separator between two digits is part of the number: "1.5", "15" and "1 5" are three texts.
_IGNORED = re.compile(r"(?<!\d)[^\w+\-%$<>=]|[^\w+\-%$<>=](?!\d)|_")


def text_key(texts: Sequence[str]) -> str:
    """What must change for the text to count as new: letters, digits and signs that change a value ("-5", "1.5", "50%").
    Case, spacing, line breaks and other punctuation do not count."""
    joined = " ".join(" ".join(texts).casefold().split())
    return _IGNORED.sub("", joined)


class WatchSession:
    """The gates for one watched area. Not thread-safe: the GUI thread owns it. ``now`` is any monotonic clock in seconds."""

    def __init__(self) -> None:
        self._known: Deque[np.ndarray] = deque(maxlen=MAX_KNOWN)     # looks of the text that was read last
        self._previous: Optional[np.ndarray] = None
        self._still_since = 0.0
        self._changed_since: Optional[float] = None
        self._reading: Optional[np.ndarray] = None
        self._text: Optional[str] = None
        self._retry_at: Optional[float] = None

    def should_read(self, frame: np.ndarray, now: float) -> bool:
        """Feed one grab. ``True`` = run OCR on exactly this grab and report the text with :meth:`text_read`."""
        if self._previous is None or differs(frame, self._previous):
            self._still_since = now
        self._previous = frame
        if self._retry_at is not None and now >= self._retry_at:
            return self._read(frame)
        if any(not differs(frame, known) for known in self._known):
            self._changed_since = None
            return False
        if not self._known:                                          # the first grab: the user has just chosen this picture
            return self._read(frame)
        if self._changed_since is None:
            self._changed_since = now
        if now - self._still_since >= SETTLE_S or now - self._changed_since >= MAX_WAIT_S:
            return self._read(frame)
        return False

    def _read(self, frame: np.ndarray) -> bool:
        self._reading, self._changed_since, self._retry_at = frame, None, None
        return True

    def text_read(self, texts: Sequence[str]) -> str:
        """Report the text of the grab that :meth:`should_read` accepted: ``NEW`` (translate it), ``SAME`` or ``BLANK``."""
        key = text_key(texts)
        same = key == self._text
        if not same:
            self._known.clear()
            self._text = key
        if self._reading is not None:
            self._known.append(self._reading)
            self._reading = None
        if not key:
            return BLANK
        return SAME if same else NEW

    def failed(self, now: float) -> None:
        """OCR or translation failed: forget the text and look again after ``RETRY_S`` even if the picture does not change."""
        self._text = None
        self._retry_at = now + RETRY_S
        if self._reading is not None:                                # OCR itself failed: do not repeat it at every tick
            self._known.append(self._reading)
            self._reading = None


def next_poll(grab_s: float) -> float:
    """Seconds until the next grab. A slow grab (large monitors) lowers the rate, so grabbing stays near 10 % of the GUI thread."""
    return min(MAX_POLL_S, max(POLL_S, grab_s * 10.0))


# ------------------------------------------------------------------------------------------------ privacy
@dataclass(frozen=True)
class SeenWindow:
    process: str              # "" = our own window, or one that cannot be identified
    sensitive: bool = False


def may_grab(owner: str, inside: Sequence[SeenWindow], foreground: SeenWindow) -> str:
    """Watching goes on while the user does something else, so every grab asks again what is on the screen.

    ``inside`` = the windows found at sample points of the area. Anything but the application that was chosen pauses the watch, also
    an unknown window: it could show private text, and that text would be sent to a translation service."""
    if foreground.sensitive or any(w.sensitive for w in inside):
        return PAUSED_SENSITIVE
    if not owner or not inside or any(w.process != owner for w in inside):
        return PAUSED_WINDOW
    return OK


def sample_points(area: Rect) -> Tuple[Tuple[int, int], ...]:
    """A 5 x 3 grid from edge to edge. A window that fits between the points is not noticed."""
    x, y, w, h = area
    xs = [x + (w - 1) * i // 4 for i in range(5)]
    ys = [y + (h - 1) * i // 2 for i in range(3)]
    return tuple((px, py) for py in ys for px in xs)


# ---------------------------------------------------------------------------------------------- card place
MIN_CARD_W, MIN_CARD_H, MAX_CARD_W, CARD_GAP = 260, 90, 760, 12


def card_room(area: Rect, screen: Rect) -> Optional[Tuple[str, Rect]]:
    """``(side, free rectangle)`` for the translation next to the area: below, above, right or left. ``None`` = no room.

    The card never covers the area: it would hide the text, and what lies under the card could not be checked."""
    ax, ay, aw, ah = area
    sx, sy, sw, sh = screen
    width = min(sw, max(MIN_CARD_W, min(aw, MAX_CARD_W)))
    left = min(max(ax, sx), sx + sw - width)
    below, above = sy + sh - (ay + ah + CARD_GAP), ay - CARD_GAP - sy
    right, before = sx + sw - (ax + aw + CARD_GAP), ax - CARD_GAP - sx
    if below >= MIN_CARD_H:
        return "below", (left, ay + ah + CARD_GAP, width, below)
    if above >= MIN_CARD_H:
        return "above", (left, sy, width, above)
    top = max(ay, sy)
    height = sy + sh - top
    if height >= MIN_CARD_H and right >= MIN_CARD_W:
        return "right", (ax + aw + CARD_GAP, top, min(right, MAX_CARD_W), height)
    if height >= MIN_CARD_H and before >= MIN_CARD_W:
        w = min(before, MAX_CARD_W)
        return "left", (ax - CARD_GAP - w, top, w, height)
    return None
