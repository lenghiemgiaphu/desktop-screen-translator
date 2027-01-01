"""Ordered engine chain: pacing, timeout, back-off, per-engine circuit breaker and automatic fallback.

``EngineChain.translate_batch`` returns one :class:`ChainOutcome` per input text. The first engine that
answers wins; when it fails (or is open-circuit / unconfigured) the *same lines* go to the next engine.
Everything time-related is injectable, so the behaviour is unit-tested without sleeping.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Union

from .base import (EngineContext, EngineError, EngineResult, ErrorKind, TranslationEngine, as_result,
                   classify_exception, failure_label, public_message, redact)
from .ratelimit import RateLimiter

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
BACKOFF_BASE = 0.6
BREAKER_THRESHOLD = 3          # consecutive failures that open the circuit
BREAKER_COOLDOWN = 30.0        # seconds, doubled each time the half-open trial fails (max 5 minutes)
BREAKER_MAX = 300.0
AUTH_COOLDOWN = 600.0          # a rejected key is not retried for 10 minutes (until settings change)
QUOTA_COOLDOWN = 3600.0


@dataclass
class ChainOutcome:
    text: str
    engine_id: str
    engine_label: str
    detected_lang: str = ""


class CircuitBreaker:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.failures = 0
        self.open_until = 0.0
        self.cooldown = BREAKER_COOLDOWN
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            return self.clock() >= self.open_until           # open -> False; half-open (cooldown over) -> True

    def remaining(self) -> float:
        with self._lock:
            return max(0.0, self.open_until - self.clock())

    def success(self) -> None:
        with self._lock:
            self.failures = 0
            self.open_until = 0.0
            self.cooldown = BREAKER_COOLDOWN

    def failure(self, kind: ErrorKind, retry_after: float = 0.0) -> None:
        with self._lock:
            if kind is ErrorKind.AUTH:
                self.open_until = self.clock() + AUTH_COOLDOWN
                return
            if kind is ErrorKind.QUOTA:
                self.open_until = self.clock() + QUOTA_COOLDOWN
                return
            half_open_failed = self.failures >= BREAKER_THRESHOLD
            self.failures += 1
            if self.failures >= BREAKER_THRESHOLD:
                if half_open_failed:
                    self.cooldown = min(self.cooldown * 2, BREAKER_MAX)
                self.open_until = self.clock() + max(self.cooldown, retry_after)

    def reset(self) -> None:
        self.success()


MAX_ABANDONED = 4               # threads of one engine that may hang at the same time


def run_with_timeout(fn: Callable, timeout: float, *args, abandoned: Optional[List[threading.Thread]] = None):
    """Run ``fn(*args)`` in a daemon thread; ``TimeoutError`` after ``timeout`` seconds (``deep-translator`` sets no timeout).

    Python cannot stop the thread of a stuck request. ``abandoned`` collects such threads; with ``MAX_ABANDONED`` of them
    still alive further calls fail at once, so a dead network cannot pile up threads."""
    if abandoned is not None:
        abandoned[:] = [t for t in abandoned if t.is_alive()]
        if len(abandoned) >= MAX_ABANDONED:
            raise TimeoutError("translation backend is not responding")
    box: Dict[str, object] = {}

    def target() -> None:
        try:
            box["value"] = fn(*args)
        except BaseException as exc:  # noqa: BLE001 - re-raised in the caller
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        if abandoned is not None:
            abandoned.append(thread)
        raise TimeoutError(f"timed out after {timeout:.0f}s")
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


LineOutcome = Union[EngineResult, EngineError]


class EngineRunner:
    """One engine plus its limiter and breaker."""

    def __init__(self, engine: TranslationEngine, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, rng: Callable[[], float] = random.random,
                 use_timeout_thread: bool = True, limiter: Optional[RateLimiter] = None, use_breaker: bool = True):
        self.engine = engine
        self.clock, self.sleep, self.rng = clock, sleep, rng
        self.limiter = limiter or (RateLimiter(engine.rate, clock, sleep) if engine.rate > 0 else None)
        self.breaker = CircuitBreaker(clock)
        self.use_breaker = use_breaker and engine.pause_after_errors
        self.use_timeout_thread = use_timeout_thread
        self.last_error: Optional[EngineError] = None
        self._abandoned: List[threading.Thread] = []

    def usable(self, retry: bool = False) -> bool:
        """``retry``: the user asked for another try, which skips a pause after errors but not a rejected key or a used-up quota."""
        if not self.engine.is_configured():
            return False
        if self.breaker.allow():
            return True
        return retry and self.last_error is not None and self.last_error.kind not in (ErrorKind.AUTH, ErrorKind.QUOTA)

    def run(self, texts: Sequence[str], source: str, target: str,
            context: Optional[EngineContext]) -> List[LineOutcome]:
        """One result or error per text. The engine counts as failed only when not a single line was translated."""
        outcomes: List[LineOutcome]
        try:
            outcomes = self._send(texts, source, target, context)
        except EngineError as err:
            # More requests would make a rate limit worse and cannot fix a key or a quota.
            if self.engine.per_line_fallback and len(texts) > 1 and err.kind in (ErrorKind.NETWORK, ErrorKind.BAD_RESPONSE):
                log.info("engine %s failed, %s; falling back to per-line", self.engine.id, failure_label(err))
                outcomes = self._line_by_line(texts, source, target, context)
            else:
                outcomes = [err for _ in texts]
        errors = [o for o in outcomes if isinstance(o, EngineError)]
        if len(errors) < len(outcomes):
            self.breaker.success()
        else:
            log.info("engine %s failed, %s", self.engine.id, failure_label(errors[-1]))
            self._fail(errors[-1])
        return outcomes

    def _line_by_line(self, texts: Sequence[str], source: str, target: str,
                      context: Optional[EngineContext]) -> List[LineOutcome]:
        out: List[LineOutcome] = []
        fatal: Optional[EngineError] = None                   # the network is down or limited: do not try the other lines
        for text in texts:
            if fatal is not None:
                out.append(fatal)
                continue
            try:
                out.extend(self._send([text], source, target, context))
            except EngineError as err:
                out.append(err)
                fatal = err if err.kind is not ErrorKind.BAD_RESPONSE else None
        return out

    def _send(self, texts: Sequence[str], source: str, target: str,
              context: Optional[EngineContext]) -> List[LineOutcome]:
        """One paced request; on a rate limit it backs off (exponential, jittered) inside the engine's time budget."""
        started = self.clock()
        budget = self.engine.timeout
        for attempt in range(MAX_ATTEMPTS):
            if self.limiter is not None:
                wait_cap = None if attempt == 0 else max(0.0, budget - (self.clock() - started))
                if not self.limiter.acquire(max_wait=wait_cap):
                    raise EngineError("rate limiter budget exhausted", ErrorKind.RATE_LIMIT)
            try:
                args = (texts, source, target, context)
                raw = (run_with_timeout(self.engine.translate_batch, budget, *args, abandoned=self._abandoned)
                       if self.use_timeout_thread else self.engine.translate_batch(*args))
                results = [as_result(r) for r in (raw or [])]
                if len(results) != len(texts):
                    raise EngineError("wrong number of translations", ErrorKind.BAD_RESPONSE)
                return [r if r.text.strip() else EngineError("empty translation", ErrorKind.BAD_RESPONSE) for r in results]
            except Exception as exc:  # noqa: BLE001
                kind = classify_exception(exc)
                if kind is ErrorKind.RATE_LIMIT and attempt < MAX_ATTEMPTS - 1:
                    delay = max(getattr(exc, "retry_after", 0.0), BACKOFF_BASE * (2 ** attempt) * (0.5 + self.rng()))
                    if delay <= budget - (self.clock() - started):
                        log.info("%s rate limited (try %d), backing off %.1fs", self.engine.id, attempt + 1, delay)
                        self.sleep(delay)
                        continue
                if isinstance(exc, EngineError):
                    raise
                raise EngineError(redact(public_message(exc))[:160] or type(exc).__name__, kind) from exc
        raise EngineError("retries exhausted", ErrorKind.RATE_LIMIT)    # pragma: no cover

    def _fail(self, err: EngineError) -> None:
        self.last_error = err
        if self.use_breaker:
            self.breaker.failure(err.kind, err.retry_after)


class EngineChain:
    """``limiter`` replaces the limiter of every engine; ``use_breaker=False`` never pauses an engine after errors, which
    only makes sense when there is another engine to use meanwhile."""

    def __init__(self, engines: Sequence[TranslationEngine], *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, rng: Callable[[], float] = random.random,
                 use_timeout_thread: bool = True, limiter: Optional[RateLimiter] = None, use_breaker: bool = True):
        self.runners = [EngineRunner(e, clock=clock, sleep=sleep, rng=rng, use_timeout_thread=use_timeout_thread,
                                     limiter=limiter, use_breaker=use_breaker) for e in engines]

    @property
    def engines(self) -> List[TranslationEngine]:
        return [r.engine for r in self.runners]

    def runner(self, engine_id: str) -> Optional[EngineRunner]:
        return next((r for r in self.runners if r.engine.id == engine_id), None)

    def reset_breakers(self) -> None:
        for r in self.runners:
            r.breaker.reset()

    def has_offline(self) -> bool:
        """True when an enabled engine runs locally (nothing leaves the machine)."""
        return any(getattr(r.engine.capabilities, "offline", False) and r.engine.is_configured() for r in self.runners)

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None,
                        offline_only: bool = False,
                        only: Optional[Sequence[str]] = None,
                        retry: bool = False) -> List[Union[ChainOutcome, Exception]]:
        """One outcome per text. Lines an engine could not translate go to the next engine; the others are kept.

        ``offline_only`` (sensitive contexts) skips every engine that sends text off the machine; ``only`` (an
        application profile) restricts the chain to those engine ids, keeping the chain's order; ``retry`` also asks
        engines that are paused after errors."""
        done: Dict[int, ChainOutcome] = {}
        errors: Dict[int, EngineError] = {}
        waiting = list(range(len(texts)))
        asked = False
        offline_paused: List[EngineRunner] = []              # paused because the network failed

        def ask(runner: EngineRunner) -> None:
            nonlocal waiting
            for i, outcome in zip(waiting, runner.run([texts[i] for i in waiting], source, target, context)):
                if isinstance(outcome, EngineResult):
                    done[i] = ChainOutcome(outcome.text, runner.engine.id, runner.engine.label, outcome.detected_lang)
                elif i not in errors or outcome.kind is not ErrorKind.AUTH:      # a rejected key never hides another error
                    errors[i] = outcome
            waiting = [i for i in waiting if i not in done]
        for runner in self.runners:
            engine = runner.engine
            if not waiting:
                break
            if offline_only and not getattr(engine.capabilities, "offline", False):
                continue
            if only is not None and engine.id not in only:
                continue
            if not runner.usable(retry):
                if engine.is_configured() and runner.breaker.remaining() > 0:
                    paused = runner.last_error or EngineError(f"{engine.label} is paused after errors", ErrorKind.NETWORK,
                                                              runner.breaker.remaining())
                    for i in waiting:
                        errors.setdefault(i, paused)
                    if paused.kind is ErrorKind.NETWORK:
                        offline_paused.append(runner)
                continue
            asked = True
            ask(runner)
        if not asked:
            # A pause makes sense while another engine can answer. With all of them paused, the user would wait up to
            # five minutes after the network is back.
            for runner in offline_paused:
                if waiting:
                    ask(runner)
        nothing = EngineError("no translation engine is available", ErrorKind.NETWORK)
        return [done[i] if i in done else errors.get(i, nothing) for i in range(len(texts))]
