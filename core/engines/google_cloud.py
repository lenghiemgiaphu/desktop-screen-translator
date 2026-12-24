"""Google Cloud Translation, Basic (v2): the official API with the user's own key.

Not to be confused with :mod:`core.engines.google`, which uses the unofficial web endpoint without a key.
"""
from __future__ import annotations

from typing import Iterator, List, Optional, Sequence, Union

from . import codes
from .base import Capabilities, EngineContext, EngineError, EngineResult, ErrorKind, TranslationEngine
from .http import request_json

API_URL = "https://translation.googleapis.com/language/translate/v2"
MAX_STRINGS = 128                # hard limit of one request
MAX_CHARS = 5000                 # recommended size of one request


def _requests(texts: Sequence[str]) -> Iterator[List[str]]:
    """Split the lines so that each request respects both limits (one longer line travels alone)."""
    part: List[str] = []
    size = 0
    for text in texts:
        if part and (len(part) == MAX_STRINGS or size + len(text) > MAX_CHARS):
            yield part
            part, size = [], 0
        part.append(text)
        size += len(text)
    if part:
        yield part


def _reclassify(exc: EngineError) -> EngineError:
    """Google answers 400 to a wrong key and 403 to a used-up quota; the HTTP status alone would mislead the chain."""
    message = str(exc).lower()
    kind = exc.kind
    if "api key not valid" in message or "api key expired" in message:
        kind = ErrorKind.AUTH
    elif "user rate limit exceeded" in message:
        kind = ErrorKind.RATE_LIMIT
    elif "daily limit exceeded" in message:
        kind = ErrorKind.QUOTA
    return EngineError(str(exc), kind, exc.retry_after)


class GoogleCloudEngine(TranslationEngine):
    id = "google_cloud"
    label = "Google Cloud (API key)"
    capabilities = Capabilities(batch=True, detect_language=True, needs_key=True, offline=False)
    rate = 5.0
    privacy_note = "Sends the recognised text to Google Cloud Translation with your key. Google bills your account above its free allowance."

    def __init__(self, api_key: str = "", timeout: float = 10.0, endpoint: str = API_URL):
        self.api_key, self.timeout, self._url = api_key.strip(), timeout, endpoint

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        if not self.api_key:
            raise EngineError("Google Cloud key is not set", ErrorKind.AUTH)
        out: List[Union[str, EngineResult]] = []
        for part in _requests(texts):
            out.extend(self._translate(part, source, target))
        return out

    def _translate(self, texts: List[str], source: str, target: str) -> List[EngineResult]:
        # "text": the default is HTML, which would return "&amp;" and drop anything that looks like a tag
        body = {"q": texts, "target": target, "format": "text"}
        if source != "auto":
            body["source"] = source
        try:
            # the key goes into a header, not into the URL, so that no log or error message can quote it
            data = request_json(self._url, payload=body, headers={"X-goog-api-key": self.api_key}, timeout=self.timeout)
        except EngineError as exc:
            raise _reclassify(exc) from exc
        try:
            out = [EngineResult(str(i["translatedText"]).strip(), codes.to_app_code(i.get("detectedSourceLanguage", "")))
                   for i in data["data"]["translations"]]
        except (KeyError, TypeError, AttributeError):
            raise EngineError("unexpected Google Cloud answer", ErrorKind.BAD_RESPONSE)
        if len(out) != len(texts) or not all(r.text for r in out):
            raise EngineError("Google Cloud returned the wrong number of lines", ErrorKind.BAD_RESPONSE)
        return out
