"""Redacted diagnostics for the crash dialog / Settings > Advanced (safe to paste into a bug report).

Never included: device id, recognised or translated text, API keys / endpoints, file names of the user's
documents, the Windows user name (paths are rewritten to ``<user>``).
"""
from __future__ import annotations

import getpass
import os
import platform
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional

_SECRET_KEYS = ("device_uuid", "supabase_anon_key", "supabase_url", "api_key", "key", "token", "password")
_DROP_KEYS = {"tesseract_path", "sync_folder"}                     # paths: reported only as <set>
_WIN_USER = re.compile(r"(?i)([A-Z]:[\\/]+Users[\\/]+)[^\\/\s\"']+")
_POSIX_USER = re.compile(r"(/(?:home|Users)/)[^/\s\"']+")


def redact_paths(text: str, extra_names: Iterable[str] = ()) -> str:
    out = _WIN_USER.sub(r"\1<user>", text or "")
    out = _POSIX_USER.sub(r"\1<user>", out)
    names = {n for n in list(extra_names) + [_safe_user()] if n and len(n) >= 3}
    for name in sorted(names, key=len, reverse=True):
        out = re.sub(re.escape(name), "<user>", out, flags=re.IGNORECASE)
    return out


def _safe_user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001
        return os.environ.get("USERNAME", "") or os.environ.get("USER", "")


def redact_config(values: Mapping[str, object]) -> Dict[str, object]:
    out: Dict[str, object] = {}
    for key, value in values.items():
        low = key.lower()
        if any(s in low for s in _SECRET_KEYS):
            out[key] = "<hidden>" if value else ""
        elif key in _DROP_KEYS:
            out[key] = "<set>" if value else ""
        elif key == "engine_settings":
            out[key] = {eid: sorted(v) for eid, v in value.items()} if isinstance(value, dict) else {}
        elif key in ("overlay_geometry", "glossary_geometry", "database_geometry") or key.endswith("_header_state"):
            continue                                              # noise, and screen names can identify a machine
        elif key == "app_rules" and isinstance(value, dict):
            out[key] = f"{len(value)} rule(s)"
        else:
            out[key] = value
    return out


def build_report(config_values: Mapping[str, object], *, app_version: str, versions: Optional[Mapping[str, str]] = None,
                 counts: Optional[Mapping[str, int]] = None, traceback_text: str = "", log_tail: Iterable[str] = (),
                 extra: Optional[Mapping[str, object]] = None) -> str:
    lines: List[str] = [f"Contextual UI Screen Translator {app_version}",
                        f"Python {platform.python_version()} on {platform.system()} {platform.release()}",
                        f"Frozen build: {bool(getattr(sys, 'frozen', False))}"]
    for name, ver in sorted((versions or {}).items()):
        lines.append(f"{name}: {ver}")
    for name, n in sorted((counts or {}).items()):
        lines.append(f"{name}: {n}")
    for key, value in (extra or {}).items():
        lines.append(f"{key}: {value}")
    lines.append("")
    lines.append("Settings (redacted):")
    for key, value in sorted(redact_config(config_values).items()):
        lines.append(f"  {key}: {value}")
    if traceback_text:
        lines += ["", "Last error:", redact_paths(traceback_text)]
    tail = [redact_paths(l.rstrip()) for l in list(log_tail)[-40:]]
    if tail:
        lines += ["", "Log tail:"] + ["  " + l for l in tail]
    return "\n".join(lines)


def package_versions(names=("PyQt5", "pytesseract", "PIL", "numpy", "deep_translator", "keyboard",
                            "rapidfuzz", "pypinyin", "keyring", "genanki", "openpyxl", "argostranslate",
                            "rapidocr_onnxruntime")) -> Dict[str, str]:
    import importlib
    out: Dict[str, str] = {}
    for name in names:
        try:
            mod = importlib.import_module(name)
            out[name] = str(getattr(mod, "__version__", None) or getattr(mod, "PYQT_VERSION_STR", None) or "installed")
        except Exception:  # noqa: BLE001
            out[name] = "not installed"
    return out
