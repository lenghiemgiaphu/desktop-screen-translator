"""Guard rails: sensitive contexts and per-application profiles (v3.1, Qt-free).

* **Sensitive contexts** - when the foreground window is a password manager (built-in list, fully visible and
  editable in Settings) the app must leave no trace: no history record, no translation-memory persistence and no
  online engine (only the Glossary / Packs / Database / offline engine answer). The popup shows a shield badge.
* **Application profiles** - ``{process.exe: {target_lang, engines, ocr_engine, compact, domain}}`` applied when a
  capture starts, so e.g. Acrobat always translates to Vietnamese with the offline engine.

Matching uses plain, case-insensitive text (no regular expressions). Window titles are only compared here; they
are never stored or logged.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import context_detector as cd
from .languages import LANG_MAP

BUILTIN_PROCESSES: Tuple[str, ...] = (
    "1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "lastpass.exe", "dashlane.exe",
    "enpass.exe", "nordpass.exe", "roboform.exe", "keeper.exe", "protonpass.exe", "psono.exe",
)
BUILTIN_TITLE_KEYWORDS: Tuple[str, ...] = (
    "1password", "bitwarden", "keepass", "lastpass", "dashlane", "enpass", "nordpass", "password manager",
)
MAX_LIST = 100
OCR_CHOICES = ("auto", "tesseract", "windows", "onnx")
MAX_PROFILES = 60


def sanitize_text_list(raw, *, lower: bool = True, max_items: int = MAX_LIST, max_len: int = 80) -> List[str]:
    """Distinct, trimmed, length-capped strings (order kept); anything that is not a string is dropped."""
    out: List[str] = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, str):
            continue
        text = re.sub(r"[\x00-\x1f]", "", item).strip()
        text = text.lower() if lower else text
        if text and len(text) <= max_len and text not in out:
            out.append(text)
        if len(out) >= max_items:
            break
    return out


def sanitize_process_list(raw) -> List[str]:
    return [p for p in (cd.process_basename(x) for x in sanitize_text_list(raw)) if p]


def match_sensitive(process_name: str, window_title: str, processes: Sequence[str],
                    titles: Sequence[str]) -> Optional[str]:
    """``"process"`` / ``"title"`` when the foreground window is sensitive, else ``None``."""
    exe = cd.process_basename(process_name or "")
    if exe and exe in {p.lower() for p in processes}:
        return "process"
    low = (window_title or "").casefold()
    if low and any(k and k.casefold() in low for k in titles):
        return "title"
    return None


def sanitize_app_profiles(raw, valid_domains: Iterable[str]) -> Dict[str, Dict[str, object]]:
    """Valid ``{process.exe: profile}``; unknown keys / values inside a profile are dropped, empty profiles too."""
    out: Dict[str, Dict[str, object]] = {}
    if not isinstance(raw, dict):
        return out
    domains = set(valid_domains)
    for proc, spec in raw.items():
        name = cd.process_basename(str(proc))
        if not name or len(name) > 80 or not isinstance(spec, dict):
            continue
        prof: Dict[str, object] = {}
        lang = spec.get("target_lang")
        if isinstance(lang, str) and lang in LANG_MAP:
            prof["target_lang"] = lang
        engines = sanitize_text_list(spec.get("engines"), max_items=10, max_len=24)
        if engines:
            prof["engines"] = engines
        if spec.get("ocr_engine") in OCR_CHOICES:
            prof["ocr_engine"] = spec["ocr_engine"]
        if isinstance(spec.get("compact"), bool):
            prof["compact"] = spec["compact"]
        domain = spec.get("domain")
        if isinstance(domain, str) and domain.strip().lower() in domains:
            prof["domain"] = domain.strip().lower()
        if prof:
            out[name] = prof
        if len(out) >= MAX_PROFILES:
            break
    return out


def resolve_profile(process_name: str, profiles: Dict[str, Dict[str, object]]) -> Dict[str, object]:
    """The profile of ``process_name`` (a copy), or ``{}``."""
    return dict(profiles.get(cd.process_basename(process_name or ""), {}))
