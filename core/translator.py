"""Hybrid translation pipeline: Glossary -> memory -> LRU cache -> engine chain (by default only Google).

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
from .engines.base import ErrorKind, classify_exception, public_message
from .engines.chain import ChainOutcome, EngineChain
from .engines.google import GoogleEngine, default_backend
from .engines.ratelimit import RateLimiter
from .glossary import KIND_GLOSSARY, KIND_PACK, LOOKUP_ORDER, Glossary, GlossaryMatch
from .i18n import tr
from .languages import lang_codes
from .pronunciation import pinyin_for_pair
from .text_utils import (clean_cjk_spaces, clean_for_glossary, collapse_ws, decompose_ui_text, has_han,
                         has_hangul, has_kana)

log = logging.getLogger(__name__)

Backend = Callable[[str, str, str], str]  # (text, source_lang, target_lang) -> translation


FAILURE_CACHE_SECONDS = 30.0      # a failed (text, target) is not re-sent for this long
BLOCKED_SENSITIVE = "sensitive"     # TranslationResult.error_kind: online engines are off for a sensitive app
BLOCKED_PROFILE = "profile"         # error_kind: the application profile allows none of the enabled engines
BLOCKED_NO_ENGINE = "no_engine"     # error_kind: the user switched every engine off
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
    engine: str = ""            # id of the engine that answered ("google", "deepl", "offline" ...); "" = no engine was asked
    engine_label: str = ""      # its display name, shown in the badge
    detected_lang: str = ""     # source language reported by the engine (app code, e.g. "zh-CN"); "" = unknown

    @property
    def error_message(self) -> str:
        """What an error card says (kind-specific, never just "check your connection")."""
        if self.source is not Source.ERROR:
            return ""
        if self.error_kind == BLOCKED_SENSITIVE:
            return tr("err.sensitive")
        if self.error_kind == BLOCKED_NO_ENGINE:
            return tr("err.no_engine")
        if self.error_kind == BLOCKED_PROFILE:
            return tr("err.profile")
        if self.error_kind == ErrorKind.RATE_LIMIT.value:
            wait = max(1, int(math.ceil(self.retry_after))) if self.retry_after else 0
            return tr("err.rate_wait", n=wait) if wait else tr("err.rate")
        if self.error_kind == ErrorKind.BAD_RESPONSE.value:
            return tr("err.bad_response")
        if self.error_kind == ErrorKind.AUTH.value:
            return tr("err.auth")
        if self.error_kind == ErrorKind.QUOTA.value:
            return tr("err.quota")
        return tr("err.unavailable")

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
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 rng: Callable[[], float] = random.random, chain=None, tm=None):
        stores = [glossaries] if isinstance(glossaries, Glossary) else list(glossaries)
        # D1: user Glossary before bundled Database (stable: equal kinds keep the given order)
        self.glossaries: List[Glossary] = sorted(stores, key=_store_rank)
        self.backend = backend or default_backend
        self.cache = cache if cache is not None else LRUCache()
        self.timeout = timeout
        self.batch_char_limit = batch_char_limit
        self.clock, self.sleep, self.rng = clock, sleep, rng
        # The default setup: only Google. There is no other engine to use meanwhile, so it is never paused after errors.
        google = GoogleEngine(lambda *args: self.backend(*args))          # looked up per call: ``backend`` may be replaced
        google.timeout = timeout
        self._default_chain = EngineChain([google], clock=clock, sleep=sleep, rng=rng, limiter=limiter, use_breaker=False)
        self.tm = tm                                    # core.tm.TranslationMemory or None (no memory)
        self.share_site_with_ai = False                 # setting: the short site label may go to AI engines
        self._chain = None
        self._fingerprint_cache: Tuple[int, str] = (-1, "")
        self._failures: Dict[tuple, Tuple[float, str, str]] = {}   # _failure_key(...) -> (until, kind, message)
        self._failures_lock = threading.Lock()
        self.chain = chain

    @property
    def chain(self):
        """The ordered engines of the user, or ``None`` in the default setup (only Google)."""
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

    @property
    def active_chain(self) -> EngineChain:
        return self._default_chain if self._chain is None else self._chain

    def _any_engine_allowed(self, engines: Optional[Sequence[str]]) -> bool:
        """False when ``engines`` rules out every enabled engine: then nothing may be sent anywhere."""
        if engines is None:
            return True
        return any(getattr(e, "id", "?") in engines for e in self.active_chain.engines)

    def engine_fingerprint(self, engines: Optional[Sequence[str]] = None) -> str:
        """Identifies the engine setup of a call (``engines`` = its restriction): part of the cache key, so reordering /
        enabling engines is effective at once and a restricted app never gets the answer of an engine it excludes."""
        try:
            ids = [str(getattr(e, "id", "?")) for e in self.active_chain.engines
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
            if sensitive and not self.active_chain.has_offline():
                for idx, text in items:                  # nothing local can answer: say so, never go online
                    results[idx] = TranslationResult(text, "", Source.ERROR, error="online translation is off",
                                                     error_kind=BLOCKED_SENSITIVE)
            elif not self.active_chain.engines:
                for idx, text in items:
                    results[idx] = TranslationResult(text, "", Source.ERROR, error="every engine is off",
                                                     error_kind=BLOCKED_NO_ENGINE)
            elif not self._any_engine_allowed(engines):
                for idx, text in items:
                    results[idx] = TranslationResult(text, "", Source.ERROR, error="no enabled engine is allowed for this app",
                                                     error_kind=BLOCKED_PROFILE)
            else:
                self._translate_pending(bucket, items, gt_code, db_code, context, results, domain, sensitive,
                                        only=engines, retry=not use_failure_cache)

        for store, entry_ids in used.values():
            try:
                store.touch(entry_ids)          # usage counter; must never break a translation
            except Exception:  # noqa: BLE001
                log.debug("could not update glossary usage", exc_info=True)

        return [r for r in results if r is not None]  # all slots are filled by now

    def warm_up(self) -> None:
        """A capture is about to be made (called off the GUI thread). Loads modules only, never touches the network."""
        for engine in self.active_chain.engines:
            engine.warm_up()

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

    def _recent_failure(self, key: tuple) -> Optional[Tuple[float, str, str]]:
        with self._failures_lock:
            entry = self._failures.get(key)
            if entry is None:
                return None
            if entry[0] <= self.clock():
                del self._failures[key]
                return None
            return entry

    def forget_network_failures(self) -> None:
        """For a capture made by hand: ask again about lines that failed because of the network or a broken answer. A rate
        limit, a rejected key and a used-up quota stay remembered, because asking again would not help or make it worse."""
        gone = (ErrorKind.NETWORK.value, ErrorKind.BAD_RESPONSE.value)
        with self._failures_lock:
            self._failures = {k: v for k, v in self._failures.items() if v[1] not in gone}

    def _remember_failure(self, key: tuple, exc: BaseException) -> Tuple[str, str]:
        kind = classify_exception(exc).value
        message = (public_message(exc)[:120] or type(exc).__name__)
        with self._failures_lock:
            if len(self._failures) > 512:
                now = self.clock()
                self._failures = {k: v for k, v in self._failures.items() if v[0] > now}
            self._failures[key] = (self.clock() + FAILURE_CACHE_SECONDS, kind, message)
        return kind, message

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

    def _translate_pending(self, source: str, items: List[Tuple[int, str]], gt_code: str, db_code: str,
                           context: Optional[AppContext], results: List[Optional[TranslationResult]], domain: str,
                           sensitive: bool, only: Optional[Sequence[str]], retry: bool) -> None:
        from .langguess import detect_source_lang
        for chunk in self._chunks(items):
            texts = [t for _, t in chunk]
            outcomes = self.active_chain.translate_batch(texts, source, gt_code, self._engine_context(texts, db_code, context),
                                                  offline_only=sensitive, only=only, retry=retry)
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
                    wait = float(getattr(outcome, "retry_after", 0.0) or FAILURE_CACHE_SECONDS)
                    results[idx] = TranslationResult(text, "", Source.ERROR, error=message, error_kind=kind,
                                                     retry_after=wait)
