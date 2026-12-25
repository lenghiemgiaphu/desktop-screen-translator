"""What the History window shows: records grouped by day and filtered by a search (Qt-free).

``history.json`` can be edited or damaged by hand, so nothing here trusts the shape of a record.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List, Optional, Sequence, Tuple

from .history import parse_history_time
from .text_search import matches


@dataclass(frozen=True)
class HistoryLine:
    source: str
    translation: str
    pinyin: str = ""
    badge: str = ""


@dataclass(frozen=True)
class HistoryEntry:
    """One capture. ``record`` is the stored dict itself: it is what the store is asked to delete."""
    record: Dict[str, object]
    when: Optional[datetime]
    target_lang: str
    app: str
    lines: Tuple[HistoryLine, ...]          # the lines that match the search

    @property
    def day(self) -> Optional[date]:
        return self.when.date() if self.when else None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _lines(record: Dict[str, object]) -> List[HistoryLine]:
    items = record.get("items")
    if not isinstance(items, list):
        return []
    found = [HistoryLine(_text(i.get("raw")), _text(i.get("translated")), _text(i.get("pinyin")), _text(i.get("source")))
             for i in items if isinstance(i, dict)]
    return [line for line in found if line.source or line.translation]


def build_entries(records: Sequence[object], search: str = "", target_lang: str = "",
                  today: Optional[datetime] = None) -> List[HistoryEntry]:
    """Newest first, as stored. A search that names the application keeps all lines of the capture."""
    out: List[HistoryEntry] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        lang, app = _text(record.get("target_lang")), _text(record.get("context"))
        if target_lang and lang != target_lang:
            continue
        lines = _lines(record)
        if not (search.strip() and matches(search, app)):
            lines = [line for line in lines if matches(search, line.source, line.translation, line.pinyin)]
        if lines:
            out.append(HistoryEntry(record, parse_history_time(_text(record.get("time")), today), lang, app, tuple(lines)))
    return out


def target_languages(records: Sequence[object]) -> List[str]:
    return sorted({_text(r.get("target_lang")) for r in records if isinstance(r, dict)} - {""})


def group_by_day(entries: Sequence[HistoryEntry]) -> List[Tuple[Optional[date], List[HistoryEntry]]]:
    """Consecutive entries of the same day together; the order of the store is kept."""
    groups: List[Tuple[Optional[date], List[HistoryEntry]]] = []
    for entry in entries:
        if not groups or groups[-1][0] != entry.day:
            groups.append((entry.day, []))
        groups[-1][1].append(entry)
    return groups
