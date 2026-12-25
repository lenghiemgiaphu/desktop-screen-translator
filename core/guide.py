"""On-screen guide: which text on the screen is the control that a pasted instruction names? (Qt-free, unit-tested)

The user follows a tutorial in one language while the program is shown in another. Three pure steps:

* ``parse_steps``  - instruction text -> steps, each with the label of the control to use ("Click File > Save" -> File, Save);
* ``candidates``   - OCR result -> every run of neighbouring words that could be one control;
* ``find``         - label (original and translated) + candidates -> FOUND, AMBIGUOUS or MISSING.

The guide only ever points at text that was read from the screen, and it prefers "not found" to a wrong place: a wrong
arrow makes the user click something else. The limits below were set by hand and are not calibrated. A trained encoder
finds labels more often but could not refuse reliably, so it is not used here (RQ6 in ``docs/research/QUESTIONS.md``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

from .glossary import ratio
from .ocr_engine import OcrLine, OcrResult, words_to_text
from .text_utils import collapse_ws, is_shortcut, normalize_for_match

Rect = Tuple[int, int, int, int]            # x, y, width, height (pixels of the grabbed image)

FOUND, AMBIGUOUS, MISSING = "found", "ambiguous", "missing"
MIN_SCORE = 80              # 0..100 text similarity; below it nothing is shown
CUT_PENALTY = 25            # "Save" inside "Save As" is another control: a cut there must fall below MIN_SCORE
MIN_LEAD = 5                # a second place this close to the best one makes the answer ambiguous
MAX_SHOWN = 3               # places shown for an ambiguous answer, and the most that are suggested
MIN_SUGGEST = 60            # a suggestion ("is it one of these?") may be this far off; set by hand like the others
CONTROL_GAP = 0.8           # a gap wider than this (x line height) separates two controls
MAX_WORDS = 12              # longest run of words tried as one control
MAX_STEPS = 60
MAX_TEXT = 8000


@dataclass(frozen=True)
class Step:
    text: str               # the instruction as the user pasted it
    label: str              # the control to look for; "" = the step names none


@dataclass(frozen=True)
class Candidate:
    text: str
    box: Rect
    cuts: int               # 0..2: sides on which the run was cut out of a longer text


@dataclass(frozen=True)
class Hit:
    candidate: Candidate
    score: int


@dataclass(frozen=True)
class Answer:
    status: str
    hits: Tuple[Hit, ...] = ()


# ------------------------------------------------------------------------------------------------ instructions
_BULLET = re.compile(r"^\s*(?:step\s+\d+\s*[:.)-]|\d+\s*[.)]|[-*\u2022](?=\s))\s*", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+(?=[A-Z\"\u201c'\u2018])")
_QUOTED = re.compile(r"\*\*(.+?)\*\*|\"([^\"]+)\"|\u201c([^\u201d]+)\u201d|\u00ab([^\u00bb]+)\u00bb|\u300c([^\u300d]+)\u300d"
                     r"|(?<!\w)'([^']+)'(?!\w)|\u2018([^\u2019]+)\u2019")
_ARROW = re.compile(r"\s*(?:>|\u2192|->|\u203a|\u00bb)\s*")
_AFTER_ARROW = re.compile(r"(?:>|\u2192|->|\u203a|\u00bb)\s*$")
_CAPITALISED = re.compile(r"(?:[A-Z][\w-]*\s*)+")              # "Select All", "Go To"
_VERB = re.compile(r"\b(?:right-click|double-click|click|select|choose|press|tap|hit|pick|tick|check|uncheck|open|go to|navigate to)"
                   r"\s+(?:on\s+)?(?:the\s+)?", re.IGNORECASE)
# Lower case on purpose: "Zoom In" and "Save As" are labels, "Save in the toolbar" is not.
# "Check for Updates" and "Go to Line" are the two common labels with such a word inside.
_LABEL_END = re.compile(r"(?<!\bCheck)(?<!\bGo)\s+(?:button|menu|tab|option|item|icon|link|checkbox|check box|field|dialog|window|panel|command|key"
                        r"|in|on|from|at|to|and|or|then|under|inside|with|for|if|when)\b.*$|[,;:!?].*$")


def _clean_label(text: str) -> str:
    label = _LABEL_END.sub("", collapse_ws(text))
    return label.strip(" .\"'*\u201c\u201d")


def _instructions(sentence: str) -> List["re.Match[str]"]:
    """The verbs that tell the user to do something. In "Edit > Select All" and "Click Open Recent" the second verb is the
    beginning of a label: it has a capital letter and stands right after an arrow or after another verb."""
    found: List["re.Match[str]"] = []
    start = 0
    while (verb := _VERB.search(sentence, start)) is not None:
        before = sentence[:verb.start()]
        in_label = verb[0][0].isupper() and (_AFTER_ARROW.search(before) or (found and not sentence[found[-1].end():verb.start()].strip()))
        if in_label:
            words = _CAPITALISED.match(sentence, verb.start())
            start = words.end() if words else verb.end()     # the other words of the label are not verbs either
        else:
            found.append(verb)
            start = verb.end()
    return found


def _labels(sentence: str) -> List[str]:
    """Labels of the controls in the order in which the sentence names them."""
    quoted = [next(g for g in m.groups() if g) for m in _QUOTED.finditer(sentence)]
    if quoted:
        return [label.strip(" ,;") for q in quoted for label in _ARROW.split(q) if label.strip(" ,;")]
    verbs = _instructions(sentence)
    if not verbs:
        parts = _ARROW.split(sentence)
        # Without a verb only a menu path or a bare label ("Merge Down") is accepted, never a sentence.
        if len(parts) > 1 or (len(sentence.split()) <= 3 and not sentence.endswith((".", "!", "?"))):
            return [label for label in map(_clean_label, parts) if label]
        return []
    found: List[str] = []
    for i, verb in enumerate(verbs):
        end = verbs[i + 1].start() if i + 1 < len(verbs) else len(sentence)
        for label in map(_clean_label, _ARROW.split(sentence[verb.end():end])):
            # "open the file you want": many words that start in lower case describe a thing, they are not a label
            if label and not (label[0].islower() and len(label.split()) > 2):
                found.append(label)
    return found


def parse_steps(text: str) -> List[Step]:
    """One step per control. A sentence that names no control is kept, so that the user still sees it."""
    steps: List[Step] = []
    for line in text[:MAX_TEXT].splitlines():
        line = _BULLET.sub("", line).strip()
        for sentence in filter(None, (s.strip() for s in _SENTENCE.split(line))):
            labels = [label for label in _labels(sentence) if not is_shortcut(label)]
            steps += [Step(sentence, label) for label in labels or [""]]
    return steps[:MAX_STEPS]


# ------------------------------------------------------------------------------------------------ the screen
def _joined(left, right, height: int) -> bool:
    """Do two neighbouring words belong to one text? A symbol (usually a misread icon) next to a label does not count."""
    return right.left - left.right <= CONTROL_GAP * height and all(any(c.isalnum() for c in w.text) for w in (left, right))


def _runs(line: OcrLine) -> Iterable[Candidate]:
    words = sorted(line.words, key=lambda w: w.left)
    height = max(1, line.height)
    joined = [_joined(a, b, height) for a, b in zip(words, words[1:])]
    for i in range(len(words)):
        for j in range(i, min(len(words), i + MAX_WORDS)):
            run = words[i:j + 1]
            left, top = min(w.left for w in run), min(w.top for w in run)
            box = left, top, max(w.right for w in run) - left, max(w.bottom for w in run) - top
            cuts = int(i > 0 and joined[i - 1]) + int(j + 1 < len(words) and joined[j])
            yield Candidate(words_to_text(run), box, cuts)


def candidates(result: OcrResult) -> List[Candidate]:
    return [c for block in result.blocks for line in block.lines if line.words for c in _runs(line)]


# ------------------------------------------------------------------------------------------------ matching
def _similarity(wanted: str, seen: str) -> int:
    if re.findall(r"\d+", wanted) != re.findall(r"\d+", seen):
        return 0                                             # "Layer 1" and "Layer 2" look alike and are different things
    return ratio(wanted, seen)


def _overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def find(labels: Sequence[str], seen: Sequence[Candidate]) -> Answer:
    """``labels``: the forms the control may have on the screen (its translation, and the original if it was not translated)."""
    wanted = [form for form in map(normalize_for_match, labels) if form]
    hits: List[Hit] = []
    for candidate in seen:
        text = normalize_for_match(candidate.text)
        score = max((_similarity(form, text) for form in wanted), default=0) - CUT_PENALTY * candidate.cuts
        if score >= MIN_SCORE:
            hits.append(Hit(candidate, score))
    hits.sort(key=lambda h: (-h.score, h.candidate.box[1], h.candidate.box[0]))
    places: List[Hit] = []                                   # the runs of one line overlap: keep the best of each place
    for hit in hits:
        if not any(_overlap(hit.candidate.box, p.candidate.box) for p in places):
            places.append(hit)
    if not places:
        return Answer(MISSING)
    close = [p for p in places if places[0].score - p.score < MIN_LEAD]
    if len(close) > 1:
        return Answer(AMBIGUOUS, tuple(close[:MAX_SHOWN]))
    return Answer(FOUND, (places[0],))


def suggest(labels: Sequence[str], seen: Sequence[Candidate]) -> Tuple[Hit, ...]:
    """Up to ``MAX_SHOWN`` places that resemble the label, best first, for the user to choose from after :func:`find` found nothing.
    Only whole texts are suggested. Whether marking several places helps is the open question of RQ7."""
    wanted = [form for form in map(normalize_for_match, labels) if form]
    hits = [Hit(c, max((_similarity(form, normalize_for_match(c.text)) for form in wanted), default=0)) for c in seen if not c.cuts]
    hits.sort(key=lambda h: (-h.score, h.candidate.box[1], h.candidate.box[0]))
    return tuple(h for h in hits if h.score >= MIN_SUGGEST)[:MAX_SHOWN]


# ------------------------------------------------------------------------------------------------ where the card goes
def card_corner(card: Tuple[int, int], screen: Rect, boxes: Sequence[Rect], margin: int = 16) -> Tuple[int, int]:
    """Top-left of the card in the first corner of the screen where it hides no box (bottom right if there is none)."""
    w, h = card
    left, top = screen[0] + margin, screen[1] + margin
    right, bottom = screen[0] + screen[2] - w - margin, screen[1] + screen[3] - h - margin
    corners = ((right, bottom), (left, bottom), (right, top), (left, top))
    for x, y in corners:
        if not any(_overlap((x, y, w, h), box) for box in boxes):
            return x, y
    return corners[0]
