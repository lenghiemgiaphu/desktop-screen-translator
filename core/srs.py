"""Spaced repetition (SM-2), study queue and session bookkeeping. Pure Python, Qt-free, injectable clock.

State lives in the Glossary entry itself (``due``, ``interval``, ``ease``, ``reps``, ``lapses``,
``last_review``) so it travels with backups, sync and JSON export. An entry without ``due`` is a *new* card.
"""
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Deque, Dict, Iterable, List, Optional, Sequence, Tuple

MIN_EASE = 1.3
START_EASE = 2.5
GRADES = {"again": 1, "hard": 3, "good": 4, "easy": 5}        # SM-2 quality scores
RELEARN_GAP = 3                                              # a failed card comes back after this many others


@dataclass(frozen=True)
class SrsState:
    due: Optional[date] = None          # None = new card
    interval: int = 0                   # days
    ease: float = START_EASE
    reps: int = 0                       # successful reviews in a row
    lapses: int = 0

    @property
    def is_new(self) -> bool:
        return self.due is None

    def is_due(self, today: date) -> bool:
        return self.due is not None and self.due <= today

    def to_fields(self, today: date) -> Dict[str, object]:
        """Fields for ``Glossary.update_entry`` (typed exactly as it validates them)."""
        return {"due": self.due.isoformat() if self.due else "", "interval": int(self.interval),
                "ease": round(float(self.ease), 3), "reps": int(self.reps), "lapses": int(self.lapses),
                "last_review": today.isoformat()}


def _int(value, default=0) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else default


def parse_due(raw) -> Optional[date]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip()).date()
    except ValueError:
        return None


def state_from_entry(entry: dict) -> SrsState:
    ease = entry.get("ease")
    ease = float(ease) if isinstance(ease, (int, float)) and not isinstance(ease, bool) and ease >= MIN_EASE else START_EASE
    return SrsState(parse_due(entry.get("due")), _int(entry.get("interval")), ease, _int(entry.get("reps")),
                    _int(entry.get("lapses")))


def schedule(state: SrsState, grade: str, today: date) -> SrsState:
    """The SM-2 step. ``grade`` is again / hard / good / easy (quality 1 / 3 / 4 / 5).

    The grade changes the ease first and the interval uses the new ease, so hard / good / easy differ from the third
    review on. The published steps leave this order open; the first two intervals are 1 and 6 days for every passing grade."""
    if grade not in GRADES:
        raise ValueError(f"unknown grade {grade!r}")
    q = GRADES[grade]
    if q < 3:                                                   # lapse: restart, ease untouched (as SuperMemo)
        return SrsState(today + timedelta(days=1), 1, state.ease, 0, state.lapses + (0 if state.is_new else 1))
    ease = max(MIN_EASE, state.ease + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)))
    if state.reps == 0:
        interval = 1
    elif state.reps == 1:
        interval = 6
    else:
        interval = int(state.interval * ease + 0.5)
    return SrsState(today + timedelta(days=max(1, interval)), max(1, interval), ease, state.reps + 1, state.lapses)


def preview_intervals(state: SrsState, today: date) -> Dict[str, int]:
    """Days until the next review for each grade. A failed card is also asked again in the running session."""
    return {g: (schedule(state, g, today).due - today).days for g in GRADES}      # type: ignore[operator]


# ------------------------------------------------------------------ queue / session
@dataclass
class StudyCard:
    entry_id: str
    state: SrsState
    context: str = ""
    tags: Tuple[str, ...] = ()
    starred: bool = False


@dataclass
class SessionSummary:
    reviewed: int = 0
    new_cards: int = 0
    again: int = 0
    correct: int = 0                    # grades >= hard
    seconds: float = 0.0
    updates: Dict[str, SrsState] = field(default_factory=dict)

    @property
    def accuracy(self) -> float:
        return self.correct / self.reviewed if self.reviewed else 0.0


def build_queue(cards: Sequence[StudyCard], today: date, *, new_limit: int = 20, review_limit: int = 200,
                rng: Optional[random.Random] = None, only_starred: bool = False,
                tags: Optional[Iterable[str]] = None, context: Optional[str] = None) -> List[StudyCard]:
    """Due reviews (most overdue first), then up to ``new_limit`` new cards (starred first)."""
    rng = rng or random.Random()
    wanted_tags = {t.lower() for t in tags} if tags else None

    def keep(c: StudyCard) -> bool:
        if only_starred and not c.starred:
            return False
        if wanted_tags and not wanted_tags & {t.lower() for t in c.tags}:
            return False
        return not context or c.context == context
    pool = [c for c in cards if keep(c)]
    due = sorted((c for c in pool if c.state.is_due(today)), key=lambda c: (c.state.due, rng.random()))
    new = [c for c in pool if c.state.is_new]
    rng.shuffle(new)
    new.sort(key=lambda c: not c.starred)
    return due[:max(0, review_limit)] + new[:max(0, new_limit)]


class StudySession:
    """Walks a queue; failed cards return after ``RELEARN_GAP`` others. ``clock`` returns today's date."""

    def __init__(self, queue: Sequence[StudyCard], clock: Callable[[], date] = date.today,
                 timer: Optional[Callable[[], float]] = None):
        import time
        self._timer = timer or time.monotonic
        self.clock = clock
        self._queue: Deque[StudyCard] = deque(queue)
        self._shown_at = self._timer()
        self.summary = SessionSummary()
        self._seen_new: set = set()
        self.total = len(queue)

    @property
    def remaining(self) -> int:
        return len(self._queue)

    @property
    def finished(self) -> bool:
        return not self._queue

    def current(self) -> Optional[StudyCard]:
        return self._queue[0] if self._queue else None

    def answer(self, grade: str) -> SrsState:
        card = self._queue.popleft()
        now = self._timer()
        today = self.clock()
        new_state = schedule(card.state, grade, today)
        self.summary.seconds += max(0.0, min(now - self._shown_at, 120.0))
        self._shown_at = now
        self.summary.reviewed += 1
        if card.state.is_new and card.entry_id not in self._seen_new:
            self._seen_new.add(card.entry_id)
            self.summary.new_cards += 1
        if grade == "again":
            self.summary.again += 1
            card.state = SrsState(card.state.due, card.state.interval, card.state.ease, 0, card.state.lapses)
            pos = min(RELEARN_GAP, len(self._queue))
            self._queue.insert(pos, card)
            self.summary.updates[card.entry_id] = new_state            # tomorrow, even if re-asked today
        else:
            self.summary.correct += 1
            self.summary.updates[card.entry_id] = new_state
        return new_state
