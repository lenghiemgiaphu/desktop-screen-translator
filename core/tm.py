"""Translation memory: answers repeated UI strings without calling an engine (Qt-free, stdlib only).

What is stored: ``source template -> target template`` (placeholders instead of numbers / file names, see
:mod:`core.placeholders`), the target language, the domain class, the engine that produced it and a *status*:

* ``machine`` - learned from an engine answer;
* ``verified`` - confirmed by the user (kept above machine rows);
* ``user`` - a correction the user typed (always wins).

Values (the concrete numbers, names, paths) are never stored: a stored row holds a template such as
``{0} files changed``, which makes the file less sensitive than a history of captured text. Persistence is a setting
(``tm_persist``); with it off the store lives in memory only and vanishes with the process.

Safety: SQLite in WAL mode, one lock around the connection, at most :data:`MAX_ROWS` rows (least used are evicted),
and an unreadable / corrupt file is moved aside (``tm.sqlite.corrupt``) and replaced by an empty store - it is never
deleted and never crashes the app.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional, Union

from . import placeholders as ph

log = logging.getLogger(__name__)

MAX_ROWS = 50_000
EVICT_FRACTION = 0.05           # when the cap is hit, drop this share of the least-used rows at once
STATUS_RANK = {"machine": 0, "verified": 1, "user": 2}
RULES_VERSION = 1               # stored as PRAGMA user_version; raise it when machine templates must be learned again
FLUSH_EVERY = 25                # buffered "uses" counters are written after this many hits

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tm (
    key TEXT PRIMARY KEY, src TEXT NOT NULL, tgt TEXT NOT NULL, kinds TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL, domain TEXT NOT NULL, engine TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'machine',
    uses INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, last_used REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS tm_use ON tm (uses, last_used);
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value INTEGER NOT NULL DEFAULT 0);
"""


@dataclass(frozen=True)
class TmHit:
    text: str                  # the target with the values restored
    engine: str
    status: str


def make_key(parsed: ph.Parsed, lang: str, domain: str) -> str:
    """Hash of (template, slot kinds, number classes, target language, domain class)."""
    raw = "\x1f".join((parsed.template, ",".join(parsed.kinds), ph.plural_key(lang, parsed), (lang or "").lower(),
                       domain or "general"))
    return hashlib.sha1(raw.encode("utf-8"), usedforsecurity=False).hexdigest()


class TranslationMemory:
    """``path=None`` keeps everything in memory (``tm_persist`` off)."""

    def __init__(self, path: Optional[Union[str, Path]] = None, *, max_rows: int = MAX_ROWS,
                 clock: Callable[[], float] = time.time):
        self.path = Path(path) if path else None
        self.max_rows = max(10, int(max_rows))
        self.clock = clock
        self._lock = threading.RLock()
        self._pending: Dict[str, int] = {}
        self._pending_hits = 0
        self.recovered = False                      # True when a corrupt file was moved aside at start
        self._conn = self._open()

    # ----------------------------------------------------------------------------- connection
    def _connect(self) -> sqlite3.Connection:
        target = str(self.path) if self.path else ":memory:"
        conn = sqlite3.connect(target, check_same_thread=False, timeout=5.0)
        try:
            if self.path:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(_SCHEMA)
            conn.execute("SELECT COUNT(*) FROM tm").fetchone()          # raises DatabaseError on a damaged file
            if conn.execute("PRAGMA user_version").fetchone()[0] < RULES_VERSION:
                # Up to 4.0.2 a template learned from 0 or 1 answered every number. Machine templates are learned again
                # from the engine; plain lines and everything the user verified or typed stay.
                conn.execute("DELETE FROM tm WHERE kinds <> '' AND status = 'machine'")
                conn.execute(f"PRAGMA user_version = {RULES_VERSION}")
            conn.commit()
        except Exception:
            # Release the file handle before the caller tries to move the damaged file aside: on Windows an open
            # handle makes os.replace() fail with WinError 32 and the recovery would never happen.
            conn.close()
            raise
        return conn

    def _open(self) -> sqlite3.Connection:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            return self._connect()
        except sqlite3.DatabaseError:
            if not self.path:
                raise
            log.warning("translation memory is unreadable; moving it aside and starting empty")
            aside = self.path.with_name(self.path.name + ".corrupt")
            try:
                for suffix in ("", "-wal", "-shm"):
                    src = Path(str(self.path) + suffix)
                    if src.exists():
                        os.replace(src, Path(str(aside) + suffix))
            except OSError:
                log.warning("could not move the damaged translation memory aside", exc_info=True)
            self.recovered = True
            return self._connect()

    def close(self) -> None:
        with self._lock:
            self.flush()
            try:
                self._conn.close()
            except sqlite3.Error:
                pass

    # ------------------------------------------------------------------------------- queries
    def __len__(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM tm").fetchone()[0])

    def lookup(self, text: str, lang: str, domain: str) -> Optional[TmHit]:
        """Translation of ``text`` from memory, with the line's own values put back, or ``None``."""
        if not ph.templatable(text):
            return None
        parsed = ph.parse(text)
        key = make_key(parsed, lang, domain)
        with self._lock:
            row = self._conn.execute("SELECT tgt, engine, status FROM tm WHERE key=?", (key,)).fetchone()
            if row is None:
                return None
            target, engine, status = row
            restored = ph.restore(target, parsed.values) if parsed.has_slots else target
            if restored is None:
                return None
            self._pending[key] = self._pending.get(key, 0) + 1
            self._pending_hits += 1
            if self._pending_hits >= FLUSH_EVERY:
                self.flush()
        return TmHit(restored, engine, status)

    def learn(self, text: str, translated: str, lang: str, domain: str, engine: str = "",
              status: str = "machine") -> bool:
        """Remember ``text -> translated``. Returns whether a row was written.

        A line with slots is stored only when the alignment is unambiguous (:func:`core.placeholders.align`); a plain
        line is stored as it is. A machine answer never overwrites a verified / user row.
        """
        if status not in STATUS_RANK or not translated or not ph.templatable(text):
            return False
        parsed = ph.parse(text)
        if parsed.has_slots:
            target = ph.align(parsed, translated)
            if target is None:
                return False
        else:
            target = translated.strip()
            if not target or "{" in target or "}" in target:
                return False
        key = make_key(parsed, lang, domain)
        now = self.clock()
        with self._lock:
            old = self._conn.execute("SELECT status FROM tm WHERE key=?", (key,)).fetchone()
            if old is not None and STATUS_RANK.get(old[0], 0) > STATUS_RANK[status]:
                return False
            self._conn.execute(
                "INSERT INTO tm (key, src, tgt, kinds, lang, domain, engine, status, uses, created, last_used) "
                "VALUES (?,?,?,?,?,?,?,?,0,?,?) ON CONFLICT(key) DO UPDATE SET tgt=excluded.tgt, engine=excluded.engine, "
                "status=excluded.status, last_used=excluded.last_used",
                (key, parsed.template, target, ",".join(parsed.kinds), (lang or "").lower(), domain or "general",
                 engine or "", status, now, now))
            self._evict_if_needed()
            self._conn.commit()
        return True

    def forget(self, text: str, lang: str, domain: str) -> bool:
        parsed = ph.parse(text)
        with self._lock:
            cur = self._conn.execute("DELETE FROM tm WHERE key=?", (make_key(parsed, lang, domain),))
            self._conn.commit()
            return cur.rowcount > 0

    def clear(self) -> None:
        with self._lock:
            self._pending.clear()
            self._pending_hits = 0
            self._conn.execute("DELETE FROM tm")
            self._conn.execute("DELETE FROM meta")
            self._conn.commit()

    # -------------------------------------------------------------------------- maintenance
    def _evict_if_needed(self) -> None:
        count = self._conn.execute("SELECT COUNT(*) FROM tm").fetchone()[0]
        if count <= self.max_rows:
            return
        drop = max(1, int(self.max_rows * EVICT_FRACTION)) + (count - self.max_rows)
        self._conn.execute(
            "DELETE FROM tm WHERE key IN (SELECT key FROM tm ORDER BY "
            "CASE status WHEN 'user' THEN 2 WHEN 'verified' THEN 1 ELSE 0 END ASC, uses ASC, last_used ASC LIMIT ?)",
            (drop,))

    def flush(self) -> None:
        """Write the buffered ``uses`` counters (lookups stay free of disk writes until this runs)."""
        with self._lock:
            if not self._pending:
                return
            now = self.clock()
            self._conn.executemany("UPDATE tm SET uses = uses + ?, last_used = ? WHERE key = ?",
                                   [(n, now, key) for key, n in self._pending.items()])
            self._conn.commit()
            self._pending.clear()
            self._pending_hits = 0

    # ------------------------------------------------------------------------------ counters
    def count_answer(self, lines: int, requests_saved: int) -> None:
        """Local statistic shown in Settings ("Memory answered N lines (saved ~M requests)"). Never sent anywhere."""
        with self._lock:
            for name, delta in (("answered", lines), ("saved_requests", requests_saved)):
                if delta:
                    self._conn.execute("INSERT INTO meta (name, value) VALUES (?, ?) ON CONFLICT(name) DO UPDATE "
                                       "SET value = value + excluded.value", (name, int(delta)))
            self._conn.commit()

    def stats(self) -> Dict[str, int]:
        with self._lock:
            meta = dict(self._conn.execute("SELECT name, value FROM meta").fetchall())
            return {"rows": len(self), "answered": int(meta.get("answered", 0)),
                    "saved_requests": int(meta.get("saved_requests", 0))}
