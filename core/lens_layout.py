"""Geometry and colour helpers for the in-place Lens overlay and hover translate (Qt-free, unit-tested).

The Lens draws translated text over the original region. Everything that can be wrong by a few pixels is a
pure function here: mapping OCR boxes (pixels of the captured image) to screen coordinates at any DPI scale,
estimating the background colour from the crop, choosing a readable text colour, fitting a font size to a box
and wrapping text (with CJK-aware breaking).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

Rect = Tuple[int, int, int, int]            # x, y, width, height
RGB = Tuple[int, int, int]


def map_box_to_screen(box: Rect, capture_origin: Tuple[int, int], dpr: float) -> Rect:
    """OCR box (pixels of the grabbed image) -> logical (Qt) screen coordinates.

    ``capture_origin`` is the top-left of the capture in *logical* screen coordinates; the image was grabbed in
    physical pixels, so box values are divided by the device-pixel ratio. Rounding is outward so the lens never
    clips the source glyphs (error < 1 px at 100 / 125 / 150 / 200 %)."""
    import math
    x, y, w, h = box
    dpr = dpr if dpr > 0 else 1.0
    left = capture_origin[0] + math.floor(x / dpr)
    top = capture_origin[1] + math.floor(y / dpr)
    right = capture_origin[0] + math.ceil((x + w) / dpr)
    bottom = capture_origin[1] + math.ceil((y + h) / dpr)
    return left, top, right - left, bottom - top


def estimate_background(pixels: Sequence[RGB]) -> RGB:
    """Dominant colour of a crop: the most frequent colour after coarse quantisation (text pixels are the minority)."""
    if not pixels:
        return (255, 255, 255)
    buckets: dict = {}
    for r, g, b in pixels:
        key = (r >> 4, g >> 4, b >> 4)
        entry = buckets.setdefault(key, [0, 0, 0, 0])
        entry[0] += 1
        entry[1] += r
        entry[2] += g
        entry[3] += b
    n, sr, sg, sb = max(buckets.values(), key=lambda e: e[0])
    return sr // n, sg // n, sb // n


def border_pixels(image, box: Rect, margin: int = 2) -> List[RGB]:
    """Pixels of a PIL image on the frame around ``box`` (background without the glyphs)."""
    x, y, w, h = box
    width, height = image.size
    x0, y0 = max(0, x - margin), max(0, y - margin)
    x1, y1 = min(width, x + w + margin), min(height, y + h + margin)
    px = image.convert("RGB").load()
    out: List[RGB] = []
    for xx in range(x0, x1):
        out.append(px[xx, y0])
        out.append(px[xx, y1 - 1])
    for yy in range(y0, y1):
        out.append(px[x0, yy])
        out.append(px[x1 - 1, yy])
    return out


def luminance(rgb: RGB) -> float:
    def lin(channel: int) -> float:
        c = channel / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a: RGB, b: RGB) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def readable_text_colour(background: RGB) -> RGB:
    """Black or white, whichever is more readable on ``background`` (>= 4.5:1 for any background)."""
    return (0, 0, 0) if contrast((0, 0, 0), background) >= contrast((255, 255, 255), background) else (255, 255, 255)


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x3040 <= o <= 0x30FF or 0x3400 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xFF00 <= o <= 0xFFEF
            or 0x3000 <= o <= 0x303F)


_NO_LINE_START = set("，。、．：；！？）」』】》〉”’,.:;!?)]}%")
_NO_LINE_END = set("（「『【《〈“‘([{")


def wrap_text(text: str, max_width: float, measure: Callable[[str], float]) -> List[str]:
    """Greedy wrap. Latin breaks at spaces; CJK may break between any two characters (never before closing
    punctuation or after opening brackets). ``measure(str) -> width`` is the font metric."""
    lines: List[str] = []
    for paragraph in text.replace("\r", "").split("\n"):
        tokens: List[str] = []
        buf = ""
        for ch in paragraph:
            if is_cjk(ch):
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
            elif ch == " ":
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(" ")
            else:
                buf += ch
        if buf:
            tokens.append(buf)
        line = ""
        for tok in tokens:
            candidate = line + tok
            if line and measure(candidate.rstrip()) > max_width:
                if tok in _NO_LINE_START or (line and line[-1] in _NO_LINE_END):
                    line = candidate                     # kinsoku: keep punctuation with its neighbour
                    continue
                lines.append(line.rstrip())
                line = "" if tok == " " else tok
            else:
                line = candidate
        lines.append(line.rstrip())
    return [l for l in lines if l] or [""]


LINE_HEIGHT = 1.25              # distance between two lines, in font sizes
LAST_LINE = 1.15                # the last line needs room for its letters only: accents and descenders, no gap below


def text_height(lines: int, size: float) -> float:
    return ((lines - 1) * LINE_HEIGHT + LAST_LINE) * size


def fit_font_size(text: str, box_w: float, box_h: float,
                  measure: Callable[[str, float], float], min_size: float = 6.0,
                  max_size: float = 40.0) -> Tuple[float, List[str]]:
    """Largest font size (0.5 pt steps) whose wrapped text fits the box; falls back to ``min_size``.

    ``measure(text, size)`` returns the pixel width of one line at that size."""
    best: Optional[Tuple[float, List[str]]] = None
    lo, hi = int(min_size * 2), int(max_size * 2)
    while lo <= hi:
        mid = (lo + hi) // 2
        size = mid / 2
        def measure_at(s: str, size: float = size) -> float:             # size bound per iteration
            return measure(s, size)
        lines = wrap_text(text, box_w, measure_at)
        if text_height(len(lines), size) <= box_h and all(measure(l, size) <= box_w + 0.5 for l in lines):
            best, lo = (size, lines), mid + 1
        else:
            hi = mid - 1
    if best is None:
        size = min_size
        return size, wrap_text(text, box_w, lambda s: measure(s, size))
    return best


@dataclass(frozen=True)
class LensItem:
    box: Rect                      # logical screen coordinates: the painted area, a little larger than the text
    text: str
    background: RGB
    foreground: RGB
    size: float
    lines: Tuple[str, ...]


def build_lens_items(blocks: Sequence[Tuple[Rect, str]], image, capture_origin: Tuple[int, int], dpr: float,
                     measure: Callable[[str, float], float], pad: int = 2) -> List[LensItem]:
    """``blocks`` = ``[(ocr box in image pixels, translated text)]`` -> ready-to-paint items.

    An OCR box ends at the letters. So the painted area is ``pad`` larger on every side: it covers the soft edges of the old
    letters, and the new text may be about as tall as the old one."""
    items: List[LensItem] = []
    for box, text in blocks:
        if not text.strip():
            continue
        bg = estimate_background(border_pixels(image, box))
        x, y, w, h = map_box_to_screen(box, capture_origin, dpr)
        x, y, w, h = x - pad, y - pad, w + 2 * pad, h + 2 * pad
        size, lines = fit_font_size(text, max(4, w - 2 * pad), h, measure)
        items.append(LensItem((x, y, w, h), text, bg, readable_text_colour(bg), size, tuple(lines)))
    return items


# ------------------------------------------------------------------------------------ hover translate
def hover_region(cursor: Tuple[int, int], screen: Rect, half_w: int = 160, half_h: int = 28) -> Rect:
    """A small rectangle around the cursor, clamped to the screen (the only pixels hover ever captures)."""
    sx, sy, sw, sh = screen
    w, h = min(2 * half_w, sw), min(2 * half_h, sh)
    x = max(sx, min(cursor[0] - half_w, sx + sw - w))
    y = max(sy, min(cursor[1] - half_h, sy + sh - h))
    return x, y, w, h


class Throttle:
    """Allow at most one hover capture per ``interval`` seconds and only after the cursor settled."""

    def __init__(self, interval: float = 0.35, settle: float = 0.25, clock: Callable[[], float] = time.monotonic):
        self.interval, self.settle, self.clock = interval, settle, clock
        self._last_run = -1e9
        self._last_move = 0.0
        self._pos: Optional[Tuple[int, int]] = None

    def moved(self, pos: Tuple[int, int]) -> None:
        if self._pos is None or abs(pos[0] - self._pos[0]) + abs(pos[1] - self._pos[1]) > 4:
            self._pos = pos
            self._last_move = self.clock()

    def ready(self) -> bool:
        now = self.clock()
        return self._pos is not None and now - self._last_move >= self.settle and now - self._last_run >= self.interval

    def consumed(self) -> None:
        self._last_run = self.clock()
        self._pos = None
