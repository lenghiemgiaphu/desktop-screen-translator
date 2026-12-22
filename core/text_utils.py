"""Dependency-free text helpers shared by the OCR, glossary and translation layers."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional, Tuple

# CJK ideographs, kana, hangul, CJK punctuation and full-width forms
CJK_CHAR_CLASS = r"\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af\u3000-\u303f\uff00-\uffef"
_CJK_GAP_RE = re.compile(rf"(?<=[{CJK_CHAR_CLASS}])\s+(?=[{CJK_CHAR_CLASS}])")
_CJK_CHAR_RE = re.compile(rf"[{CJK_CHAR_CLASS}]")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
_THAI_RE = re.compile(r"[\u0e00-\u0e7f]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
# letters that (practically) only occur in Vietnamese
_VIET_RE = re.compile(
    "[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.IGNORECASE)

_KEY = r"(?:f\d{1,2}|[a-z0-9]|enter|esc|tab|del|delete|space|home|end|pgup|pgdn|[+\-=,./\[\]])"
# "Ctrl" is frequently mangled by OCR into Ctri / Ctril / Cti / Ctr, so accept those forms
_CTRL = r"c[tl]r?[l1i|]*"
_MOD = rf"(?:{_CTRL}|control|alt|shift|cmd|win|meta)"
_SHORTCUT_RE = re.compile(
    rf"\s+(?:(?:{_MOD}\s*\+\s*)+{_KEY}|f\d{{1,2}})\s*$", re.IGNORECASE)
_PURE_SHORTCUT_RE = re.compile(
    rf"(?:(?:{_MOD}\s*\+\s*)+{_KEY}|f\d{{1,2}})", re.IGNORECASE)
_ELLIPSIS_RE = re.compile(r"(?:\.{2,}|\u2026+)\s*$")


def is_cjk_char(ch: str) -> bool:
    return bool(ch) and bool(_CJK_CHAR_RE.match(ch))


def has_cjk(text: str) -> bool:
    return bool(_CJK_CHAR_RE.search(text))


def has_han(text: str) -> bool:
    """True when the text contains Chinese ideographs (used for Pinyin display)."""
    return bool(_HAN_RE.search(text))


def has_kana(text: str) -> bool:
    """True when the text contains Japanese Hiragana / Katakana."""
    return bool(_KANA_RE.search(text))


def has_hangul(text: str) -> bool:
    """True when the text contains Korean Hangul syllables."""
    return bool(_HANGUL_RE.search(text))


def has_cjk_reading_script(text: str) -> bool:
    """True when a reading line (Pinyin / Romaji / Revised Romanization) can apply to the text."""
    return has_han(text) or has_kana(text) or has_hangul(text)


def clean_cjk_spaces(text: str) -> str:
    """Remove the spurious spaces Tesseract inserts between CJK characters."""
    return _CJK_GAP_RE.sub("", text)


def join_text(left: str, right: str, tight: bool = False) -> str:
    """Join two text fragments, without a space when both sides are CJK.

    ``tight`` tells the function that the two fragments were *very close* on
    screen; only then may STEM glue rules (``f (x)`` -> ``f(x)``, ``x _1`` ->
    ``x_1``) remove the space. The default keeps the historical behaviour.
    """
    if not left:
        return right
    if not right:
        return left
    if is_cjk_char(left[-1]) and is_cjk_char(right[0]):
        return left + right
    if tight and stem_spacing(left, right) is False:
        return left + right
    return f"{left} {right}"


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


# --------------------------------------------------------------- STEM / math symbols
# Greek letters, operators and relations that must survive OCR + joining untouched.
# Both the Latin-1 micro sign (U+00B5) and Greek mu (U+03BC) appear in the wild, as do
# the OHM SIGN / INCREMENT code points, which NFKC would silently rewrite.
GREEK_MATH_SYMBOLS = "\u03b1\u03b2\u03b3\u0394\u03a3\u03b8\u03bb\u03c0\u03a9\u00b5"   # α β γ Δ Σ θ λ π Ω µ
MATH_OPERATOR_SYMBOLS = "\u221e\u2264\u2265\u2260\u2248"                                # ∞ ≤ ≥ ≠ ≈
_MATH_SYMBOL_RE = re.compile(
    "[\u0391-\u03a9\u03b1-\u03c9"      # Greek capitals / smalls
    "\u00b5\u2126\u2206"               # micro sign, ohm sign, increment
    "\u00b1\u00d7\u00f7"               # plus-minus, multiplication, division
    "\u2190-\u21ff"                    # arrows
    "\u2200-\u22ff]")                  # mathematical operators (∞ ≤ ≥ ≠ ≈ ∑ √ ∈ ...)
# names after which a parenthesis is an argument list: log(n), max(a, b) ...
_MATH_FUNCTIONS = frozenset({
    "log", "ln", "lg", "exp", "sin", "cos", "tan", "cot", "sec", "csc", "sinh", "cosh", "tanh",
    "max", "min", "sup", "inf", "lim", "det", "dim", "gcd", "lcm", "arg", "mod", "sqrt", "erf",
    "argmax", "argmin", "softmax", "var", "cov", "pr"})
_ENGLISH_SINGLE_LETTERS = frozenset("aAI")   # "a (very ...", "I (think)" are prose, not f(x)
# a pixel gap narrower than this fraction of a glyph still reads as "touching" in maths
# typesetting (italic letters and brackets are kerned tighter than prose words)
STEM_GLUE_GAP_RATIO = 0.45


def is_math_symbol(ch: str) -> bool:
    """True for one Greek letter / mathematical operator (``\u03b1 \u0394 \u03a3 \u221e \u2264 \u2260 \u2248`` ...)."""
    return len(ch) == 1 and bool(_MATH_SYMBOL_RE.match(ch))


def has_math_symbols(text: str) -> bool:
    return bool(_MATH_SYMBOL_RE.search(text))


def _last_word(text: str) -> str:
    parts = text.split()
    return parts[-1] if parts else ""


def _is_callable_name(token: str) -> bool:
    """``f``, ``g``, ``\u03c3`` or a known function name such as ``log`` / ``max``."""
    bare = token.rstrip("_")
    if len(bare) == 1:
        return bare.isalpha() and bare not in _ENGLISH_SINGLE_LETTERS
    return bare.casefold() in _MATH_FUNCTIONS


def stem_spacing(left: str, right: str) -> Optional[bool]:
    """Spacing opinion for two *touching* fragments of a formula.

    Returns ``False`` when no space may separate them (function application
    ``f``+``(x)``, sub/superscripts ``x``+``_1`` / ``x``+``^2``, text hugging a
    bracket), and ``None`` when there is no STEM-specific opinion. It never asks
    for a space: whether a visible gap exists is decided by the pixel geometry.
    """
    if not left or not right:
        return None
    last, first = left[-1], right[0]
    if last in "_^" or first in "_^":
        return False
    if last in "([{" or first in ")]}":
        return False
    if first == "(" and (last.isalnum() or last in ")]}") and _is_callable_name(_last_word(left)):
        return False
    return None


def chinese_side(raw: str, translated: str) -> Optional[str]:
    """Which side of a card is Chinese: ``"source"``, ``"translation"`` or ``None``.

    The source wins when the captured text is Chinese, otherwise the translation
    when *that* is Chinese.
    """
    if has_han(raw):
        return "source"
    if has_han(translated):
        return "translation"
    return None


def pinyin_side(raw: str, translated: str, pinyin: str) -> Optional[str]:
    """Which text a Pinyin line annotates: ``"source"``, ``"translation"`` or ``None``.

    Pinyin belongs under the Chinese side of a card (see :func:`chinese_side`).
    """
    if not pinyin:
        return None
    return chinese_side(raw, translated)


def reading_side(raw: str, translated: str, reading: str) -> Optional[str]:
    """Which text a reading line annotates: ``"source"``, ``"translation"`` or ``None``.

    Like :func:`pinyin_side`, but for Chinese, Japanese and Korean; the source wins.
    """
    if not reading:
        return None
    if has_cjk_reading_script(raw):
        return "source"
    if has_cjk_reading_script(translated):
        return "translation"
    return None


@dataclass(frozen=True)
class UiText:
    """A UI string split into its translatable core and decorations."""
    core: str
    ellipsis: str = ""   # "…" if the item opens a dialog
    shortcut: str = ""   # e.g. "Ctrl+T"


def has_trailing_shortcut(text: str) -> bool:
    return bool(_SHORTCUT_RE.search(nfkc(text)))


_MOD_FIX_RE = re.compile(
    rf"(?<![A-Za-z])({_CTRL}|control|alt|shift|win|cmd|meta)\s*\+\s*"
    rf"(?=(?:f\d{{1,2}}|[a-z0-9]|enter|esc|tab|del|delete|space|home|end|pgup|pgdn|{_CTRL}|alt|shift)(?![a-z0-9]))",
    re.IGNORECASE)
_CANON_MOD = {"alt": "Alt", "shift": "Shift", "win": "Win", "cmd": "Cmd", "meta": "Meta", "control": "Ctrl"}


def canonicalize_shortcuts(text: str) -> str:
    """Repair OCR slips in keyboard shortcuts: ``Ctri+ Shift+ Del`` -> ``Ctrl+Shift+Del``.

    Only fires when a modifier is followed by ``+`` and then something that
    looks like a key, so prose such as "shift + click" is left untouched.
    """
    def fix(m: "re.Match[str]") -> str:
        return _CANON_MOD.get(m.group(1).lower(), "Ctrl") + "+"
    return _MOD_FIX_RE.sub(fix, text)


def is_shortcut(text: str) -> bool:
    """True when the whole string is a keyboard shortcut such as ``Ctrl+Shift+T``."""
    return bool(_PURE_SHORTCUT_RE.fullmatch(collapse_ws(nfkc(text))))


def decompose_ui_text(text: str) -> UiText:
    """Split "Print...   Ctrl+P" into core="Print", ellipsis="…", shortcut="Ctrl+P"."""
    work = collapse_ws(clean_cjk_spaces(nfkc(text)))
    shortcut = ""
    m = _SHORTCUT_RE.search(work)
    if m:
        shortcut = canonicalize_shortcuts(collapse_ws(m.group(0))).replace(" ", "")
        work = work[:m.start()]
    ellipsis = ""
    m = _ELLIPSIS_RE.search(work)
    if m:
        ellipsis = "\u2026"
        work = work[:m.start()]
    return UiText(core=work.rstrip(" .\u00b7").strip(), ellipsis=ellipsis, shortcut=shortcut)


_PAREN_SHORTCUT_RE = re.compile(r"\s*\(([^()]+)\)\s*$")
SENTENCE_MIN_WORDS = 4      # from this many words on, a trailing period is part of the text


def clean_for_glossary(text: str) -> str:
    """The storable form of one side of a saved pair.

    Always removes a trailing keyboard shortcut (also in the ``"Mở…  (Ctrl+O)"`` form the
    Local-DB path renders) and a trailing ellipsis. A trailing period is removed only when the
    text has three words or fewer (a UI label such as ``"Print."``); a full sentence keeps it.
    """
    work = (text or "").strip()
    m = _PAREN_SHORTCUT_RE.search(work)
    if m and is_shortcut(m.group(1)):
        work = work[:m.start()]
    work = collapse_ws(clean_cjk_spaces(nfkc(work)))
    m = _SHORTCUT_RE.search(work)
    if m:
        work = work[:m.start()]
    m = _ELLIPSIS_RE.search(work)
    if m:                                           # "Print..." -> "Print"
        return work[:m.start()].rstrip(" .\u00b7").strip()
    stripped = work.rstrip(" .\u00b7").strip()
    if work.rstrip().endswith(".") and len(stripped.split()) >= SENTENCE_MIN_WORDS:
        return stripped + "."                       # "This is a sentence." stays as written
    return stripped


def normalize_for_match(text: str) -> str:
    """Canonical form used for glossary lookup (NFKC, no shortcut/ellipsis, lower-case)."""
    return decompose_ui_text(text).core.casefold()


def guess_lang_code(text: str) -> str:
    """Best-effort source-language guess, only used to label glossary entries."""
    if _KANA_RE.search(text):
        return "ja"
    if _HANGUL_RE.search(text):
        return "ko"
    if _HAN_RE.search(text):
        return "zh"
    if _THAI_RE.search(text):
        return "th"
    if _CYRILLIC_RE.search(text):
        return "ru"
    if _VIET_RE.search(text):
        return "vi"
    return "en"


# ----------------------------------------------------------------- numbers (digit guard for fuzzy matching)
_NUM_RE = re.compile(r"\d+(?:[.,:]\d+)*")
_CJK_NUM_RUN = re.compile(r"[\u3007\u96f6\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07]+")
_CJK_DIGIT = {"\u3007": 0, "\u96f6": 0, "\u4e00": 1, "\u4e8c": 2, "\u4e24": 2, "\u4e09": 3, "\u56db": 4, "\u4e94": 5,
              "\u516d": 6, "\u4e03": 7, "\u516b": 8, "\u4e5d": 9}
_CJK_UNIT = {"\u5341": 10, "\u767e": 100, "\u5343": 1000}


def _cjk_number(run: str) -> Optional[str]:
    """Value of a run of Chinese numerals as a decimal string (``\u4e09`` -> ``3``, ``\u5341\u4e8c`` -> ``12``,
    ``\u4e8c\u4e09`` (positional) -> ``23``); ``None`` when the run is not a number."""
    if not run:
        return None
    if "\u4e07" in run:                                  # 10 000: rare in UI text; keep the literal run as a token
        return run
    if not any(ch in _CJK_UNIT for ch in run):
        if all(ch in _CJK_DIGIT for ch in run):
            return str(int("".join(str(_CJK_DIGIT[ch]) for ch in run)))
        return None
    total, current = 0, None
    for ch in run:
        if ch in _CJK_DIGIT:
            current = _CJK_DIGIT[ch]
        else:
            unit = _CJK_UNIT[ch]
            total += (1 if current is None else current) * unit
            current = None
    return str(total + (current or 0))


def numeric_tokens(text: str) -> Tuple[str, ...]:
    """Every number of ``text`` in order (ASCII and full-width digits, decimals, versions, times, Chinese numerals).

    ``"Python 3.12"`` -> ``("3.12",)``; ``"Page 12 of 30"`` -> ``("12", "30")``; ``"\u7b2c\u4e09\u9875"`` -> ``("3",)``.
    The fuzzy glossary match refuses a candidate whose numbers differ from the query's: "Step 2" must never be
    answered with the stored translation of "Step 1".
    """
    work = nfkc(text or "")
    found = [(m.start(), m.group(0).replace(",", ".")) for m in _NUM_RE.finditer(work)]
    for m in _CJK_NUM_RUN.finditer(work):
        value = _cjk_number(m.group(0))
        if value is not None and len(m.group(0)) <= 6:
            found.append((m.start(), value))
    return tuple(v for _pos, v in sorted(found))
