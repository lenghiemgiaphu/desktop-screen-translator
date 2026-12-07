"""Application services shared by the UI components (composition root lives in main.py)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from config import Config
from core.glossary import Glossary
from core.history import HistoryStore
from core.ocr_engine import OcrEngine
from core.translator import HybridTranslator


@dataclass
class AppServices:
    config: Config
    glossary: Glossary    # the user's Glossary (glossary.json): only what was saved with Save
    translator: HybridTranslator
    ocr: OcrEngine
    history: HistoryStore
    pool: Any            # QThreadPool
    telemetry: Any = None  # core.TelemetryDispatcher (None when telemetry is off)
    speech: Any = None     # ui.tts.SpeechEngine shared by every card (None = no text-to-speech)
    database: Optional[Glossary] = None   # bundled / seed Database (database.json)
    corrections: Any = None               # core.corrections.Corrections (local corrections + OCR-fix memory)
