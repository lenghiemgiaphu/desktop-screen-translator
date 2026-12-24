"""Detect which application the user is looking at (foreground window).

On Windows the process image name and window title are read with plain
``ctypes`` calls (``GetForegroundWindow``, ``GetWindowThreadProcessId``,
``QueryFullProcessImageNameW``) -- no third-party dependency. The mapping from
process to *domain* is pure Python and therefore unit-testable on any OS.
"""
from __future__ import annotations

import ntpath
import os
import re
import sys
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple, cast

GENERAL = "general"
GLOBAL_CONTEXT = "global"  # glossary entries valid in every application
DOMAINS = ("browser", "ide", "design", "office", "gaming", GENERAL)
DOMAIN_LABELS = {
    "browser": "Browser", "ide": "IDE", "design": "Design",
    "office": "Office", "gaming": "Gaming", GENERAL: "General",
}

# Manual domain lock offered by the overlay: ``None`` = detect automatically from the foreground app.
# Lets a student reading a paper inside Chrome pin the domain to ``academic``.
DOMAIN_OVERRIDE_CHOICES: Tuple[Tuple[Optional[str], str], ...] = (
    (None, "Auto"), ("academic", "Academic"), ("ide", "IDE"), ("office", "Office"),
    ("browser", "Browser"), ("design", "Design"), ("gaming", "Gaming"), (GENERAL, "General"),
)

# --------------------------------------------------------- user-defined domains / per-app rules
# {"medical": {"label": "Medical", "boost": 12, "penalty": 8}}; filled from config by ``set_custom_domains``.
CUSTOM_DOMAINS: Dict[str, Dict[str, object]] = {}
_CUSTOM_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,23}$")
BUILTIN_DOMAIN_NAMES = frozenset(set(DOMAINS) | {"academic"})
MAX_CUSTOM_DOMAINS = 12


def sanitize_custom_domains(raw) -> Dict[str, Dict[str, object]]:
    """Valid ``{name: {"label", "boost", "penalty"}}``; built-in names, bad names and junk are dropped."""
    out: Dict[str, Dict[str, object]] = {}
    if not isinstance(raw, dict):
        return out
    for name, spec in raw.items():
        key = str(name).strip().lower()
        if not _CUSTOM_NAME_RE.match(key) or key in BUILTIN_DOMAIN_NAMES or not isinstance(spec, dict):
            continue
        def clamp(value, default):
            return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 30 else default
        label = str(spec.get("label") or key.title()).strip()[:24] or key.title()
        out[key] = {"label": label, "boost": clamp(spec.get("boost"), 10), "penalty": clamp(spec.get("penalty"), 10)}
        if len(out) >= MAX_CUSTOM_DOMAINS:
            break
    return out


def set_custom_domains(raw) -> None:
    CUSTOM_DOMAINS.clear()
    CUSTOM_DOMAINS.update(sanitize_custom_domains(raw))


def domain_adjustments(domain: Optional[str]) -> Tuple[int, int]:
    """``(boost, penalty)`` for a domain (the global constants unless the user customised it)."""
    spec = CUSTOM_DOMAINS.get(domain or "")
    if not spec:
        return (10, 10)
    return (int(cast(int, spec["boost"])), int(cast(int, spec["penalty"])))     # sanitize_custom_domains stores ints


def all_domain_choices() -> Tuple[Tuple[Optional[str], str], ...]:
    return DOMAIN_OVERRIDE_CHOICES + tuple((n, str(s["label"])) for n, s in CUSTOM_DOMAINS.items())


def sanitize_app_rules(raw, custom: Optional[Dict[str, Dict[str, object]]] = None) -> Dict[str, str]:
    """``{process.exe: domain}`` - the domain must be built-in or a custom domain; names are lower-cased."""
    out: Dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    valid = BUILTIN_DOMAIN_NAMES | set(CUSTOM_DOMAINS if custom is None else custom)
    for proc, domain in raw.items():
        name = process_basename(str(proc))
        dom = str(domain).strip().lower()
        if name and len(name) <= 80 and dom in valid:
            out[name] = dom
        if len(out) >= 100:
            break
    return out


def apply_app_rules(ctx: "AppContext", rules: Dict[str, str]) -> "AppContext":
    """The user's per-application rule replaces the detected domain (the label and process are kept)."""
    domain = rules.get(ctx.process_name) if ctx.process_name else None
    if not domain or domain == ctx.domain:
        return ctx
    return replace(ctx, domain=domain)


# process image name (lower case) -> (domain, friendly application name)
PROCESS_MAP: Dict[str, Tuple[str, str]] = {
    # browsers
    "chrome.exe": ("browser", "Chrome"), "msedge.exe": ("browser", "Edge"),
    "firefox.exe": ("browser", "Firefox"), "brave.exe": ("browser", "Brave"),
    "opera.exe": ("browser", "Opera"), "vivaldi.exe": ("browser", "Vivaldi"),
    "coccoc.exe": ("browser", "Cốc Cốc"),
    # IDEs / code editors
    "code.exe": ("ide", "VS Code"), "cursor.exe": ("ide", "Cursor"),
    "devenv.exe": ("ide", "Visual Studio"), "pycharm64.exe": ("ide", "PyCharm"),
    "idea64.exe": ("ide", "IntelliJ IDEA"), "clion64.exe": ("ide", "CLion"),
    "webstorm64.exe": ("ide", "WebStorm"), "rider64.exe": ("ide", "Rider"),
    "studio64.exe": ("ide", "Android Studio"), "sublime_text.exe": ("ide", "Sublime Text"),
    "notepad++.exe": ("ide", "Notepad++"), "eclipse.exe": ("ide", "Eclipse"),
    "windowsterminal.exe": ("ide", "Terminal"),
    # design
    "figma.exe": ("design", "Figma"), "photoshop.exe": ("design", "Photoshop"),
    "illustrator.exe": ("design", "Illustrator"), "xd.exe": ("design", "Adobe XD"),
    "blender.exe": ("design", "Blender"), "krita.exe": ("design", "Krita"),
    "inkscape.exe": ("design", "Inkscape"), "canva.exe": ("design", "Canva"),
    "afterfx.exe": ("design", "After Effects"),
    "adobe premiere pro.exe": ("design", "Premiere Pro"),
    # office / documents
    "winword.exe": ("office", "Word"), "excel.exe": ("office", "Excel"),
    "powerpnt.exe": ("office", "PowerPoint"), "outlook.exe": ("office", "Outlook"),
    "onenote.exe": ("office", "OneNote"), "acrobat.exe": ("office", "Acrobat"),
    "acrord32.exe": ("office", "Acrobat Reader"), "soffice.exe": ("office", "LibreOffice"),
    "soffice.bin": ("office", "LibreOffice"), "notion.exe": ("office", "Notion"),
    "obsidian.exe": ("office", "Obsidian"),
    # gaming
    "steam.exe": ("gaming", "Steam"), "epicgameslauncher.exe": ("gaming", "Epic Games"),
    "leagueclient.exe": ("gaming", "League of Legends"),
    "riotclientservices.exe": ("gaming", "Riot Client"),
    "genshinimpact.exe": ("gaming", "Genshin Impact"),
    "valorant-win64-shipping.exe": ("gaming", "Valorant"),
}

# Window-title hints for processes that host many apps (UWP frame host, Electron shells ...)
TITLE_HINTS: List[Tuple["re.Pattern[str]", str, str]] = [
    (re.compile(r"visual studio code|pycharm|intellij|android studio", re.I), "ide", ""),
    (re.compile(r"\bfigma\b|photoshop|illustrator", re.I), "design", ""),
    (re.compile(r"\bword\b|\bexcel\b|powerpoint|google docs|google sheets", re.I), "office", ""),
]

# Shell processes that say nothing about what the user is reading
IGNORED_PROCESSES = {"explorer.exe", "shellexperiencehost.exe", "searchhost.exe",
                     "searchapp.exe", "startmenuexperiencehost.exe", "python.exe",
                     "pythonw.exe"}


@dataclass(frozen=True)
class AppContext:
    process_name: str = ""
    window_title: str = ""
    domain: str = GENERAL
    app_label: str = ""
    site_label: str = ""         # display only ("GitHub"); never sent to telemetry, logs or AI engines by default
    sensitive: bool = False      # a password manager etc.: no history, no memory persistence, no online engine

    @property
    def domain_label(self) -> str:
        custom = CUSTOM_DOMAINS.get(self.domain)
        if custom:
            return str(custom["label"])
        return DOMAIN_LABELS.get(self.domain, self.domain.title())

    @property
    def label(self) -> str:
        """Human readable, e.g. ``VS Code (IDE)`` or ``General``."""
        if self.domain == GENERAL:
            return self.app_label or "General"
        if self.app_label and self.app_label != self.domain_label:
            where = f"{self.app_label} - {self.site_label}" if self.site_label else self.app_label
            return f"{where} ({self.domain_label})"
        return self.domain_label


def normalize_domain_override(value: Optional[str]) -> Optional[str]:
    """``'Academic'`` -> ``'academic'``; ``None`` / ``'auto'`` / anything unknown -> ``None`` (= automatic)."""
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    return key if key in {d for d, _ in all_domain_choices() if d} else None


def resolve_context(detected: Optional[AppContext], override: Optional[str] = None) -> AppContext:
    """The context to translate with: the detected one, or its domain replaced by a manual ``override``.

    The process / window title / application name are kept, so the pill still
    reads ``Chrome (Academic)`` when a browser tab is locked to the academic domain.
    """
    base = detected if detected is not None else AppContext()
    domain = normalize_domain_override(override)
    if domain is None or domain == base.domain:
        return base
    return replace(base, domain=domain)


def process_basename(path_or_name: str) -> str:
    """``C:\\Program Files\\Google\\Chrome\\chrome.exe`` -> ``chrome.exe`` (lower case)."""
    return ntpath.basename(path_or_name.replace("/", "\\")).lower()


def classify(process_name: str, window_title: str = "") -> AppContext:
    """Map a process image name (+ window title) to an :class:`AppContext`."""
    exe = process_basename(process_name or "")
    if exe in PROCESS_MAP:
        domain, label = PROCESS_MAP[exe]
        if domain == "browser":
            # v3.1: a browser is not "just a browser": the page (host / title) decides, e.g. arXiv -> academic
            from . import web_context
            return web_context.resolve(exe, window_title).context
        return AppContext(exe, window_title or "", domain, label)
    if exe not in IGNORED_PROCESSES:
        for pattern, domain, label in TITLE_HINTS:
            if pattern.search(window_title or ""):
                return AppContext(exe, window_title or "", domain, label)
    return AppContext(exe, window_title or "", GENERAL, "")


def get_foreground_context() -> AppContext:
    """Return the context of the foreground window; ``general`` when unknown."""
    if sys.platform != "win32":
        return AppContext()
    try:
        return _win32_foreground()
    except Exception:  # never let context detection break a capture
        return AppContext()


def get_foreground_hwnd() -> int:
    """Handle of the foreground window (0 when unknown / not Windows / it is our own window)."""
    if sys.platform != "win32":
        return 0
    try:  # pragma: no cover - Windows only
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return 0 if pid.value == os.getpid() else int(hwnd)
    except Exception:  # noqa: BLE001
        return 0


def get_window_context(hwnd: int) -> AppContext:
    """Like :func:`get_foreground_context` for the window ``hwnd``; no process name when it is ours or unreadable."""
    if sys.platform != "win32" or not hwnd:
        return AppContext()
    try:
        return _win32_foreground(hwnd)
    except Exception:  # noqa: BLE001 - never let context detection break a capture
        return AppContext()


def get_window_at_cursor() -> int:
    """Handle of the top-level window under the mouse cursor (0 when unknown / not Windows)."""
    return _window_at(None)


def get_window_at_point(x: int, y: int) -> int:
    """Handle of the top-level window at a screen point in PHYSICAL pixels (0 when unknown / not Windows)."""
    return _window_at((x, y))


def _window_at(position: Optional[Tuple[int, int]]) -> int:
    if sys.platform != "win32":
        return 0
    try:  # pragma: no cover - Windows only
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        point = wintypes.POINT(*(position or (0, 0)))        # physical pixels, unlike QCursor.pos()
        if position is None and not user32.GetCursorPos(ctypes.byref(point)):
            return 0
        hwnd = user32.WindowFromPoint(point)
        ga_root = 2
        return int(user32.GetAncestor(hwnd, ga_root) or hwnd) if hwnd else 0
    except Exception:  # noqa: BLE001
        return 0


def _win32_foreground(hwnd: int = 0) -> AppContext:  # pragma: no cover - Windows only
    """Context of the foreground window, or of ``hwnd`` when given."""
    import ctypes
    import sys
    from ctypes import wintypes

    if sys.platform !="win32":
        raise RuntimeError("Windows only")

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    hwnd = hwnd or user32.GetForegroundWindow()
    if not hwnd:
        return AppContext()

    length = user32.GetWindowTextLengthW(hwnd)
    title_buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, title_buf, length + 1)

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return AppContext(window_title=title_buf.value)

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    image = ""
    if handle:
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                image = buf.value
        finally:
            kernel32.CloseHandle(handle)
    return classify(image, title_buf.value)
