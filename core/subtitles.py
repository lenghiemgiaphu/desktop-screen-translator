"""Reading subtitles over a moving film (Qt-free, unit-tested): when to read, and a picture in which only the letters are left.

Normal Watch mode (:mod:`core.watch`) waits for the picture to stand still. A film never does. A subtitle does, though, and it is
light and thin:

1. **Darkest value over time.** Each pixel keeps the lowest brightness of the last grabs. Light letters stay light; a background that
   moves falls to the darkest thing that passed by.
2. **Thin parts only.** Everything light that is wider than a stroke (sky, a white shirt) is removed, which also works when the
   scene does not move ("white top-hat": the picture minus its opening).
3. **The letters decide.** What remains is the ink of the subtitle. A new reading is due when that ink disappears or new ink stays,
   not when the film moves.

Assumes light text (white or yellow) with a dark edge or box, as players draw it. Measured on synthetic streams only: RQ9 in
``docs/research/QUESTIONS.md``.
"""
from __future__ import annotations

import re
from collections import deque
from typing import Deque, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from .text_utils import join_text
from .watch import BLANK, NEW, RETRY_S, SAME, text_key

FUSE = 3                      # grabs laid over each other before a subtitle is read
STROKE_PX = 15                # light parts at least this wide are background (odd number)
LIGHT = 150                   # brightness of ink (0-255) ...
CONTRAST = 60                 # ... and how much lighter it must be than what surrounds it
SOFT_EDGE = 90                # brightness at which the soft edge of a letter ends
SAME_LIGHT = 50               # how much the brightness of one subtitle varies
EDGE_PX = 9                   # the dark edge of a letter lies within this square (odd number) ...
EDGE_CONTRAST = 120           # ... and is this much darker than the ink
EDGE_DARKER = 30              # the edge is at least this much below LIGHT ...
EDGE_ROUND = 0.85             # ... on this share of the way around a letter
SPECK_ROUND = 0.95            # the same for dots and accents, which are easier to confuse with the scene
KEPT = 0.7                    # share of the ink that must still be light, otherwise the subtitle has changed
GROWN = 0.3                   # new ink, as a share of the old, that means that a line was added
MIN_LETTER_PX = 8             # lower shapes cannot be letters that text recognition reads
OTHER = 1.5                   # this much more ink in two of the grabs than in all: they show two subtitles
MIN_INK = 0.002               # share of the area; less is no text
MAX_HEIGHT = 260              # a higher area is made smaller first: strokes on a 4K screen are wider than STROKE_PX
_COMPLETE = tuple(".!?\u2026:\"\u201d\u3002\uff01\uff1f")
_LONE_BAR = re.compile(r"(?<![^\s\"'(\u201c\u2018-])\|(?=[\s'\u2019,.!?]|$)")
CONSTANTS = ("FUSE", "STROKE_PX", "LIGHT", "CONTRAST", "SOFT_EDGE", "SAME_LIGHT", "EDGE_PX", "EDGE_CONTRAST", "EDGE_DARKER", "EDGE_ROUND", "SPECK_ROUND", "KEPT", "GROWN", "MIN_LETTER_PX", "OTHER", "MIN_INK")


def brightness(image: Image.Image) -> np.ndarray:
    """The lower one of red and green: high for white and yellow, low for blue sky and for skin in shadow."""
    if image.height > MAX_HEIGHT:
        image = image.resize((max(1, round(image.width * MAX_HEIGHT / image.height)), MAX_HEIGHT), Image.Resampling.BILINEAR)
    return np.asarray(image.convert("RGB"))[:, :, :2].min(axis=2)


def _square(values: np.ndarray, size: int, pick: np.ufunc) -> np.ndarray:
    """``pick`` (``np.minimum`` or ``np.maximum``) over a square of ``size`` (odd) around each pixel. The window doubles at each
    step, so a large square costs little more than a small one; Pillow's filters took 60 ms where this takes 2."""
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (size // 2, size // 2)
        values = np.pad(values, pad, mode="edge")
        reach = 1
        while reach < size:
            step = min(reach, size - reach)
            head = [slice(None), slice(None)]
            tail = [slice(None), slice(None)]
            head[axis], tail[axis] = slice(None, -step), slice(step, None)
            values = pick(values[tuple(head)], values[tuple(tail)])
            reach += step
    return values


def thin_parts(light: np.ndarray) -> np.ndarray:
    """How much lighter each pixel is than the widest light shape it belongs to (0 inside large light areas)."""
    opened = _square(_square(light, STROKE_PX, np.minimum), STROKE_PX, np.maximum)
    return light - np.minimum(light, opened)


def ink_of(light: np.ndarray, thin: np.ndarray) -> np.ndarray:
    """Light, thin, as light as the lightest ink (a subtitle has one brightness), and close to something much darker (its edge)."""
    ink = (light >= LIGHT) & (thin >= CONTRAST)
    if ink.any():
        ink &= light >= np.percentile(light[ink], 90) - SAME_LIGHT
    return ink & (light.astype(np.int16) - _square(light, EDGE_PX, np.minimum) >= EDGE_CONTRAST)


def components(ink: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Connected shapes (8 neighbours): a picture of shape numbers (0 = paper) and one row ``left, top, right, bottom, pixels`` for
    each shape. Joins horizontal runs, so the cost follows the amount of ink and not the area."""
    h, w = ink.shape
    edges = np.diff(np.pad(ink, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rows, starts = np.nonzero(edges == 1)
    ends = np.nonzero(edges == -1)[1]                                # exclusive
    parent = list(range(len(rows)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = np.searchsorted(rows, np.arange(h + 1))
    for y in range(1, h):
        i, j = int(first[y - 1]), int(first[y])
        i_end, j_end = j, int(first[y + 1])
        while i < i_end and j < j_end:
            if starts[i] <= ends[j] and starts[j] <= ends[i]:        # they overlap or touch at a corner
                a, b = root(i), root(j)
                parent[max(a, b)] = min(a, b)
            if ends[i] < ends[j]:
                i += 1
            else:
                j += 1
    _roots, number = np.unique([root(i) for i in range(len(rows))], return_inverse=True)
    count = len(_roots)
    boxes = np.zeros((count, 5), dtype=np.int64)
    boxes[:, 0], boxes[:, 1] = w, h
    np.minimum.at(boxes[:, 0], number, starts)
    np.minimum.at(boxes[:, 1], number, rows)
    np.maximum.at(boxes[:, 2], number, ends)
    np.maximum.at(boxes[:, 3], number, rows + 1)
    np.add.at(boxes[:, 4], number, ends - starts)
    label = np.zeros(ink.shape, dtype=np.int32)
    label[ink] = np.repeat(number + 1, ends - starts)
    return label, boxes


def letters_only(ink: np.ndarray, lightest: np.ndarray) -> np.ndarray:
    """Drop the shapes of the scene. A letter has its dark edge on all sides, and the edge is dark in every grab (``lightest`` = the
    highest brightness of each pixel over the same grabs). Smaller shapes stay when they belong to a row of letters as a dot, a
    comma or an accent does."""
    if not ink.any():
        return ink
    label, box = components(ink)
    left, top, right, bottom, pixels = box.T
    near = _square(label, 3, np.maximum)
    ring = np.where(near == 0, _square(label, 5, np.maximum), 0)                  # two pixels away: past the soft edge of the letter
    dark = _square(lightest, 3, np.minimum) < LIGHT - EDGE_DARKER
    around = np.bincount(ring.ravel(), minlength=len(box) + 1)[1:]
    share = np.bincount(ring.ravel(), weights=dark.ravel(), minlength=len(box) + 1)[1:] / np.maximum(around, 1)
    edged = share >= EDGE_ROUND
    height = bottom - top
    tall = edged & (height >= MIN_LETTER_PX)
    if not tall.any():
        return np.zeros_like(ink)
    size = float(np.median(height[tall]))
    letter = edged & (height >= 0.6 * size)                          # an "l" in small type can be one pixel wide
    keep = letter.copy()
    small = ~letter & (share >= SPECK_ROUND) & (pixels >= max(3.0, (0.1 * size) ** 2))
    for i in np.nonzero(small)[0]:
        beside = (left[i] >= right) | (right[i] <= left)
        over, under = bottom[i] <= top + 1, top[i] >= bottom - 1                 # dot of an i, accent; dot below
        high, low = bottom[i] <= top + 0.5 * size, top[i] >= bottom - 0.4 * size  # apostrophe, quotation mark; full stop, comma
        close = ((left[i] < right + 0.6 * size) & (right[i] > left - 0.6 * size)
                 & (top[i] < bottom + 0.3 * size) & (bottom[i] > top - 0.5 * size))
        inside = ((np.minimum(right, right[i]) - np.maximum(left, left[i]) >= 2)   # seen through a letter: the hole of an "o"
                  & (np.minimum(bottom, bottom[i]) - np.maximum(top, top[i]) >= 2))
        keep[i] = bool(np.any(letter & close & np.where(beside, high | low, over | under)) and not np.any(letter & inside))
    return np.concatenate(([False], keep))[label]


def ink_in(grabs: Sequence[np.ndarray]) -> Tuple[np.ndarray, np.ndarray]:
    """``(letters, lowest brightness)`` of what stays the same in all ``grabs``."""
    darkest, lightest = np.minimum.reduce(list(grabs)), np.maximum.reduce(list(grabs))
    return letters_only(ink_of(darkest, thin_parts(darkest)), lightest), darkest


def letters(light: np.ndarray, ink: np.ndarray) -> Image.Image:
    """Dark letters on white, as text recognition likes them: the ink with its soft edge, everything else is paper."""
    near = _square(ink, 3, np.logical_or)
    dark = np.clip((light.astype(np.float32) - SOFT_EDGE) / (LIGHT - SOFT_EDGE), 0, 1) * near
    return Image.fromarray((255 * (1 - dark)).astype(np.uint8)).convert("RGB")


def spoken(texts: Sequence[str]) -> List[str]:
    """The recognised blocks as sentences. Lines that the layout kept apart are joined unless the first one is complete, because half
    a sentence translates badly. A standing stroke that is a word of its own is "I", a frequent misreading in dialogue."""
    out: List[str] = []
    for text in (_LONE_BAR.sub("I", t).strip() for t in texts):
        if out and text and not out[-1].endswith(_COMPLETE):
            out[-1] = join_text(out[-1], text)
        elif text:
            out.append(text)
    return out


class SubtitleSession:
    """Decides for one watched area. Not thread-safe: one call at a time, from any thread. ``now`` is any monotonic clock in seconds."""

    def __init__(self) -> None:
        self._recent: Deque[np.ndarray] = deque(maxlen=FUSE)
        self._ink: Optional[np.ndarray] = None                       # of the subtitle that was read last
        self._text: Optional[str] = None
        self._retry_at: Optional[float] = None
        self._waited = 0
        self.empty_since: Optional[float] = None                     # no subtitle on the screen since then

    def feed(self, image: Image.Image, now: float) -> Optional[Image.Image]:
        """Take one grab. Returns the picture to read, if a reading is due; report its text with :meth:`text_read`."""
        light = brightness(image)
        if self._recent and self._recent[-1].shape != light.shape:
            self._recent.clear()
            self._ink = None
        if self._retry_at is not None and now >= self._retry_at:
            self._retry_at, self._ink = None, None
        if self._ink is not None and not self._changed(light):
            self._recent.append(light)
            return None
        if self._ink is not None:                                    # this grab is the first one of something else
            self._ink = None
            self._recent.clear()
        self._recent.append(light)
        if len(self._recent) < FUSE:
            return None
        ink, darkest = ink_in(self._recent)
        if self._waited < 2:                                         # no more: a busy scene can look like a change for ever
            limit = OTHER * ink.sum() + MIN_INK * ink.size
            grabs = list(self._recent)
            older, newer = ink_in(grabs[:-1])[0].sum(), ink_in(grabs[1:])[0].sum()
            if max(older, newer) > limit:                            # two subtitles are in these grabs: keep the later one
                self._waited += 1
                for _ in range(1 if newer >= older else FUSE - 1):
                    self._recent.popleft()
                return None
        self._waited = 0
        if ink.mean() < MIN_INK:
            if self.empty_since is None:
                self.empty_since = now
            self._text = None                                        # the same words later are a new subtitle
            return None
        self.empty_since = None
        self._ink = ink
        return letters(darkest, ink)

    def _changed(self, light: np.ndarray) -> bool:
        assert self._ink is not None
        if (light[self._ink] >= LIGHT).mean() < KEPT:
            return True
        if not self._recent:
            return False
        known = _square(self._ink, 7, np.logical_or)
        fresh = ink_in((self._recent[-1], light))[0] & ~known
        return bool(fresh.sum() > GROWN * self._ink.sum())

    def text_read(self, texts: Sequence[str]) -> str:
        """Report the text of the picture that :meth:`feed` returned: ``NEW`` (translate it), ``SAME`` or ``BLANK``."""
        key = text_key(texts)
        same, self._text = key == self._text, key
        if not key:
            return BLANK
        return SAME if same else NEW

    def failed(self, now: float) -> None:
        """Reading or translating failed: read again after ``RETRY_S`` although the subtitle is the same."""
        self._text = None
        self._retry_at = now + RETRY_S
