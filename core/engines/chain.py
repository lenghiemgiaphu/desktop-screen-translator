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
                   classify_exception, redact)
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


def run_with_timeout(fn: Callable, timeout: float):
    """Run ``fn()`` in a daemon thread and give up after ``timeout`` seconds (a stuck socket cannot hang us)."""
    box: Dict[str, object] = {}

    def target() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the caller
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise EngineError(f"timed out after {timeout:.0f}s", ErrorKind.NETWORK)
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


class EngineRunner:
    """One engine plus its limiter and breaker."""

    def __init__(self, engine: TranslationEngine, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, rng: Callable[[], float] = random.random,
                 use_timeout_thread: bool = True):
        self.engine = engine
        self.clock, self.sleep, self.rng = clock, sleep, rng
        self.limiter = RateLimiter(engine.rate, clock, sleep) if engine.rate > 0 else None
        self.breaker = CircuitBreaker(clock)
        self.use_timeout_thread = use_timeout_thread
        self.last_error: Optional[EngineError] = None

    @property
    def usable(self) -> bool:
        return self.engine.is_configured() and self.breaker.allow()

    def run(self, texts: Sequence[str], source: str, target: str,
            context: Optional[EngineContext]) -> List[EngineResult]:
        started = self.clock()
        budget = self.engine.timeout
        for attempt in range(MAX_ATTEMPTS):
            if self.limiter is not None:
                wait_cap = None if attempt == 0 else max(0.0, budget - (self.clock() - started))
                if not self.limiter.acquire(max_wait=wait_cap):
                    err = EngineError("rate limiter budget exhausted", ErrorKind.RATE_LIMIT)
                    self._fail(err)
                    raise err
            try:
                call = lambda: self.engine.translate_batch(texts, source, target, context)  # noqa: E731
                raw = run_with_timeout(call, budget) if self.use_timeout_thread else call()
                results = [as_result(r) for r in (raw or [])]
                if len(results) != len(texts) or not all(r.text.strip() for r in results):
                    raise EngineError("wrong number of translations", ErrorKind.BAD_RESPONSE)
                self.breaker.success()
                return results
            except Exception as exc:  # noqa: BLE001
                kind = classify_exception(exc)
                err = exc if isinstance(exc, EngineError) else EngineError(redact(exc)[:160], kind)
                if kind is ErrorKind.RATE_LIMIT and attempt < MAX_ATTEMPTS - 1:
                    delay = max(getattr(err, "retry_after", 0.0), BACKOFF_BASE * (2 ** attempt) * (0.5 + self.rng()))
                    if delay <= budget - (self.clock() - started):
                        log.info("%s rate limited (try %d), backing off %.1fs", self.engine.id, attempt + 1, delay)
                        self.sleep(delay)
                        continue
                self._fail(err)
                raise err
        raise EngineError("retries exhausted", ErrorKind.RATE_LIMIT)    # pragma: no cover

    def _fail(self, err: EngineError) -> None:
        self.last_error = err
        self.breaker.failure(err.kind, err.retry_after)


class EngineChain:
    def __init__(self, engines: Sequence[TranslationEngine], *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, rng: Callable[[], float] = random.random,
                 use_timeout_thread: bool = True):
        self.runners = [EngineRunner(e, clock=clock, sleep=sleep, rng=rng, use_timeout_thread=use_timeout_thread)
                        for e in engines]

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
                        only: Optional[Sequence[str]] = None) -> List[Union[ChainOutcome, Exception]]:
        """One outcome per text. If every engine fails, every outcome is the last meaningful error.

        ``offline_only`` (sensitive contexts) skips every engine that sends text off the machine; ``only`` (an
        application profile) restricts the chain to those engine ids, keeping the chain's order."""
        if not texts:
            return []
        last: Optional[EngineError] = None
        for runner in self.runners:
            if offline_only and not getattr(runner.engine.capabilities, "offline", False):
                continue
            if only is not None and runner.engine.id not in only:
                continue
            if not runner.usable:
                if runner.engine.is_configured() and runner.breaker.remaining() > 0 and last is None:
                    last = runner.last_error or EngineError(f"{runner.engine.label} is paused after errors",
                                                            ErrorKind.NETWORK, runner.breaker.remaining())
                continue
            try:
                results = runner.run(texts, source, target, context)
            except EngineError as err:
                log.info("engine %s failed (%s: %s); trying the next one", runner.engine.id, err.kind.value,
                         redact(err))
                last = err if (last is None or err.kind is not ErrorKind.AUTH) else last
                continue
            return [ChainOutcome(r.text, runner.engine.id, runner.engine.label, r.detected_lang) for r in results]
        failure = last or EngineError("no translation engine is available", ErrorKind.NETWORK)
        return [failure] * len(texts)
