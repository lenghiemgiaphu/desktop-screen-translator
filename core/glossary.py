"""Context-weighted fuzzy glossary stores (``database.json`` and ``glossary.json``).

Two stores share this class, told apart by ``kind``:

* ``"database"`` -- the bundled / seed data (``database.json``). Read-mostly; edited only
  through the Database Manager. IDs are ``UI_001``...
* ``"glossary"`` -- what the user stored with *Save* (``glossary.json``). IDs are
  ``GL_0001``... and every entry carries metadata (``created``, ``origin``, ``uses``...).

Behaviour that is common to both:

* 100 % backward compatible: entries without a ``"context"`` field behave as before
  (neutral, valid everywhere) and entries without metadata keep loading as they are.
* An entry may carry ``"context": "ide"`` (or a list such as ``["browser", "ide"]``). When
  the active application's domain matches, the fuzzy score gets a **+10** boost (capped at
  100); when it conflicts, the score gets a **-10** penalty.
* A boost never creates a match on its own: an entry must reach the similarity threshold on
  text alone (``base_score >= threshold``). The boost only re-ranks candidates; the penalty
  can reject a borderline match.

The schema rules (which keys are metadata and which are languages) live **only** here:
``NON_LANGUAGE_KEYS``, :func:`entry_languages` and :func:`entry_pair`.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Sequence, Tuple, Union

from . import jsonsafe
from .context_detector import GENERAL, GLOBAL_CONTEXT, domain_adjustments
from .langguess import UNDETERMINED
from .text_utils import has_han, is_shortcut, normalize_for_match, numeric_tokens

log = logging.getLogger(__name__)

CONTEXT_BOOST = 10
CONTEXT_PENALTY = 10
DEFAULT_THRESHOLD = 80

# ----------------------------------------------------------------- store kinds
KIND_DATABASE = "database"
KIND_GLOSSARY = "glossary"
KIND_PACK = "pack"                 # read-only domain pack (core/packs.py)
STORE_KINDS = (KIND_DATABASE, KIND_GLOSSARY, KIND_PACK)
# D1: the user's Glossary is consulted before the bundled Database; on an equal score the
# earlier store wins. (Named constant so the decision can be changed in one place.)
LOOKUP_ORDER = (KIND_GLOSSARY, KIND_PACK, KIND_DATABASE)
# entry id prefix and zero-padding per store
ID_FORMAT = {KIND_DATABASE: ("UI_", 3), KIND_GLOSSARY: ("GL_", 4), KIND_PACK: ("PK_", 4)}
BACKUP_COUNT = 3                       # <file>.bak1 .. <file>.bak3

# ------------------------------------------------------------------ the schema
# Every string field of an entry that is NOT in this set (and looks like a language code) is a
# language. Adding a metadata field therefore means adding it here, nowhere else.
SRS_KEYS = frozenset({"due", "interval", "ease", "reps", "lapses", "last_review"})   # spaced-repetition state
NON_LANGUAGE_KEYS = frozenset({"pinyin", "context", "src_lang", "created", "updated", "origin",
                               "app", "note", "tags", "starred", "uses", "example", "template", "pack"}) | SRS_KEYS
_LANG_CODE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]+)?$")
_TEXT_META_KEYS = frozenset({"pinyin", "src_lang", "created", "updated", "origin", "app", "note", "example"})


def is_language_key(key) -> bool:
    """True when ``key`` is a language code (``en``, ``zh``, ``zh-CN``) and not metadata."""
    return isinstance(key, str) and key not in NON_LANGUAGE_KEYS and bool(_LANG_CODE_RE.match(key))


def entry_languages(entry) -> Dict[str, str]:
    """``{language code: text}`` of an entry, in file order; blank and non-string values dropped."""
    if not isinstance(entry, dict):
        return {}
    return {k: v.strip() for k, v in entry.items()
            if is_language_key(k) and isinstance(v, str) and v.strip()}


def entry_tag_list(entry) -> list:
    """The ``tags`` of an entry as a list (empty when missing or not a list); the items are returned as stored."""
    raw = entry.get("tags") if isinstance(entry, dict) else None
    return raw if isinstance(raw, list) else []


def normalize_tags(tags: Union[str, Sequence[str], None]) -> List[str]:
    """Clean tag list: stripped, non-empty, no case-insensitive repeats. A string is split on ``,`` / ``;``."""
    if isinstance(tags, str):
        tags = tags.replace(";", ",").split(",")
    seen: Dict[str, str] = {}
    for tag in tags or ():
        text = str(tag).strip()
        if text:
            seen.setdefault(text.casefold(), text)
    return list(seen.values())


def entry_pinyin(entry) -> str:
    value = entry.get("pinyin", "") if isinstance(entry, dict) else ""
    return value if isinstance(value, str) else ""


def entry_pair(entry, prefer_target: Optional[str] = None) -> Tuple[str, str, str, str]:
    """``(src_lang, src_text, tgt_lang, tgt_text)`` for display and export.

    The source language is the entry's ``src_lang`` when present, else the first language key
    in file order (which is how new entries are written). ``prefer_target`` selects the
    translation shown; when the entry has no explicit ``src_lang`` and its first language *is*
    the preferred target, the next language is used as the source instead. Missing parts are
    empty strings.
    """
    langs = entry_languages(entry)
    if not langs:
        return "", "", "", ""
    declared = entry.get("src_lang")
    if isinstance(declared, str) and declared in langs:
        src = declared
    else:
        src = next(iter(langs))
        if prefer_target and src == prefer_target and len(langs) > 1:
            src = next(k for k in langs if k != prefer_target)
    others = [k for k in langs if k != src]
    if prefer_target and prefer_target in others:
        tgt = prefer_target
    else:
        tgt = others[0] if others else ""
    return src, langs[src], tgt, langs.get(tgt, "")


def entry_pairs(entry) -> List[Tuple[str, str, str, str]]:
    """Every ``(src_lang, src_text, tgt_lang, tgt_text)`` of an entry (source = :func:`entry_pair`'s)."""
    langs = entry_languages(entry)
    src, src_text, _t, _tt = entry_pair(entry)
    return [(src, src_text, tgt, text) for tgt, text in langs.items() if tgt != src] if src else []


# ------------------------------------------------------------------- contexts
def parse_contexts(raw) -> FrozenSet[str]:
    """Normalise an entry's ``context`` value. Empty set means *global*."""
    if raw is None:
        return frozenset()
    values = [raw] if isinstance(raw, str) else list(raw)
    cleaned = {str(v).strip().lower() for v in values if str(v).strip()}
    if not cleaned or cleaned & {GLOBAL_CONTEXT, GENERAL}:
        return frozenset()
    return frozenset(cleaned)


def context_value(raw) -> Union[str, List[str]]:
    """The value stored in ``"context"``: a lower-case string, a list, or ``"global"``."""
    if raw is None:
        return GLOBAL_CONTEXT
    if isinstance(raw, str):
        return raw.strip().lower() or GLOBAL_CONTEXT
    cleaned: List[str] = []
    for item in raw:
        value = str(item).strip().lower()
        if value and value not in cleaned:
            cleaned.append(value)
    if not cleaned or set(cleaned) & {GLOBAL_CONTEXT, GENERAL}:
        return GLOBAL_CONTEXT
    return cleaned


def context_adjustment(entry_contexts: FrozenSet[str], active_domain: Optional[str]) -> int:
    """+10 when the entry targets the active domain, -10 when it targets others."""
    if not entry_contexts or not active_domain or active_domain == GENERAL:
        return 0
    boost, penalty = domain_adjustments(active_domain)
    return boost if active_domain in entry_contexts else -penalty


def dedupe_key(source_lang: str, text: str, target_lang: str, context=GLOBAL_CONTEXT) -> tuple:
    """D4: de-duplication key ``(source_lang, normalised source text, target_lang, context set)``."""
    return (source_lang, normalize_for_match(text), target_lang, parse_contexts(context))


# ------------------------------------------------------------------ similarity
def indel_ratio(a: str, b: str) -> int:
    """Pure-Python equivalent of ``fuzz.ratio`` (0-100, indel-distance based)."""
    if a == b:
        return 100
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0
    prev = [0] * (lb + 1)
    for ca in a:
        cur = [0]
        for j, cb in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if ca == cb else max(prev[j], cur[j - 1]))
        prev = cur
    lcs = prev[-1]
    return int(round(100.0 * 2 * lcs / (la + lb)))


try:  # prefer the fast C implementation when installed (thefuzz depends on it)
    from rapidfuzz import fuzz as _rf_fuzz

    def ratio(a: str, b: str) -> int:
        return int(round(_rf_fuzz.ratio(a, b)))
except ImportError:  # pragma: no cover - depends on the environment
    try:
        from thefuzz import fuzz as _tf_fuzz

        def ratio(a: str, b: str) -> int:
            return int(_tf_fuzz.ratio(a, b))
    except ImportError:
        ratio = indel_ratio


# --------------------------------------------------------------------- results
@dataclass(frozen=True)
class GlossaryMatch:
    translated: str
    score: int                 # after context adjustment (what the UI shows)
    base_score: int            # pure text similarity
    pinyin: str = ""
    entry_id: str = ""
    contexts: FrozenSet[str] = frozenset()
    context_matched: bool = False
    matched_term: str = ""
    origin: str = KIND_DATABASE    # which store the match came from ("glossary" | "database")
    matched_lang: str = ""         # language of the entry's text that matched (= source language)

    @property
    def context_label(self) -> str:
        """Short tag shown in the badge, e.g. ``IDE``; empty for global entries."""
        if not self.contexts:
            return ""
        from .context_detector import DOMAIN_LABELS
        first = sorted(self.contexts)[0]
        return DOMAIN_LABELS.get(first, first.upper())

    @property
    def origin_label(self) -> str:
        return {KIND_GLOSSARY: "Glossary", KIND_PACK: "Pack"}.get(self.origin, "Local DB")

    def as_tuple(self) -> Tuple[str, str, str, int]:
        """``(translated_text, source_badge, pinyin, confidence_score)``."""
        tail = f" \u2022 {self.context_label})" if self.context_matched else ")"
        return self.translated, f"{self.origin_label} ({self.score}%{tail}", self.pinyin, self.score


class SaveOutcome(NamedTuple):
    """Result of :meth:`Glossary.save_translation` (unpacks like ``(entry_id, action)``).

    ``action`` is ``"added"`` (new entry), ``"updated"`` (an existing entry gained a target
    language, a new note or new tags), ``"overwritten"`` (an existing translation was replaced) or ``"skipped"``
    (it was already stored and was kept).
    """
    entry_id: str
    action: str


@dataclass
class _Term:
    norm: str
    lang: str
    entry_id: str
    translations: Dict[str, str]
    pinyin: str
    contexts: FrozenSet[str]
    nums: Tuple[str, ...] = ()           # the numbers of the term (digit guard); ignored for template entries
    template: bool = False


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


# ----------------------------------------------------------------------- store
class Glossary:
    def __init__(self, path: Optional[os.PathLike] = None, threshold: int = DEFAULT_THRESHOLD,
                 data: Optional[dict] = None, kind: str = KIND_DATABASE):
        if kind not in STORE_KINDS:
            raise ValueError(f"kind must be one of {STORE_KINDS}, not {kind!r}")
        self.kind = kind
        self.path = Path(path) if path else None
        self.threshold = threshold
        self.pack_id: Optional[str] = None          # set by PackManager for stores built from an installed pack
        self.pack_name: Optional[str] = None
        self._lock = threading.RLock()
        self._raw: Dict[str, dict] = {}
        self._terms: List[_Term] = []
        # (terms, {numbers: {length: [positions]}}, [template positions]): replaced as ONE tuple on rebuild so a
        # lookup never mixes an old term list with a new index.
        self._snap: Tuple[List[_Term], Dict[Tuple[str, ...], Dict[int, List[int]]], List[int]] = ([], {}, [])
        self._mtime: Optional[float] = None
        self._changed = False
        self._listeners: List[Callable[[], None]] = []
        # "ok" | "unreadable" (transient I/O error) | "corrupt" (not valid JSON). Anything but
        # "ok" means the in-memory copy is NOT known to contain what is on disk, so save()
        # must not blindly overwrite the file.
        self._load_state = "ok"
        if data is not None:
            self._raw = dict(data)
            self._rebuild()
        else:
            self.reload()

    # ------------------------------------------------------------------ io
    def reload(self) -> None:
        """Re-read the JSON file. A missing file is an empty store (and is *not* created here).

        The whole read-then-swap runs under the (re-entrant) lock. Without it a
        ``save_translation`` from another thread could slip in between the file read and the
        swap, and the stale copy would later overwrite the new entry on disk (lost update).
        """
        with self._lock:
            raw: Dict[str, dict] = {}
            mtime = None
            if self.path and self.path.exists():
                try:
                    mtime = self.path.stat().st_mtime
                    with open(self.path, "r", encoding="utf-8") as fh:
                        loaded = jsonsafe.load(fh)
                except OSError as exc:
                    # A transient read failure (file locked by AV, mid-write) must NOT wipe the
                    # in-memory entries: the next save() would otherwise persist an empty file.
                    log.warning("Could not read %s: %s (keeping in-memory copy)", self.path, exc)
                    if not self._raw:
                        self._load_state = "unreadable"
                    return
                except ValueError as exc:
                    log.warning("Could not parse %s: %s (keeping in-memory copy)", self.path, exc)
                    if not self._raw:
                        self._load_state = "corrupt"
                    return
                if not isinstance(loaded, dict):
                    log.warning("%s must contain a JSON object; keeping the in-memory copy", self.path)
                    self._mtime = mtime
                    if not self._raw:
                        self._load_state = "corrupt"
                    return
                raw = loaded
            self._raw = raw
            self._mtime = mtime
            self._load_state = "ok"
            self._rebuild()

    def refresh_if_changed(self) -> bool:
        """Reload when the file changed on disk (lets users edit it while running)."""
        if not self.path:
            return False
        try:
            mtime = self.path.stat().st_mtime if self.path.exists() else None
        except OSError:
            return False
        if mtime != self._mtime:
            self.reload()
            self._notify()
            return True
        return False

    # ------------------------------------------------------------- listeners
    def add_listener(self, callback: Callable[[], None]) -> None:
        """Call ``callback()`` after every successful save / update / delete / reload.

        The callback may run on any thread (the translation worker saves too): a GUI must
        bridge it to its own thread with a signal. Exceptions in a callback are logged only.
        """
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def _notify(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:  # noqa: BLE001 - a broken listener must never break saving
                log.exception("glossary listener failed")

    def _bak(self, n: int) -> Path:
        path = self.path
        if path is None:
            raise ValueError("a glossary without a file has no backups")
        return path.with_name(f"{path.name}.bak{n}")

    def _rotate_backups(self) -> None:
        """Keep the last ``BACKUP_COUNT`` versions as ``<file>.bak1`` (newest) .. ``.bak3``."""
        if not self.path or not self.path.exists():
            return
        try:
            for n in range(BACKUP_COUNT, 1, -1):
                if self._bak(n - 1).exists():
                    os.replace(self._bak(n - 1), self._bak(n))
            shutil.copy2(self.path, self._bak(1))
        except OSError as exc:         # a failed backup must never block saving the entry
            log.warning("could not rotate backups of %s: %s", self.path, exc)

    def save(self, backup: bool = True) -> None:
        """Atomically write the store (temp file + ``os.replace``) under the lock.

        The file and its folder are created on the first successful save, never at startup.
        """
        if not self.path:
            return
        with self._lock:
            if self._load_state == "unreadable":
                self.reload()
            if self._load_state == "unreadable":
                raise OSError(f"{self.path.name} could not be read; not overwriting it")
            if self._load_state == "corrupt":
                aside = self.path.with_name(self.path.name + ".corrupt")
                try:
                    os.replace(self.path, aside)       # keep the unreadable file, never destroy it
                    log.warning("moved unreadable %s to %s", self.path.name, aside.name)
                except OSError as exc:
                    raise OSError(f"{self.path.name} is not valid JSON and could not be moved aside: {exc}")
                self._load_state = "ok"
            payload = json.dumps(self._raw, ensure_ascii=False, indent=2)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                if backup:
                    self._rotate_backups()
                os.replace(tmp, self.path)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
            self._mtime = self.path.stat().st_mtime

    def _transaction(self, mutate: Callable[[], object]):
        """Run ``mutate`` and persist when it changed something.

        If saving fails the in-memory change is rolled back, so a card that says "Not saved"
        really is not in the store; if nothing changed (an idempotent Save) the file is not
        rewritten and the backups are not rotated.
        """
        with self._lock:
            snapshot = copy.deepcopy(self._raw)
            self._changed = False
            try:
                result = mutate()
                changed = self._changed
                if changed:
                    self._rebuild()
                    self.save()
            except Exception:
                self._raw = snapshot
                self._rebuild()
                raise
        if changed:
            self._notify()
        return result

    def _rebuild(self) -> None:
        terms: List[_Term] = []
        for entry_id, entry in self._raw.items():
            if not isinstance(entry, dict):
                continue
            translations = entry_languages(entry)
            pinyin = entry_pinyin(entry)
            contexts = parse_contexts(entry.get("context"))
            for lang, text in translations.items():
                norm = normalize_for_match(text)
                if norm:
                    terms.append(_Term(norm, lang, str(entry_id), translations, pinyin, contexts,
                                       numeric_tokens(norm), entry.get("template") is True))
        index: Dict[Tuple[str, ...], Dict[int, List[int]]] = {}
        template_positions: List[int] = []
        for position, term in enumerate(terms):
            if term.template:
                template_positions.append(position)
            else:
                index.setdefault(term.nums, {}).setdefault(len(term.norm), []).append(position)
        self._terms = terms
        self._snap = (terms, index, template_positions)

    def __len__(self) -> int:
        return len(self._raw)

    def entries(self) -> List[Tuple[str, dict]]:
        """Return ``(entry_id, entry)`` pairs in stable insertion order."""
        with self._lock:
            return list(self._raw.items())

    # ------------------------------------------------------------------ CRUD
    def list_entries(self) -> List[Tuple[str, dict]]:
        """Return a snapshot list of ``(entry_id, entry_dict)`` pairs.

        Thread-safe: acquires the internal lock and returns a shallow copy
        of each entry dict so callers can iterate without holding the lock.
        """
        with self._lock:
            return [(eid, dict(entry)) for eid, entry in self._raw.items() if isinstance(entry, dict)]

    def get_entry(self, entry_id: str) -> Optional[dict]:
        with self._lock:
            entry = self._raw.get(entry_id)
            return dict(entry) if isinstance(entry, dict) else None

    def update_entry(self, entry_id: str, **fields) -> bool:
        """Update fields of an existing entry. Returns True if the entry existed.

        * a language code (``en="..."``) sets that translation; an empty string removes it
          when at least two languages remain;
        * ``pinyin`` / ``note`` / ``src_lang`` / ``app`` ... accept a string, and an **empty
          string clears the field**;
        * ``context`` accepts a string or a list (``["browser", "ide"]``); empty / ``"global"``
          makes the entry global;
        * ``starred`` (bool), ``uses`` (int) and ``tags`` (list of str) are typed;
        * anything else (unknown keys, wrong types) is ignored.

        Thread-safe and atomically persisted; the in-memory entry is rolled back if the save
        fails.
        """
        if not entry_id:
            return False
        with self._lock:
            entry = self._raw.get(entry_id)
            if not isinstance(entry, dict):
                return False

            def mutate() -> None:
                changed = False
                content_changed = False
                for key, value in fields.items():
                    did = self._apply_field(entry, key, value)
                    changed = did or changed
                    content_changed = (did and key not in SRS_KEYS) or content_changed
                if changed:
                    # study progress alone must not look like an edit (it would churn sync / "recently edited")
                    if self.kind == KIND_GLOSSARY and "updated" not in fields and content_changed:
                        entry["updated"] = _now()
                    self._changed = True
            self._transaction(mutate)
            return True

    @staticmethod
    def _apply_field(entry: dict, key: str, value) -> bool:
        """Apply one ``update_entry`` field; True when the entry changed."""
        if key == "context":
            if value is None:
                return False
            new = context_value(value)
            if parse_contexts(entry.get("context")) == parse_contexts(new) and "context" in entry:
                return False                              # same meaning: leave the entry untouched
            entry["context"] = new
            return True
        if key in _TEXT_META_KEYS:
            if not isinstance(value, str):
                return False
            value = value.strip()
            if not value:
                return entry.pop(key, None) is not None          # clearing removes the key
            if entry.get(key) == value:
                return False
            entry[key] = value
            return True
        if key == "starred":
            if not isinstance(value, bool) or entry.get(key) == value:
                return False
            entry[key] = value
            return True
        if key == "uses":
            if isinstance(value, bool) or not isinstance(value, int) or value < 0 or entry.get(key) == value:
                return False
            entry[key] = value
            return True
        if key in ("interval", "reps", "lapses"):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0 or entry.get(key) == value:
                return False
            entry[key] = value
            return True
        if key == "ease":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1.3 <= float(value) <= 5.0:
                return False
            value = round(float(value), 3)
            if entry.get(key) == value:
                return False
            entry[key] = value
            return True
        if key in ("due", "last_review"):
            if not isinstance(value, str):
                return False
            value = value.strip()
            if not value:
                return entry.pop(key, None) is not None
            try:
                datetime.fromisoformat(value)
            except ValueError:
                return False
            if entry.get(key) == value:
                return False
            entry[key] = value
            return True
        if key == "tags":
            if not isinstance(value, (list, tuple)):
                return False
            tags = [str(t).strip() for t in value if str(t).strip()]
            if entry.get(key) == tags:
                return False
            entry[key] = tags
            return True
        if is_language_key(key) and isinstance(value, str):
            value = value.strip()
            if value:
                if entry.get(key) == value:
                    return False
                entry[key] = value
                return True
            remaining = [k for k in entry_languages(entry) if k != key]
            if key in entry and len(remaining) >= 2:
                del entry[key]
                return True
        return False

    def delete_entry(self, entry_id: str) -> bool:
        """Remove an entry by ID. Returns True if the entry existed and was removed.

        Thread-safe and atomically persisted.
        """
        return bool(self.delete_many([entry_id])) if entry_id else False

    def delete_many(self, entry_ids: Iterable[str]) -> int:
        """Remove several entries with a single save. Returns how many existed."""
        wanted = [i for i in dict.fromkeys(entry_ids) if i]
        with self._lock:
            present = [i for i in wanted if i in self._raw]
            if not present:
                return 0

            def mutate() -> int:
                for entry_id in present:
                    del self._raw[entry_id]
                self._changed = True
                return len(present)
            return self._transaction(mutate)

    def contains(self, source_lang: str, text: str, target_lang: str,
                 context=GLOBAL_CONTEXT) -> bool:
        """True when this store already holds that translation (see :func:`dedupe_key`)."""
        norm = normalize_for_match(text or "")
        if not norm:
            return False
        with self._lock:
            found = self._find(norm, (source_lang, target_lang), parse_contexts(context))
            return bool(found and target_lang in entry_languages(found[1]))

    def find_entry(self, source_lang: str, text: str, target_lang: str,
                   context=GLOBAL_CONTEXT) -> Optional[dict]:
        """A copy of the entry a Save of this translation would merge into, or ``None``."""
        norm = normalize_for_match(text or "")
        if not norm:
            return None
        with self._lock:
            found = self._find(norm, (source_lang, target_lang), parse_contexts(context))
            return dict(found[1]) if found else None

    def touch(self, entry_ids: Union[str, Iterable[str]]) -> int:
        """Count a use of one or several entries (glossary store only). Returns how many.

        Persisted without a backup rotation. Callers on the translation path must treat an
        ``OSError`` as non-fatal.
        """
        if self.kind != KIND_GLOSSARY:
            return 0
        ids = [entry_ids] if isinstance(entry_ids, str) else list(entry_ids)
        with self._lock:
            hit = [i for i in dict.fromkeys(ids) if isinstance(self._raw.get(i), dict)]
            if not hit:
                return 0
            for entry_id in hit:
                uses = self._raw[entry_id].get("uses")
                self._raw[entry_id]["uses"] = (uses if isinstance(uses, int) and not isinstance(uses, bool) else 0) + 1
            self.save(backup=False)
            return len(hit)

    # ---------------------------------------------------------------- lookup
    def lookup(self, text: str, target_code: str,
               active_domain: Optional[str] = GENERAL) -> Optional[GlossaryMatch]:
        query = normalize_for_match(text)
        if not query:
            return None
        terms, index, template_positions = self._snap   # one consistent snapshot (replaced atomically on rebuild)
        best: Optional[GlossaryMatch] = None
        best_key: Tuple[int, int, int] = (-1, -1, -1)
        lq = len(query)
        qnums = numeric_tokens(query)
        # Candidate terms: same numbers as the query and a length that can still reach the threshold
        # (ratio <= 2*min/(la+lb)), plus the rare template entries. This is exactly the set the checks below
        # would let through, in the original order, so the result is identical to scanning every term.
        low = int(self.threshold * lq / max(1, 200 - self.threshold))
        while low > 0 and 200 * min(lq, low - 1) >= self.threshold * (lq + low - 1):
            low -= 1
        high = lq * (200 - self.threshold) // max(1, self.threshold) + 1
        positions: List[int] = list(template_positions)
        by_length = index.get(qnums)
        if by_length:
            for length in range(max(1, low), high + 1):
                found = by_length.get(length)
                if found:
                    positions.extend(found)
        positions.sort()
        for position in positions:
            term = terms[position]
            if target_code not in term.translations:
                continue
            if not term.template and term.nums != qnums:
                continue                       # digit guard: "Step 2" is never answered with the entry of "Step 1"
            lt = len(term.norm)
            # cheap upper bound: ratio <= 2*min/(la+lb)
            if 200 * min(lq, lt) < self.threshold * (lq + lt):
                continue
            base = ratio(query, term.norm)
            if base < self.threshold:
                continue
            adjusted = max(0, min(100, base + context_adjustment(term.contexts, active_domain)))
            if adjusted < self.threshold:
                continue
            matched = bool(term.contexts) and active_domain in term.contexts
            key = (adjusted, base, int(matched))
            if key > best_key:
                best_key = key
                pinyin = term.pinyin if (target_code == "zh" or has_han(text)) else ""
                best = GlossaryMatch(
                    translated=term.translations[target_code], score=adjusted, base_score=base,
                    pinyin=pinyin, entry_id=term.entry_id, contexts=term.contexts,
                    context_matched=matched, matched_term=term.norm,
                    origin=self.kind, matched_lang=term.lang)
        return best

    def term_hints(self, texts: Sequence[str], target_code: str, active_domain: Optional[str] = GENERAL,
                   limit: int = 12) -> List[Tuple[str, str]]:
        """``[(source term, translation)]`` of stored terms that occur as whole words inside ``texts``.

        Used as hard constraints in context-aware LLM prompts. Terms for another context are skipped;
        a term that matches the active domain ranks first, then longer terms (more specific).
        """
        hay = " ".join(normalize_for_match(t) for t in texts if t)
        if not hay:
            return []
        found: Dict[str, Tuple[int, int, str, str]] = {}
        for term in self._terms:
            if len(term.norm) < 3 or term.norm not in hay:
                continue
            target = term.translations.get(target_code)
            if not target or term.lang == target_code:
                continue
            adjust = context_adjustment(term.contexts, active_domain)
            if adjust < 0:
                continue
            if term.norm not in hay:                        # cheap substring test first: the regex runs on hits only
                continue
            if not re.search(r"(?<![\w.,:])" + re.escape(term.norm) + r"(?!\w)(?![.,:]\d)", hay):
                continue
            source = term.translations.get(term.lang, term.norm)
            key = term.norm
            rank = (adjust, len(term.norm))
            if key not in found or rank > found[key][:2]:
                found[key] = (adjust, len(term.norm), source, target)
        ordered = sorted(found.values(), key=lambda v: (-v[0], -v[1], v[2]))
        return [(src, tgt) for _a, _l, src, tgt in ordered[:limit]]

    # ----------------------------------------------------------- persistence
    def add_entry(self, source_text: str, source_lang: str, target_lang: str,
                  translated: str, context: str = GLOBAL_CONTEXT, pinyin: str = "") -> str:
        """Store a translation the user approved. Returns the entry id (thin wrapper).

        An entry with the same source text **and the same context set** gets the target
        language added; an existing translation is never overwritten. The action taken is
        lost here -- use :meth:`save_translation` when the caller needs it.
        """
        return self.save_translation(source_text, source_lang, target_lang, translated,
                                     context=context, pinyin=pinyin).entry_id

    def merge_entry(self, source_text: str, source_lang: str, target_lang: str,
                    translated: str, context: Union[str, List[str]] = GLOBAL_CONTEXT,
                    pinyin: str = "", overwrite: bool = False) -> Tuple[str, str]:
        """Merge a single translation; returns ``(entry_id, action)`` (thin wrapper)."""
        return self.save_translation(source_text, source_lang, target_lang, translated,
                                     context=context, pinyin=pinyin, overwrite=overwrite)

    def save_translation(self, source_text: str, source_lang: str, target_lang: str,
                         translated: str, context: Union[str, List[str]] = GLOBAL_CONTEXT,
                         pinyin: str = "", *, overwrite: bool = False, app: str = "",
                         origin: str = "scan", note: str = "",
                         tags: Union[str, Sequence[str], None] = None) -> SaveOutcome:
        """Store one translation and say what happened (:class:`SaveOutcome`).

        Entries are matched on the source text (in the source *or* target language, so the
        reverse direction does not create a duplicate) **and an equal context set**: "Branch"
        in the IDE and "Branch" in Office are two entries. ``overwrite=True`` replaces an
        existing translation; otherwise it is kept (``"skipped"``). Saving the same thing
        twice is idempotent and does not touch the file the second time.

        A non-empty ``note`` replaces the stored one; ``tags`` are added to the existing ones. An empty
        value never removes anything.

        Raises ``ValueError`` for empty text, identical languages or text that is only a
        shortcut. Raises ``OSError`` when the file cannot be written (the in-memory store is
        then left unchanged).
        """
        return self._transaction(lambda: self._merge_locked(
            source_text, source_lang, target_lang, translated, context, pinyin,
            overwrite, app, origin, note=note, tags=tags))

    def save_many(self, rows: Iterable[tuple]) -> List[Union[SaveOutcome, ValueError]]:
        """Save several translations with ONE file write.

        ``rows`` are ``(source_text, source_lang, target_lang, translated, context, pinyin, app,
        origin, note, tags)`` tuples (missing trailing items default). Returns one :class:`SaveOutcome` per
        row, or the ``ValueError`` that made that row invalid (it does not stop the others).
        An ``OSError`` rolls the whole batch back and is raised.
        """
        prepared = [tuple(r) for r in rows]
        outcomes: List[Union[SaveOutcome, ValueError]] = []

        def mutate() -> None:
            for row in prepared:
                source_text, source_lang, target_lang, translated = row[:4]
                context = row[4] if len(row) > 4 else GLOBAL_CONTEXT
                pinyin = row[5] if len(row) > 5 else ""
                app = row[6] if len(row) > 6 else ""
                origin = row[7] if len(row) > 7 else "scan"
                note = row[8] if len(row) > 8 else ""
                tags = row[9] if len(row) > 9 else None
                try:
                    outcomes.append(self._merge_locked(source_text, source_lang, target_lang, translated,
                                                       context, pinyin, False, app, origin,
                                                       note=note, tags=tags))
                except ValueError as exc:
                    outcomes.append(exc)
        if prepared:
            self._transaction(mutate)
        return outcomes

    def snapshot(self) -> Dict[str, dict]:
        """A deep copy of all entries (undo / redo, "Reset to bundled" backups)."""
        with self._lock:
            return copy.deepcopy(self._raw)

    def restore(self, data: Dict[str, dict], expected: Optional[Dict[str, dict]] = None) -> bool:
        """Replace ALL entries with ``data`` (atomic, rolled back if the save fails).

        ``expected``: do it only while the store still holds exactly this; ``False`` = it was edited meanwhile, nothing changed."""
        new = copy.deepcopy(dict(data))

        def mutate() -> bool:
            if expected is not None and self._raw != expected:
                return False
            self._raw = new
            self._changed = True
            return True
        return bool(self._transaction(mutate))

    def pairs(self) -> Dict[Tuple[str, str], int]:
        """``{(source_lang, target_lang): entries}`` for every pair that exists (see entry_pairs)."""
        counts: Dict[Tuple[str, str], int] = {}
        with self._lock:
            for entry in self._raw.values():
                for src, _s, tgt, _t in entry_pairs(entry):
                    counts[(src, tgt)] = counts.get((src, tgt), 0) + 1
        return counts

    def import_entries(self, other: "Glossary", entry_ids: Optional[Iterable[str]] = None,
                       overwrite: bool = False) -> Dict[str, int]:
        """Copy entries of another store into this one with a single save (D3).

        Every language pair of an entry is merged with the entry's own context, so an
        ``en / zh / vi`` database entry becomes one glossary entry. Returns the number of
        ``added`` / ``updated`` / ``overwritten`` / ``skipped`` merges and of ``errors``.
        """
        wanted = None if entry_ids is None else set(entry_ids)
        counts = {"added": 0, "updated": 0, "overwritten": 0, "skipped": 0, "errors": 0}
        rows = [(eid, entry) for eid, entry in other.list_entries() if wanted is None or eid in wanted]

        def mutate() -> None:
            for _eid, entry in rows:
                src, src_text, _tgt, _tgt_text = entry_pair(entry)
                for tgt, tgt_text in entry_languages(entry).items():
                    if tgt == src:
                        continue
                    try:
                        _id, action = self._merge_locked(
                            src_text, src, tgt, tgt_text, entry.get("context", GLOBAL_CONTEXT),
                            entry_pinyin(entry), overwrite, "", "import")
                    except ValueError:
                        counts["errors"] += 1
                    else:
                        counts[action] += 1
        if rows:
            self._transaction(mutate)
        return counts

    def _find(self, norm: str, langs: Sequence[str],
              contexts: FrozenSet[str]) -> Optional[Tuple[str, dict]]:
        for entry_id, entry in self._raw.items():
            if not isinstance(entry, dict) or parse_contexts(entry.get("context")) != contexts:
                continue
            for lang, text in entry_languages(entry).items():
                # "und" (language not determined) matches whatever the other side calls it
                if (lang in langs or lang == UNDETERMINED or UNDETERMINED in langs) \
                        and normalize_for_match(text) == norm:
                    return str(entry_id), entry
        return None

    def _merge_locked(self, source_text, source_lang, target_lang, translated, context, pinyin,
                      overwrite, app, origin, *, note="", tags=None) -> SaveOutcome:
        """Mutate ``_raw`` (no save). Runs inside :meth:`_transaction`, i.e. under the lock."""
        source_text, translated = (source_text or "").strip(), (translated or "").strip()
        if not source_text or not translated:
            raise ValueError("source text and translation must not be empty")
        if source_lang == target_lang:
            raise ValueError("source and target language are identical")
        norm = normalize_for_match(source_text)
        if not norm or is_shortcut(source_text):
            raise ValueError("source text has nothing to translate")
        stored_context = context_value(context)
        pinyin = (pinyin or "").strip()
        note = note.strip() if isinstance(note, str) else ""
        tags = normalize_tags(tags)
        is_user_store = self.kind == KIND_GLOSSARY

        found = self._find(norm, (source_lang, target_lang), parse_contexts(stored_context))
        if found is not None:
            entry_id, entry = found
            existing = entry_languages(entry).get(target_lang)
            changed = False
            action = "skipped"
            if existing is None:
                entry[target_lang] = translated
                action, changed = "updated", True
            elif overwrite:
                action = "overwritten"
                if existing != translated:
                    entry[target_lang] = translated
                    changed = True
            if pinyin and not entry_pinyin(entry):
                entry["pinyin"] = pinyin
                changed = True
            annotated = False
            if note and note != str(entry.get("note", "") or "").strip():
                entry["note"] = note
                annotated = True
            if tags:
                current = entry_tag_list(entry)
                known = {str(t).casefold() for t in current}
                added = [t for t in tags if t.casefold() not in known]
                if added:
                    entry["tags"] = current + added
                    annotated = True
            if annotated:
                changed = True
                if action == "skipped":
                    action = "updated"
            if changed:
                if is_user_store:
                    entry["updated"] = _now()
                self._changed = True
            return SaveOutcome(entry_id, action)

        new_entry: Dict[str, object] = {source_lang: source_text, target_lang: translated}
        if pinyin:
            new_entry["pinyin"] = pinyin
        new_entry["context"] = stored_context
        if is_user_store:
            now = _now()
            new_entry.update({"src_lang": source_lang, "created": now, "updated": now,
                              "origin": origin or "scan"})
            if app:
                new_entry["app"] = app
            new_entry.update({"uses": 1, "note": "", "starred": False})
        if note:
            new_entry["note"] = note
        if tags:
            new_entry["tags"] = tags
        entry_id = self._next_id()
        self._raw[entry_id] = new_entry
        self._changed = True
        return SaveOutcome(entry_id, "added")

    def _next_id(self) -> str:
        prefix, width = ID_FORMAT[self.kind]
        pattern = re.compile(re.escape(prefix) + r"(\d+)")
        nums = [int(m.group(1)) for k in self._raw if (m := pattern.fullmatch(str(k)))]
        return f"{prefix}{(max(nums) if nums else 0) + 1:0{width}d}"
