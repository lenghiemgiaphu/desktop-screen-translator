"""OCR backend interface (Qt-free). A backend returns the same :class:`~core.ocr_engine.OcrResult` as the
Tesseract engine, so the layout grouping and everything downstream is shared."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Optional, Sequence

from PIL import Image

from ..ocr_engine import OcrResult, OcrWord, layout_blocks

LOW_CONFIDENCE = 60.0


class OcrBackend(ABC):
    id: str = ""
    label: str = ""
    #: scripts the backend is *good* at (Auto uses this); "latin" | "cjk" | "any"
    strengths: Sequence[str] = ("any",)

    @abstractmethod
    def is_available(self) -> bool:
        """Cheap, side-effect free check (is the package / binary / OS feature present?)."""

    def warm_up(self) -> None:  # noqa: B027 - optional
        """An image will come soon: do the slow preparations now. Called off the GUI thread; optional."""

    def cool_down(self) -> None:  # noqa: B027 - optional
        """Undo :meth:`warm_up` when no image came."""

    @abstractmethod
    def recognize(self, image: Image.Image) -> OcrResult:
        """Blocks with bounding boxes in ``image`` pixel space. May raise; the selector falls back."""


def result_from_words(words: Sequence[OcrWord], backend_id: str, started: float, *,
                      group_paragraphs: bool = True) -> OcrResult:
    """Build an :class:`OcrResult` from raw words (for backends that do not use the Tesseract pipeline)."""
    words = [w for w in words if w.text.strip()]
    blocks = layout_blocks(words, group_paragraphs=group_paragraphs, gate_conf=None)
    mean = (sum(w.conf for w in words) / len(words)) if words else 0.0
    return OcrResult(blocks=blocks, mean_conf=mean, elapsed_ms=(time.perf_counter() - started) * 1000.0,
                     backend=backend_id)


def result_quality(result: Optional[OcrResult]) -> float:
    """0..100 score used to compare backends: mean confidence, discounted when almost nothing was read."""
    if result is None or not result.blocks:
        return 0.0
    chars = sum(len(b.text.strip()) for b in result.blocks)
    return result.mean_conf * min(1.0, chars / 4.0)


def has_cjk(text: str) -> bool:
    return any("\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af"
               or "\u0e00" <= ch <= "\u0e7f" for ch in text)
