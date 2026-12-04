"""API keys live in the Windows Credential Manager through ``keyring`` (lazy, optional).

Never in ``config.json``, logs or telemetry. When ``keyring`` is not installed the key is kept in
memory for the running session only (and an environment variable ``CUT_KEY_<NAME>`` is honoured, handy
for CI). Qt-free.
"""
from __future__ import annotations

import logging
import os
from typing import Dict, Optional

from .engines.base import register_secret

log = logging.getLogger(__name__)
SERVICE = "ContextualUITranslator"

_session: Dict[str, str] = {}
_UNSET = object()
_keyring = _UNSET


def _load_keyring():
    global _keyring
    if _keyring is _UNSET:
        try:
            import keyring as module   # type: ignore[import-not-found]
            _keyring = module
        except Exception:  # noqa: BLE001 - ImportError or a broken backend
            _keyring = None
    return _keyring


def backend_name() -> str:
    """``"keyring"`` when keys persist in the OS vault, else ``"session"`` (memory only)."""
    return "keyring" if _load_keyring() is not None else "session"


def get_secret(name: str) -> str:
    env = os.environ.get("CUT_KEY_" + name.upper())
    if env:
        register_secret(name, env)
        return env
    kr = _load_keyring()
    value = ""
    if kr is not None:
        try:
            value = kr.get_password(SERVICE, name) or ""
        except Exception as exc:  # noqa: BLE001
            log.warning("could not read the %s key from the credential vault (%s)", name, type(exc).__name__)
    value = value or _session.get(name, "")
    register_secret(name, value)
    return value


def set_secret(name: str, value: str) -> bool:
    """Store ``value`` (empty = delete). Returns True when it was persisted in the vault."""
    value = (value or "").strip()
    register_secret(name, value)
    kr = _load_keyring()
    if not value:
        _session.pop(name, None)
        if kr is not None:
            try:
                kr.delete_password(SERVICE, name)
            except Exception:  # noqa: BLE001 - PasswordDeleteError when it never existed
                pass
        return True
    _session[name] = value
    if kr is None:
        return False
    try:
        kr.set_password(SERVICE, name, value)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("could not store the %s key in the credential vault (%s)", name, type(exc).__name__)
        return False


def has_secret(name: str) -> bool:
    return bool(get_secret(name))


def reset_for_tests(keyring_module: Optional[object] = _UNSET) -> None:
    global _keyring
    _session.clear()
    _keyring = keyring_module
