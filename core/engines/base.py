"""Translation engine interface, error taxonomy and the secret-redaction helpers (Qt-free).

An *engine* turns a list of strings into a list of translations. Everything that is common
(ordering, pacing, retries, circuit breaking, fallback) lives in :mod:`core.engines.chain`, so
an engine only has to talk to one backend and raise :class:`EngineError` with the right
:class:`ErrorKind`.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple, Union


class ErrorKind(str, Enum):
    RATE_LIMIT = "rate_limit"
    NETWORK = "network"
    BAD_RESPONSE = "bad_response"
    AUTH = "auth"            # missing / rejected API key: retrying is pointless
    QUOTA = "quota"          # paid / free quota used up: retrying today is pointless


class EngineError(RuntimeError):
    """A backend failure with a classified ``kind`` (message never contains a secret)."""

    def __init__(self, message: str, kind: ErrorKind = ErrorKind.NETWORK, retry_after: float = 0.0):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after


_URL = re.compile(r"(?i)\burl: \S+|https?://\S+|/\S*\?\S*=\S*")
_HTTP_STATUS = re.compile(r"\bHTTP (\d{3})\b")


def public_message(exc: BaseException) -> str:
    """``str(exc)`` without the text that was being translated.

    ``deep_translator`` starts its messages with that text and ``requests`` quotes the whole URL (``...&q=<text>``), so
    neither may reach the log, and neither may be searched for words like "403" to find out what went wrong."""
    message = getattr(exc, "message", None)
    if hasattr(exc, "val") and isinstance(message, str):          # deep_translator.exceptions.BaseError
        return message
    text = str(exc)
    url = _URL.search(text)
    return text if url is None else text[:url.start()] + "<url>"      # cut the rest: the text may contain spaces or line breaks


def failure_label(exc: BaseException) -> str:
    """What the log says about a failed request: its kind, exception class and HTTP status, never its message."""
    source = exc.__cause__ or exc.__context__ or exc if isinstance(exc, EngineError) else exc
    status = _HTTP_STATUS.match(str(exc)) if isinstance(exc, EngineError) else None
    label = f"kind={classify_exception(exc).value}, error={type(source).__name__}"
    return f"{label}, http={status.group(1)}" if status else label


def kind_from_http_status(status: int) -> ErrorKind:
    if status in (401, 403):
        return ErrorKind.AUTH
    if status == 456:                       # DeepL: quota exceeded
        return ErrorKind.QUOTA
    if status == 402:
        return ErrorKind.QUOTA
    if status in (408, 425, 429):
        return ErrorKind.RATE_LIMIT
    if 500 <= status < 600:
        return ErrorKind.NETWORK
    return ErrorKind.BAD_RESPONSE


_RATE_HINTS = ("429", "too many requests", "toomanyrequests", "rate limit", "ratelimit", "requests per second")
_QUOTA_HINTS = ("quota", "limit exceeded", "out of credit", "insufficient_quota", "billing")
_AUTH_HINTS = ("401", "403", "unauthorized", "forbidden", "invalid api key", "invalid_api_key", "authentication")


def classify_exception(exc: BaseException) -> ErrorKind:
    """Best-effort classification of any exception (engines raise :class:`EngineError` directly)."""
    if isinstance(exc, EngineError):
        return exc.kind
    text = f"{type(exc).__name__} {public_message(exc)}".lower()
    if any(h in text for h in _RATE_HINTS):
        return ErrorKind.RATE_LIMIT
    if any(h in text for h in _QUOTA_HINTS):
        return ErrorKind.QUOTA
    if any(h in text for h in _AUTH_HINTS):
        return ErrorKind.AUTH
    if "empty translation" in text or "bad response" in text or "no translation was found" in text:
        return ErrorKind.BAD_RESPONSE
    return ErrorKind.NETWORK


@dataclass(frozen=True)
class Capabilities:
    batch: bool = True               # several lines per request
    detect_language: bool = False    # reports the detected source language
    needs_key: bool = False
    offline: bool = False
    sends_text_off_device: bool = True


@dataclass
class EngineContext:
    """What the engine may use to translate better (only text-level information, never pixels)."""
    app_label: str = ""              # e.g. "Visual Studio Code"
    domain: str = ""                 # context_detector domain, e.g. "ide"
    block_kind: str = "ui"           # "ui" (menu item / label) | "sentence"
    glossary_terms: Sequence[Tuple[str, str]] = field(default_factory=tuple)   # hard constraints (src, tgt)


@dataclass(frozen=True)
class EngineResult:
    text: str
    detected_lang: str = ""          # engine-reported source language ("" when unknown)


Outcome = Union[EngineResult, Exception]


class TranslationEngine(ABC):
    """One translation backend. ``translate_batch`` returns exactly one string / result per input."""

    id: str = ""
    label: str = ""
    capabilities: Capabilities = Capabilities()
    #: requests per second this backend tolerates (0 = unpaced, e.g. an offline model)
    rate: float = 4.0
    timeout: float = 8.0
    #: send the lines one by one when a batch comes back unusable (only for engines without a price per request)
    per_line_fallback: bool = False
    #: False for an engine that answers at once: a pause after errors would only keep the next lines from it
    pause_after_errors: bool = True
    #: one-line privacy notice shown in Settings next to the engine
    privacy_note: str = ""

    def is_configured(self) -> bool:
        """False when a required key / endpoint is missing (the chain skips the engine)."""
        return True

    def warm_up(self) -> None:  # noqa: B027 - optional
        """Lines may come soon: load slow modules now. Must not open a connection, nothing may be sent before there is a line."""

    @abstractmethod
    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        """``source`` is a code or ``"auto"``; ``target`` is the engine-neutral language code."""

    def test_connection(self) -> str:
        """Translate one word; returns the translation or raises :class:`EngineError`."""
        out = self.translate_batch(["Hello"], "en", "fr")
        first = out[0]
        return first.text if isinstance(first, EngineResult) else str(first)


def as_result(item: Union[str, EngineResult]) -> EngineResult:
    return item if isinstance(item, EngineResult) else EngineResult(str(item))


# ------------------------------------------------------------------- redaction
_SECRET_PATTERNS = (
    re.compile(r"(sk-[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(sk-ant-[A-Za-z0-9_\-]{12,})"),
    re.compile(r"([A-Fa-f0-9\-]{20,}:fx)"),
    re.compile(r"((?i:bearer|deepl-auth-key|key=)\s*[A-Za-z0-9_\-:.]{8,})"),
)
_registered: Dict[str, str] = {}


def register_secret(name: str, value: str) -> None:
    """Remember a live secret so :func:`redact` removes it from any text, whatever its format."""
    if value and len(value) >= 6:
        _registered[name] = value
    else:
        _registered.pop(name, None)


def redact(text: object) -> str:
    out = str(text)
    for value in sorted(_registered.values(), key=len, reverse=True):
        out = out.replace(value, "<key>")
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("<key>", out)
    return out


def clear_registered_secrets() -> None:      # for tests
    _registered.clear()
