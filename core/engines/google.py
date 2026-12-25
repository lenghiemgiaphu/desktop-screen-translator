"""Google Translate through ``deep-translator`` (unofficial web endpoint; the historical default)."""
from __future__ import annotations

import importlib
from types import ModuleType
from typing import Any, Callable, List, Optional, Sequence, Union

from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine, classify_exception, public_message


REQUEST_TIMEOUT_S = 10.0         # slightly longer than the engine's own time budget, so the caller gives up first


class _TimedRequests:
    """The ``requests`` module with a default timeout for ``get``."""

    def __init__(self, module: ModuleType):
        self._module = module

    def __getattr__(self, name: str) -> Any:
        return getattr(self._module, name)

    def get(self, *args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("timeout", REQUEST_TIMEOUT_S)
        return self._module.get(*args, **kwargs)


def _limit_request_time() -> None:
    """``deep-translator`` sends its requests without a timeout. A connection that dies silently (sleep, change of network) then
    blocks its thread for ever, and after a few of them the engine would refuse to work until the application is restarted."""
    module: Any = importlib.import_module("deep_translator.google")
    if isinstance(getattr(module, "requests", None), ModuleType):
        module.requests = _TimedRequests(module.requests)


def default_backend(text: str, source: str, target: str) -> str:
    from deep_translator import GoogleTranslator          # lazy: the app starts without it
    _limit_request_time()
    return GoogleTranslator(source=source, target=target).translate(text) or ""


class GoogleEngine(TranslationEngine):
    id = "google"
    label = "Google"
    capabilities = Capabilities(batch=True, detect_language=False, needs_key=False, offline=False)
    rate = 4.0
    per_line_fallback = True                               # the service sometimes merges or splits lines
    privacy_note = ("Sends the recognised text to Google's public web translation endpoint (unofficial, may be "
                    "rate-limited or blocked).")

    def __init__(self, backend: Optional[Callable[[str, str, str], str]] = None):
        self._backend = backend or default_backend

    def _one(self, text: str, source: str, target: str) -> str:
        try:
            return self._backend(text, source, target) or ""
        except EngineError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise EngineError(public_message(exc)[:160] or type(exc).__name__, classify_exception(exc))

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        """One request for all lines, joined by line breaks."""
        answer = self._one("\n".join(texts), source, target).replace("\r", "").strip()
        parts = [p.strip() for p in answer.split("\n")] if len(texts) > 1 else [answer]
        if len(parts) != len(texts) or not all(parts):
            raise EngineError("empty translation" if not answer else "the lines were merged or split", ErrorKind.BAD_RESPONSE)
        return list(parts)
