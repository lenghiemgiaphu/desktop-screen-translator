"""Adaptive computer-vision preprocessing + confidence-scored multi-pass OCR.

Pipeline
--------
1. ``preprocess``: grayscale -> Dark-Mode detection (mean luminance) and
   inversion -> adaptive upscaling -> contrast normalisation (+ Otsu
   binarisation when the contrast is low) -> background-matched padding.
2. Several Tesseract page-segmentation modes (PSM 6 / 7 / 11) run concurrently
   through ``image_to_data``; noisy tokens are dropped and the pass with the
   highest *confidence-weighted character mass* wins (not the first non-empty).
3. Words are mapped back to the original pixel space, rebuilt into lines,
   split on very wide gaps (label ... value, item ... shortcut) and merged
   into paragraphs by geometry, while keeping menu items separate.
4. Code-aware layout: fixed-pitch (monospace) captures get their dot-split
   identifiers re-glued (``glossary. lookup`` -> ``glossary.lookup``), source lines /
   file names / indentation jumps are never merged as wrapped prose, and short
   valid code or STEM tokens (``->``, ``i++``, ``\u2264``) survive the noise filters.

All geometry functions are pure and are unit-tested with bounding-box fixtures.
"""
from __future__ import annotations

import logging
import os
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageOps

from .ocr_warm import WarmStart
from .text_utils import (STEM_GLUE_GAP_RATIO, canonicalize_shortcuts, clean_cjk_spaces, has_math_symbols,
                         has_trailing_shortcut, is_cjk_char, is_shortcut, join_text)

try:  # lazy-friendly: pure functions stay importable without pytesseract
    import pytesseract
    from pytesseract import Output
except ImportError:  # pragma: no cover
    pytesseract = None
    Output = None

log = logging.getLogger(__name__)

DARK_LUMINANCE_THRESHOLD = 110.0   # mean luminance below this => Dark Mode UI
LOW_CONTRAST_SPREAD = 90.0         # (p99.8 - p0.2) below this => normalise + binarise
MIN_WORD_CONF = 35.0               # noise floor used when *scoring* a pass
KEEP_WORD_CONF = 0.0               # weak tokens are kept ...
LINE_GATE_CONF = 35.0              # ... as long as their line holds at least one word >= this
DEFAULT_PSMS = (6, 7, 11)          # superset; the engine picks two of them per image

MIN_WEAK_LINE_ALNUM = 4            # a low-confidence line must spell at least this many characters
SPACE_GAP_RATIO = 0.3              # gap < 0.3 x average glyph width => no space between tokens
OCR_TIMEOUT_S = 30                 # a hung tesseract.exe must not block a worker thread forever
WARM_PSMS = (6,)                   # mode started early: 6 is the first pass of every capture with several lines
READY_PSMS = (6, 7)                # modes kept ready between captures: 7 is the first pass of a single line
FAST_PATH_CONF = 88.0              # first pass at least this confident => skip the other passes

# layout-grouping tunables (all relative to the median line height)
GAP_SPLIT_FACTOR = 3.0             # horizontal gap that separates two UI items on one row
TIGHT_GAP_FACTOR = 0.55            # max vertical gap between wrapped lines of a paragraph
LOOSE_GAP_FACTOR = 0.90            # ... when the next line clearly continues a sentence
MIN_PREV_WIDTH_RATIO = 0.60        # a wrapped line spans most of the paragraph width
HEIGHT_RATIO_RANGE = (0.65, 1.55)  # same font size on both lines
ALIGN_TOLERANCE = 1.5              # left-edge tolerance (x line height)
BULLET_HEIGHT_RATIO = 0.75         # a list marker is lower than the words of its line ...
BULLET_GAP_FACTOR = 0.7            # ... and further away from them than a word space (x their height)
BULLET_LETTER_CONF = 70.0          # a round bullet is often read as "e" or "o", with little confidence
INDENT_JUMP_FACTOR = 0.8           # left-edge jump (x line height) = code / tree nesting, not wrapped prose

# fixed-pitch (monospace) detection: every glyph advances the same distance, so the
# per-character width of whole words barely varies. Measured on synthetic captures:
# CV 0.001-0.042 for a code font (pixel rounding dominates) vs >= 0.057 for proportional
# UI text, so the CV test is backed by a second, independent test on the word gaps.
FIXED_PITCH_CV = 0.05
FIXED_PITCH_MIN_TOKENS = 4
FIXED_PITCH_SPACE_RATIO = 1.0      # in a fixed-pitch font a space is a whole cell: a narrower gap is no space
FIXED_PITCH_MIN_GAP_CELLS = 0.9    # ... so the typical gap between two words is about one cell (>= 1.10 measured)


# ------------------------------------------------------------------ data model
@dataclass(frozen=True)
class OcrWord:
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def center_y(self) -> float:
        return self.top + self.height / 2.0


@dataclass
class OcrLine:
    words: List[OcrWord]
    text: str = ""
    list_item: bool = False            # a bullet stood before the words: the line starts a new item

    def __post_init__(self):
        if not self.text:
            self.text = words_to_text(self.words)

    @property
    def left(self) -> int:
        return min(w.left for w in self.words)

    @property
    def right(self) -> int:
        return max(w.right for w in self.words)

    @property
    def top(self) -> int:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> int:
        return max(w.bottom for w in self.words)

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2.0

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2.0

    @property
    def conf(self) -> float:
        return sum(w.conf for w in self.words) / len(self.words)


@dataclass
class OcrBlock:
    text: str
    lines: List[OcrLine]
    kind: str          # "item" (single line / menu entry) or "paragraph"

    @property
    def conf(self) -> float:
        return sum(l.conf for l in self.lines) / len(self.lines)

    @property
    def bbox(self) -> Tuple[int, int, int, int]:
        l = min(x.left for x in self.lines)
        t = min(x.top for x in self.lines)
        return l, t, max(x.right for x in self.lines) - l, max(x.bottom for x in self.lines) - t


@dataclass
class PassSummary:
    psm: int
    n_words: int
    mean_conf: float
    score: float


@dataclass
class OcrResult:
    blocks: List[OcrBlock] = field(default_factory=list)
    psm: Optional[int] = None
    mean_conf: float = 0.0
    inverted: bool = False
    luminance: float = 0.0
    scale: float = 1.0
    elapsed_ms: float = 0.0
    passes: List[PassSummary] = field(default_factory=list)
    backend: str = ""               # id of the OCR backend that produced this result ("" = legacy Tesseract path)

    @property
    def texts(self) -> List[str]:
        return [b.text for b in self.blocks]

    @property
    def full_text(self) -> str:
        return "\n".join(self.texts)


# ---------------------------------------------------------------- preprocessing
def mean_luminance(img: Image.Image) -> float:
    return float(np.asarray(img.convert("L"), dtype=np.float64).mean())


def is_dark_background(img: Image.Image, threshold: float = DARK_LUMINANCE_THRESHOLD) -> bool:
    """Dark-Mode UI heuristic: mean luminance below ``threshold`` (0-255)."""
    return mean_luminance(img) < threshold


def otsu_threshold(gray: np.ndarray) -> int:
    """Otsu's method on an 8-bit grayscale array (pure NumPy)."""
    hist = np.bincount(gray.ravel().astype(np.uint8), minlength=256).astype(np.float64)
    total = hist.sum()
    if total == 0:
        return 127
    sum_all = float(np.dot(np.arange(256), hist))
    sum_b = 0.0
    w_b = 0.0
    best_var, best_t = -1.0, 127
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b, m_f = sum_b / w_b, (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var:
            best_var, best_t = var, t
    return best_t


def estimate_background(gray: np.ndarray) -> int:
    """Median of the border ring: robust against text touching one edge."""
    h, w = gray.shape
    ring = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]]) if h > 1 and w > 1 \
        else gray.ravel()
    return int(np.median(ring))


def choose_scale(width: int, height: int) -> float:
    """Upscale small captures so glyphs reach a size Tesseract handles well."""
    if max(width, height) >= 1600:
        return 1.0
    if height < 48:
        scale = 3.0
    elif max(width, height) < 900:
        scale = 2.0
    else:
        scale = 1.0
    while scale > 1.0 and width * scale > 3600:
        scale -= 0.5
    return max(scale, 1.0)


def estimate_line_count(gray: np.ndarray) -> int:
    """Count text rows with a horizontal projection profile (dark ink on light paper).

    Runs of ink rows separated by a gap smaller than 20 % of the run height are
    merged, so the dot of an "i" does not split a line in two.
    """
    if gray.size == 0:
        return 1
    ink = gray <= otsu_threshold(gray)
    if ink.mean() > 0.5:          # background is not the majority: profile is meaningless
        return 2
    rows = ink.sum(axis=1) >= 2
    runs: List[List[int]] = []
    start = None
    for y, on in enumerate(rows):
        if on and start is None:
            start = y
        elif not on and start is not None:
            runs.append([start, y - 1])
            start = None
    if start is not None:
        runs.append([start, len(rows) - 1])
    merged: List[List[int]] = []
    for run in runs:
        if merged:
            prev = merged[-1]
            gap = run[0] - prev[1] - 1
            if gap <= 0.2 * max(prev[1] - prev[0] + 1, run[1] - run[0] + 1):
                prev[1] = run[1]
                continue
        merged.append(run)
    return max(1, len(merged))


def choose_psms(n_lines: int) -> Tuple[int, ...]:
    """Single line: PSM 7 (+6 as safety net). Several lines: PSM 6 (+11 for sparse layouts)."""
    return (7, 6) if n_lines <= 1 else (6, 11)


@dataclass
class Preprocessed:
    image: Image.Image
    inverted: bool
    luminance: float
    scale: float
    pad: int
    binarized: bool = False
    n_lines: int = 1


def preprocess(img: Image.Image, *, invert_dark: bool = True, pad: int = 24,
               scale: Optional[float] = None) -> Preprocessed:
    rgb = img.convert("RGB")
    gray = rgb.convert("L")
    lum = float(np.asarray(gray, dtype=np.float64).mean())
    inverted = bool(invert_dark and lum < DARK_LUMINANCE_THRESHOLD)
    if inverted:
        gray = ImageOps.invert(gray)

    if scale is None:
        scale = choose_scale(gray.width, gray.height)
    if scale != 1.0:
        gray = gray.resize((max(1, int(round(gray.width * scale))),
                            max(1, int(round(gray.height * scale)))), Image.Resampling.LANCZOS)

    arr = np.asarray(gray)
    lo, hi = np.percentile(arr, (0.2, 99.8))   # robust to sparse text (a few % of pixels)
    binarized = False
    if (hi - lo) < LOW_CONTRAST_SPREAD:
        gray = ImageOps.autocontrast(gray, cutoff=1)
        arr = np.asarray(gray)
        t = otsu_threshold(arr)
        gray = Image.fromarray(np.where(arr > t, 255, 0).astype(np.uint8), mode="L")
        binarized = True

    n_lines = estimate_line_count(np.asarray(gray))
    bg = estimate_background(np.asarray(gray))
    gray = ImageOps.expand(gray, border=pad, fill=bg)
    return Preprocessed(gray, inverted, lum, scale, pad, binarized, n_lines)


# ---------------------------------------------------------------- word handling
# operators that are real content when they sit *between* two tokens of a row (``x = 1``, ``a + b``)
# but icon / bullet noise when they stand at the edge of a row
_INFIX_OPERATORS = frozenset("=+-*/<>^%~&")
INFIX_MIN_CONF = 20.0              # a weaker symbol than this is noise even between two words
INFIX_GAP_FACTOR = 1.5             # max distance to each neighbour (x the taller of symbol / neighbour height)


def _same_row(a: OcrWord, b: OcrWord) -> bool:
    overlap = min(a.bottom, b.bottom) - max(a.top, b.top)
    return overlap >= 0.5 * min(a.height, b.height)


def _is_infix(symbol: OcrWord, others: Sequence[OcrWord]) -> bool:
    """A neighbour on the same row within reach on *both* sides, at least one of them confident."""
    def reach(w: OcrWord) -> float:      # "=" is only a few pixels tall: measure against its neighbour too
        return INFIX_GAP_FACTOR * max(symbol.height, w.height, 1)
    left = [w for w in others if _same_row(symbol, w) and 0 <= symbol.left - w.right <= reach(w)]
    right = [w for w in others if _same_row(symbol, w) and 0 <= w.left - symbol.right <= reach(w)]
    return bool(left and right and any(w.conf >= MIN_WORD_CONF for w in left + right))


def words_from_tesseract_data(data: Dict[str, list], min_conf: float = MIN_WORD_CONF) -> List[OcrWord]:
    """Convert ``image_to_data`` output into clean :class:`OcrWord` objects.

    Weak 1-2 character symbols are treated as stray borders / icons and dropped, except
    valid code operators and STEM symbols (``->``, ``\u2264``) and arithmetic operators
    that stand between two neighbours of their row (``f(x) = 1``).
    """
    kept: List[Tuple[int, OcrWord]] = []
    maybe_infix: List[Tuple[int, OcrWord]] = []
    n = len(data.get("text", []))
    for i in range(n):
        text = str(data["text"][i]).strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            continue
        if not text or conf < min_conf:   # conf == -1 marks structural (non-word) rows
            continue
        word = OcrWord(text, int(data["left"][i]), int(data["top"][i]),
                       int(data["width"][i]), int(data["height"][i]), conf)
        if len(text) <= 2 and not any(c.isalnum() for c in text) and conf < 70:
            if conf >= MIN_WORD_CONF and (text in _CODE_OPERATOR_TOKENS or has_math_symbols(text)):
                kept.append((i, word))     # a valid operator that is merely a little weak
            elif conf >= INFIX_MIN_CONF and (text in _CODE_OPERATOR_TOKENS or has_math_symbols(text)
                                             or all(c in _INFIX_OPERATORS for c in text)):
                maybe_infix.append((i, word))
            continue                       # stray borders / underlines read as "|" or "_"
        kept.append((i, word))
    base = [w for _, w in kept]
    kept += [(i, w) for i, w in maybe_infix if _is_infix(w, base)]
    return [w for _, w in sorted(kept, key=lambda item: item[0])]


def pass_score(words: Sequence[OcrWord], min_conf: float = MIN_WORD_CONF) -> float:  # noqa: D401
    """Confidence-weighted character mass: sum(len * (conf - tau) / (100 - tau)).

    Plain mean confidence rewards a pass that reads *less* (one confident word
    beats six slightly less confident ones). Weighting by characters rewards
    coverage, and subtracting the noise floor keeps low-confidence garbage from
    inflating a pass.
    """
    span = 100.0 - min_conf
    return sum(len(w.text) * max(0.0, w.conf - min_conf) / span for w in words)


def _map_back(words: Sequence[OcrWord], pre: Preprocessed) -> List[OcrWord]:
    s, p = pre.scale, pre.pad
    return [OcrWord(w.text, int(round((w.left - p) / s)), int(round((w.top - p) / s)),
                    max(1, int(round(w.width / s))), max(1, int(round(w.height / s))), w.conf)
            for w in words]


def words_to_text(words: Sequence[OcrWord]) -> str:
    """Join words; a space is only inserted when the pixel gap really looks like one.

    ``image_to_data`` sometimes splits ``glossary.lookup`` into two tokens with no
    visible gap, which would otherwise surface as a spurious space.
    """
    text = ""
    prev: Optional[OcrWord] = None
    for w in sorted(words, key=lambda x: x.left):
        tight = False
        if prev is not None:
            gap = w.left - prev.right
            char_w = (prev.width / max(len(prev.text), 1) + w.width / max(len(w.text), 1)) / 2.0
            if gap < SPACE_GAP_RATIO * char_w and not (is_cjk_char(prev.text[-1:]) or is_cjk_char(w.text[:1])):
                text += w.text
                prev = w
                continue
            # maths is kerned tighter than prose: f (x) / x _1 / O (n) still read as touching
            tight = gap < STEM_GLUE_GAP_RATIO * char_w
        text = join_text(text, w.text, tight=tight)
        prev = w
    return canonicalize_shortcuts(clean_cjk_spaces(text)).strip()


# ------------------------------------------------------------------- layout
def group_words_into_lines(words: Sequence[OcrWord]) -> List[OcrLine]:
    """Cluster words into text lines by vertical overlap (reading order preserved)."""
    ordered = sorted(words, key=lambda w: (w.center_y, w.left))
    clusters: List[List[OcrWord]] = []
    for w in ordered:
        if clusters:
            current = clusters[-1]
            top = min(x.top for x in current)
            bottom = max(x.bottom for x in current)
            overlap = min(bottom, w.bottom) - max(top, w.top)
            if overlap >= 0.5 * min(w.height, bottom - top):
                current.append(w)
                continue
        clusters.append([w])
    return [OcrLine(sorted(c, key=lambda x: x.left)) for c in clusters]


def median_line_height(lines: Sequence[OcrLine]) -> float:
    return float(statistics.median(l.height for l in lines)) if lines else 0.0


_BULLET_SYMBOLS = frozenset("\u2022\u25e6\u25aa\u25ab\u25cf\u25cb\u25a0\u00b7\u00b0*+-\u2013\u2014")


def strip_bullet(line: OcrLine) -> OcrLine:
    """Take the marker off a list item. OCR reads it as ``+``, ``e`` or ``*``, and with it the item starts further left than
    its second line, which then looked like a separate text. ``- 5`` keeps its sign: only words can follow a marker."""
    if len(line.words) < 2:
        return line
    mark, rest = line.words[0], line.words[1:]
    height = statistics.median(w.height for w in rest)
    symbol = all(c in _BULLET_SYMBOLS for c in mark.text)
    misread = len(mark.text) <= 2 and mark.conf < BULLET_LETTER_CONF and not is_cjk_char(mark.text[:1])
    if ((symbol or misread) and rest[0].text[:1].isalpha() and mark.height <= BULLET_HEIGHT_RATIO * height
            and rest[0].left - mark.right >= BULLET_GAP_FACTOR * height):
        return OcrLine(rest, list_item=True)
    return line


def split_line_on_gaps(line: OcrLine, ref_height: float,
                       gap_factor: float = GAP_SPLIT_FACTOR) -> List[OcrLine]:
    """Split a row into separate items at very wide horizontal gaps.

    A trailing keyboard shortcut (``Ctrl+T``) stays attached to its menu item
    even when it is right-aligned far away from the label.
    """
    if len(line.words) < 2 or ref_height <= 0:
        return [line]
    groups: List[List[OcrWord]] = [[line.words[0]]]
    for prev, word in zip(line.words, line.words[1:]):
        if word.left - prev.right > gap_factor * ref_height:
            groups.append([word])
        else:
            groups[-1].append(word)
    segments = [OcrLine(g) for g in groups]
    segments[0].list_item = line.list_item
    merged = [segments[0]]
    for seg in segments[1:]:
        if is_shortcut(seg.text):
            merged[-1] = OcrLine(merged[-1].words + seg.words, list_item=merged[-1].list_item)
        else:
            merged.append(seg)
    return merged


_CODE_SYMBOLS = set("(){}[];=<>_\\/")
# statements that start with one of these are source code (none of them opens an English sentence)
_CODE_START = ("def ", "class ", "import ", "from ", "return ", "git ", "for ", "while ", "if ", "#include",
               "self.", "const ", "async ", "await ", "function ", "elif ", "lambda ", "func ", "fn ",
               "public ", "private ", "protected ", "static ", "namespace ", "package ", "export ",
               "pip ", "npm ", "sudo ")
# ... these are also ordinary English words ("let the river ..."), so they need a code symbol too
_CODE_START_WEAK = ("let ", "var ", "with ", "try ", "else ", "print ", "type ", "using ")
_CODE_OPERATORS = ("->", "::", "==", "!=", "=>", "<=", ">=", "&&", "||")
_CODE_OPERATOR_TOKENS = frozenset(_CODE_OPERATORS) | {"++", "--", "+=", "-=", "*=", "/=", ":=", "...",
                                                      "()", "[]", "{}", "<>", "</>"}
_CODE_KEYWORDS = frozenset({"if", "for", "fn", "def", "let", "var", "int", "str", "try", "use", "pub", "mod",
                            "do", "new", "del", "nil", "null", "self", "this", "elif", "else", "case", "goto",
                            "None", "True", "False"})
_FILE_EXTENSIONS = ("py|pyw|ipynb|js|jsx|ts|tsx|mjs|java|kt|c|h|cc|cpp|hpp|cs|go|rs|rb|php|swift|lua|sh|bat|ps1|"
                    "json|yaml|yml|toml|ini|cfg|xml|html|css|scss|md|txt|csv|sql|lock|log")
# a whole line that is one file name (``main.py``) or dotted identifier (``glossary.lookup``)
_FILENAME_RE = re.compile(rf"^[\w\-]+(?:\.[\w\-]+)*\.(?:{_FILE_EXTENSIONS})$", re.IGNORECASE)
_DOTTED_IDENT_RE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?:\(.*\))?$")
# i++  x=1  n+=2  a[i]  f()
_SHORT_STATEMENT_RE = re.compile(r"^[A-Za-z_]\w{0,15}(?:\(\)|\[\w*\]|\+\+|--|\s*[-+*/%&|^]?=\s*[\w'\".\-]+)$")


def looks_like_code(text: str) -> bool:
    """Source code lines are separate statements, never wrapped prose."""
    t = text.strip()
    if not t:
        return False
    if (sum(c in _CODE_SYMBOLS for c in t) >= 2 or t.startswith(_CODE_START)
            or t.endswith((":", ";", "{", "}"))):
        return True
    if any(op in t for op in _CODE_OPERATORS):
        return True
    if t.startswith(_CODE_START_WEAK) and any(c in _CODE_SYMBOLS for c in t):
        return True
    return bool(_FILENAME_RE.match(t) or _DOTTED_IDENT_RE.match(t))


def is_short_code_token(text: str) -> bool:
    """A *short* line that is nevertheless valid code or STEM notation (kept despite weak OCR confidence)."""
    t = text.strip()
    if not t or len(t) > 24:
        return False
    if t in _CODE_OPERATOR_TOKENS or t in _CODE_KEYWORDS:
        return True
    if has_math_symbols(t):
        return True
    return bool(_SHORT_STATEMENT_RE.match(t) or _FILENAME_RE.match(t) or _DOTTED_IDENT_RE.match(t))


def estimate_fixed_pitch(words: Sequence[OcrWord]) -> Optional[float]:
    """Glyph cell width (px) when the capture is set in a fixed-pitch font, else ``None``.

    Two independent tests must agree:

    * the per-character width of whole alphanumeric words barely varies (punctuation
      is ignored: its ink is narrower than its cell);
    * the usual gap between two words is about one cell wide (a proportional space is
      only about half a glyph).
    """
    per_char = [w.width / len(w.text) for w in words
                if len(w.text) >= 3 and w.text.isalnum() and w.conf >= MIN_WORD_CONF]
    if len(per_char) < FIXED_PITCH_MIN_TOKENS:
        return None
    mean = statistics.fmean(per_char)
    if mean <= 0 or statistics.pstdev(per_char) / mean > FIXED_PITCH_CV:
        return None
    cell = float(statistics.median(per_char))
    gaps = [b.left - a.right
            for line in group_words_into_lines([w for w in words if w.conf >= MIN_WORD_CONF])
            for a, b in zip(line.words, line.words[1:])
            if not _glued_boundary(a.text, b.text)]
    if len(gaps) >= 2 and statistics.median(gaps) < FIXED_PITCH_MIN_GAP_CELLS * cell:
        return None                                   # tight word gaps: proportional text
    return cell


def _ident_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _dot_boundary(a: str, b: str) -> bool:
    """Do ``a`` and ``b`` meet at a ``.`` between two identifier parts (``glossary.`` + ``lookup``)?"""
    if a.endswith(".") and len(a) >= 2 and (_ident_char(a[-2]) or a[-2] in ")]") and _ident_char(b[:1]):
        return True
    if b.startswith(".") and len(b) >= 2 and (_ident_char(a[-1:]) or a[-1:] in ")]") and _ident_char(b[1]):
        return True
    return b == "." and (_ident_char(a[-1:]) or a[-1:] in ")]")


def _call_boundary(a: str, b: str) -> bool:
    """``backend`` + ``(text)``: an opening bracket hugging the name before it."""
    return b[:1] in ("(", "[") and (_ident_char(a[-1:]) or a[-1:] in ")]")


def _glued_boundary(a: str, b: str) -> bool:
    return _dot_boundary(a, b) or _call_boundary(a, b)


def glue_fixed_pitch_tokens(words: Sequence[OcrWord], cell: float) -> List[OcrWord]:
    """Re-join identifiers that Tesseract split at a dot (``main.`` + ``py``) or before a bracket.

    Narrow glyphs such as ``.`` and ``(`` sit in a full-width cell, so the box gap
    next to them can look like a space. In a fixed-pitch font a real space is a whole
    cell (measured >= 1.10 cells vs 0.56-0.93 for these splits), hence such a boundary
    with a gap below ``FIXED_PITCH_SPACE_RATIO`` cells is not a space.
    """
    ordered = sorted(words, key=lambda w: w.left)
    if not ordered or cell <= 0:
        return list(ordered)
    out: List[OcrWord] = [ordered[0]]
    for nxt in ordered[1:]:
        cur = out[-1]
        gap = nxt.left - cur.right
        if gap < FIXED_PITCH_SPACE_RATIO * cell and _glued_boundary(cur.text, nxt.text):
            top, bottom = min(cur.top, nxt.top), max(cur.bottom, nxt.bottom)
            total = len(cur.text) + len(nxt.text)
            conf = (cur.conf * len(cur.text) + nxt.conf * len(nxt.text)) / total
            out[-1] = OcrWord(cur.text + nxt.text, cur.left, top, nxt.right - cur.left, bottom - top, conf)
        else:
            out.append(nxt)
    return out


def _continues(prev: OcrLine, nxt: OcrLine) -> bool:
    """Does ``nxt`` read like the continuation of ``prev``'s sentence?"""
    first = nxt.text[:1]
    if first and (first.islower() or is_cjk_char(first)):
        return True
    return prev.text.rstrip().endswith((",", ";", "-"))


def should_merge(prev: OcrLine, nxt: OcrLine, ref_height: float, ref_width: float) -> bool:
    """Decide whether two consecutive lines belong to the same paragraph."""
    if ref_height <= 0:
        return False
    if prev.text.rstrip().endswith(("\u2026", "...")) or has_trailing_shortcut(prev.text):
        return False                                  # menu item (opens dialog / has shortcut)
    if nxt.list_item:
        return False
    if looks_like_code(prev.text) or looks_like_code(nxt.text):
        return False                                  # code lines are separate statements
    gap = nxt.top - prev.bottom
    if gap < -0.3 * ref_height:
        return False                                  # same row, different column
    ratio = nxt.height / max(prev.height, 1)
    if not (HEIGHT_RATIO_RANGE[0] <= ratio <= HEIGHT_RATIO_RANGE[1]):
        return False                                  # different font size (title vs body)
    centred = abs(nxt.center_x - prev.center_x) <= ref_height
    if abs(nxt.left - prev.left) > INDENT_JUMP_FACTOR * ref_height and not centred:
        return False                                  # indentation jump = code / tree nesting, not wrapping
    aligned = abs(nxt.left - prev.left) <= ALIGN_TOLERANCE * ref_height or centred
    if not aligned:
        return False
    if ref_width > 0 and prev.width < MIN_PREV_WIDTH_RATIO * ref_width:
        return False                                  # a wrapped line runs close to full width
    limit = LOOSE_GAP_FACTOR if _continues(prev, nxt) else TIGHT_GAP_FACTOR
    return gap <= limit * ref_height


def merge_lines_into_blocks(lines: Sequence[OcrLine], *, merge_paragraphs: bool = True) -> List[OcrBlock]:
    if not lines:
        return []
    ref_h = median_line_height(lines)
    ref_w = float(max(l.width for l in lines))
    groups: List[List[OcrLine]] = [[lines[0]]]
    for nxt in lines[1:]:
        if merge_paragraphs and should_merge(groups[-1][-1], nxt, ref_h, ref_w):
            groups[-1].append(nxt)
        else:
            groups.append([nxt])
    blocks = []
    for g in groups:
        text = ""
        for line in g:
            text = join_text(text, line.text)
        blocks.append(OcrBlock(clean_cjk_spaces(text).strip(), g, "paragraph" if len(g) > 1 else "item"))
    return [b for b in blocks if b.text]


def _passes_gate(line: OcrLine, gate_conf: float) -> bool:
    """Line-level gating: confident word, enough spelled characters, or a valid short code/STEM token."""
    return (max(w.conf for w in line.words) >= gate_conf
            or sum(c.isalnum() for c in line.text) >= MIN_WEAK_LINE_ALNUM
            or is_short_code_token(line.text))


def layout_blocks(words: Sequence[OcrWord], *, group_paragraphs: bool = True,
                  gate_conf: Optional[float] = LINE_GATE_CONF) -> List[OcrBlock]:
    """Words -> lines -> (gap-split) items -> paragraphs / menu entries.

    ``gate_conf`` implements line-level gating: a weak token such as the
    ``Ctri+J`` of a shortcut survives when its line contains a confident word.
    A line made only of weak tokens is kept when it still spells at least
    ``MIN_WEAK_LINE_ALNUM`` letters/digits (e.g. ``main.py`` in a monospace
    font, which Tesseract reads with confidence ~0) or is a valid short code /
    STEM token (``->``, ``i++``, ``x\u22645``), and dropped otherwise (icons and
    borders usually decode to 1-3 stray characters).
    """
    lines = group_words_into_lines(words)
    cell = estimate_fixed_pitch(words)
    if cell:                                         # monospace capture: repair dot-split identifiers
        lines = [OcrLine(glue_fixed_pitch_tokens(l.words, cell)) for l in lines]
    else:                                            # in source code "*" and "-" at the start are content
        lines = [strip_bullet(l) for l in lines]
    if gate_conf is not None:
        lines = [l for l in lines if _passes_gate(l, gate_conf)]
    if not lines:
        return []
    ref_h = median_line_height(lines)
    items: List[OcrLine] = []
    for line in lines:
        items.extend(split_line_on_gaps(line, ref_h))
    return merge_lines_into_blocks(items, merge_paragraphs=group_paragraphs)


# --------------------------------------------------------------------- engine
def available_languages(preferred: Sequence[str], installed: Optional[Sequence[str]] = None) -> str:
    """Join the preferred Tesseract packs that are installed (``eng`` as fallback)."""
    if installed is None:
        try:
            installed = pytesseract.get_languages(config="")
        except Exception:  # noqa: BLE001
            return "eng"
    matched = [l for l in preferred if l in installed]
    return "+".join(matched) if matched else "eng"


def limit_threads() -> None:
    """One thread for each Tesseract process. More do not make it faster, but two processes at once (watch mode during a
    capture) then wait for each other until the time-out: docs/PERFORMANCE.md. Only the environment that ``pytesseract``
    hands to its processes is changed, because other libraries in this process may need their threads."""
    pytesseract.pytesseract.environ = {"OMP_THREAD_LIMIT": "1", **os.environ}


class OcrEngine:
    def __init__(self, lang: str = "eng", tesseract_cmd: Optional[str] = None,
                 psms: Optional[Sequence[int]] = None, min_conf: float = MIN_WORD_CONF,
                 keep_conf: float = KEEP_WORD_CONF, fast_path_conf: Optional[float] = FAST_PATH_CONF,
                 dark_mode_auto_invert: bool = True, auto_group_paragraphs: bool = True,
                 parallel: bool = True):
        self.lang = lang
        self.psms = tuple(psms) if psms else None   # None = choose from the estimated line count
        self.min_conf = min_conf
        self.keep_conf = keep_conf
        self.fast_path_conf = fast_path_conf
        self.dark_mode_auto_invert = dark_mode_auto_invert
        self.auto_group_paragraphs = auto_group_paragraphs
        self.parallel = parallel
        self._warm = WarmStart()
        self._found = ""                            # the Tesseract program that has answered
        if tesseract_cmd:
            self.set_tesseract(tesseract_cmd)

    @staticmethod
    def set_tesseract(path: str) -> None:
        if pytesseract is None:
            raise RuntimeError("pytesseract is not installed")
        pytesseract.pytesseract.tesseract_cmd = path

    @staticmethod
    def is_available() -> bool:
        if pytesseract is None:
            return False
        try:
            pytesseract.get_tesseract_version()
            return True
        except Exception:  # noqa: BLE001
            return False

    @property
    def keep_ready(self) -> bool:
        """Keep Tesseract loaded between captures. Costs memory, saves the loading time of every capture."""
        return self._warm.keep

    @keep_ready.setter
    def keep_ready(self, value: bool) -> None:
        self._warm.keep = bool(value)
        if not value:
            self._warm.clear()

    def seen_available(self) -> bool:
        """``is_available``, but a program that answered once is not started again just to ask. If it disappears, the
        next scan fails with the usual message."""
        command = pytesseract.pytesseract.tesseract_cmd if pytesseract is not None else ""
        if not command or self._found != command:
            self._found = command if self.is_available() else ""
        return bool(self._found)

    def warm_up(self) -> None:
        """An image will come soon: load the language models now."""
        if pytesseract is not None:
            limit_threads()
            self._warm.start(pytesseract.pytesseract.tesseract_cmd, self.lang, self.psms or (READY_PSMS if self.keep_ready else WARM_PSMS))

    def cool_down(self) -> None:
        """Stop the processes that still wait for an image (the application closes)."""
        self._warm.clear()

    # one OCR pass -----------------------------------------------------------
    def _run_pass(self, image: Image.Image, psm: int) -> Tuple[int, List[OcrWord]]:
        limit_threads()
        data = self._warm.read(pytesseract.pytesseract.tesseract_cmd, self.lang, psm, image, OCR_TIMEOUT_S)
        if data is None:
            data = pytesseract.image_to_data(image, lang=self.lang, config=f"--psm {psm}",
                                             output_type=Output.DICT, timeout=OCR_TIMEOUT_S)
        return psm, words_from_tesseract_data(data, self.keep_conf)

    def _run_passes(self, image: Image.Image, psms: Sequence[int]) -> List[Tuple[int, List[OcrWord]]]:
        """Run the primary pass; only when it is not clearly good run the others (in parallel)."""
        first = self._run_pass(image, psms[0])
        words = first[1]
        if self.fast_path_conf is not None and words and \
                sum(w.conf for w in words) / len(words) >= self.fast_path_conf:
            return [first]
        rest = list(psms[1:])
        if not rest:
            return [first]
        if self.parallel and len(rest) > 1:
            with ThreadPoolExecutor(max_workers=len(rest)) as pool:
                return [first] + list(pool.map(lambda p: self._run_pass(image, p), rest))
        return [first] + [self._run_pass(image, p) for p in rest]

    @staticmethod
    def _select(passes: List[Tuple[int, List[OcrWord]]], min_conf: float):
        """Pick the best pass; a later pass must beat the incumbent by >3 % to win."""
        best = None
        best_score = 0.0
        for psm, words in passes:
            score = pass_score(words, min_conf)
            if best is None or score > best_score * 1.03:
                best, best_score = (psm, words), score
        return best, best_score

    # public -----------------------------------------------------------------
    def recognize(self, image: Image.Image) -> OcrResult:
        if pytesseract is None:
            raise RuntimeError("pytesseract is not installed")
        try:
            return self._recognize(image)
        finally:
            self._warm.finished()

    def _recognize(self, image: Image.Image) -> OcrResult:
        t0 = time.perf_counter()
        pre = preprocess(image, invert_dark=self.dark_mode_auto_invert)
        passes = self._run_passes(pre.image, self.psms or choose_psms(pre.n_lines))
        best, score = self._select(passes, self.min_conf)

        if score <= 0:   # nothing found: retry once at the opposite scale (huge / tiny text)
            alt = 1.0 if pre.scale > 1.0 else 0.5
            pre = preprocess(image, invert_dark=self.dark_mode_auto_invert, scale=alt)
            passes = self._run_passes(pre.image, (7, 6))
            best, score = self._select(passes, self.min_conf)

        summaries = [PassSummary(p, len(w), (sum(x.conf for x in w) / len(w)) if w else 0.0,
                                 pass_score(w, self.min_conf)) for p, w in passes]
        psm, words = best if best else (None, [])
        mapped = _map_back(words, pre)
        blocks = layout_blocks(mapped, group_paragraphs=self.auto_group_paragraphs,
                               gate_conf=self.min_conf)
        mean_conf = (sum(w.conf for w in words) / len(words)) if words else 0.0
        return OcrResult(blocks=blocks, psm=psm, mean_conf=mean_conf, inverted=pre.inverted,
                         luminance=pre.luminance, scale=pre.scale,
                         elapsed_ms=(time.perf_counter() - t0) * 1000.0, passes=summaries)
