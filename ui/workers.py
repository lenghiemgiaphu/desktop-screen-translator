"""Background jobs: OCR + translation run off the GUI thread (QRunnable on QThreadPool)."""
from __future__ import annotations

import logging
import time
from typing import List, Optional

from PyQt5.QtCore import QObject, QRunnable, pyqtSignal

from core.context_detector import AppContext
from core.i18n import tr
from core.pipeline_events import translation_event
from ui.services import AppServices

log = logging.getLogger(__name__)


class WorkerSignals(QObject):
    """Signals are emitted from worker threads and delivered queued to the GUI thread.

    Create it *without* a Qt parent: a parented instance is destroyed together with
    its parent (the overlay) while a job may still be emitting on it.
    """
    stage = pyqtSignal(int, str)          # job id, status text
    ocr_done = pyqtSignal(int, object)    # job id, OcrResult
    metrics = pyqtSignal(int, object)     # job id, partial translation_events payload (numbers only)
    finished = pyqtSignal(int, object)    # job id, List[TranslationResult]
    failed = pyqtSignal(int, str, str)    # job id, kind ("tesseract" | "error"), message


class PipelineJob(QRunnable):
    """Either OCR + translate a captured image, or just re-translate known texts."""

    def __init__(self, job_id: int, services: AppServices, signals: WorkerSignals, target_lang: str,
                 context: Optional[AppContext], image=None, texts: Optional[List[str]] = None,
                 use_failure_cache: bool = True, engines: Optional[List[str]] = None):
        super().__init__()
        self.job_id = job_id
        self.services = services
        self.signals = signals
        self.target_lang = target_lang
        self.context = context
        self.image = image
        self.texts = texts or []
        self.use_failure_cache = use_failure_cache     # False for Retry: re-send lines that failed recently
        # The profile's engines, fixed when the job is created: a newer capture of another application must not
        # change what this job may use while it is still in OCR.
        self.engines = tuple(engines) if engines else None

    def run(self) -> None:
        started = time.monotonic()
        ocr_ms = api_ms = 0
        try:
            texts = self.texts
            ocr = None
            if self.image is not None:
                self.signals.stage.emit(self.job_id, tr("popup.recognizing"))
                t0 = time.monotonic()
                ocr = self.services.ocr.recognize(self.image)
                ocr_ms = int((time.monotonic() - t0) * 1000)
                self.signals.ocr_done.emit(self.job_id, ocr)
                texts = ocr.texts
                corrections = getattr(self.services, "corrections", None)
                if corrections is not None:           # exact, user-approved OCR fixes (core.corrections)
                    texts = [fixed for fixed, _original in corrections.apply_ocr_fixes(list(texts))]
            results = []
            if texts:
                self.signals.stage.emit(self.job_id, tr("popup.translating"))
                t1 = time.monotonic()
                results = self.services.translator.translate_texts(texts, self.target_lang, self.context,
                                                                use_failure_cache=self.use_failure_cache,
                                                                engines=self.engines)
                api_ms = int((time.monotonic() - t1) * 1000)
            self._emit_metrics(results, ocr, ocr_ms, api_ms, int((time.monotonic() - started) * 1000))
            self.signals.finished.emit(self.job_id, results)
        except Exception as exc:  # noqa: BLE001 - report every failure to the UI
            log.exception("pipeline job %s failed", self.job_id)
            # "tesseract" covers both a missing tesseract binary (pytesseract raises
            # TesseractNotFoundError) and a missing pytesseract package (OcrEngine
            # raises RuntimeError("pytesseract is not installed"))
            kind = "tesseract" if (type(exc).__name__ == "TesseractNotFoundError"
                                   or (isinstance(exc, RuntimeError) and "pytesseract" in str(exc))) else "error"
            try:
                self.signals.failed.emit(self.job_id, kind, str(exc))
            except RuntimeError:
                pass  # the overlay (signal receiver) was destroyed while this job was running

    def _emit_metrics(self, results, ocr, ocr_ms: int, api_ms: int, latency_ms: int) -> None:
        """Hand the numeric metrics to the overlay, which adds ``render_ms`` and sends the event.

        Skipped entirely (nothing is even computed) when telemetry is off.
        """
        telemetry = self.services.telemetry
        if telemetry is None or not getattr(telemetry, "enabled", True):
            return
        try:
            event = translation_event(results, ocr, target_lang_name=self.target_lang,
                                      context_domain=self.context.domain if self.context else None,
                                      ocr_ms=ocr_ms, api_ms=api_ms, latency_ms=latency_ms)
            if event is not None:
                self.signals.metrics.emit(self.job_id, event)
        except RuntimeError:
            pass          # receiver destroyed
        except Exception:  # noqa: BLE001 - telemetry must never break a translation
            log.debug("could not build telemetry event", exc_info=True)
