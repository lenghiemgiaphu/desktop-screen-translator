"""Hover translate decisions (Qt-free, unit-tested): which OCR block is under the cursor, which engines hover may use.

Before 4.0.1 the hover handler translated ``max(texts, key=len)`` of everything OCR found in the strip around the cursor, i.e.
the longest line, not the one being pointed at, and it sent that line to whatever engine chain was configured (including a
paid LLM, on every poll). Now:

* ``block_at`` picks the block whose box contains the cursor (the smallest one if boxes overlap); if none contains it, the
  nearest block within ``tolerance`` pixels; otherwise nothing is translated (no guessing).
* ``HoverBudget.engines()`` returns the engine ids hover may use. By default only CHEAP engines (local or free, no key, no
  per-request cost): ``offline``, ``google``, ``mymemory``, ``libretranslate``. Metered engines (``deepl``, ``azure``,
  ``google_cloud``) are never used by hover. The LLM engine is added only when the user switched ``hover_allow_llm`` on, and then at most
  ``hover_llm_per_minute`` hover translations per rolling minute may use it.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Deque, Optional, Sequence, Tuple

Rect = Tuple[int, int, int, int]            # x, y, width, height (pixels of the grabbed image)
CHEAP_ENGINES: Tuple[str, ...] = ("offline", "google", "mymemory", "libretranslate")
METERED_ENGINES: Tuple[str, ...] = ("deepl", "azure", "google_cloud")
LLM_ENGINE = "llm"
DEFAULT_TOLERANCE = 12.0


def cursor_in_image(cursor: Tuple[float, float], capture_origin: Tuple[float, float], dpr: float) -> Tuple[float, float]:
    """Cursor (logical screen coordinates) -> pixel position inside the image grabbed at ``capture_origin`` with ratio ``dpr``."""
    dpr = dpr if dpr and dpr > 0 else 1.0
    return (cursor[0] - capture_origin[0]) * dpr, (cursor[1] - capture_origin[1]) * dpr


def _contains(rect: Rect, point: Tuple[float, float]) -> bool:
    x, y, w, h = rect
    return x <= point[0] <= x + w and y <= point[1] <= y + h


def distance_to_rect(rect: Rect, point: Tuple[float, float]) -> float:
    """0 inside the rectangle, else the Euclidean distance to its nearest edge."""
    x, y, w, h = rect
    dx = max(x - point[0], 0.0, point[0] - (x + w))
    dy = max(y - point[1], 0.0, point[1] - (y + h))
    return (dx * dx + dy * dy) ** 0.5


def block_at(blocks: Sequence, point: Tuple[float, float], tolerance: float = DEFAULT_TOLERANCE):
    """The block (object with ``.text`` and ``.bbox = (x, y, w, h)``) the cursor points at, or ``None``."""
    usable = [b for b in blocks if str(getattr(b, "text", "")).strip()]
    inside = [b for b in usable if _contains(tuple(b.bbox), point)]
    if inside:
        return min(inside, key=lambda b: (b.bbox[2] * b.bbox[3], usable.index(b)))       # innermost; reading order on a tie
    near = [(distance_to_rect(tuple(b.bbox), point), i, b) for i, b in enumerate(usable)]
    near = [n for n in near if n[0] <= tolerance]
    return min(near, key=lambda n: (n[0], n[1]))[2] if near else None


def hover_line(result, point: Tuple[float, float], tolerance: float = DEFAULT_TOLERANCE) -> Optional[str]:
    """The text to translate for an OCR result and a cursor position (pixels of the image), or ``None``.

    A backend that returns text without boxes can only be trusted when it found exactly one line."""
    blocks = getattr(result, "blocks", None)
    if blocks:
        block = block_at(blocks, point, tolerance)
        return str(block.text).strip() if block is not None else None
    texts = [t for t in getattr(result, "texts", []) if str(t).strip()]
    return str(texts[0]).strip() if len(texts) == 1 else None


def restrict(engines: Sequence[str], profile_engines: Optional[Sequence[str]]) -> Tuple[str, ...]:
    """``engines`` without those the hovered application's profile excludes (no profile engines = no limit)."""
    return tuple(e for e in engines if not profile_engines or e in profile_engines)


class MinuteCap:
    """At most ``limit`` acquisitions in any rolling ``window`` seconds (thread-safe, injectable clock)."""

    def __init__(self, limit: int, window: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window, self.clock = max(0, int(limit)), float(window), clock
        self._stamps: Deque[float] = deque()
        self._lock = threading.Lock()

    def try_acquire(self) -> bool:
        with self._lock:
            now = self.clock()
            while self._stamps and now - self._stamps[0] >= self.window:
                self._stamps.popleft()
            if len(self._stamps) >= self.limit:
                return False
            self._stamps.append(now)
            return True

    def used(self) -> int:
        with self._lock:
            now = self.clock()
            return sum(1 for s in self._stamps if now - s < self.window)


class HoverBudget:
    """The engines one hover translation may use. ``allow_llm`` is the explicit user setting."""

    def __init__(self, allow_llm: bool = False, per_minute: int = 6, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self.allow_llm = bool(allow_llm)
        self.cap = MinuteCap(per_minute, 60.0, clock)

    def configure(self, allow_llm: bool, per_minute: int) -> None:
        """Apply new settings; the rolling count is kept when only ``allow_llm`` changed."""
        self.allow_llm = bool(allow_llm)
        if max(0, int(per_minute)) != self.cap.limit:
            self.cap = MinuteCap(per_minute, 60.0, self._clock)

    def engines(self) -> Tuple[str, ...]:
        """Engine ids for the next hover translation (consumes one LLM slot when it includes the LLM)."""
        if self.allow_llm and self.cap.try_acquire():
            return CHEAP_ENGINES + (LLM_ENGINE,)
        return CHEAP_ENGINES
