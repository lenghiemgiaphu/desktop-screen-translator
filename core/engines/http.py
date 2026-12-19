"""Tiny stdlib HTTP helper for the web engines (no third-party dependency, no key in any message)."""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional

from .base import EngineError, ErrorKind, kind_from_http_status, redact

USER_AGENT = "ContextualUITranslator/3.0 (+https://github.com/)"
MAX_RESPONSE_BYTES = 2_000_000


def request_json(url: str, *, payload: Optional[object] = None, headers: Optional[Dict[str, str]] = None,
                 timeout: float = 8.0, method: Optional[str] = None, form: Optional[Dict[str, str]] = None):
    """GET / POST ``url`` and parse the JSON answer. Raises :class:`EngineError` (never leaks headers)."""
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise ValueError("Only http and https URLs are allowed")
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    hdrs.update(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as resp: #nossec B310
            body = resp.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        retry = 0.0
        try:
            retry = float(exc.headers.get("Retry-After", 0) or 0)
        except (TypeError, ValueError):
            pass
        detail = ""
        try:
            detail = exc.read(300).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            pass
        raise EngineError(redact(f"HTTP {exc.code} {detail}".strip()), kind_from_http_status(exc.code), retry)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise EngineError(redact(f"network error: {getattr(exc, 'reason', exc)}"), ErrorKind.NETWORK)
    if len(body) > MAX_RESPONSE_BYTES:
        raise EngineError("response too large", ErrorKind.BAD_RESPONSE)
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise EngineError("the service did not answer with JSON", ErrorKind.BAD_RESPONSE)
