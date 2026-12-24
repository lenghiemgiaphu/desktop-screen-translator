"""Hybrid translation pipeline: Glossary -> LRU cache -> batched Google Translate.

The class is Qt-free and the network backend is injectable, so the whole
routing logic (glossary hit, cache hit, batching, per-line fallback, offline
handling) is unit-tested with a fake backend.
"""
from __future__ import annotations

import logging
import math
import random
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from .context_detector import AppContext, GENERAL
from .glossary import KIND_GLOSSARY, KIND_PACK, LOOKUP_ORDER, Glossary, GlossaryMatch
from .languages import lang_codes
from .pronunciation import pinyin_for_pair
from .text_utils import (clean_cjk_spaces, clean_for_glossary, collapse_ws, decompose_ui_text, has_han,
                         has_hangul, has_kana)

log = logging.getLogger(__name__)

Backend = Callable[[str, str, str], str]  # (text, source_lang, target_lang) -> translation


# ------------------------------------------------------------- rate limit & errors
MAX_REQUESTS_PER_SECOND = 4.0     # Google's unofficial endpoint answers "5 requests per second" with an error
MAX_ATTEMPTS = 3                  # tries per request on a rate-limit error
BACKOFF_BASE_SECONDS = 0.6        # 0.6 s, 1.2 s ... each multiplied by a random 0.5-1.5 jitter
FAILURE_CACHE_SECONDS = 30.0      # a failed (text, target) is not re-sent for this long


from .engines.base import EngineError, ErrorKind, failure_label, public_message  # noqa: E402,F401  (shared taxonomy, re-exported)
from .engines.chain import ChainOutcome  # noqa: E402
from .engines.ratelimit import RateLimiter  # noqa: E402,F401  (re-exported)


class BadResponse(RuntimeError):
    """The backend answered, but not with a usable translation (empty / wrong line count)."""


_RATE_HINTS = ("429", "too many requests", "toomanrequests", "toomanyrequests", "rate limit", "ratelimit",
               "requests per second", "quota")


def classify_error(exc: BaseException) -> ErrorKind:
    """Default error classifier (pluggable: pass ``classifier=`` to :class:`HybridTranslator`)."""
    text = f"{type(exc).__name__} {public_message(exc)}".lower()
    if any(hint in text for hint in _RATE_HINTS):
        return ErrorKind.RATE_LIMIT
    if isinstance(exc, BadResponse) or "empty translation" in text or "no translation was found" in text:
        return ErrorKind.BAD_RESPONSE
    return ErrorKind.NETWORK


BLOCKED_SENSITIVE = "sensitive"     # TranslationResult.error_kind: online engines are off for a sensitive app
BLOCKED_PROFILE = "profile"         # error_kind: the application profile allows none of the enabled engines
BLOCKED_NO_ENGINE = "no_engine"     # error_kind: the user switched every engine off
DEFAULT_ENGINE = "google"           # id of the engine behind the single-backend path (no chain)
USER_ENGINE = "user"                # TranslationResult.engine of a translation the user corrected in the popup
MEMORY_ENGINE = "memory"            # TranslationResult.engine of a translation-memory answer (Source stays CACHE)


class Source(str, Enum):
    GLOSSARY = "glossary"
    GOOGLE = "google"
    CACHE = "cache"
    ERROR = "error"
    EMPTY = "empty"


@dataclass
class TranslationResult:
    source_text: str
    translated: str
    source: Source
    pinyin: str = ""
    score: Optional[int] = None
    entry_context: str = ""     # glossary entry's domain label when it matched the active app
    error: str = ""
    origin: str = ""            # Source.GLOSSARY only: "glossary" (user store) | "database" (bundled)
    src_lang: str = ""          # source language when the pipeline knows it (glossary hits); else ""
    clean_source: str = ""      # source / translation without "…" and shortcut: what Save stores
    clean_translated: str = ""
    error_kind: str = ""        # Source.ERROR only: an ErrorKind value
    retry_after: float = 0.0    # Source.ERROR only: seconds until a new request is allowed (failure cache)
    engine: str = ""            # id of the engine that answered ("google", "deepl", "offline" ...); "" = legacy path
    engine_label: str = ""      # its display name, shown in the badge
    detected_lang: str = ""     # source language reported by the engine (app code, e.g. "zh-CN"); "" = unknown

    @property
    def error_message(self) -> str:
        """What an error card says (kind-specific, never just "check your connection")."""
        if self.source is not Source.ERROR:
            return ""
        if self.error_kind == BLOCKED_SENSITIVE:
            return "Online translation is off for this app (sensitive) - use an offline engine or the glossary"
        if self.error_kind == BLOCKED_NO_ENGINE:
            return "All translation engines are off - turn one on in Settings > Translation engines"
        if self.error_kind == BLOCKED_PROFILE:
            return "This app's profile allows none of the enabled engines - check Settings > Context and Translation engines"
        if self.error_kind == ErrorKind.RATE_LIMIT.value:
            wait = max(1, int(math.ceil(self.retry_after))) if self.retry_after else 0
            return f"Rate limited - retrying in {wait} s" if wait else "Rate limited - try again in a moment"
        if self.error_kind == ErrorKind.BAD_RESPONSE.value:
            return "Translation service sent an unusable answer - try again"
        if self.error_kind == ErrorKind.AUTH.value:
            return "A translation engine rejected its API key - check Settings > Translation engines"
        if self.error_kind == ErrorKind.QUOTA.value:
            return "A translation engine's quota is used up - try another engine or wait"
        return "Translation unavailable. Check your connection and try again."

    def __post_init__(self) -> None:
        # Results built by hand (tests, history) get the same clean text as translator results.
        if self.ok:
            if not self.clean_source:
                self.clean_source = clean_for_glossary(self.source_text)
            if not self.clean_translated:
                self.clean_translated = clean_for_glossary(self.translated)

    @property
    def ok(self) -> bool:
        return self.source in (Source.GLOSSARY, Source.GOOGLE, Source.CACHE)

    @property
    def badge(self) -> str:
        if self.source is Source.GLOSSARY:
            tail = f" \u2022 {self.entry_context}" if self.entry_context else ""
            label = {KIND_GLOSSARY: "Glossary", KIND_PACK: "Pack"}.get(self.origin, "Local DB")
            return f"{label} \u2022 {self.score}%{tail}"
        if self.source is Source.GOOGLE:
            return self.engine_label or "Google"
        if self.source is Source.CACHE:
            return {MEMORY_ENGINE: "Memory", USER_ENGINE: "Edited"}.get(self.engine, "Cached")
        if self.source is Source.ERROR:
            return "Offline / Error"
        return ""

    def as_tuple(self) -> Tuple[str, str, str, Optional[int]]:
        return self.translated, self.badge, self.pinyin, self.score

    def to_history_item(self) -> dict:
        return {"raw": self.source_text, "translated": self.translated,
                "pinyin": self.pinyin, "source": self.badge}


class LRUCache:
    """Small thread-safe LRU cache."""

    def __init__(self, maxsize: int = 512):
        self.maxsize = maxsize
        self._data: "OrderedDict[tuple, str]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            if key not in self._data:
                return None
            self._data.move_to_end(key)
            return self._data[key]

    def put(self, key, value) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key) -> bool:
        return key in self._data


@dataclass(frozen=True)
class CachedTranslation:
    """What the in-memory cache remembers: the text AND who produced it (the badge / detected language of a
    cached line must not be lost)."""
    text: str
    engine: str = ""
    engine_label: str = ""
    detected_lang: str = ""


# Threads whose request outlived its timeout cannot be killed in Python. They are
# tracked so a dead network cannot pile up an unbounded number of them.
MAX_ABANDONED = 4
_ABANDONED: List[threading.Thread] = []
_ABANDONED_LOCK = threading.Lock()


def run_with_timeout(fn: Callable, timeout: float, *args):
    """Run ``fn(*args)`` in a daemon thread; raise ``TimeoutError`` after ``timeout`` s.

    ``deep-translator`` issues HTTP requests without a timeout, which could
    leave the loading state spinning forever on a black-holed network. After
    ``MAX_ABANDONED`` stuck requests, further calls fail fast instead of
    spawning more threads.
    """
    with _ABANDONED_LOCK:
        _ABANDONED[:] = [t for t in _ABANDONED if t.is_alive()]
        if len(_ABANDONED) >= MAX_ABANDONED:
            raise TimeoutError("translation backend is not responding")
    box: Dict[str, object] = {}

    def target():
        try:
            box["value"] = fn(*args)
        except BaseException as exc:  # noqa: BLE001 - re-raised in caller
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        with _ABANDONED_LOCK:
            _ABANDONED.append(thread)
        raise TimeoutError(f"translation backend timed out after {timeout:.0f}s")
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


def google_backend(text: str, source: str, target: str) -> str:
    """Default backend: Google Translate through ``deep-translator`` (lazy import)."""
    from deep_translator import GoogleTranslator
    return GoogleTranslator(source=source, target=target).translate(text) or ""


def _source_bucket(text: str, gt_target: str) -> str:
    """Short CJK strings are mis-detected by 'auto'; pin them to the language their script shows."""
    if has_kana(text):                      # before Han: Japanese text often mixes Kana and Kanji
        return "auto" if gt_target == "ja" else "ja"
    if has_hangul(text) and gt_target != "ko":
        return "ko"
    return "zh-CN" if (has_han(text) and gt_target not in ("zh-CN", "zh-TW")) else "auto"


def _store_rank(store: Glossary) -> int:
    kind = getattr(store, "kind", "")
    return LOOKUP_ORDER.index(kind) if kind in LOOKUP_ORDER else len(LOOKUP_ORDER)


class HybridTranslator:
    def __init__(self, glossaries: Union[Glossary, Sequence[Glossary]], backend: Optional[Backend] = None,
                 cache: Optional[LRUCache] = None, timeout: float = 8.0,
                 batch_char_limit: int = 3500, limiter: Optional[RateLimiter] = None,
                 classifier: Callable[[BaseException], ErrorKind] = classify_error,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 rng: Callable[[], float] = random.random, chain=None, tm=None):
        stores = [glossaries] if isinstance(glossaries, Glossary) else list(glossaries)
        # D1: user Glossary before bundled Database (stable: equal kinds keep the given order)
        self.glossaries: List[Glossary] = sorted(stores, key=_store_rank)
        self.backend = backend or google_backend
        self.cache = cache if cache is not None else LRUCache()
        self.timeout = timeout
        self.batch_char_limit = batch_char_limit
        self.clock, self.sleep, self.rng = clock, sleep, rng
        self.limiter = limiter or RateLimiter(MAX_REQUESTS_PER_SECOND, clock, sleep)
        self.classifier = classifier
        # Optional ordered engine chain (core.engines.chain.EngineChain). ``None`` keeps the proven
        # single-backend path below (the default: only Google enabled).
        self.tm = tm                                    # core.tm.TranslationMemory or None (no memory)
        self.share_site_with_ai = False                 # setting: the short site label may go to AI engines
        self._chain = None
        self._fingerprint_cache: Tuple[int, str] = (-1, "")
        self._failures: Dict[tuple, Tuple[float, str, str]] = {}   # _failure_key(...) -> (until, kind, message)
        self._failures_lock = threading.Lock()
        self.chain = chain

    @property
    def chain(self):
        return self._chain

    @chain.setter
    def chain(self, value) -> None:
        """Replacing the engine chain (Settings > Translation engines) drops every remembered translation: they
        were produced by other engines / another order. Remembered failures go too (the user may have fixed a key)."""
        self._chain = value
        self._fingerprint_cache = (-1, "")
        self.cache.clear()
        with self._failures_lock:
            self._failures.clear()

    def _any_engine_allowed(self, engines: Optional[Sequence[str]]) -> bool:
        """False when ``engines`` rules out every enabled engine: then nothing may be sent anywhere."""
        if engines is None:
            return True
        enabled = [DEFAULT_ENGINE] if self._chain is None else [getattr(e, "id", "?") for e in self._chain.engines]
        return any(e in engines for e in enabled)

    def engine_fingerprint(self, engines: Optional[Sequence[str]] = None) -> str:
        """Identifies the engine setup of a call (``engines`` = its restriction): part of the cache key, so reordering /
        enabling engines is effective at once and a restricted app never gets the answer of an engine it excludes."""
        if self._chain is None:
            return "legacy"
        try:
            ids = [str(getattr(e, "id", "?")) for e in self._chain.engines
                   if getattr(e, "is_configured", lambda: True)()
                   and (engines is None or getattr(e, "id", "?") in engines)]
            return "|".join(ids)
        except Exception:  # noqa: BLE001 - a broken engine must not break the cache
            return "chain"

    def _cache_key(self, text: str, gt_code: str, domain: str, engines: Optional[Sequence[str]] = None) -> tuple:
        """(text, target, domain class, engine fingerprint): the same untranslated string in an IDE and in Office
        is cached separately, and a changed engine setup never serves old answers."""
        return (text, gt_code, domain or GENERAL, self.engine_fingerprint(engines))

    def _failure_key(self, text: str, gt_code: str, engines: Optional[Sequence[str]], sensitive: bool) -> tuple:
        """A failure only counts for calls with the same limits: an application restricted to a broken offline engine
        must not stop another application from using the online one."""
        return (text, gt_code, self.engine_fingerprint(engines), sensitive)

    def set_stores(self, stores: Sequence[Glossary]) -> None:
        """Replace the lookup stores (Glossary, enabled packs, Database): sorted by kind, given order kept inside a kind."""
        self.glossaries = sorted(list(stores), key=_store_rank)

    @property
    def glossary(self) -> Optional[Glossary]:
        """The highest-priority store (kept for code written before there were two stores)."""
        return self.glossaries[0] if self.glossaries else None

    def _lookup(self, text: str, db_code: str, domain: str) -> Optional[Tuple[GlossaryMatch, Glossary]]:
        """Best match over all stores by ``(adjusted, base, context matched, store priority)``."""
        best: Optional[Tuple[GlossaryMatch, Glossary]] = None
        best_key: Tuple[int, int, int, int] = (-1, -1, -1, -1)
        for rank, store in enumerate(self.glossaries):
            match = store.lookup(text, db_code, domain)
            if match is None:
                continue
            key = (match.score, match.base_score, int(match.context_matched), -rank)
            if key > best_key:
                best, best_key = (match, store), key
        return best

    # ----------------------------------------------------------------- API
    def translate_texts(self, texts: Sequence[str], target_lang_name: str,
                        context: Optional[AppContext] = None,
                        use_failure_cache: bool = True,
                        engines: Optional[Sequence[str]] = None) -> List[TranslationResult]:
        """Translate ``texts``. ``use_failure_cache=False`` (the Retry button) re-sends lines that
        failed in the last 30 s instead of answering with the remembered error.

        ``engines`` restricts the call to those engine ids: the application's profile, for hover also the cheap engines.
        It is an argument and not translator state, so a capture of another app cannot change it. ``None`` = no limit; when
        no enabled engine is in it, lines without a local answer fail with ``BLOCKED_PROFILE`` and nothing is sent."""
        codes = lang_codes(target_lang_name)
        db_code, gt_code = codes["db"], codes["gt"]
        domain = context.domain if context else GENERAL
        sensitive = bool(getattr(context, "sensitive", False))
        for store in self.glossaries:
            store.refresh_if_changed()
        tm_lines = 0

        used: Dict[int, Tuple[Glossary, List[str]]] = {}      # user-store entries that won a lookup
        results: List[Optional[TranslationResult]] = [None] * len(texts)
        pending: Dict[str, List[Tuple[int, str]]] = {}   # source bucket -> [(index, text)]

        for i, raw in enumerate(texts):
            text = collapse_ws(clean_cjk_spaces(raw or ""))
            if not text:
                results[i] = TranslationResult(raw or "", "", Source.EMPTY)
                continue
            found = self._lookup(text, db_code, domain)
            if found:
                match, store = found
                parts = decompose_ui_text(text)
                translated = match.translated + parts.ellipsis
                if parts.shortcut:
                    translated += f"  ({parts.shortcut})"
                results[i] = TranslationResult(
                    text, translated, Source.GLOSSARY,
                    pinyin=pinyin_for_pair(text, match.translated, match.pinyin), score=match.score,
                    entry_context=match.context_label if match.context_matched else "",
                    origin=match.origin, src_lang=match.matched_lang,
                    clean_source=clean_for_glossary(text), clean_translated=clean_for_glossary(match.translated))
                if store.kind == KIND_GLOSSARY and match.entry_id:
                    used.setdefault(id(store), (store, []))[1].append(match.entry_id)
                continue
            if self.tm is not None:                       # translation memory: instant, no engine call
                try:
                    memo = self.tm.lookup(text, gt_code, domain)
                except Exception:  # noqa: BLE001 - memory must never break a translation
                    log.debug("translation memory lookup failed", exc_info=True)
                    memo = None
                if memo is not None:
                    tm_lines += 1
                    results[i] = TranslationResult(text, memo.text, Source.CACHE, pinyin=pinyin_for_pair(text, memo.text),
                                                   engine=MEMORY_ENGINE, engine_label="Memory")
                    continue
            cached = self.cache.get(self._cache_key(text, gt_code, domain, engines))
            if cached is not None:
                if isinstance(cached, str):                       # an entry written by older code
                    cached = CachedTranslation(cached)
                results[i] = TranslationResult(
                    text, cached.text, Source.CACHE, pinyin=pinyin_for_pair(text, cached.text),
                    engine=cached.engine, engine_label=cached.engine_label, detected_lang=cached.detected_lang,
                    src_lang=(cached.detected_lang.split("-")[0] if cached.detected_lang else ""))
                continue
            failed = self._recent_failure(self._failure_key(text, gt_code, engines, sensitive)) if use_failure_cache else None
            if failed is not None:
                until, kind, message = failed
                results[i] = TranslationResult(text, "", Source.ERROR, error=message, error_kind=kind,
                                               retry_after=max(0.0, until - self.clock()))
                continue
            pending.setdefault(_source_bucket(text, gt_code), []).append((i, text))

        if tm_lines and self.tm is not None:
            try:                                         # a batch fully answered from memory = one request saved
                self.tm.count_answer(tm_lines, 1 if not pending else 0)
            except Exception:  # noqa: BLE001
                log.debug("translation memory counter failed", exc_info=True)

        for bucket, items in pending.items():
            if sensitive and not (self.chain is not None and self.chain.has_offline()):
                for idx, text in items:                  # nothing local can answer: say so, never go online
                    results[idx] = TranslationResult(text, "", Source.ERROR, error="online translation is off",
                                                     error_kind=BLOCKED_SENSITIVE)
            elif self.chain is not None and not self.chain.engines:
                for idx, text in items:
                    results[idx] = TranslationResult(text, "", Source.ERROR, error="every engine is off",
                                                     error_kind=BLOCKED_NO_ENGINE)
            elif not self._any_engine_allowed(engines):
                for idx, text in items:
                    results[idx] = TranslationResult(text, "", Source.ERROR, error="no enabled engine is allowed for this app",
                                                     error_kind=BLOCKED_PROFILE)
            elif self.chain is not None:
                self._translate_with_chain(bucket, items, gt_code, db_code, context, results, domain, sensitive,
                                           only=engines)
            else:
                self._translate_pending(bucket, items, gt_code, results, domain, only=engines)

        for store, entry_ids in used.values():
            try:
                store.touch(entry_ids)          # usage counter; must never break a translation
            except Exception:  # noqa: BLE001
                log.debug("could not update glossary usage", exc_info=True)

        return [r for r in results if r is not None]  # all slots are filled by now

    def translate_one(self, text: str, target_lang_name: str,
                      context: Optional[AppContext] = None) -> TranslationResult:
        return self.translate_texts([text], target_lang_name, context)[0]

    # ------------------------------------------------------------ internals
    def _chunks(self, items: List[Tuple[int, str]]) -> List[List[Tuple[int, str]]]:
        chunks: List[List[Tuple[int, str]]] = []
        current: List[Tuple[int, str]] = []
        size = 0
        for item in items:
            cost = len(item[1]) + 1
            if current and size + cost > self.batch_char_limit:
                chunks.append(current)
                current, size = [], 0
            current.append(item)
            size += cost
        if current:
            chunks.append(current)
        return chunks

    def _call(self, text: str, source: str, target: str) -> str:
        return run_with_timeout(self.backend, self.timeout, text, source, target)

    def _recent_failure(self, key: tuple) -> Optional[Tuple[float, str, str]]:
        with self._failures_lock:
            entry = self._failures.get(key)
            if entry is None:
                return None
            if entry[0] <= self.clock():
                del self._failures[key]
                return None
            return entry

    def _remember_failure(self, key: tuple, exc: BaseException) -> Tuple[str, str]:
        kind = (exc.kind if isinstance(exc, EngineError) else self.classifier(exc)).value
        message = (public_message(exc)[:120] or type(exc).__name__)
        with self._failures_lock:
            if len(self._failures) > 512:
                now = self.clock()
                self._failures = {k: v for k, v in self._failures.items() if v[0] > now}
            self._failures[key] = (self.clock() + FAILURE_CACHE_SECONDS, kind, message)
        return kind, message

    def _request(self, text: str, source: str, target: str) -> str:
        """One backend request: paced by the shared limiter; on a rate-limit error it backs off
        (exponential, jittered) up to ``MAX_ATTEMPTS`` tries within the ``timeout`` budget."""
        started = self.clock()
        for attempt in range(MAX_ATTEMPTS):
            elapsed = self.clock() - started
            if not self.limiter.acquire(max_wait=None if attempt == 0 else max(0.0, self.timeout - elapsed)):
                break                                              # the next slot is beyond the budget
            try:
                return self._call(text, source, target)
            except Exception as exc:  # noqa: BLE001
                if self.classifier(exc) is not ErrorKind.RATE_LIMIT or attempt == MAX_ATTEMPTS - 1:
                    raise
                delay = BACKOFF_BASE_SECONDS * (2 ** attempt) * (0.5 + self.rng())
                if delay > self.timeout - (self.clock() - started):
                    raise                                          # no time left to wait
                log.info("rate limited (try %d/%d), backing off %.1fs", attempt + 1, MAX_ATTEMPTS, delay)
                self.sleep(delay)
        raise RuntimeError("Server Error: too many requests (rate limiter budget exhausted)")

    def _engine_context(self, texts: Sequence[str], db_code: str, context: Optional[AppContext]):
        """Text-only hints for the engines: app, domain and the stored terms found in these lines."""
        from .engines.base import EngineContext
        domain = context.domain if context else GENERAL
        terms: List[Tuple[str, str]] = []
        for store in self.glossaries:
            try:
                terms.extend(store.term_hints(texts, db_code, domain))
            except Exception:  # noqa: BLE001 - hints are optional
                log.debug("term hints failed", exc_info=True)
        seen, unique = set(), []
        for pair in terms:
            if pair[0].lower() not in seen:
                seen.add(pair[0].lower())
                unique.append(pair)
        kind = "ui" if all(len(t) < 60 and "\n" not in t for t in texts) else "sentence"
        label = getattr(context, "app_label", "") or getattr(context, "process_name", "") or ""
        site = getattr(context, "site_label", "") if self.share_site_with_ai else ""
        if site:
            label = f"{label} - {site}" if label else site
        return EngineContext(app_label=str(label), domain=domain if domain != GENERAL else "",
                             block_kind=kind, glossary_terms=tuple(unique[:12]))

    def _learn(self, text: str, translated: str, gt_code: str, domain: str, engine: str) -> None:
        if self.tm is None:
            return
        try:
            self.tm.learn(text, translated, gt_code, domain, engine)
        except Exception:  # noqa: BLE001 - learning is best effort
            log.debug("translation memory learn failed", exc_info=True)

    def _translate_with_chain(self, source: str, items: List[Tuple[int, str]], gt_code: str, db_code: str,
                              context: Optional[AppContext],
                              results: List[Optional[TranslationResult]], domain: str = GENERAL,
                              sensitive: bool = False, only: Optional[Sequence[str]] = None) -> None:
        from .langguess import detect_source_lang
        for chunk in self._chunks(items):
            texts = [t for _, t in chunk]
            outcomes = self.chain.translate_batch(texts, source, gt_code, self._engine_context(texts, db_code, context),
                                                  offline_only=sensitive, only=only)
            for (idx, text), outcome in zip(chunk, outcomes):
                if isinstance(outcome, ChainOutcome):
                    detected = outcome.detected_lang or ""
                    if not detected:
                        guess = detect_source_lang(text)
                        detected = guess.code if guess.code and guess.code != "und" else ""
                    self.cache.put(self._cache_key(text, gt_code, domain, only),
                                   CachedTranslation(outcome.text, outcome.engine_id, outcome.engine_label, detected))
                    if not sensitive:
                        self._learn(text, outcome.text, gt_code, domain, outcome.engine_id)
                    results[idx] = TranslationResult(
                        text, outcome.text, Source.GOOGLE, pinyin=pinyin_for_pair(text, outcome.text),
                        engine=outcome.engine_id, engine_label=outcome.engine_label, detected_lang=detected,
                        src_lang=(detected.split("-")[0] if detected else ""))
                else:
                    kind, message = self._remember_failure(self._failure_key(text, gt_code, only, sensitive), outcome)
                    retry = getattr(outcome, "retry_after", 0.0) or FAILURE_CACHE_SECONDS
                    results[idx] = TranslationResult(text, "", Source.ERROR, error=message, error_kind=kind,
                                                     retry_after=retry)

    def _translate_pending(self, source: str, items: List[Tuple[int, str]], gt_code: str,
                           results: List[Optional[TranslationResult]], domain: str = GENERAL,
                           only: Optional[Sequence[str]] = None) -> None:
        for chunk in self._chunks(items):
            translations = self._translate_chunk(source, [t for _, t in chunk], gt_code)
            for (idx, text), outcome in zip(chunk, translations):
                if isinstance(outcome, Exception):
                    kind, message = self._remember_failure(self._failure_key(text, gt_code, only, False), outcome)
                    results[idx] = TranslationResult(text, "", Source.ERROR, error=message, error_kind=kind,
                                                     retry_after=FAILURE_CACHE_SECONDS)
                else:
                    self.cache.put(self._cache_key(text, gt_code, domain, only), CachedTranslation(outcome))
                    self._learn(text, outcome, gt_code, domain, "google")
                    results[idx] = TranslationResult(text, outcome, Source.GOOGLE, pinyin=pinyin_for_pair(text, outcome))

    def _translate_chunk(self, source: str, texts: List[str], gt_code: str):
        """Return one ``str`` (or ``Exception``) per input text.

        A rate-limit failure of the batch is final for the whole chunk: falling back to one request
        per line (the v2.3 behaviour) multiplies the requests and makes the limit worse.
        """
        if len(texts) > 1:
            try:
                joined = self._request("\n".join(texts), source, gt_code) or ""
                parts = [p.strip() for p in joined.replace("\r", "").split("\n")]
                if len(parts) == len(texts) and all(parts):
                    return parts
                log.info("batch split mismatch (%d != %d); falling back to per-line",
                         len(parts), len(texts))
            except Exception as exc:  # noqa: BLE001
                if self.classifier(exc) is ErrorKind.RATE_LIMIT:
                    return [exc] * len(texts)
                log.info("batch translation failed, %s; falling back to per-line", failure_label(exc))
        outcomes: list = []
        failure: Optional[Exception] = None
        for text in texts:
            if failure is not None:   # circuit breaker: assume the network is down / limited
                outcomes.append(failure)
                continue
            try:
                value = (self._request(text, source, gt_code) or "").strip()
                outcomes.append(value if value else BadResponse("empty translation"))
            except Exception as exc:  # noqa: BLE001
                failure = exc
                outcomes.append(exc)
        return outcomes
