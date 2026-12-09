"""Endpoint policy shared by every component that can send data to a user-configured URL.

Rule (docs/DECISIONS.md #31): ``https`` is always allowed; plain ``http`` is allowed only for a loopback
host (``localhost``, ``127.0.0.0/8``, ``::1``). Private-LAN hosts (RFC 1918 / ULA / link-local) are allowed over
``http`` only when the caller passes ``allow_lan=True`` - the UI exposes that as an explicit
"I understand the traffic is not encrypted" toggle with a visible warning.

The URL is parsed with :mod:`urllib.parse`, not matched by prefix, so tricks such as
``http://localhost.evil.com`` or ``http://localhost@evil.com`` are not mistaken for loopback.
Qt-free, network-free.
"""
from __future__ import annotations

import ipaddress
from typing import Optional
from urllib.parse import urlsplit

__all__ = ["host_of", "is_loopback_url", "is_private_lan_url", "endpoint_allowed", "endpoint_problem"]


def host_of(url: str) -> Optional[str]:
    """Lower-case host of ``url`` (no brackets / port / userinfo), or None when it cannot be parsed."""
    try:
        parts = urlsplit((url or "").strip())
        host = parts.hostname          # strips userinfo, port and the [] of IPv6 literals
        parts.port                     # noqa: B018 - raises ValueError for a malformed port
    except ValueError:
        return None
    return host.lower() if host else None


def _ip(host: str):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _scheme(url: str) -> str:
    try:
        return urlsplit((url or "").strip()).scheme.lower()
    except ValueError:
        return ""


def _host_is_loopback(host: Optional[str]) -> bool:
    if not host:
        return False
    if host == "localhost":
        return True
    ip = _ip(host)
    return bool(ip and ip.is_loopback)


def is_loopback_url(url: str) -> bool:
    """http(s) URL whose host is this computer."""
    return _scheme(url) in ("http", "https") and _host_is_loopback(host_of(url))


def is_private_lan_url(url: str) -> bool:
    """http(s) URL whose host is a private-network IP literal (never a DNS name: names can be re-pointed)."""
    if _scheme(url) not in ("http", "https"):
        return False
    host = host_of(url)
    ip = _ip(host) if host else None
    return bool(ip and not ip.is_loopback and (ip.is_private or ip.is_link_local))


def endpoint_allowed(url: str, allow_lan: bool = False) -> bool:
    """True when it is acceptable to send text / API keys to ``url``."""
    scheme = _scheme(url)
    host = host_of(url)
    if not host:
        return False
    if scheme == "https":
        return True
    if scheme == "http":
        return _host_is_loopback(host) or (allow_lan and is_private_lan_url(url))
    return False


def endpoint_problem(url: str, allow_lan: bool = False) -> str:
    """Human-readable reason why ``url`` is refused, or "" when it is fine (for Settings text)."""
    if endpoint_allowed(url, allow_lan):
        return ""
    if _scheme(url) == "http" and host_of(url):
        if is_private_lan_url(url):
            return "Plain http to a LAN address is blocked. Tick the LAN option to accept unencrypted traffic, or use https."
        return "Plain http is only allowed for this computer (localhost). Use https for remote servers."
    return "Enter a full https:// URL (http:// only for localhost)."
