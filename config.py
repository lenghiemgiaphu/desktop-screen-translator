"""Persistent user settings (``config.json``) and Tesseract auto-discovery."""
from __future__ import annotations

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

from core.languages import DEFAULT_TARGET_LANG, LANG_MAP, PREFERRED_OCR_LANGS  # noqa: F401 (re-export)

log = logging.getLogger(__name__)

APP_VERSION = "2.4.0"

APP_NAME = "Contextual UI Screen Translator"
APP_SERVER_NAME = "ContextualUITranslatorSingleInstance_v3"
MAX_HISTORY = 100
# Frozen (PyInstaller one-file): bundled data lives in the temporary _MEIPASS folder.
BASE_DIR = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)
DATA_DIR_NAME = "ContextualUITranslator"

# UI themes (palettes live in ``ui/styles.py``; a unit test keeps both lists in sync)
THEME_ACADEMIC_LIGHT = "academic_light"
THEME_STUDIO_DARK = "studio_dark"
THEME_NAMES = (THEME_ACADEMIC_LIGHT, THEME_STUDIO_DARK)
DEFAULT_THEME = THEME_ACADEMIC_LIGHT

DEFAULTS: Dict[str, object] = {
    "last_target_lang": DEFAULT_TARGET_LANG,
    "hotkey": "f8",
    "retranslate_hotkey": "ctrl+shift+f8",
    "clipboard_hotkey": "ctrl+shift+f9",   # not ctrl+shift+v: that is "paste as plain text" in many apps
    "tesseract_path": "",
    "auto_group_paragraphs": True,
    "dark_mode_auto_invert": True,
    "ocr_languages": [],          # empty = every installed pack from PREFERRED_OCR_LANGS
    "theme": DEFAULT_THEME,       # "academic_light" | "studio_dark"
    "save_history": True,         # keep the last captures in history.json (local only)
    "unpinned_behavior": "behind",   # unpinned popup: "behind" other windows when it loses focus | "ontop"
    "keep_rescan_snapshot": True,    # keep the last capture IN MEMORY for Re-scan (never written to disk)
    # Window geometry per screen {"<screen name>": [x, y, width, height]} and table header layouts
    "overlay_geometry": {},
    "glossary_geometry": {},
    "database_geometry": {},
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
               ("clipboard_hotkey", "Clipboard text hotkey"))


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
                     clipboard_hotkey: str = "") -> List[str]:
    """Return human-readable messages for every duplicate hotkey combination.

    An empty list means the three hotkeys are all distinct (empty values are
    ignored). Used by the settings dialog to block saving conflicting combos.
    """
    values = {"hotkey": normalize_hotkey(hotkey) or "",
              "retranslate_hotkey": normalize_hotkey(retranslate_hotkey) or "",
              "clipboard_hotkey": normalize_hotkey(clipboard_hotkey) or ""}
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
GEOMETRY_KEYS = ("overlay_geometry", "glossary_geometry", "database_geometry")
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


def sanitize(raw: dict, apply_env: bool = True) -> dict:
    """Merge ``raw`` over the defaults, discarding values of the wrong type.

    Keys that are missing (e.g. ``theme`` in a ``config.json`` written by an older
    version) simply keep their :data:`DEFAULTS` value. ``apply_env=False`` skips the
    ``CUT_SUPABASE_*`` overrides (used to know what is really stored on disk).
    """
    out = dict(DEFAULTS)
    out["ocr_languages"] = []
    if isinstance(raw.get("last_target_lang"), str) and raw["last_target_lang"] in LANG_MAP:
        out["last_target_lang"] = raw["last_target_lang"]
    theme = normalize_theme(raw.get("theme"))
    if theme:
        out["theme"] = theme
    hotkey = normalize_hotkey(raw.get("hotkey"))
    if hotkey:
        out["hotkey"] = hotkey
    for key in ("retranslate_hotkey", "clipboard_hotkey"):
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
        combo = out[key]
        if not combo:
            continue
        if combo not in seen:
            seen[combo] = key
            continue
        fallback = DEFAULTS[key]
        if fallback in seen:
            fallback = ""
        if fallback:
            seen[fallback] = key
        log.warning("Hotkey %r for %s conflicts with %s; using %r",
                    combo, key, seen[combo], fallback)
        out[key] = fallback
    if isinstance(raw.get("tesseract_path"), str):
        out["tesseract_path"] = raw["tesseract_path"].strip()
    for key in ("auto_group_paragraphs", "dark_mode_auto_invert", "save_history", "telemetry_prompted"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if raw.get("unpinned_behavior") in UNPINNED_CHOICES:
        out["unpinned_behavior"] = raw["unpinned_behavior"]
    if isinstance(raw.get("keep_rescan_snapshot"), bool):
        out["keep_rescan_snapshot"] = raw["keep_rescan_snapshot"]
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
                    loaded = json.load(fh)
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
