"""Google Translate through ``deep-translator`` (unofficial web endpoint; the historical default)."""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence, Union

from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine, classify_exception, public_message


def default_backend(text: str, source: str, target: str) -> str:
    from deep_translator import GoogleTranslator          # lazy: the app starts without it
    return GoogleTranslator(source=source, target=target).translate(text) or ""


class GoogleEngine(TranslationEngine):
    id = "google"
    label = "Google"
    capabilities = Capabilities(batch=True, detect_language=False, needs_key=False, offline=False)
    rate = 4.0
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
        if len(texts) > 1:
            joined = self._one("\n".join(texts), source, target)
            parts = [p.strip() for p in joined.replace("\r", "").split("\n")]
            if len(parts) == len(texts) and all(parts):
                return list(parts)
        out: List[Union[str, EngineResult]] = []
        for text in texts:
            value = self._one(text, source, target).strip()
            if not value:
                raise EngineError("empty translation", ErrorKind.BAD_RESPONSE)
            out.append(value)
        return out
