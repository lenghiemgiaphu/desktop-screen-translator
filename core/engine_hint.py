"""One-time onboarding hint about the default (Google) engine. Qt-free.

The logs of the reference installation show repeated Google "rate limited" back-offs: the default engine is an
unofficial endpoint (deep-translator). The hint is shown once, only when it is relevant, and never again.
"""
from __future__ import annotations

from typing import Dict, Sequence


def should_show_engine_hint(config: Dict[str, object], engines: Sequence[Dict[str, object]]) -> bool:
    """True once: the hint has not been shown and Google is the only enabled engine."""
    if config.get("engine_hint_shown"):
        return False
    enabled = [str(e.get("id")) for e in engines if e.get("enabled")]
    return enabled == ["google"] or not engines            # no list at all = the default setup
