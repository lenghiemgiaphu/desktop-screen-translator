"""Redacted diagnostics for the crash dialog / Settings > Advanced (safe to paste into a bug report).

Never included: device id, recognised or translated text, API keys / endpoints, file names of the user's
documents, the names of the applications, sites and window titles in the user's rules (only their number), the Windows
user name (paths are rewritten to ``<user>``). Exception messages are removed: they can quote the text on the screen.
"""
from __future__ import annotations

import getpass
import os
import platform
import re
import sys
from typing import Dict, Iterable, List, Mapping, Optional

_SECRET_KEYS = ("device_uuid", "supabase_anon_key", "supabase_url", "api_key", "key", "token", "password")
_DROP_KEYS = {"tesseract_path", "sync_folder"}                     # paths: reported only as <set>
_COUNT_ONLY = {"app_rules", "app_profiles", "web_rules", "custom_domains", "sensitive_processes", "sensitive_titles"}
_WIN_USER = re.compile(r"(?i)([A-Z]:[\\/]+Users[\\/]+)[^\\/\s\"']+")
_LOG_HEAD = re.compile(r"^(\d{4}-\d\d-\d\d [\d:,]+ [A-Z]+ [\w.]+: )(.*)$")
_TRANSLATION_LOGGERS = (" core.translator: ", " core.engines.chain: ")
_SAFE_FAILURE = re.compile(r"^kind=\w+, error=\w+(, http=\d{3})?(; falling back to per-line)?$")
_FRAME = re.compile(r'^\s*File "[^"]*", line \d+')
_EXCEPTION = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt|Exit|Warning|Timeout|NotFound|Requests))\b(: .*)?$")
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


def redact_traceback(text: str) -> List[str]:
    """Frames and exception classes only: an exception message or a source line can contain what was on the screen."""
    out: List[str] = []
    for line in (text or "").splitlines():
        error = _EXCEPTION.match(line.strip())
        if _FRAME.match(line) or line.startswith("Traceback "):
            out.append(redact_paths(line.rstrip()))
        elif error:
            out.append(error.group(1) + (": <message removed>" if error.group(2) else ""))
    return out


def redact_log(lines: Iterable[str]) -> List[str]:
    """Log lines for a report. Up to 4.1.0 a failed request was logged with the text to translate, sometimes over several
    lines, and old log files stay on disk: such details are cut, and lines without a log header are kept only as frames."""
    out: List[str] = []
    for line in lines:
        head = _LOG_HEAD.match(line.rstrip())
        if head is None:
            out.extend(redact_traceback(line))
            continue
        prefix, message = head.groups()
        if any(name in prefix for name in _TRANSLATION_LOGGERS) and " failed" in message:
            before, _, details = message.partition(" failed")
            details = details.lstrip(", ")
            message = f"{before} failed, {details}" if _SAFE_FAILURE.match(details) else f"{before} failed <details removed>"
        out.append(redact_paths(prefix + message))
    return out


def redact_config(values: Mapping[str, object]) -> Dict[str, object]:
    out: Dict[str, object] = {}
    for key, value in values.items():
        low = key.lower()
        if "hotkey" not in low and any(s in low for s in _SECRET_KEYS):
            out[key] = "<hidden>" if value else ""
        elif key in _DROP_KEYS:
            out[key] = "<set>" if value else ""
        elif key == "engine_settings":
            out[key] = {eid: sorted(v) for eid, v in value.items()} if isinstance(value, dict) else {}
        elif key.endswith(("_geometry", "_header_state")):
            continue                                              # noise, and screen names can identify a machine
        elif key in _COUNT_ONLY and isinstance(value, (dict, list)):
            out[key] = f"{len(value)} rule(s)"                    # names of the user's applications, sites and window titles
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
        lines += ["", "Last error:"] + redact_traceback(traceback_text)
    tail = redact_log(list(log_tail)[-40:])
    if tail:
        lines += ["", "Log tail:"] + ["  " + l for l in tail]
    return "\n".join(lines)


def package_versions(names=("PyQt5", "pytesseract", "PIL", "numpy", "deep_translator", "keyboard",
                            "rapidfuzz", "pypinyin", "keyring", "genanki", "openpyxl", "ctranslate2", "sentencepiece", "argostranslate",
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
