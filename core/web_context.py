"""Site-level context: which *web page* is the user looking at inside a browser?

Before v3.1 every Chrome / Edge / Firefox window was just "browser": the process map answered first and the
window-title hints never ran. A student reading arXiv in Chrome got browser terms. This module (Qt-free, pure
Python) adds the missing layer:

* :class:`SiteRule` - ``host`` (exact host or sub-domain suffix), ``title_contains`` or ``title_starts``.
  There are deliberately NO user regular expressions (a ReDoS vector); patterns are plain text <= 80 chars
  and a user can store at most 200 rules.
* :data:`BUILTIN_RULES` - a small, reviewable table (GitHub / arXiv / Figma / Google Docs ...).
* :func:`split_browser_title` - strips the browser's own suffix (" - Google Chrome", " - Microsoft Edge" ...).
* :func:`resolve` - the single place that implements the documented PRECEDENCE::

      manual domain lock (popup, applied by the overlay)
        > user web rules > user app rules > built-in web rules > PROCESS_MAP > TITLE_HINTS

Privacy: titles and hosts are used for matching only. Only the resulting *domain* enum (and a short display
label such as "GitHub") leaves this module; nothing here logs or stores a title or a host.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import context_detector as cd
from .context_detector import AppContext, GENERAL

KINDS = ("host", "title_contains", "title_starts")
MAX_RULES = 200
MAX_PATTERN = 80

# precedence labels (also what the Settings "Test" box prints)
SRC_USER_WEB = "user web rule"
SRC_USER_APP = "user application rule"
SRC_BUILTIN_WEB = "built-in web rule"
SRC_PROCESS = "application (process list)"
SRC_TITLE_HINT = "window title hint"
SRC_NONE = "nothing matched"


@dataclass(frozen=True)
class SiteRule:
    kind: str
    pattern: str
    domain: str
    label: str = ""                       # short display name of the site ("GitHub"); optional

    def to_dict(self) -> Dict[str, str]:
        out = {"kind": self.kind, "pattern": self.pattern, "domain": self.domain}
        if self.label:
            out["label"] = self.label
        return out


# ----------------------------------------------------------------------------------- built-in table
def _h(pattern: str, domain: str, label: str) -> SiteRule:
    return SiteRule("host", pattern, domain, label)


def _t(pattern: str, domain: str, label: str) -> SiteRule:
    return SiteRule("title_contains", pattern, domain, label)


BUILTIN_RULES: Tuple[SiteRule, ...] = (
    # developer sites -> ide
    _h("github.com", "ide", "GitHub"), _h("gitlab.com", "ide", "GitLab"),
    _h("stackoverflow.com", "ide", "Stack Overflow"), _h("stackexchange.com", "ide", "Stack Exchange"),
    _h("developer.mozilla.org", "ide", "MDN"), _h("docs.python.org", "ide", "Python Docs"),
    _h("learn.microsoft.com", "ide", "Microsoft Learn"), _h("npmjs.com", "ide", "npm"), _h("pypi.org", "ide", "PyPI"),
    # scholarly sites -> academic
    _h("arxiv.org", "academic", "arXiv"), _h("scholar.google.*", "academic", "Google Scholar"),
    _h("semanticscholar.org", "academic", "Semantic Scholar"), _h("pubmed.ncbi.nlm.nih.gov", "academic", "PubMed"),
    _h("sciencedirect.com", "academic", "ScienceDirect"), _h("ieee.org", "academic", "IEEE"),
    _h("dl.acm.org", "academic", "ACM"), _h("nature.com", "academic", "Nature"), _h("jstor.org", "academic", "JSTOR"),
    # design
    _h("figma.com", "design", "Figma"), _h("canva.com", "design", "Canva"),
    _h("dribbble.com", "design", "Dribbble"), _h("behance.net", "design", "Behance"),
    # documents / office suites
    _h("docs.google.com", "office", "Google Docs"), _h("notion.so", "office", "Notion"),
    _h("office.com", "office", "Office"), _h("sharepoint.com", "office", "SharePoint"),
    # pages for which the title is all we can see (e.g. a PDF tab)
    _t("Figma", "design", "Figma"), _t("Canva", "design", "Canva"),
    _t("GitHub", "ide", "GitHub"), _t("Stack Overflow", "ide", "Stack Overflow"),
    _t("MDN Web Docs", "ide", "MDN"), _t("arXiv", "academic", "arXiv"), _t("Google Scholar", "academic", "Google Scholar"),
    _t("PubMed", "academic", "PubMed"), _t("Google Docs", "office", "Google Docs"),
    _t("Google Sheets", "office", "Google Sheets"), _t("Google Slides", "office", "Google Slides"),
)

_ARXIV_ID = re.compile(r"^(?:arxiv:\s*)?\d{4}\.\d{4,5}(?:v\d+)?(?:\.pdf)?(?:\s|$)", re.I)       # "2401.01234v2"
_ARXIV_OLD = re.compile(r"^(?:arxiv:\s*)?[a-z\-]+(?:\.[a-z]{2})?/\d{7}(?:v\d+)?(?:\.pdf)?(?:\s|$)", re.I)   # "hep-th/9901001"

BROWSER_PROCESSES = frozenset(p for p, (d, _l) in cd.PROCESS_MAP.items() if d == "browser")

# ------------------------------------------------------------------------------------ browser titles
_NAME = r"(?:Google Chrome|Chromium|Microsoft[\u200b\u200c\u200d\s]*Edge|Mozilla Firefox|Brave|Opera(?: GX)?|Vivaldi|C\u1ed1c C\u1ed1c)"
_DASH = r"[\-\u2013\u2014]"
# "Page - Google Chrome", "Page - Google Chrome - Work" (profile AFTER the name), Edge: "Page - Personal - Microsoft Edge"
_SUFFIX = re.compile(r"\s+" + _DASH + r"\s+" + _NAME + r"(?:\s+" + _DASH + r"\s+[^\-\u2013\u2014]{1,40})?\s*$", re.I)
_BROWSER_NAMES = re.compile(r"(Google Chrome|Chromium|Microsoft[\u200b\u200c\u200d\s]*Edge|Mozilla Firefox|Brave|Opera|Vivaldi|C\u1ed1c C\u1ed1c)\s*(?:\s+"
                            + _DASH + r"\s+[^\-\u2013\u2014]{1,40})?\s*$", re.I)


def split_browser_title(title: str) -> Tuple[str, str]:
    """``("page title", "browser name")``; the browser name is ``""`` when the title carries none.

    Only the browser's own suffix is removed. A profile name before "Microsoft Edge" cannot be told apart from the
    end of the page title ("... - Stack Overflow - Microsoft Edge"), so it is kept: matching a title rule against
    a title that still contains a profile word is harmless, losing the site name is not.
    """
    text = (title or "").strip()
    m = _SUFFIX.search(text)
    if not m:
        return text, ""
    name = _BROWSER_NAMES.search(m.group(0))
    return text[:m.start()].strip(), (name.group(1) if name else "").replace("\u200b", "")


# ------------------------------------------------------------------------------------------ hosts
_HOST_OK = re.compile(r"^[a-z0-9.*\-]{1,80}$")


def hostname_only(raw: str) -> str:
    """Reduce whatever an address bar shows to a bare lower-case hostname (``""`` if it is not a URL / host).

    The path, query and credentials are dropped HERE, so nothing downstream can log or store them.
    """
    text = (raw or "").strip().lower()
    if not text or " " in text:
        return ""
    text = re.sub(r"^[a-z][a-z0-9+.\-]*://", "", text)
    text = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    text = text.rsplit("@", 1)[-1]
    if text.startswith("["):                                   # IPv6 literal: not a site we have rules for
        return ""
    text = text.split(":", 1)[0].strip(".")
    if not text or "." not in text or not _HOST_OK.match(text):
        return ""
    return text


def host_matches(host: str, pattern: str) -> bool:
    """Exact host or sub-domain suffix. ``scholar.google.*`` matches any TLD (``.com``, ``.co.uk``)."""
    host, pattern = (host or "").lower().strip("."), (pattern or "").lower().strip(".")
    if not host or not pattern:
        return False
    if pattern.startswith("*."):
        pattern = pattern[2:]
    if pattern.endswith(".*"):
        stem = pattern[:-1]                                    # "scholar.google."
        if not (host.startswith(stem) or ("." + stem) in host):
            return False
        rest = host.split(stem, 1)[1]
        return 1 <= len(rest.split(".")) <= 2 and all(rest.split("."))
    return host == pattern or host.endswith("." + pattern)


# ---------------------------------------------------------------------------------------- matching
def rule_matches(rule: SiteRule, host: str, page_title: str) -> bool:
    if rule.kind == "host":
        return host_matches(host, rule.pattern)
    title = (page_title or "").casefold()
    pattern = rule.pattern.casefold()
    if not title or not pattern:
        return False
    if rule.kind == "title_contains":
        return pattern in title
    if rule.kind == "title_starts":
        return title.startswith(pattern)
    return False


def first_match(rules: Iterable[SiteRule], host: str, page_title: str) -> Optional[SiteRule]:
    for rule in rules:
        if rule_matches(rule, host, page_title):
            return rule
    return None


def builtin_match(host: str, page_title: str) -> Optional[SiteRule]:
    """Built-in table, then the arXiv-id title shape (a PDF tab is titled just ``2401.01234v2``)."""
    rule = first_match(BUILTIN_RULES, host, page_title)
    if rule is not None:
        return rule
    if _ARXIV_ID.match(page_title or "") or _ARXIV_OLD.match(page_title or ""):
        return SiteRule("title_starts", "arXiv id", "academic", "arXiv")
    return None


# ---------------------------------------------------------------------------------------- config
def sanitize_web_rules(raw, custom: Optional[Dict[str, Dict[str, object]]] = None) -> List[Dict[str, str]]:
    """Valid ``[{"kind", "pattern", "domain", "label"?}]``: known kinds, plain-text patterns (<= 80 chars), a
    built-in or custom domain, no duplicates, at most 200 rules. Anything else is dropped silently."""
    out: List[Dict[str, str]] = []
    if not isinstance(raw, (list, tuple)):
        return out
    valid = cd.BUILTIN_DOMAIN_NAMES | set(cd.CUSTOM_DOMAINS if custom is None else custom)
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", "")).strip()
        pattern = str(item.get("pattern", "")).strip()
        domain = str(item.get("domain", "")).strip().lower()
        if kind not in KINDS or not pattern or len(pattern) > MAX_PATTERN or domain not in valid:
            continue
        if kind == "host":
            pattern = hostname_only(pattern)                # drops scheme / path / port; keeps "scholar.google.*"
            if not pattern:
                continue
        label = re.sub(r"[\x00-\x1f]", "", str(item.get("label", "")).strip())[:24]
        key = (kind, pattern.casefold(), domain)
        if key in seen:
            continue
        seen.add(key)
        entry = {"kind": kind, "pattern": pattern, "domain": domain}
        if label:
            entry["label"] = label
        out.append(entry)
        if len(out) >= MAX_RULES:
            break
    return out


def rules_from_config(raw) -> List[SiteRule]:
    return [SiteRule(r["kind"], r["pattern"], r["domain"], r.get("label", "")) for r in sanitize_web_rules(raw)]


# --------------------------------------------------------------------------------------- resolve
@dataclass(frozen=True)
class Resolution:
    context: AppContext
    source: str                           # one of the SRC_* labels
    rule: Optional[SiteRule] = None

    def describe(self) -> str:
        """One line for the Settings "Test" box (domain + which rule decided)."""
        ctx = self.context
        label = cd.DOMAIN_LABELS.get(ctx.domain, ctx.domain_label)
        if self.rule is not None:
            return f"{label} - {self.source}: {self.rule.kind} \"{self.rule.pattern}\""
        return f"{label} - {self.source}"


def resolve(process_name: str, window_title: str = "", host: str = "", *,
            user_rules: Sequence[SiteRule] = (), app_rules: Optional[Dict[str, str]] = None,
            use_builtin: bool = True) -> Resolution:
    """Context of a foreground window with the full precedence chain applied (see the module docstring)."""
    exe = cd.process_basename(process_name or "")
    is_browser = exe in BROWSER_PROCESSES
    page_title, browser_name = split_browser_title(window_title) if is_browser else ((window_title or "").strip(), "")
    host = hostname_only(host)
    base = _classify_without_web(exe, window_title)
    app_label = base.app_label or browser_name

    def made(domain: str, label: str, source: str, rule: Optional[SiteRule]) -> Resolution:
        return Resolution(AppContext(exe, window_title or "", domain, app_label, site_label=label), source, rule)

    # 1. user web rules (host rules only mean something in a browser; title rules work for any window)
    candidates = [r for r in user_rules if r.kind != "host" or is_browser]
    rule = first_match(candidates, host, page_title)
    if rule is not None:
        return made(rule.domain, rule.label or _short(rule), SRC_USER_WEB, rule)
    # 2. user application rules
    domain = (app_rules or {}).get(exe)
    if domain:
        return made(domain, "", SRC_USER_APP, None)
    # 3. built-in web rules (browsers only)
    if use_builtin and is_browser:
        rule = builtin_match(host, page_title)
        if rule is not None:
            return made(rule.domain, rule.label, SRC_BUILTIN_WEB, rule)
    # 4/5. process map, then window-title hints
    source = SRC_NONE
    if exe in cd.PROCESS_MAP:
        source = SRC_PROCESS
    elif base.domain != GENERAL:
        source = SRC_TITLE_HINT
    return Resolution(replace(base, app_label=app_label, window_title=window_title or ""), source, None)


def _short(rule: SiteRule) -> str:
    return rule.pattern if len(rule.pattern) <= 24 else rule.pattern[:23] + "\u2026"


def _classify_without_web(exe: str, window_title: str) -> AppContext:
    """PROCESS_MAP / TITLE_HINTS only (what ``classify`` did before the web layer existed)."""
    if exe in cd.PROCESS_MAP:
        domain, label = cd.PROCESS_MAP[exe]
        return AppContext(exe, window_title or "", domain, label)
    if exe not in cd.IGNORED_PROCESSES:
        for pattern, domain, label in cd.TITLE_HINTS:
            if pattern.search(window_title or ""):
                return AppContext(exe, window_title or "", domain, label)
    return AppContext(exe, window_title or "", GENERAL, "")
