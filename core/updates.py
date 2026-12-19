"""Opt-in update check against the project's GitHub releases (never downloads or installs anything)."""
from __future__ import annotations

import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from . import jsonsafe

DEFAULT_REPO = "lenghiemgiaphu/UI_Screen_Translator_Tool"
API = "https://api.github.com/repos/{repo}/releases/latest"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,60}/[A-Za-z0-9_.-]{1,100}$")
_VER_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    url: str
    notes: str
    published: str


def parse_version(text: str) -> Optional[Tuple[int, int, int]]:
    m = _VER_RE.search(text or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return bool(a and b and a > b)


def valid_repo(repo: str) -> bool:
    return bool(_REPO_RE.match(repo or ""))


def parse_release(data: object) -> Optional[ReleaseInfo]:
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or "")
    if not parse_version(tag) or not url.startswith("https://github.com/"):
        return None
    return ReleaseInfo(tag.lstrip("vV"), url, str(data.get("body") or "")[:2000], str(data.get("published_at") or "")[:10])


def check_for_update(current: str, repo: str = DEFAULT_REPO, *, timeout: float = 6.0,
                     opener: Optional[Callable] = None, api: str = API) -> Optional[ReleaseInfo]:
    """The newer release, or ``None`` (up to date, offline, or any problem - an update check never raises)."""
    if not valid_repo(repo):
        return None
    request = urllib.request.Request(api.format(repo=repo), headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"ContextualUITranslator/{current}"})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as resp:
            data = jsonsafe.loads(resp.read(300_000).decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None
    info = parse_release(data)
    return info if info and is_newer(info.version, current) else None
