"""Fuzzy ranking for the command palette (Ctrl+K). Qt-free; uses the same similarity as the glossary."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

from .glossary import ratio
from .text_utils import normalize_for_match


@dataclass(frozen=True)
class Command:
    id: str
    title: str
    keywords: str = ""
    shortcut: str = ""
    group: str = ""
    enabled: bool = True


def score(query: str, command: Command) -> float:
    """0..100. Exact prefix > word prefix > substring > fuzzy; keywords count less than the title."""
    q = normalize_for_match(query)
    if not q:
        return 50.0
    title = normalize_for_match(command.title)
    words = title.split()
    best = 0.0
    if title.startswith(q):
        best = 100.0
    elif any(w.startswith(q) for w in words):
        best = 92.0
    elif q in title:
        best = 84.0
    else:
        tokens = q.split()
        if len(tokens) > 1 and all(any(w.startswith(t) for w in words) for t in tokens):
            best = 88.0
    keys = normalize_for_match(command.keywords)
    if keys and q in keys:
        best = max(best, 70.0)
    fuzzy = max([ratio(q, title)] + [ratio(q, w) for w in words]) * 0.8
    return max(best, fuzzy)


def rank(commands: Sequence[Command], query: str, limit: int = 12, min_score: float = 55.0) -> List[Command]:
    scored: List[Tuple[float, int, Command]] = []
    for i, c in enumerate(commands):
        s = score(query, c)
        if s >= (min_score if query.strip() else 0):
            scored.append((s, i, c))
    scored.sort(key=lambda t: (-t[0], not t[2].enabled, t[1]))
    return [c for _s, _i, c in scored[:limit]]
