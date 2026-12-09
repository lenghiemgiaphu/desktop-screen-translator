"""LibreTranslate (self-hosted or any instance the user trusts). Open-source (AGPL) server; the app only
speaks its HTTP API. The public instance may require an API key - self-hosting is the private option."""
from __future__ import annotations

from typing import List, Optional, Sequence, Union

from . import codes
from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine
from ..netpolicy import endpoint_allowed
from .http import request_json


class LibreTranslateEngine(TranslationEngine):
    id = "libretranslate"
    label = "LibreTranslate"
    capabilities = Capabilities(batch=True, detect_language=True, needs_key=False, offline=False)
    rate = 3.0
    privacy_note = "Sends the recognised text to the LibreTranslate server you configured (self-host to keep it local)."

    def __init__(self, endpoint: str = "", api_key: str = "", timeout: float = 10.0, allow_lan_http: bool = False):
        self.endpoint = endpoint.strip().rstrip("/")
        self.allow_lan_http = bool(allow_lan_http)
        self.api_key, self.timeout = api_key.strip(), timeout

    def is_configured(self) -> bool:
        return endpoint_allowed(self.endpoint, self.allow_lan_http)

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        if not self.is_configured():
            raise EngineError("LibreTranslate endpoint is not configured", ErrorKind.AUTH)
        body = {"q": list(texts), "source": "auto" if source == "auto" else codes.libre(source),
                "target": codes.libre(target), "format": "text"}
        if self.api_key:
            body["api_key"] = self.api_key
        data = request_json(self.endpoint + "/translate", payload=body, timeout=self.timeout)
        try:
            translated = data["translatedText"]
            detected = data.get("detectedLanguage")
        except (KeyError, TypeError, AttributeError):
            raise EngineError("unexpected LibreTranslate answer", ErrorKind.BAD_RESPONSE)
        if isinstance(translated, str):
            translated = [translated]
        if not isinstance(translated, list) or len(translated) != len(texts) \
                or not all(isinstance(t, str) and t.strip() for t in translated):
            raise EngineError("LibreTranslate returned the wrong number of lines", ErrorKind.BAD_RESPONSE)
        langs: List[str] = [""] * len(texts)
        if isinstance(detected, list) and len(detected) == len(texts):
            langs = [codes.to_app_code(d.get("language", "")) if isinstance(d, dict) else "" for d in detected]
        elif isinstance(detected, dict):
            langs = [codes.to_app_code(detected.get("language", ""))] * len(texts)
        return [EngineResult(t.strip(), l) for t, l in zip(translated, langs)]
