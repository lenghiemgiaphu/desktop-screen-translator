"""RapidOCR (PaddleOCR models on ONNX Runtime): better CJK / mixed-script accuracy than Tesseract.

Optional: ``pip install rapidocr-onnxruntime`` (Apache-2.0; adds ~30-60 MB of wheels + models - measure with
``scripts/dependency_sizes.py`` before shipping it in the exe). Imported lazily; absent = unavailable.
Both the older ``rapidocr_onnxruntime`` and the newer ``rapidocr`` packages are understood.
"""
from __future__ import annotations

import importlib
import threading
import time
from typing import Any, Callable, List, Optional

import numpy as np
from PIL import Image

from ..ocr_engine import OcrResult, OcrWord
from .base import OcrBackend, result_from_words


def _load_factory(module_names=("rapidocr_onnxruntime", "rapidocr")):
    for name in module_names:
        try:
            module = importlib.import_module(name)
        except Exception:  # noqa: BLE001
            continue
        factory = getattr(module, "RapidOCR", None)
        if factory is not None:
            return factory
    return None


def parse_rapidocr_output(output) -> List[OcrWord]:
    """Understand both result shapes: ``(list of [box, text, score], elapsed)`` and an object with
    ``boxes`` / ``txts`` / ``scores``. Boxes are four ``[x, y]`` corners. Scores are 0..1 -> conf 0..100."""
    items = []
    if output is None:
        return []
    if hasattr(output, "txts") and getattr(output, "txts", None) is not None:
        boxes = getattr(output, "boxes", None)
        scores = getattr(output, "scores", None)
        for i, text in enumerate(output.txts):
            items.append((boxes[i] if boxes is not None else None, text, scores[i] if scores is not None else 0.9))
    else:
        rows = output[0] if isinstance(output, tuple) else output
        for row in rows or []:
            if len(row) >= 3:
                items.append((row[0], row[1], row[2]))
    words: List[OcrWord] = []
    for box, text, score in items:
        text = str(text).strip()
        if not text or box is None:
            continue
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except (TypeError, IndexError, ValueError):
            continue
        left, top = int(min(xs)), int(min(ys))
        words.append(OcrWord(text, left, top, max(1, int(max(xs)) - left), max(1, int(max(ys)) - top),
                             max(0.0, min(100.0, float(score) * 100.0))))
    return words


class OnnxBackend(OcrBackend):
    id = "onnx"
    label = "RapidOCR (ONNX)"
    strengths = ("cjk", "latin")

    def __init__(self, factory: Optional[Callable[[], Any]] = None) -> None:
        self._factory: Optional[Callable[[], Any]] = factory if factory is not None else _load_factory()
        self._engine: Any = None
        self._lock = threading.Lock()                # the ONNX sessions are not re-entrant

    def is_available(self) -> bool:
        return self._factory is not None

    def _get(self) -> Any:
        if self._engine is None:
            if self._factory is None:
                raise RuntimeError("rapidocr is not installed")
            self._engine = self._factory()
        return self._engine

    def recognize(self, image: Image.Image) -> OcrResult:
        if self._factory is None:
            raise RuntimeError("rapidocr is not installed")
        started = time.perf_counter()
        arr = np.asarray(image.convert("RGB"))
        with self._lock:
            output = self._get()(arr)
        return result_from_words(parse_rapidocr_output(output), self.id, started)
