"""Persistent translation history (last N captures) stored as JSON."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from . import jsonsafe

log = logging.getLogger(__name__)

HISTORY_TIME_FORMAT = "%Y-%m-%d %H:%M"      # v2.4: with the year
LEGACY_TIME_FORMAT = "%d/%m %H:%M"          # v2.3 and older records are still read
DUPLICATE_WINDOW_SECONDS = 60


def parse_history_time(text: str, today: Optional[datetime] = None) -> Optional[datetime]:
    """Parse a record's ``time`` in the new or the legacy format (legacy: the year is inferred)."""
    text = (text or "").strip()
    try:
        return datetime.strptime(text, HISTORY_TIME_FORMAT)
    except ValueError:
        pass
    try:
        parsed = datetime.strptime(text, LEGACY_TIME_FORMAT)
    except ValueError:
        return None
    today = today or datetime.now()
    guess = parsed.replace(year=today.year)
    return guess.replace(year=today.year - 1) if guess > today else guess


def _signature(items: List[dict]) -> list:
    return [(str(i.get("raw", "")), str(i.get("translated", ""))) for i in items if isinstance(i, dict)]


class HistoryStore:
    def __init__(self, path: os.PathLike, max_entries: int = 100):
        self.path = Path(path)
        self.max_entries = max_entries
        self._lock = threading.Lock()

    def load(self) -> List[dict]:
        if not self.path.exists():
            return []
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = jsonsafe.load(fh)
            return data if isinstance(data, list) else []
        except (OSError, ValueError) as exc:
            log.warning("Could not read history %s: %s", self.path, exc)
            return []

    def add(self, target_lang: str, items: List[dict], context: str = "",
            now: Optional[datetime] = None) -> bool:
        """Insert a record. Returns ``False`` (nothing written) when it repeats the most recent
        record (same language, same texts and translations) within 60 s: changing the domain lock
        used to write one duplicate row per change."""
        if not items:
            return False
        now = now or datetime.now()
        with self._lock:
            history = self.load()
            if history and isinstance(history[0], dict):
                latest = history[0]
                ts = latest.get("ts")
                if (isinstance(ts, (int, float)) and 0 <= now.timestamp() - ts <= DUPLICATE_WINDOW_SECONDS
                        and latest.get("target_lang") == target_lang
                        and _signature(latest.get("items") or []) == _signature(items)):
                    return False
            history.insert(0, {"time": now.strftime(HISTORY_TIME_FORMAT), "ts": int(now.timestamp()),
                               "target_lang": target_lang, "context": context, "items": items})
            self._write(history[: self.max_entries])
            return True

    def clear(self) -> bool:
        with self._lock:
            return self._write([])

    def remove(self, record: dict) -> Optional[int]:
        """Delete one record. Returns the place it had (for :meth:`put_back`), or ``None`` when nothing was deleted.
        The record is found by its content, because a capture may have been added since the caller read the list."""
        with self._lock:
            history = self.load()
            if record not in history:
                return None
            place = history.index(record)
            del history[place]
            return place if self._write(history) else None

    def put_back(self, place: int, record: dict) -> bool:
        """Undo of :meth:`remove`. Newer captures stay above it: its place is found again by its time when it has one."""
        with self._lock:
            history = self.load()
            ts = record.get("ts")
            if isinstance(ts, (int, float)):
                newer = [i for i, r in enumerate(history) if isinstance(r, dict) and isinstance(r.get("ts"), (int, float)) and r["ts"] > ts]
                place = max(place, newer[-1] + 1 if newer else 0)
            history.insert(max(0, min(place, len(history))), record)
            return self._write(history[: self.max_entries])

    def _write(self, data: list) -> bool:
        try:
            fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            return True
        except OSError as exc:
            log.warning("Could not write history %s: %s", self.path, exc)
            return False
