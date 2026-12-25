"""Tesseract through the existing, benchmarked :class:`core.ocr_engine.OcrEngine` (the default backend)."""
from __future__ import annotations

from PIL import Image

from ..ocr_engine import OcrEngine, OcrResult
from .base import OcrBackend


class TesseractBackend(OcrBackend):
    id = "tesseract"
    label = "Tesseract"
    strengths = ("latin",)

    def __init__(self, engine: OcrEngine):
        self.engine = engine

    @property
    def lang(self) -> str:
        return self.engine.lang

    @lang.setter
    def lang(self, value: str) -> None:
        self.engine.lang = value

    def is_available(self) -> bool:
        return self.engine.seen_available()

    def warm_up(self) -> None:
        self.engine.warm_up()

    def cool_down(self) -> None:
        self.engine.cool_down()

    def recognize(self, image: Image.Image) -> OcrResult:
        result = self.engine.recognize(image)
        result.backend = self.id
        return result
