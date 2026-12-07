"""Templates with typed slots for the translation memory (pure Python).

UI strings repeat with different numbers and names: ``3 files changed``, ``12 files changed``,
``Uploading report_2026.pdf...``. This module turns a line into a *template* plus its *values*::

    "3 files changed"  ->  template "{0} files changed", values ("3",), kinds ("int",)

and puts translated values back (:func:`restore`). Placeholders are NEVER sent to a translation engine (engines
mangle ``{0}`` and the quality drops): the engine always translates the original line, and a template is learned
afterwards by *aligning* the original and its translation (:func:`align`). Alignment is deliberately strict - when
anything is ambiguous nothing is learned.

Only short UI-like lines are templated (<= :data:`MAX_LINE` chars); code and mathematical lines never are.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .text_utils import has_math_symbols, nfkc

MAX_LINE = 80
MAX_SLOTS = 6

_EXT = ("pdf|docx?|xlsx?|pptx?|txt|csv|json|xml|html?|py|js|ts|tsx|jsx|png|jpe?g|gif|bmp|webp|svg|zip|rar|7z|tar|gz|exe|msi|"
        "md|log|mp3|mp4|mov|avi|mkv|wav|ini|cfg|ya?ml|toml|dll|bat|ps1|sh|c|cpp|h|hpp|java|cs|go|rs|sql|db|sqlite|iso|dmg|apk")

# (kind, pattern): tried in this order at every position; the leftmost match wins, and at one position the
# earlier (more specific) kind wins.
_KINDS: Tuple[Tuple[str, str], ...] = (
    ("url", r"https?://[^\s<>\"']+"),
    ("email", r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"),
    ("path", r"(?:[A-Za-z]:[\\/]|\\\\)[^\s\"<>|*?]*|(?:\.{1,2}[\\/])[\w.\-\\/]+|[\w.\-]+(?:[\\/][\w.\-]+)+"),
    ("file", r"[\w\-]+(?:\.[\w\-]+)*\.(?:" + _EXT + r")(?![\w])"),
    ("datetime", r"\d{4}-\d{2}-\d{2}(?:[T ]\d{1,2}:\d{2}(?::\d{2})?)?|\d{1,2}/\d{1,2}/\d{2,4}"),
    ("time", r"\d{1,2}:\d{2}(?::\d{2})?"),
    ("color", r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![\w])"),
    ("version", r"v?\d+(?:\.\d+){2,}"),
    ("percent", r"\d+(?:[.,]\d+)?\s?%"),
    ("decimal", r"\d+[.,]\d+"),
    ("int", r"\d+"),
)
_SLOT_RE = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern in _KINDS))
_LEFT_BOUND = re.compile(r"[A-Za-z0-9_]")


@dataclass(frozen=True)
class Parsed:
    template: str                      # "{0} files changed"
    values: Tuple[str, ...]            # ("3",)
    kinds: Tuple[str, ...]             # ("int",)

    @property
    def has_slots(self) -> bool:
        return bool(self.values)


_CODEISH = re.compile(r"\S\s*(?:==|!=|<=|>=|=>|->|::|\+\+|--|=)\s*\S|[;{}]|\w\([^)]*\)")


def templatable(text: str) -> bool:
    """Short UI-like line that may be templated / remembered (never code or maths, never ``{...}`` text)."""
    if not text or len(text) > MAX_LINE or "\n" in text or "{" in text or "}" in text or _CODEISH.search(text):
        return False
    from .ocr_engine import looks_like_code      # lazy: pulls numpy / Pillow, which the rest of this module does not need
    return not (looks_like_code(text) or has_math_symbols(text))


def parse(text: str) -> Parsed:
    """Split ``text`` into a template and its typed values (``has_slots`` is False for a plain line)."""
    work = nfkc(text or "").strip()
    parts: List[str] = []
    values: List[str] = []
    kinds: List[str] = []
    pos = 0
    for m in _SLOT_RE.finditer(work):
        start = m.start()
        if start > 0 and _LEFT_BOUND.match(work[start - 1]) and m.lastgroup in ("int", "decimal", "version", "percent"):
            continue                    # a digit glued to a letter ("Win32", "x64", "H2O") is part of a word
        parts.append(work[pos:start])
        parts.append("{%d}" % len(values))
        values.append(m.group(0))
        kinds.append(m.lastgroup or "int")
        pos = m.end()
        if len(values) > MAX_SLOTS:
            return Parsed(work, (), ())                 # too many slots: treat as a plain line, never a template
    parts.append(work[pos:])
    return Parsed("".join(parts), tuple(values), tuple(kinds))


def restore(template: str, values: Sequence[str]) -> Optional[str]:
    """Put ``values`` back into a target template; ``None`` when the template needs a slot that is missing."""
    try:
        used = {int(n) for n in re.findall(r"\{(\d+)\}", template)}
    except ValueError:
        return None
    if any(i >= len(values) for i in used):
        return None
    return re.sub(r"\{(\d+)\}", lambda m: values[int(m.group(1))], template)


def _occurrences(target: str, value: str) -> List[int]:
    """Start offsets of ``value`` in ``target`` as a whole token (not inside a longer number / word)."""
    found: List[int] = []
    start = 0
    while True:
        i = target.find(value, start)
        if i < 0:
            return found
        before = target[i - 1] if i > 0 else ""
        after = target[i + len(value)] if i + len(value) < len(target) else ""
        after2 = target[i + len(value) + 1] if i + len(value) + 1 < len(target) else ""
        glued_before = bool(before) and (before.isalnum() or before == "_")
        glued_after = bool(after) and (after.isalnum() or after == "_")
        continues_number = after in (".", ",", ":") and after2.isdigit()
        follows_number = before in (".", ",", ":") and i >= 2 and target[i - 2].isdigit()
        if not (glued_before or glued_after or continues_number or follows_number):
            found.append(i)
        start = i + 1


def align(source: Parsed, translated: str) -> Optional[str]:
    """Target template for ``source`` learned from its translation, or ``None`` when it is not unambiguous.

    Every source value must occur EXACTLY once in the translation, unchanged (a language that localises digits or
    separators - ``3.5`` -> ``3,5`` - teaches nothing), two slots with the same value are ambiguous, and the
    translation must not contain extra numbers of its own. Slots may appear in another order.
    """
    if not source.has_slots or not translated:
        return None
    target = nfkc(translated).strip()
    if "{" in target or "}" in target or not target:
        return None
    if len(set(source.values)) != len(source.values):
        return None                                      # "3 of 3": which 3 is which?
    spans: List[Tuple[int, int, int]] = []              # (start, end, slot index)
    for index, value in enumerate(source.values):
        where = _occurrences(target, value)
        if len(where) != 1:
            return None
        spans.append((where[0], where[0] + len(value), index))
    spans.sort()
    for (_s1, e1, _i1), (s2, _e2, _i2) in zip(spans, spans[1:]):
        if s2 < e1:
            return None                                   # overlapping matches
    out, pos = [], 0
    for start, end, index in spans:
        out.append(target[pos:start])
        out.append("{%d}" % index)
        pos = end
    out.append(target[pos:])
    template = "".join(out)
    # numbers that are not one of ours = the engine localised or invented something: learn nothing
    leftover = re.sub(r"\{\d+\}", " ", template)
    if re.search(r"\d", leftover) and any(k in ("int", "decimal", "percent", "version") for k in source.kinds):
        return None
    return template


# ----------------------------------------------------------------------------------------- plurals
def plural_category(lang: str, number: int) -> str:
    """CLDR plural category of an integer for the target languages where it changes the wording.

    Russian (and the East-Slavic family) distinguishes ``one`` / ``few`` / ``many``; every other supported language
    uses ``other`` here (English / Vietnamese forms are part of the *source* template: ``{0} file`` vs ``{0} files``).
    """
    if (lang or "").split("-")[0].lower() not in ("ru", "uk", "be"):
        return "other"
    n = abs(number)
    if n % 10 == 1 and n % 100 != 11:
        return "one"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "few"
    return "many"


def plural_key(lang: str, parsed: Parsed) -> str:
    """Plural categories of the integer slots, e.g. ``"few"`` or ``"one,many"``; ``""`` when they never matter."""
    if (lang or "").split("-")[0].lower() not in ("ru", "uk", "be"):
        return ""
    cats = []
    for kind, value in zip(parsed.kinds, parsed.values):
        if kind == "int":
            cats.append(plural_category(lang, int(value)))
    return ",".join(cats)
