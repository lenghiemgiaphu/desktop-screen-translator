"""``AutoOcr``: pick the OCR backend(s) from the user's setting and fall back on empty / weak results."""
from __future__ import annotations

import logging
import time
from typing import Dict, List, Optional, Sequence

from PIL import Image

from ..ocr_engine import OcrResult
from .base import LOW_CONFIDENCE, OcrBackend, result_quality

log = logging.getLogger(__name__)

OCR_MODES = ("auto", "tesseract", "windows", "onnx")
CJK_PACKS = frozenset({"chi_sim", "chi_tra", "jpn", "kor", "tha"})


def sanitize_mode(value) -> str:
    return value if value in OCR_MODES else "auto"


def plan_backends(mode: str, available: Dict[str, OcrBackend], languages: Sequence[str] = ()) -> List[OcrBackend]:
    """Ordered backends to try. Unavailable backends are skipped; Tesseract is always the last resort."""
    mode = sanitize_mode(mode)
    cjk = bool(CJK_PACKS & set(languages))
    if mode == "auto":
        order = ["onnx", "tesseract", "windows"] if cjk else ["tesseract", "onnx", "windows"]
    elif mode == "tesseract":
        order = ["tesseract"]
    else:
        order = [mode, "tesseract"]
    plan = [available[i] for i in order if i in available and available[i].is_available()]
    if not plan and "tesseract" in available:
        plan = [available["tesseract"]]              # let it raise the familiar "tesseract not found" error
    return plan


class AutoOcr:
    """Drop-in replacement for :class:`core.ocr_engine.OcrEngine` as ``services.ocr``."""

    def __init__(self, backends: Dict[str, OcrBackend], mode: str = "auto", languages: Sequence[str] = (),
                 low_confidence: float = LOW_CONFIDENCE):
        self.backends = backends
        self.mode = sanitize_mode(mode)
        self.languages = list(languages)
        self.low_confidence = low_confidence
        self.last_backend = ""

    # the Tesseract language string is still set by main.py as ``ocr.lang``
    @property
    def lang(self) -> str:
        t = self.backends.get("tesseract")
        return getattr(t, "lang", "eng") if t else "eng"

    @lang.setter
    def lang(self, value: str) -> None:
        t = self.backends.get("tesseract")
        if t is not None:
            t.lang = value                                # type: ignore[attr-defined]

    def _engine(self):
        t = self.backends.get("tesseract")
        return getattr(t, "engine", None)

    @property
    def dark_mode_auto_invert(self):
        e = self._engine()
        return getattr(e, "dark_mode_auto_invert", True)

    @dark_mode_auto_invert.setter
    def dark_mode_auto_invert(self, value) -> None:
        e = self._engine()
        if e is not None:
            e.dark_mode_auto_invert = value

    @property
    def auto_group_paragraphs(self):
        e = self._engine()
        return getattr(e, "auto_group_paragraphs", True)

    @auto_group_paragraphs.setter
    def auto_group_paragraphs(self, value) -> None:
        e = self._engine()
        if e is not None:
            e.auto_group_paragraphs = value

    @property
    def keep_ready(self) -> bool:
        return getattr(self._engine(), "keep_ready", False)

    @keep_ready.setter
    def keep_ready(self, value: bool) -> None:
        e = self._engine()
        if e is not None:
            e.keep_ready = value

    def configure(self, mode: Optional[str] = None, languages: Optional[Sequence[str]] = None) -> None:
        if mode is not None:
            self.mode = sanitize_mode(mode)
        if languages is not None:
            self.languages = list(languages)

    def available_ids(self) -> List[str]:
        return [i for i, b in self.backends.items() if b.is_available()]

    def warm_up(self) -> None:
        """A capture is about to be made: prepare the engine that will be asked first."""
        for backend in plan_backends(self.mode, self.backends, self.languages)[:1]:
            backend.warm_up()

    def cool_down(self) -> None:
        for backend in self.backends.values():
            backend.cool_down()

    def recognize(self, image: Image.Image) -> OcrResult:
        plan = plan_backends(self.mode, self.backends, self.languages)
        started = time.perf_counter()
        best: Optional[OcrResult] = None
        best_q = -1.0
        first_error: Optional[BaseException] = None
        for backend in plan:
            try:
                result = backend.recognize(image)
            except Exception as exc:  # noqa: BLE001 - one broken backend must not break the scan
                log.warning("OCR backend %s failed: %s", backend.id, type(exc).__name__)
                first_error = first_error or exc
                continue
            quality = result_quality(result)
            if quality > best_q:
                best, best_q = result, quality
            if result.blocks and result.mean_conf >= self.low_confidence:
                break                                       # good enough: do not pay for another backend
        if best is None:
            if first_error is not None:
                raise first_error                           # e.g. TesseractNotFoundError -> the usual dialog
            return OcrResult(backend=plan[0].id if plan else "")
        best.elapsed_ms = (time.perf_counter() - started) * 1000.0
        self.last_backend = best.backend
        return best
