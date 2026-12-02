"""Privacy-first, allow-listed telemetry.

Design rules (each one is covered by a regression test in ``tests/``):

* **Allow-list, then validate.** Every event is reduced to a fixed set of typed
  fields (:func:`sanitize_payload`). A value is kept only if it passes a strict
  validator for its field (enum, token, UUID, bounded integer, ...); anything
  else is *dropped*, never "cleaned up". Free text therefore cannot travel, no
  matter what a caller passes in.
* **No exception messages, no source paths.** Errors are reported as the
  exception class name plus ``file.py:line:function`` frames
  (:func:`exception_payload`). Messages (which may embed OCR text or file
  names) and directory names (which contain the Windows user name) are never
  part of an event.
* **Opt-out is immediate.** Disabling telemetry discards everything already
  queued; the worker re-checks the flag right before every request.
* **Never blocks the app.** Requests run on a daemon thread with a short
  timeout and shutdown waits at most ``timeout`` seconds in total.
* **Injectable transport**, so the whole pipeline is unit-tested offline.
"""
from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
import traceback
import urllib.request
from typing import Callable, Dict, Optional

from .context_detector import DOMAIN_OVERRIDE_CHOICES, DOMAINS

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- schema
# Field -> validator kind. ``ts`` is deliberately absent: the database stamps
# each row with ``now()`` so a client can never forge or back-date an event.
_COMMON_FIELDS: Dict[str, str] = {
    "device_uuid": "uuid",
    "app_version": "version",
}
_FIELDS: Dict[str, Dict[str, str]] = {
    "translation_events": {
        "source": "enum:source",
        "latency_ms": "int:600000",
        "ocr_ms": "int:600000",
        "api_ms": "int:600000",
        "render_ms": "int:600000",
        "line_count": "int:500",
        "glossary_hit": "bool",
        "is_ocr_empty": "bool",
        "is_low_confidence": "bool",
        "context_domain": "enum:domain",
        "target_lang": "code",
    },
    "feature_events": {
        "feature": "enum:feature",
        "detail": "token",
    },
    "session_events": {
        "event": "enum:event",
        "duration_s": "int:31536000",
        "reason": "token",
        "last_session_clean": "bool",
    },
    "error_events": {
        "error_type": "errtype",
        "stack": "stack",
    },
}

_ENUMS: Dict[str, frozenset] = {
    "source": frozenset({"glossary", "google", "cache", "error"}),
    "domain": frozenset(set(DOMAINS) | {d for d, _ in DOMAIN_OVERRIDE_CHOICES if d}),
    "feature": frozenset({"pin_toggle", "domain_lock", "save_to_glossary",
                          "history_open", "glossary_export", "tts_play"}),
    "event": frozenset({"start", "stop"}),
}

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_VERSION_RE = re.compile(r"^[0-9A-Za-z.+-]{1,20}$")
_TOKEN_RE = re.compile(r"^[a-z0-9_]{1,24}$")
_CODE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")
_ERRTYPE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,79}$")
# one stack frame: ``file.py:123:function`` (no directories, no source code)
_FRAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,60}:\d{1,6}:[A-Za-z0-9_<>.\-]{1,60}$")

STACK_MAX_FRAMES = 8
STACK_MAX_CHARS = 1500


def is_valid_uuid(value: object) -> bool:
    return isinstance(value, str) and bool(_UUID_RE.match(value))


# --------------------------------------------------------------------- validators
def _clean_int(value: object, limit: int) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        number = int(float(value)) if isinstance(value, (int, float, str)) else None
    except (TypeError, ValueError, OverflowError):
        return None
    if number is None or number < 0:
        return None
    return min(number, limit)


def _clean_bool(value: object) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
        return value.strip().lower() in ("true", "1")
    return None


def _clean_stack(value: object) -> Optional[str]:
    """Keep only frame-shaped lines; a raw traceback collapses to nothing."""
    if not isinstance(value, str):
        return None
    frames = [ln.strip() for ln in value.splitlines() if _FRAME_RE.match(ln.strip())]
    text = "\n".join(frames[-STACK_MAX_FRAMES:])[:STACK_MAX_CHARS]
    return text or None


def _clean_value(kind: str, value: object):
    """Return the validated value, or ``None`` when it must be dropped."""
    if kind.startswith("int:"):
        return _clean_int(value, int(kind[4:]))
    if kind == "bool":
        return _clean_bool(value)
    if kind == "stack":
        return _clean_stack(value)
    if not isinstance(value, str):
        return None
    if kind.startswith("enum:"):
        return value if value in _ENUMS[kind[5:]] else None
    patterns = {"uuid": _UUID_RE, "version": _VERSION_RE, "token": _TOKEN_RE,
                "code": _CODE_RE, "errtype": _ERRTYPE_RE}
    pattern = patterns.get(kind)
    return value if pattern is not None and pattern.match(value) else None


def sanitize_payload(table: str, payload: dict) -> dict:
    """Reduce ``payload`` to the allow-listed, *validated* fields of ``table``.

    Unknown keys and unknown tables yield nothing; values that fail their
    validator are dropped (never truncated or "repaired").
    """
    fields = _FIELDS.get(table)
    if fields is None or not isinstance(payload, dict):
        return {}
    allowed = {**_COMMON_FIELDS, **fields}
    clean: dict = {}
    for key, kind in allowed.items():
        if key not in payload or payload[key] is None:
            continue
        value = _clean_value(kind, payload[key])
        if value is not None:
            clean[key] = value
    return clean


# ------------------------------------------------------------------ error payloads
def format_frames(tb, limit: int = STACK_MAX_FRAMES) -> str:
    """``file.py:line:function`` per frame: no directories, no source lines, no locals."""
    try:
        frames = traceback.extract_tb(tb)[-limit:]
    except Exception:  # noqa: BLE001 - a broken traceback must not break reporting
        return ""
    lines = []
    for frame in frames:
        base = re.split(r"[\\/]", frame.filename or "")[-1]
        lines.append(f"{base}:{frame.lineno}:{frame.name}")
    return "\n".join(lines)


def exception_payload(exc_type, exc_tb) -> dict:
    """Metadata-only description of an uncaught exception (class name + frames)."""
    name = getattr(exc_type, "__name__", "") or "Exception"
    return {"error_type": name, "stack": format_frames(exc_tb)}


# ----------------------------------------------------------------------- transport
def _valid_endpoint(url: str) -> bool:
    return url.startswith("https://") or url.startswith(("http://localhost", "http://127.0.0.1"))


def _default_post(url: str, payload: dict, api_key: str = "") -> None:
    """POST ``payload`` to ``url`` (Supabase REST) with the anon-key headers."""
    if not _valid_endpoint(url):
        raise ValueError("telemetry endpoint must be https")
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Prefer", "return=minimal")
    if api_key:
        req.add_header("apikey", api_key)
        req.add_header("Authorization", f"Bearer {api_key}")
    with urllib.request.urlopen(req, timeout=3) as resp:  # noqa: S310 - scheme checked above
        resp.read()


class TelemetryDispatcher:
    """Queue sanitized events and POST them from a daemon thread.

    When disabled (no URL / key, invalid device id, or the user opted out)
    every method is a no-op.
    """

    def __init__(self, url: str, api_key: str, device_uuid: str, app_version: str,
                 transport: Optional[Callable[[str, dict], None]] = None,
                 enabled: bool = True, maxsize: int = 200):
        self._url = (url or "").strip()
        self._api_key = (api_key or "").strip()
        self._device_uuid = device_uuid or ""
        self._app_version = app_version or ""
        self._configured = bool(self._url and self._api_key and is_valid_uuid(self._device_uuid)
                                and _valid_endpoint(self._url))
        self._enabled = bool(enabled and self._configured)
        self._queue: "queue.Queue" = queue.Queue(maxsize=maxsize)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._dropped = 0
        if transport is None:
            key = self._api_key
            transport = lambda u, p: _default_post(u, p, key)  # noqa: E731
        self._transport = transport

    # ------------------------------------------------------------------ state
    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def configured(self) -> bool:
        """True when an endpoint, key and valid device id exist (i.e. telemetry *could* run)."""
        return self._configured

    @property
    def dropped(self) -> int:
        """Number of *new* events discarded because the queue was full."""
        return self._dropped

    def set_enabled(self, enabled: bool) -> None:
        """Toggle at runtime (settings dialog). Opting out discards queued events."""
        self._enabled = bool(enabled and self._configured)
        if self._enabled:
            self.start()
        else:
            self._discard_pending()

    def _discard_pending(self) -> None:
        try:
            while True:
                self._queue.get_nowait()
                self._queue.task_done()
        except queue.Empty:
            pass

    # -------------------------------------------------------------- lifecycle
    def start(self) -> None:
        with self._lock:
            if not self._enabled or (self._thread is not None and self._thread.is_alive()):
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="telemetry", daemon=True)
            self._thread.start()

    def emit(self, table: str, payload: dict) -> None:
        if not self._enabled:
            return
        event = {**payload, "device_uuid": self._device_uuid, "app_version": self._app_version}
        clean = sanitize_payload(table, event)
        if not clean:
            return
        try:
            self._queue.put_nowait((table, clean))
        except queue.Full:
            with self._lock:
                self._dropped += 1

    def flush(self, timeout: float = 1.0) -> bool:
        """Wait until the queue is empty or ``timeout`` elapses. True when drained."""
        if not self._enabled:
            return True
        deadline = time.monotonic() + max(0.0, timeout)
        with self._queue.all_tasks_done:
            while self._queue.unfinished_tasks:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._queue.all_tasks_done.wait(remaining)
        return True

    def stop(self, timeout: float = 1.0) -> None:
        """Drain what is left, but never block longer than ``timeout`` seconds in total."""
        thread = self._thread
        if thread is None:
            return
        self._stop.set()
        thread.join(timeout)
        self._thread = None
        self._enabled = False            # no more events after shutdown

    # ----------------------------------------------------------------- worker
    def _run(self) -> None:
        while True:
            try:
                table, payload = self._queue.get(timeout=0.2)
            except queue.Empty:
                if self._stop.is_set():
                    return
                continue
            try:
                if self._enabled:        # re-checked per event: opt-out wins over the queue
                    self._transport(f"{self._url.rstrip('/')}/{table}", payload)
            except Exception:  # noqa: BLE001 - telemetry must never crash the app
                log.debug("telemetry post failed", exc_info=True)
            finally:
                self._queue.task_done()
