"""Opt-in update check against the project's GitHub releases (never downloads or installs anything)."""
from __future__ import annotations

import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from . import jsonsafe

DEFAULT_REPO = "lenghiemgiaphu/desktop-screen-translator"
RENAMED_REPO = "lenghiemgiaphu/UI_Screen_Translator_Tool"     # former name, still stored in older config files
API = "https://api.github.com/repos/{repo}/releases/latest"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,60}/[A-Za-z0-9_.-]{1,100}$")
_VER_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    url: str
    notes: str
    published: str


class UpdateCheckError(RuntimeError):
    """The releases could not be read (offline, rate limit, unexpected answer): not the same as "up to date"."""


def parse_version(text: str) -> Optional[Tuple[int, int, int]]:
    m = _VER_RE.search(text or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return bool(a and b and a > b)


def notes_for_version(changelog: str, version: str) -> str:
    """The section of ``version`` in a Markdown changelog (``## [4.0.2] ...`` or ``## v4.0.2 ...``), ``""`` if absent."""
    if not version:
        return ""
    heading = re.compile(rf"^## (?:\[{re.escape(version)}\]|v?{re.escape(version)}(?![\w.]))")
    out: List[str] = []
    for line in changelog.splitlines():
        if line.startswith("## "):
            if out:
                break
            if heading.match(line):
                out.append(line)
        elif out:
            out.append(line)
    return "\n".join(out).strip()


def current_repo(repo: str) -> str:
    """The repository to ask: a stored former name of this project becomes the present one."""
    return DEFAULT_REPO if repo.casefold() == RENAMED_REPO.casefold() else repo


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
    """The newer release, or ``None`` (up to date, or no valid repository). Raises :class:`UpdateCheckError` when nobody answered."""
    if not valid_repo(repo):
        return None
    request = urllib.request.Request(api.format(repo=repo), headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"ContextualUITranslator/{current}"})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as resp:
            data = jsonsafe.loads(resp.read(300_000).decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as exc:
        raise UpdateCheckError(type(exc).__name__) from exc
    info = parse_release(data)
    return info if info and is_newer(info.version, current) else None
