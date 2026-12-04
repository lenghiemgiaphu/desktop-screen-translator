"""Windows built-in OCR (``Windows.Media.Ocr``) through the maintained ``winrt-*`` projection packages.

Optional on Windows 10/11: ``pip install winrt-runtime winrt-Windows.Media.Ocr winrt-Windows.Graphics.Imaging
winrt-Windows.Storage.Streams winrt-Windows.Globalization winrt-Windows.Foundation
winrt-Windows.Foundation.Collections`` (MIT). Languages are the ones installed in Windows (Settings -> Time &
language -> Language & region). No confidence is reported, so a fixed value is used. Needs a real Windows desktop
to verify - see docs/MANUAL_QA.md.
"""
from __future__ import annotations

import asyncio
import importlib
import io
import sys
import time
from typing import List, Optional

from PIL import Image

from ..ocr_engine import OcrResult, OcrWord
from .base import OcrBackend, result_from_words

REPORTED_CONF = 90.0


def _load_modules():
    if not sys.platform.startswith("win"):
        return None
    try:
        return {name: importlib.import_module(path) for name, path in (
            ("ocr", "winrt.windows.media.ocr"), ("imaging", "winrt.windows.graphics.imaging"),
            ("streams", "winrt.windows.storage.streams"), ("globalization", "winrt.windows.globalization"))}
    except Exception:  # noqa: BLE001
        return None


class WindowsOcrBackend(OcrBackend):
    id = "windows"
    label = "Windows OCR"
    strengths = ("latin", "cjk")

    def __init__(self, modules=None, language_tag: str = ""):
        self._m = modules if modules is not None else _load_modules()
        self.language_tag = language_tag           # "" = the user's profile languages

    def is_available(self) -> bool:
        if self._m is None:
            return False
        try:
            return self._engine() is not None
        except Exception:  # noqa: BLE001
            return False

    def _engine(self):
        ocr = self._m["ocr"]
        if self.language_tag:
            lang = self._m["globalization"].Language(self.language_tag)
            if not ocr.OcrEngine.is_language_supported(lang):
                return None
            return ocr.OcrEngine.try_create_from_language(lang)
        return ocr.OcrEngine.try_create_from_user_profile_languages()

    async def _recognize_async(self, image: Image.Image):
        m = self._m
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        stream = m["streams"].InMemoryRandomAccessStream()
        writer = m["streams"].DataWriter(stream)
        writer.write_bytes(list(buf.getvalue()))
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)
        decoder = await m["imaging"].BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        return await self._engine().recognize_async(bitmap)

    def recognize(self, image: Image.Image) -> OcrResult:
        if self._m is None:
            raise RuntimeError("Windows OCR is not available")
        started = time.perf_counter()
        # a worker thread has no event loop: run a private one
        result = asyncio.run(self._recognize_async(image))
        words: List[OcrWord] = []
        for line in result.lines:
            for word in line.words:
                r = word.bounding_rect
                words.append(OcrWord(word.text, int(r.x), int(r.y), max(1, int(r.width)), max(1, int(r.height)),
                                     REPORTED_CONF))
        return result_from_words(words, self.id, started)
