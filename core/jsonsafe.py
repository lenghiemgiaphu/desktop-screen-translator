"""JSON readers that fail with a plain ``ValueError`` on hostile input.

``json.loads("[" * 100000)`` raises ``RecursionError`` (a ``RuntimeError``), which every ``except ValueError`` around an import,
a restore or a config load lets through, and the application would crash on a crafted or corrupted file. These wrappers turn it
into the same ``ValueError`` family as any other malformed JSON.
"""
from __future__ import annotations

import json
from typing import Any


def loads(text: Any) -> Any:
    try:
        return json.loads(text)
    except RecursionError:
        raise ValueError("JSON is nested too deeply") from None


def load(fh: Any) -> Any:
    try:
        return json.load(fh)
    except RecursionError:
        raise ValueError("JSON is nested too deeply") from None
