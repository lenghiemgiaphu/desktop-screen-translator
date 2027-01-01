"""MyMemory (translated.net) public API: free, no key; an optional e-mail raises the daily quota.

Terms (as last checked by the author - verify before relying on them): anonymous use has a small daily
character allowance, a request is limited to about 500 bytes, and quality is that of a translation memory
(good for short UI strings, uneven for sentences). Text is sent to translated.net.
"""
from __future__ import annotations

import urllib.parse
from typing import List, Optional, Sequence, Union

from . import codes
from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine
from .http import request_json
from ..langguess import UNDETERMINED, detect_source_lang

ENDPOINT = "https://api.mymemory.translated.net/get"
MAX_BYTES = 480
ASSUMED_SOURCE = "en"            # Latin text whose language cannot be told: most interfaces and tutorials are in English


def source_code(text: str) -> str:
    """The language of a line for ``langpair``. The translator passes "auto" for everything but CJK text, and this service
    needs a language, so it is guessed on this computer."""
    guess = detect_source_lang(text).code
    return ASSUMED_SOURCE if guess == UNDETERMINED else codes.to_app_code(guess)


class MyMemoryEngine(TranslationEngine):
    id = "mymemory"
    label = "MyMemory"
    capabilities = Capabilities(batch=False, detect_language=False, needs_key=False, offline=False)
    rate = 2.0
    privacy_note = "Sends the recognised text to api.mymemory.translated.net (free tier, small daily quota)."

    def __init__(self, email: str = "", endpoint: str = ENDPOINT, timeout: float = 8.0):
        self.email, self.endpoint, self.timeout = email.strip(), endpoint, timeout

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        out: List[Union[str, EngineResult]] = []
        for text in texts:
            if len(text.encode("utf-8")) > MAX_BYTES:
                raise EngineError("text too long for MyMemory", ErrorKind.BAD_RESPONSE)
            spoken = source_code(text) if source == "auto" else source
            if spoken == target:
                out.append(text)                              # already in the target language: the service rejects equal pairs
                continue
            params = {"q": text, "langpair": f"{spoken}|{target}"}
            if self.email:
                params["de"] = self.email
            data = request_json(self.endpoint + "?" + urllib.parse.urlencode(params), timeout=self.timeout)
            status = data.get("responseStatus") if isinstance(data, dict) else None
            if status == 429 or (isinstance(status, str) and status.strip() == "429"):
                raise EngineError("MyMemory daily quota reached", ErrorKind.QUOTA)
            try:
                value = str(data["responseData"]["translatedText"]).strip()
            except (KeyError, TypeError):
                raise EngineError("unexpected MyMemory answer", ErrorKind.BAD_RESPONSE)
            if not value or "MYMEMORY WARNING" in value.upper():
                raise EngineError("MyMemory refused the request", ErrorKind.QUOTA)
            out.append(value)
        return out
