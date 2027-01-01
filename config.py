"""Persistent user settings (``config.json``) and Tesseract auto-discovery."""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from core import jsonsafe
from core.context_detector import BUILTIN_DOMAIN_NAMES, sanitize_app_rules, sanitize_custom_domains
from core.sensitive import (BUILTIN_PROCESSES, BUILTIN_TITLE_KEYWORDS, sanitize_app_profiles, sanitize_process_list,
                            sanitize_text_list)
from core.web_context import sanitize_web_rules
from core.engines.registry import DEFAULT_ORDER, sanitize_engine_list, sanitize_engine_settings
from core.integration import is_portable, portable_data_dir
from core.languages import DEFAULT_TARGET_LANG, LANG_MAP, PREFERRED_OCR_LANGS  # noqa: F401 (re-export)
from core.updates import DEFAULT_REPO, current_repo, valid_repo

log = logging.getLogger(__name__)

APP_VERSION = "4.3.2"

APP_NAME = "Contextual UI Screen Translator"
APP_SERVER_NAME = "ContextualUITranslatorSingleInstance_v3"
MAX_HISTORY = 100
# Frozen (PyInstaller one-file): bundled data lives in the temporary _MEIPASS folder.
BASE_DIR = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)
DATA_DIR_NAME = "ContextualUITranslator"

# UI themes (palettes live in ``ui/styles.py``; a unit test keeps both lists in sync)
THEME_ACADEMIC_LIGHT = "academic_light"
THEME_STUDIO_DARK = "studio_dark"
THEME_MIDNIGHT_GLASS = "midnight_glass"
THEME_SEPIA_PAPER = "sepia_paper"
THEME_SYSTEM = "system"          # follows Windows light / dark; resolved to a palette by ui/styles.py
THEME_NAMES = (THEME_ACADEMIC_LIGHT, THEME_STUDIO_DARK, THEME_MIDNIGHT_GLASS, THEME_SEPIA_PAPER, THEME_SYSTEM)
DEFAULT_THEME = THEME_ACADEMIC_LIGHT

DEFAULTS: Dict[str, object] = {
    "last_target_lang": DEFAULT_TARGET_LANG,
    "hotkey": "f8",
    "retranslate_hotkey": "ctrl+shift+f8",
    "clipboard_hotkey": "ctrl+shift+f9",   # not ctrl+shift+v: that is "paste as plain text" in many apps
    "tesseract_path": "",
    "auto_group_paragraphs": True,
    "dark_mode_auto_invert": True,
    "ocr_keep_ready": True,         # keep Tesseract loaded between captures (memory for speed)
    "ocr_languages": [],          # empty = every installed pack from PREFERRED_OCR_LANGS
    "theme": DEFAULT_THEME,       # "academic_light" | "studio_dark"
    "save_history": True,         # keep the last captures in history.json (local only)
    "unpinned_behavior": "behind",   # unpinned popup: "behind" other windows when it loses focus | "ontop"
    "keep_rescan_snapshot": True,    # keep the last capture IN MEMORY for Re-scan (never written to disk)
    # --- v3.0 ---------------------------------------------------------------------------------
    "effects": "full",               # visual effects: "full" | "reduced" | "off" (off = no animation / translucency)
    "use_accent_colour": False,      # derive the accent from the Windows accent colour (contrast is clamped to AA)
    "popup_opacity": 100,            # unpinned popup opacity, 85-100 %
    "compact_mode": False,           # single-line result rows
    "hover_actions": False,          # result-card buttons appear on hover / focus only (still keyboard reachable)
    "ui_language": "auto",           # "auto" | "en" | "vi"
    "translation_engines": [dict(e) for e in DEFAULT_ORDER],   # ordered [{"id", "enabled"}]; only Google is on
    "engine_settings": {},           # non-secret per-engine settings (endpoint, model, region); keys live in the vault
    "llm_usage": {"tokens_in": 0, "tokens_out": 0},
    "ocr_engine": "auto",            # "auto" | "tesseract" | "windows" | "onnx"
    "app_rules": {},                 # {"acrobat.exe": "academic"}: per-application domain lock
    "custom_domains": {},            # {"medical": {"label": "Medical", "boost": 12, "penalty": 8}}
    # --- v3.1 ---
    "web_rules": [],                 # [{"kind": "host"|"title_contains"|"title_starts", "pattern", "domain", "label"?}]
    "web_context_uia": False,        # EXPERIMENTAL: read the browser's address-bar HOST through UI Automation
    "share_site_with_ai": False,     # OFF: AI engines only ever see the domain; ON adds the short site label
    "tm_persist": "auto",            # translation memory on disk: "auto" (= save_history) | "on" | "off"
    "selection_hotkey": "ctrl+shift+f10",   # translate the selected text at the cursor (no OCR); empty = off
    "selection_uia_only": False,     # selected text: UI Automation only, never send Ctrl+C (clipboard untouched)
    "sensitive_guard": True,         # password managers: no history, no memory persistence, no online engine
    "sensitive_processes": list(BUILTIN_PROCESSES),
    "sensitive_titles": list(BUILTIN_TITLE_KEYWORDS),
    "app_profiles": {},              # {"acrobat.exe": {"target_lang", "engines", "ocr_engine", "compact", "domain"}}
    "pack_order": [],                # ids of the enabled domain packs, lookup order
    "corrections_suggest": True,     # offer "always use this" after the same correction is made twice
    "sync_folder": "",               # "" = off; a OneDrive / Dropbox / share folder holding the glossary copy
    "backup_interval_hours": 24,     # 0 = no scheduled backups
    "backup_keep": 14,
    "hotkey_backend": "auto",        # "auto" (RegisterHotKey, falls back) | "native" | "keyboard" (old hook)
    "watch_subtitles": False,        # watch mode reads film subtitles (light text over a moving picture); the button on its card
    "watch_allow_keys": False,       # watch mode may use engines with the user's own key, which can cost money: OFF by default
    "watch_hotkey": "ctrl+shift+f11",  # watch an area: choose it, again to stop; empty = disabled
    "guide_suggestions": False,      # on-screen guide: mark up to 3 similar places when the control is not found (experimental)
    "lens_hotkey": "ctrl+shift+l",   # toggle the in-place Lens overlay; empty = disabled
    "autostart": False,              # start with Windows (HKCU Run key)
    "update_check": False,           # OPT-IN: ask GitHub for the latest release (never downloads)
    "update_repo": DEFAULT_REPO,
    "last_update_check": "",
    "auto_hide_seconds": 0,          # unpinned popup closes itself after N seconds (0 = never)
    "hover_translate": False,        # hold the modifier and hover text to translate it (off by default)
    "hover_modifier": "alt",         # "alt" | "ctrl" | "shift"
    "hover_allow_llm": False,        # hover may use the paid AI (LLM) engine: OFF by default, hover uses cheap engines only
    "hover_llm_per_minute": 6,       # cap on hover translations that may use the LLM per rolling minute (1-60)
    "keep_examples": False,          # OPT-IN: store the scanned sentence as an example with a saved term
    "study_new_per_day": 20,
    "study_reviews_per_day": 200,
    "study_mode": "term_to_translation",
    "tts_backend": "auto",           # "auto" (OneCore voices, falls back) | "winrt" | "sapi5"
    "tts_rate": 1.0,                 # speech rate, 0.5-2.0
    "tts_voice": "",                 # optional OneCore voice name / id hint ("" = by language)
    "snap_to_edge": True,
    "onboarding_done": False,
    "engine_hint_shown": False,       # one-time hint: Google is an unofficial endpoint (docs/ENGINES.md)
    "study_geometry": {},
    "settings_geometry": {},
    # Window geometry per screen {"<screen name>": [x, y, width, height]} and table header layouts
    "popup_geometry": {},             # only a size the user dragged; "overlay_geometry" (up to 4.3.0) also held automatic sizes
    "glossary_geometry": {},
    "database_geometry": {},
    "history_geometry": {},
    "glossary_header_state": "",      # base64 of QHeaderView.saveState()
    "database_header_state": "",
    # Telemetry (privacy-first, OPT-IN). ``device_uuid`` is a random id generated
    # once; the Supabase URL/key default to empty so nothing is sent until the
    # developer points the app at their own project (``config.json`` or the
    # ``CUT_SUPABASE_URL`` / ``CUT_SUPABASE_KEY`` env vars) AND the user agrees.
    "device_uuid": "",
    "telemetry_enabled": False,
    "telemetry_prompted": False,  # the one-time consent question has been shown
    "supabase_url": "",
    "supabase_anon_key": "",
}
_HOTKEY_RE = re.compile(r"^[a-z0-9]+(\+[a-z0-9]+)*$")
# (config key, human label) in priority order: earlier keys win a conflict
HOTKEY_KEYS = (("hotkey", "Capture hotkey"),
               ("retranslate_hotkey", "Re-translate hotkey"),
               ("clipboard_hotkey", "Clipboard text hotkey"),
               ("lens_hotkey", "Lens hotkey"),
               ("selection_hotkey", "Selected text hotkey"),
               ("watch_hotkey", "Watch area hotkey"))


def data_dir() -> Path:
    """Folder holding config/history/glossary (override with ``CUT_DATA_DIR``).

    When frozen (PyInstaller) the data lives in ``%APPDATA%\\ContextualUITranslator``
    (``~/.config`` elsewhere): always writable, even when the ``.exe`` sits in
    ``Program Files`` or on a read-only drive, and it survives updates. Running
    from source keeps the data in the project folder.
    """
    override = os.environ.get("CUT_DATA_DIR")
    if override:
        path = Path(override)
    elif getattr(sys, "frozen", False) and is_portable(Path(sys.executable).resolve().parent):
        path = portable_data_dir(Path(sys.executable).resolve().parent)     # portable mode: data next to the exe
    elif getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA") or str(Path.home() / ".config")
        path = Path(base) / DATA_DIR_NAME
    else:
        path = BASE_DIR
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:                       # never crash at start-up over a folder
        log.warning("Cannot create data dir %s: %s; using a temporary folder", path, exc)
        path = Path(tempfile.gettempdir()) / DATA_DIR_NAME
        path.mkdir(parents=True, exist_ok=True)
    return path


def normalize_hotkey(value: object) -> Optional[str]:
    """``' Ctrl + Shift+T '`` -> ``'ctrl+shift+t'``; ``None`` if it is not a valid combo."""
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s*\+\s*", "+", value.strip().lower())
    return cleaned if _HOTKEY_RE.match(cleaned) else None


def hotkey_conflicts(hotkey: str = "", retranslate_hotkey: str = "",
                     clipboard_hotkey: str = "", lens_hotkey: str = "", selection_hotkey: str = "",
                     watch_hotkey: str = "") -> List[str]:
    """Return human-readable messages for every duplicate hotkey combination.

    An empty list means the three hotkeys are all distinct (empty values are
    ignored). Used by the settings dialog to block saving conflicting combos.
    """
    values = {"hotkey": normalize_hotkey(hotkey) or "",
              "retranslate_hotkey": normalize_hotkey(retranslate_hotkey) or "",
              "clipboard_hotkey": normalize_hotkey(clipboard_hotkey) or "",
              "lens_hotkey": normalize_hotkey(lens_hotkey) or "",
              "selection_hotkey": normalize_hotkey(selection_hotkey) or "",
              "watch_hotkey": normalize_hotkey(watch_hotkey) or ""}
    messages: List[str] = []
    seen: Dict[str, str] = {}
    for key, label in HOTKEY_KEYS:
        combo = values[key]
        if not combo:
            continue
        if combo in seen:
            messages.append(f"{label} ({combo}) conflicts with {seen[combo]}")
        else:
            seen[combo] = label
    return messages


def normalize_theme(value: object) -> Optional[str]:
    """``' Studio-Dark '`` -> ``'studio_dark'``; ``None`` if it is not a known theme."""
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"[\s\-]+", "_", value.strip().lower())
    return cleaned if cleaned in THEME_NAMES else None


UNPINNED_CHOICES = ("behind", "ontop")
GEOMETRY_KEYS = ("popup_geometry", "glossary_geometry", "database_geometry", "study_geometry", "settings_geometry",
                 "history_geometry")
HEADER_STATE_KEYS = ("glossary_header_state", "database_header_state")
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/=]*$")
MAX_GEOMETRY_SCREENS = 8


def sanitize_geometry(raw) -> dict:
    """``{screen name: [x, y, w, h]}`` with sane integers; anything else is dropped."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for name, rect in raw.items():
        if (isinstance(name, str) and len(name) <= 120 and isinstance(rect, (list, tuple)) and len(rect) == 4
                and all(isinstance(v, int) and not isinstance(v, bool) for v in rect)
                and -20000 <= rect[0] <= 20000 and -20000 <= rect[1] <= 20000
                and 100 <= rect[2] <= 20000 and 80 <= rect[3] <= 20000):
            out[name] = list(rect)
        if len(out) >= MAX_GEOMETRY_SCREENS:
            break
    return out


def _int_in(value, low: int, high: int, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else default


def _sanitize_v3(raw: dict, out: dict) -> None:
    """Validation of the keys added in v3.0 (a missing / invalid value keeps its default)."""
    choices = {"effects": ("full", "reduced", "off"), "ui_language": ("auto", "en", "vi"),
               "ocr_engine": ("auto", "tesseract", "windows", "onnx"),
               "hotkey_backend": ("auto", "native", "keyboard"), "hover_modifier": ("alt", "ctrl", "shift"),
               "study_mode": ("term_to_translation", "translation_to_term", "listening", "pinyin")}
    for key, allowed in choices.items():
        if raw.get(key) in allowed:
            out[key] = raw[key]
    for key in ("use_accent_colour", "compact_mode", "hover_actions", "autostart", "update_check",
                "hover_translate", "hover_allow_llm", "watch_subtitles", "watch_allow_keys", "keep_examples", "snap_to_edge", "onboarding_done", "engine_hint_shown",
                "guide_suggestions"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    out["popup_opacity"] = _int_in(raw.get("popup_opacity"), 85, 100, 100)
    out["auto_hide_seconds"] = _int_in(raw.get("auto_hide_seconds"), 0, 600, 0)
    out["backup_interval_hours"] = _int_in(raw.get("backup_interval_hours"), 0, 24 * 90, 24)
    out["backup_keep"] = _int_in(raw.get("backup_keep"), 1, 365, 14)
    out["hover_llm_per_minute"] = _int_in(raw.get("hover_llm_per_minute"), 1, 60, 6)
    out["study_new_per_day"] = _int_in(raw.get("study_new_per_day"), 0, 500, 20)
    out["study_reviews_per_day"] = _int_in(raw.get("study_reviews_per_day"), 0, 5000, 200)
    out["translation_engines"] = sanitize_engine_list(raw.get("translation_engines"))
    out["engine_settings"] = sanitize_engine_settings(raw.get("engine_settings"))
    usage = raw.get("llm_usage")
    out["llm_usage"] = {k: (usage[k] if isinstance(usage, dict) and isinstance(usage.get(k), int)
                            and not isinstance(usage.get(k), bool) and usage[k] >= 0 else 0)
                        for k in ("tokens_in", "tokens_out")}
    out["custom_domains"] = sanitize_custom_domains(raw.get("custom_domains"))
    out["app_rules"] = sanitize_app_rules(raw.get("app_rules"), out["custom_domains"])
    for key in ("sync_folder",):
        value = raw.get(key)
        out[key] = value.strip()[:500] if isinstance(value, str) else ""
    _sanitize_v31(raw, out)
    _sanitize_tts(raw, out)
    repo = raw.get("update_repo")
    out["update_repo"] = current_repo(repo.strip()) if isinstance(repo, str) and valid_repo(repo.strip()) else DEFAULT_REPO
    last = raw.get("last_update_check")
    out["last_update_check"] = last if isinstance(last, str) and len(last) <= 40 else ""


def _sanitize_tts(raw: dict, out: dict) -> None:
    """Validation of the text-to-speech keys."""
    if raw.get("tts_backend") in ("auto", "winrt", "sapi5"):
        out["tts_backend"] = raw["tts_backend"]
    rate = raw.get("tts_rate")
    out["tts_rate"] = (float(rate) if isinstance(rate, (int, float)) and not isinstance(rate, bool)
                       and 0.5 <= rate <= 2.0 else 1.0)
    voice = raw.get("tts_voice")
    out["tts_voice"] = voice.strip()[:120] if isinstance(voice, str) else ""


def _sanitize_v31(raw: dict, out: dict) -> None:
    """Validation of the keys added in v3.1."""
    out["web_rules"] = sanitize_web_rules(raw.get("web_rules"), out["custom_domains"])
    for key in ("web_context_uia", "share_site_with_ai", "sensitive_guard", "corrections_suggest", "selection_uia_only"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if raw.get("tm_persist") in ("auto", "on", "off"):
        out["tm_persist"] = raw["tm_persist"]
    if isinstance(raw.get("sensitive_processes"), list):          # an explicit (even empty) list is the user's choice
        out["sensitive_processes"] = sanitize_process_list(raw["sensitive_processes"])
    if isinstance(raw.get("sensitive_titles"), list):
        out["sensitive_titles"] = sanitize_text_list(raw["sensitive_titles"])
    out["app_profiles"] = sanitize_app_profiles(raw.get("app_profiles"), set(BUILTIN_DOMAIN_NAMES) | set(out["custom_domains"]))
    out["pack_order"] = sanitize_text_list(raw.get("pack_order"), lower=False, max_items=50, max_len=64)


def sanitize(raw: dict, apply_env: bool = True) -> dict:
    """Merge ``raw`` over the defaults, discarding values of the wrong type.

    Keys that are missing (e.g. ``theme`` in a ``config.json`` written by an older
    version) simply keep their :data:`DEFAULTS` value. ``apply_env=False`` skips the
    ``CUT_SUPABASE_*`` overrides (used to know what is really stored on disk).
    """
    out = {k: (copy.deepcopy(v) if isinstance(v, (dict, list)) else v) for k, v in DEFAULTS.items()}
    out["ocr_languages"] = []
    if isinstance(raw.get("last_target_lang"), str) and raw["last_target_lang"] in LANG_MAP:
        out["last_target_lang"] = raw["last_target_lang"]
    theme = normalize_theme(raw.get("theme"))
    if theme:
        out["theme"] = theme
    hotkey = normalize_hotkey(raw.get("hotkey"))
    if hotkey:
        out["hotkey"] = hotkey
    for key in ("retranslate_hotkey", "clipboard_hotkey", "lens_hotkey", "selection_hotkey", "watch_hotkey"):
        if key in raw:
            # an explicit value (even an empty one = "disabled") is honoured;
            # a missing key keeps the default
            out[key] = normalize_hotkey(raw.get(key)) or ""
    # a duplicate combination is unusable: the lower-priority hotkey falls
    # back to its default (``hotkey`` wins over ``retranslate_hotkey`` over
    # ``clipboard_hotkey``); if the default is taken too, the hotkey is
    # disabled (""), which the UI treats as "not registered"
    seen: Dict[str, str] = {}
    for key, _label in HOTKEY_KEYS:
        combo = str(out[key] or "")
        if not combo:
            continue
        if combo not in seen:
            seen[combo] = key
            continue
        fallback = str(DEFAULTS[key] or "")
        if fallback in seen:
            fallback = ""
        if fallback:
            seen[fallback] = key
        log.warning("Hotkey %r for %s conflicts with %s; using %r",
                    combo, key, seen[combo], fallback)
        out[key] = fallback
    if isinstance(raw.get("tesseract_path"), str):
        out["tesseract_path"] = raw["tesseract_path"].strip()
    for key in ("auto_group_paragraphs", "dark_mode_auto_invert", "ocr_keep_ready", "save_history", "telemetry_prompted"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if raw.get("unpinned_behavior") in UNPINNED_CHOICES:
        out["unpinned_behavior"] = raw["unpinned_behavior"]
    if isinstance(raw.get("keep_rescan_snapshot"), bool):
        out["keep_rescan_snapshot"] = raw["keep_rescan_snapshot"]
    _sanitize_v3(raw, out)
    for key in GEOMETRY_KEYS:
        out[key] = sanitize_geometry(raw.get(key))
    for key in HEADER_STATE_KEYS:
        value = raw.get(key)
        if isinstance(value, str) and len(value) <= 20000 and _BASE64_RE.match(value):
            out[key] = value
    langs = raw.get("ocr_languages")
    if isinstance(langs, list):
        out["ocr_languages"] = [l for l in langs if isinstance(l, str) and l in PREFERRED_OCR_LANGS]
    # Telemetry: honour explicit values, then let env vars win (so a developer
    # can point the app at their own Supabase project without committing keys).
    if isinstance(raw.get("device_uuid"), str) and raw["device_uuid"]:
        out["device_uuid"] = raw["device_uuid"]
    if isinstance(raw.get("telemetry_enabled"), bool):
        out["telemetry_enabled"] = raw["telemetry_enabled"]
    if isinstance(raw.get("supabase_url"), str):
        out["supabase_url"] = raw["supabase_url"].strip()
    if isinstance(raw.get("supabase_anon_key"), str):
        out["supabase_anon_key"] = raw["supabase_anon_key"].strip()
    if apply_env:
        env_url = os.environ.get("CUT_SUPABASE_URL")
        if env_url:
            out["supabase_url"] = env_url.strip()
        env_key = os.environ.get("CUT_SUPABASE_KEY")
        if env_key:
            out["supabase_anon_key"] = env_key.strip()
    return out


def redacted(values: dict) -> dict:
    """A copy of ``values`` that is safe to print or paste into a bug report."""
    out = dict(values)
    for key in ("device_uuid", "supabase_anon_key"):
        if out.get(key):
            out[key] = "<hidden>"
    if out.get("supabase_url"):
        out["supabase_url"] = "<set>"
    return out


class Config:
    def __init__(self, path: Optional[os.PathLike] = None):
        self.path = Path(path) if path else data_dir() / "config.json"
        self.values: dict = dict(DEFAULTS)
        self._disk: dict = dict(DEFAULTS)      # what is stored on disk (no env overrides)
        self._lock = threading.RLock()
        self.load()

    def load(self) -> None:
        raw: dict = {}
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    loaded = jsonsafe.load(fh)
                raw = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError) as exc:
                log.warning("Ignoring unreadable config %s: %s", self.path, exc)
        with self._lock:
            self.values = sanitize(raw)
            self._disk = sanitize(raw, apply_env=False)
            if not self.values.get("device_uuid"):
                self.values["device_uuid"] = self._disk["device_uuid"] = str(uuid.uuid4())
                self.save()          # persist the id (also auto-creates the file on first run)

    def save(self) -> None:
        """Atomic write. Environment overrides (e.g. the Supabase key) are never persisted."""
        with self._lock:
            data = dict(self.values)
            for key in ("supabase_url", "supabase_anon_key"):
                data[key] = self._disk.get(key, "")
            tmp = None
            try:
                fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp, self.path)
                tmp = None
            except (OSError, TypeError, ValueError) as exc:
                log.warning("Could not save config: %s", exc)
            finally:
                if tmp and os.path.exists(tmp):
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass

    def get(self, key: str):
        return self.values[key]

    def update(self, **changes) -> None:
        with self._lock:
            for key in ("supabase_url", "supabase_anon_key"):
                if key in changes:
                    self._disk[key] = changes[key] if isinstance(changes[key], str) else ""
            self.values = sanitize({**self.values, **changes})
            self.save()


def tesseract_candidates() -> List[str]:
    candidates: List[str] = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base:
            candidates.append(os.path.join(base, "Tesseract-OCR", "tesseract.exe"))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, "Programs", "Tesseract-OCR", "tesseract.exe"))
    candidates += [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                   r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                   "/usr/bin/tesseract", "/usr/local/bin/tesseract", "/opt/homebrew/bin/tesseract"]
    return candidates


def find_tesseract(configured: str = "") -> Optional[str]:
    """Locate tesseract: user setting -> bundled (frozen) -> ``PATH`` -> well-known folders."""
    if configured and os.path.isfile(configured):
        return configured
    if getattr(sys, "frozen", False):
        roots = [Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "_MEIPASS", "") else None,
                 Path(sys.executable).resolve().parent]
        for root in (r for r in roots if r is not None):
            for bundled in (root / "tesseract" / "tesseract.exe", root / "tesseract.exe"):
                if bundled.is_file():
                    return str(bundled)
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in tesseract_candidates():
        if os.path.isfile(candidate):
            return candidate
    return None


def configure_tessdata(tesseract_path: str) -> Optional[str]:
    """Point ``TESSDATA_PREFIX`` at a ``tessdata`` folder that sits next to a bundled tesseract.

    Returns the folder used, or ``None`` when there is none (system installs ship their own).
    """
    if not tesseract_path:
        return None
    tessdata = Path(tesseract_path).resolve().parent / "tessdata"
    if tessdata.is_dir():
        os.environ["TESSDATA_PREFIX"] = str(tessdata)
        return str(tessdata)
    return None
