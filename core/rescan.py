"""Re-scan decisions (Qt-free, PIL only).

A live re-grab can never reproduce a transient UI (a menu, tooltip or context menu closes the
moment the popup takes focus). :func:`plan_smart` therefore compares the live grab with the
frozen snapshot of the last capture and says which one to OCR.
"""
from __future__ import annotations

from typing import Tuple

THUMB_SIZE = (64, 64)
BLANK_STDDEV = 4.0          # a grayscale std-dev below this is an empty / uniform area
CHANGED_THRESHOLD = 0.12    # mean absolute difference (0..1) of the 64x64 thumbnails = "differs strongly"

MODE_SMART = "smart"
MODE_SNAPSHOT = "snapshot"
MODE_LIVE = "live"
MODE_NEW_AREA = "new_area"


def thumbnail(image):
    return image.convert("L").resize(THUMB_SIZE)


def _pixels(image):
    if hasattr(image, "get_flattened_data"):
        return list(image.get_flattened_data())
    return list(image.getdata())


def thumbnail_hash(image) -> str:
    """A 64x64 grayscale fingerprint (hex of the 4096 bytes' 64-bit average hash) for debug logs."""
    thumb = thumbnail(image)
    data = _pixels(thumb)
    avg = sum(data) / len(data)
    small = thumb.resize((8, 8))
    bits = "".join("1" if px >= avg else "0" for px in _pixels(small))
    return f"{int(bits, 2):016x}"


def difference(a, b) -> float:
    """Mean absolute difference of the two thumbnails, 0 (same) .. 1 (inverted)."""
    da, db = _pixels(thumbnail(a)), _pixels(thumbnail(b))
    return sum(abs(x - y) for x, y in zip(da, db)) / (255.0 * len(da))


def is_blank(image) -> bool:
    data = _pixels(thumbnail(image))
    mean = sum(data) / len(data)
    return (sum((v - mean) ** 2 for v in data) / len(data)) ** 0.5 < BLANK_STDDEV


def plan_smart(snapshot, live, previous_had_text: bool) -> Tuple[str, str]:
    """``(source, reason)`` where source is ``"snapshot"`` or ``"live"``.

    Use the snapshot when there is one and the live grab is blank, or differs strongly while the
    previous scan had text. Without a snapshot the live grab is all there is.
    """
    if snapshot is None:
        return MODE_LIVE, "no snapshot"
    if live is None:
        return MODE_SNAPSHOT, "live grab failed"
    if is_blank(live) and not is_blank(snapshot):
        return MODE_SNAPSHOT, "live grab is blank"
    if previous_had_text and difference(snapshot, live) >= CHANGED_THRESHOLD:
        return MODE_SNAPSHOT, "the area changed"
    return MODE_LIVE, "unchanged"


CHANGED_HINT = "The area changed (menu closed?) - re-scanned the original snapshot"
