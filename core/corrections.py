"""Corrections and OCR-fix memory (Qt-free, local only).

Two things the user can do from a result card, and what the app learns from them:

* **Edit translation.** The correction goes into the translation memory as a ``user`` row at once. When the SAME
  correction of the same source in the same domain is made a SECOND time, the UI shows a non-modal suggestion
  "You corrected this twice. Always use it in <domain>?" (Save / Not now / Never for this term). Corrections that
  differ every time never trigger it.
* **Edit recognised text.** The misread string is remembered (``"Sav e"`` -> ``"Save"``) and applied before lookup on
  later scans, flagged "auto-corrected" with an undo action. Only EXACT normalised strings of at least
  :data:`MIN_OCR_FIX_LEN` characters are replaced: never fuzzy, never a substring, so a fix can never damage a
  longer line.

Storage: ``corrections.json`` (atomic write, corrupt file moved aside). Counters are keyed by a hash of the
normalised source, not by the text. Nothing here is ever sent anywhere; "Clear corrections" in Settings > Privacy
empties it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from . import jsonsafe
from .text_utils import collapse_ws, nfkc

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MIN_OCR_FIX_LEN = 4
MAX_RECORDS = 2000
MAX_OCR_FIXES = 500
MAX_TEXT = 300


def norm(text: str) -> str:
    """Normal form used for every comparison here: NFKC, collapsed white space, case-folded."""
    return collapse_ws(nfkc(text or "")).strip().casefold()


def _key(source: str, domain: str, lang: str) -> str:
    raw = "\x1f".join((norm(source), (domain or "general").lower(), (lang or "").lower()))
    return hashlib.sha1(raw.encode("utf-8"), usedforsecurity=False).hexdigest()


@dataclass(frozen=True)
class FixOutcome:
    # A NamedTuple cannot have a field called "count": it shadows tuple.count (mypy: assignment).
    action: str        # "counted" (first time / a different correction) | "suggest" (second time) | "never" | "ignored"
    count: int


class Corrections:
    def __init__(self, path: Optional[Path] = None, clock: Callable[[], float] = time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self._lock = threading.RLock()
        self.recovered = False
        self._records: Dict[str, dict] = {}
        self._never: List[str] = []
        self._ocr: Dict[str, dict] = {}                      # norm(misread) -> {"misread", "fixed", "last"}
        self._load()

    # --------------------------------------------------------------------------- persistence
    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = jsonsafe.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not an object")
            records = data.get("records", {})
            never = data.get("never", [])
            ocr = data.get("ocr_fixes", {})
            if not (isinstance(records, dict) and isinstance(never, list) and isinstance(ocr, dict)):
                raise ValueError("bad sections")
            self._records = {str(k): v for k, v in records.items() if isinstance(v, dict)}
            self._never = [str(k) for k in never][:MAX_RECORDS]
            self._ocr = {str(k): v for k, v in ocr.items() if isinstance(v, dict) and v.get("misread") and v.get("fixed")}
        except (OSError, ValueError):
            log.warning("corrections file is unreadable; moving it aside and starting empty")
            try:
                os.replace(self.path, self.path.with_name(self.path.name + ".corrupt"))
            except OSError:
                pass
            self.recovered = True

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        doc = {"version": SCHEMA_VERSION, "records": self._records, "never": self._never, "ocr_fixes": self._ocr}
        fd, tmp = tempfile.mkstemp(prefix=".corrections-", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def clear(self) -> None:
        with self._lock:
            self._records, self._never, self._ocr = {}, [], {}
            self._save()

    # ------------------------------------------------------------------- translation fixes
    def record_translation_fix(self, source: str, corrected: str, domain: str, lang: str) -> FixOutcome:
        """Register a correction. ``suggest`` means: the same correction has now been made twice."""
        corrected = (corrected or "").strip()[:MAX_TEXT]
        if not norm(source) or not corrected:
            return FixOutcome("ignored", 0)
        key = _key(source, domain, lang)
        with self._lock:
            if key in self._never:
                return FixOutcome("never", 0)
            old = self._records.get(key)
            if old and norm(str(old.get("text", ""))) == norm(corrected):
                old["count"] = int(old.get("count", 1)) + 1
                old["last"] = self.clock()
                count = old["count"]
            else:
                self._records[key] = {"text": corrected, "count": 1, "last": self.clock()}   # a different fix restarts
                count = 1
            if len(self._records) > MAX_RECORDS:
                oldest = sorted(self._records, key=lambda k: self._records[k].get("last", 0))[:len(self._records) - MAX_RECORDS]
                for k in oldest:
                    del self._records[k]
            self._save()
            return FixOutcome("suggest" if count == 2 else "counted", count)

    def never_suggest(self, source: str, domain: str, lang: str) -> None:
        with self._lock:
            key = _key(source, domain, lang)
            if key not in self._never:
                self._never.append(key)
            self._records.pop(key, None)
            self._save()

    def accepted(self, source: str, domain: str, lang: str) -> None:
        """The user pressed "Always use this": the record has done its job."""
        with self._lock:
            self._records.pop(_key(source, domain, lang), None)
            self._save()

    def is_never(self, source: str, domain: str, lang: str) -> bool:
        with self._lock:
            return _key(source, domain, lang) in self._never

    def pending(self, source: str, domain: str, lang: str) -> Optional[Tuple[str, int]]:
        """``(corrected text, count)`` remembered for this source, if any."""
        with self._lock:
            rec = self._records.get(_key(source, domain, lang))
            return (str(rec["text"]), int(rec.get("count", 1))) if rec else None

    # --------------------------------------------------------------------------- OCR fixes
    def record_ocr_fix(self, misread: str, fixed: str) -> bool:
        """Remember ``misread -> fixed`` (exact normalised string, >= 4 characters, and really different)."""
        misread, fixed = (misread or "").strip()[:MAX_TEXT], (fixed or "").strip()[:MAX_TEXT]
        key = norm(misread)
        if len(key) < MIN_OCR_FIX_LEN or not fixed or norm(fixed) == key:
            return False
        with self._lock:
            self._ocr[key] = {"misread": misread, "fixed": fixed, "last": self.clock()}
            if len(self._ocr) > MAX_OCR_FIXES:
                oldest = sorted(self._ocr, key=lambda k: self._ocr[k].get("last", 0))[:len(self._ocr) - MAX_OCR_FIXES]
                for k in oldest:
                    del self._ocr[k]
            self._save()
        return True

    def apply_ocr_fixes(self, lines: List[str]) -> List[Tuple[str, Optional[str]]]:
        """``[(line to use, original or None)]``: ``original`` is set when the line was auto-corrected (for the
        marker and the undo action). A line is replaced only when its whole normalised text equals a stored misread."""
        out: List[Tuple[str, Optional[str]]] = []
        with self._lock:
            for line in lines:
                fix = self._ocr.get(norm(line)) if len(norm(line)) >= MIN_OCR_FIX_LEN else None
                out.append((fix["fixed"], line) if fix else (line, None))
        return out

    def undo_ocr_fix(self, misread: str) -> bool:
        """Delete the fix that corrected ``misread`` (the "undo" action next to the marker)."""
        with self._lock:
            removed = self._ocr.pop(norm(misread), None) is not None
            if removed:
                self._save()
            return removed

    def list_ocr_fixes(self) -> List[Tuple[str, str]]:
        with self._lock:
            return [(v["misread"], v["fixed"]) for v in sorted(self._ocr.values(), key=lambda v: -v.get("last", 0))]

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {"corrections": len(self._records), "never": len(self._never), "ocr_fixes": len(self._ocr)}
