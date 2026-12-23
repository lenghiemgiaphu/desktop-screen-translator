"""EXPERIMENTAL: read control names from the Windows UI Automation tree (zero OCR error for native UIs).

NOT CONNECTED to the app: no capture path calls this module, so there is no setting for it (the switch that once
claimed to enable it did nothing and was removed). Uses the optional ``uiautomation`` package, imported lazily; the
rectangle filtering and ordering below are pure functions and unit-tested. Web pages, games and custom-drawn
UIs expose little or nothing, so it could only ever supplement OCR. Before connecting it, read the tree of the captured
window by handle and before the snipper opens: at OCR time the foreground window is the app's own popup.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

Rect = Tuple[int, int, int, int]            # left, top, right, bottom (screen pixels)


@dataclass(frozen=True)
class UiaNode:
    name: str
    rect: Rect


def _overlap(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    area = (a[2] - a[0]) * (a[3] - a[1])
    return (w * h) / area if area > 0 else 0.0


def select_texts(nodes: Iterable[UiaNode], region: Rect, min_overlap: float = 0.6, max_len: int = 200) -> List[str]:
    """Names of nodes that lie (mostly) inside ``region``, in reading order, without duplicates."""
    picked = []
    for node in nodes:
        name = " ".join(node.name.split())
        if not name or len(name) > max_len or node.rect[2] <= node.rect[0] or node.rect[3] <= node.rect[1]:
            continue
        if _overlap(node.rect, region) >= min_overlap:
            picked.append((node.rect[1] // 8, node.rect[0], name))     # 8 px row tolerance
    picked.sort()
    seen, out = set(), []
    for _row, _x, name in picked:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def walk_foreground(max_nodes: int = 800, module_name: str = "uiautomation") -> Optional[List[UiaNode]]:
    """All named descendants of the foreground window, or ``None`` when UI Automation is unavailable."""
    try:
        auto = importlib.import_module(module_name)
    except Exception:  # noqa: BLE001
        return None
    try:
        root = auto.GetForegroundControl()
        nodes: List[UiaNode] = []
        for control, _depth in auto.WalkControl(root, includeTop=False, maxDepth=12):
            r = control.BoundingRectangle
            nodes.append(UiaNode(control.Name or "", (r.left, r.top, r.right, r.bottom)))
            if len(nodes) >= max_nodes:
                break
        return nodes
    except Exception:  # noqa: BLE001 - UIA throws COM errors for protected windows
        return None


def texts_for_region(region: Rect, walker: Callable[[], Optional[Sequence[UiaNode]]] = walk_foreground) -> List[str]:
    nodes = walker()
    return select_texts(nodes, region) if nodes else []
