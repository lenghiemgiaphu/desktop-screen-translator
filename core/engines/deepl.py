"""DeepL API (user key). Free-plan keys end with ``:fx`` and use api-free.deepl.com."""
from __future__ import annotations

from typing import List, Optional, Sequence, Union

from . import codes
from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine
from .http import request_json

FREE_URL = "https://api-free.deepl.com/v2/translate"
PRO_URL = "https://api.deepl.com/v2/translate"


class DeepLEngine(TranslationEngine):
    id = "deepl"
    label = "DeepL"
    capabilities = Capabilities(batch=True, detect_language=True, needs_key=True, offline=False)
    rate = 5.0
    privacy_note = "Sends the recognised text and the application name to DeepL with your API key."

    def __init__(self, api_key: str = "", timeout: float = 10.0, endpoint: str = ""):
        self.api_key, self.timeout, self.endpoint = api_key.strip(), timeout, endpoint.strip()

    def is_configured(self) -> bool:
        return bool(self.api_key)

    @property
    def url(self) -> str:
        if self.endpoint:
            return self.endpoint
        return FREE_URL if self.api_key.endswith(":fx") else PRO_URL

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        if not self.api_key:
            raise EngineError("DeepL key is not set", ErrorKind.AUTH)
        body = {"text": list(texts), "target_lang": codes.deepl_target(target)}
        if source != "auto":
            body["source_lang"] = codes.deepl_source(source)
        if context and (context.app_label or context.domain):
            # DeepL's ``context`` parameter steers the translation and is not billed
            body["context"] = f"User interface text from {context.app_label or context.domain}"
        data = request_json(self.url, payload=body, timeout=self.timeout,
                            headers={"Authorization": f"DeepL-Auth-Key {self.api_key}"})
        try:
            items = data["translations"]
            out = [EngineResult(str(i["text"]).strip(), codes.to_app_code(i.get("detected_source_language", "")))
                   for i in items]
        except (KeyError, TypeError, AttributeError):
            raise EngineError("unexpected DeepL answer", ErrorKind.BAD_RESPONSE)
        if len(out) != len(texts) or not all(r.text for r in out):
            raise EngineError("DeepL returned the wrong number of lines", ErrorKind.BAD_RESPONSE)
        return list(out)
