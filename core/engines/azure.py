"""Azure AI Translator (user key + region)."""
from __future__ import annotations

import urllib.parse
from typing import List, Optional, Sequence, Union

from . import codes
from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine
from ..netpolicy import endpoint_allowed
from .http import request_json

DEFAULT_ENDPOINT = "https://api.cognitive.microsofttranslator.com"


class AzureEngine(TranslationEngine):
    id = "azure"
    label = "Azure Translator"
    capabilities = Capabilities(batch=True, detect_language=True, needs_key=True, offline=False)
    rate = 5.0
    privacy_note = "Sends the recognised text to Microsoft Azure Translator with your key."

    def __init__(self, api_key: str = "", region: str = "", endpoint: str = DEFAULT_ENDPOINT, timeout: float = 10.0):
        self.api_key, self.region, self.timeout = api_key.strip(), region.strip(), timeout
        self.endpoint = (endpoint or DEFAULT_ENDPOINT).strip().rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key) and endpoint_allowed(self.endpoint)

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        if not self.api_key:
            raise EngineError("Azure key is not set", ErrorKind.AUTH)
        params = {"api-version": "3.0", "to": codes.azure(target), "textType": "plain"}
        if source != "auto":
            params["from"] = codes.azure(source)
        headers = {"Ocp-Apim-Subscription-Key": self.api_key}
        if self.region:
            headers["Ocp-Apim-Subscription-Region"] = self.region
        data = request_json(f"{self.endpoint}/translate?{urllib.parse.urlencode(params)}",
                            payload=[{"Text": t} for t in texts], headers=headers, timeout=self.timeout)
        if not isinstance(data, list) or len(data) != len(texts):
            raise EngineError("Azure returned the wrong number of lines", ErrorKind.BAD_RESPONSE)
        out: List[Union[str, EngineResult]] = []
        for item in data:
            try:
                text = str(item["translations"][0]["text"]).strip()
                det = codes.to_app_code((item.get("detectedLanguage") or {}).get("language", ""))
            except (KeyError, IndexError, TypeError, AttributeError):
                raise EngineError("unexpected Azure answer", ErrorKind.BAD_RESPONSE)
            if not text:
                raise EngineError("empty translation", ErrorKind.BAD_RESPONSE)
            out.append(EngineResult(text, det))
        return out
