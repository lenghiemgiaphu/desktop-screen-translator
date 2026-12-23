"""Study material from glossary entries: card text per mode, review log, statistics, multiple-choice quiz.

Everything is computed from the data (entries + the review log); nothing is hard-coded. Qt-free.
"""
from __future__ import annotations

import json
import os
import random
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import jsonsafe
from .glossary import entry_languages, entry_pair, entry_pinyin, entry_tag_list, parse_contexts
from .pronunciation import guess_tts_lang, pinyin_for_pair
from .srs import StudyCard, state_from_entry
from .text_utils import has_cjk_reading_script, has_hangul, has_kana

MODES = ("term_to_translation", "translation_to_term", "listening", "pinyin")
MODE_LABELS = {"term_to_translation": "Term → translation", "translation_to_term": "Translation → term",
               "listening": "Listening", "pinyin": "Pinyin reading"}
LOG_LIMIT = 20000


@dataclass(frozen=True)
class CardFace:
    prompt: str                 # what is shown first
    answer: str                 # what is revealed
    speak_text: str = ""        # text for TTS ("" = none)
    speak_lang: str = ""
    hint: str = ""              # pinyin / context shown with the answer


def entry_to_card(entry_id: str, entry: dict, target: str) -> Optional[Tuple[StudyCard, Dict[str, str]]]:
    src, src_text, tgt, tgt_text = entry_pair(entry, prefer_target=target)
    if not (src and tgt and src_text and tgt_text):
        return None
    ctx = sorted(parse_contexts(entry.get("context")))
    tags = entry_tag_list(entry)
    card = StudyCard(entry_id, state_from_entry(entry), ctx[0] if ctx else "", tuple(str(t) for t in tags),
                     bool(entry.get("starred")))
    info = {"src": src, "term": src_text, "tgt": tgt, "translation": tgt_text, "pinyin": entry_pinyin(entry),
            "example": str(entry.get("example", "") or ""), "note": str(entry.get("note", "") or "")}
    return card, info


def cards_from_entries(entries: Iterable[Tuple[str, dict]], target: str) -> Tuple[List[StudyCard], Dict[str, Dict[str, str]]]:
    cards, infos = [], {}
    for eid, entry in entries:
        made = entry_to_card(eid, entry, target)
        if made:
            cards.append(made[0])
            infos[eid] = made[1]
    return cards, infos


def available_modes(info: Dict[str, str]) -> List[str]:
    modes = ["term_to_translation", "translation_to_term", "listening"]
    if has_cjk_reading_script(info["term"]) or has_cjk_reading_script(info["translation"]):
        modes.append("pinyin")
    return modes


def face_for(info: Dict[str, str], mode: str) -> CardFace:
    """Front / back of a card in ``mode`` (an unavailable mode degrades to term -> translation)."""
    if mode not in available_modes(info):
        mode = "term_to_translation"
    term, tr, pin = info["term"], info["translation"], info["pinyin"]
    if mode == "translation_to_term":
        return CardFace(tr, term, hint=pin if has_cjk_reading_script(term) else "")
    if mode == "listening":
        return CardFace("", term, speak_text=term, speak_lang=info["src"], hint=tr)
    if mode == "pinyin":
        side = term if has_cjk_reading_script(term) else tr
        other = tr if side == term else term
        reading = pin
        if not reading and (has_kana(side) or has_hangul(side)):
            reading = pinyin_for_pair(side, "")          # entries saved before Japanese / Korean readings existed
        lang = guess_tts_lang(side)
        lang = "zh" if lang == "zh-CN" else lang                     # Chinese keeps its established code
        return CardFace(side, reading or "", speak_text=side, speak_lang=lang, hint=other)
    return CardFace(term, tr, hint=pin if has_cjk_reading_script(tr) else "")


# --------------------------------------------------------------------- review log
class ReviewLog:
    """``study_log.json``: ``[{"d": "YYYY-MM-DD", "id": entry id, "g": grade, "c": context}]`` (no text)."""

    def __init__(self, path: Optional[os.PathLike] = None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self.rows: List[dict] = []
        self.load()

    def load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = jsonsafe.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, list):
            self.rows = [r for r in data if isinstance(r, dict) and isinstance(r.get("d"), str)
                         and isinstance(r.get("g"), str)][-LOG_LIMIT:]

    def add(self, day: date, entry_id: str, grade: str, context: str = "", new: bool = False) -> None:
        with self._lock:
            row: Dict[str, object] = {"d": day.isoformat(), "id": entry_id, "g": grade, "c": context}
            if new:
                row["n"] = 1                          # the first review of a new card (for the daily "new" limit)
            self.rows.append(row)
            del self.rows[:-LOG_LIMIT]

    def save(self) -> None:
        if not self.path:
            return
        with self._lock:
            payload = json.dumps(self.rows, ensure_ascii=False)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                os.replace(tmp, self.path)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise

    def clear(self) -> None:
        with self._lock:
            self.rows = []
        self.save()


def studied_today(log_rows: Sequence[dict], today: date) -> Tuple[int, int]:
    """``(reviews today, new cards started today)`` - the daily limits are applied against these."""
    day = today.isoformat()
    todays = [r for r in log_rows if r.get("d") == day]
    return len(todays), sum(1 for r in todays if r.get("n"))


@dataclass
class Stats:
    total_cards: int
    new_cards: int
    due_today: int
    due_tomorrow: int
    learned: int                        # reps >= 1
    mature: int                         # interval >= 21 days
    reviews_30d: int
    retention_30d: Optional[float]      # share of reviews graded hard/good/easy; None without data
    streak: int
    studied_today: int
    by_context: Dict[str, Dict[str, float]]
    forecast: List[int]                 # cards due on each of the next 14 days (index 0 = today, incl. overdue)
    daily: List[Tuple[str, int]]        # (date, reviews) for the last 14 days


def compute_stats(entries: Iterable[Tuple[str, dict]], log_rows: Sequence[dict], today: date,
                  target: str = "") -> Stats:
    cards, _infos = cards_from_entries(entries, target)
    total = len(cards)
    new = sum(c.state.is_new for c in cards)
    due_today = sum(c.state.is_due(today) for c in cards)
    tomorrow = today + timedelta(days=1)
    due_tomorrow = sum(1 for c in cards if c.state.due == tomorrow)
    learned = sum(1 for c in cards if c.state.reps >= 1)
    mature = sum(1 for c in cards if c.state.interval >= 21)
    cutoff = (today - timedelta(days=29)).isoformat()
    recent = [r for r in log_rows if r["d"] >= cutoff and r["d"] <= today.isoformat()]
    passed = sum(1 for r in recent if r["g"] != "again")
    retention = passed / len(recent) if recent else None
    per_ctx: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    for r in recent:
        bucket = per_ctx[r.get("c") or "global"]
        bucket[0] += 1
        bucket[1] += r["g"] != "again"
    by_context = {c: {"reviews": float(n), "retention": (ok / n if n else 0.0)} for c, (n, ok) in per_ctx.items()}
    days = {r["d"] for r in log_rows}
    streak, day = 0, today
    if today.isoformat() not in days:                    # the streak is alive until midnight of the next day
        day = today - timedelta(days=1)
    while day.isoformat() in days:
        streak += 1
        day -= timedelta(days=1)
    forecast = [0] * 14
    for c in cards:
        if c.state.due is None:
            continue
        offset = max(0, (c.state.due - today).days)
        if offset < 14:
            forecast[offset] += 1
    counts: Dict[str, int] = defaultdict(int)
    for r in log_rows:
        counts[r["d"]] += 1
    daily = [((today - timedelta(days=13 - i)).isoformat(), counts.get((today - timedelta(days=13 - i)).isoformat(), 0))
             for i in range(14)]
    return Stats(total, new, due_today, due_tomorrow, learned, mature, len(recent), retention, streak,
                 counts.get(today.isoformat(), 0), by_context, forecast, daily)


# ------------------------------------------------------------------------- quiz
@dataclass(frozen=True)
class QuizQuestion:
    entry_id: str
    prompt: str
    options: Tuple[str, ...]
    correct_index: int
    direction: str              # "to_translation" | "to_term"


def make_quiz(entries: Sequence[Tuple[str, dict]], target: str, count: int = 10, *,
              rng: Optional[random.Random] = None, direction: str = "to_translation",
              options: int = 4, context: Optional[str] = None) -> List[QuizQuestion]:
    """Multiple choice with distractors from the same context first, then from anywhere. Needs >= 2 usable entries."""
    rng = rng or random.Random()
    cards, infos = cards_from_entries(entries, target)
    if context:
        cards = [c for c in cards if c.context == context] or cards
    if len(cards) < 2:
        return []
    answer_key = "translation" if direction == "to_translation" else "term"
    prompt_key = "term" if direction == "to_translation" else "translation"
    all_cards, _ = cards_from_entries(entries, target)
    rng.shuffle(cards)
    questions: List[QuizQuestion] = []
    for card in cards[:count]:
        info = infos[card.entry_id]
        correct = info[answer_key]
        same = [infos[c.entry_id][answer_key] for c in all_cards if c.context == card.context and c.entry_id != card.entry_id]
        other = [infos[c.entry_id][answer_key] for c in all_cards if c.context != card.context and c.entry_id != card.entry_id]
        rng.shuffle(same)
        rng.shuffle(other)
        distractors: List[str] = []
        for text in same + other:
            if text.casefold() != correct.casefold() and text not in distractors:
                distractors.append(text)
            if len(distractors) >= options - 1:
                break
        if not distractors:
            continue
        choices = distractors + [correct]
        rng.shuffle(choices)
        questions.append(QuizQuestion(card.entry_id, info[prompt_key], tuple(choices), choices.index(correct), direction))
    return questions
