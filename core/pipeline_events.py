"""Build the ``translation_events`` telemetry row from a finished pipeline run.

Pure Python (no Qt) so the numbers sent to the server are unit-tested. Nothing
here touches text: only counts, durations, enums and booleans leave this module.
"""
from __future__ import annotations

from collections import Counter
from typing import Optional, Sequence

from .context_detector import DOMAIN_OVERRIDE_CHOICES, DOMAINS, GENERAL
from .languages import lang_codes
from .translator import Source

# Mean Tesseract word confidence (0-100) below which a capture counts as "low confidence".
LOW_CONFIDENCE_THRESHOLD = 60.0


def translation_event(results: Sequence, ocr, *, target_lang_name: str, context_domain: Optional[str],
                      ocr_ms: int, api_ms: int, latency_ms: int) -> Optional[dict]:
    """Return the event payload, or ``None`` when there is nothing worth recording.

    ``ocr`` is the :class:`core.ocr_engine.OcrResult` for image jobs and ``None`` for
    text-only jobs (clipboard). An image job whose OCR found no text *is* recorded
    (``is_ocr_empty``), because that rate is a key quality metric.
    """
    is_ocr_empty = bool(ocr is not None and not ocr.texts)
    sources = [r.source.value for r in results if r.source is not Source.EMPTY]
    if not sources and not is_ocr_empty:
        return None
    event = {
        "latency_ms": latency_ms,
        "ocr_ms": ocr_ms,
        "api_ms": api_ms,
        "line_count": len(sources),
        "glossary_hit": any(r.source is Source.GLOSSARY for r in results),
        # user-defined domains are local-only: the telemetry enum knows the built-in ones
        "context_domain": context_domain if context_domain in (set(DOMAINS) | {d for d, _ in DOMAIN_OVERRIDE_CHOICES if d})
        else GENERAL,
        "target_lang": lang_codes(target_lang_name)["db"],
    }
    if sources:
        event["source"] = Counter(sources).most_common(1)[0][0]
    if ocr is not None:
        event["is_ocr_empty"] = is_ocr_empty
        event["is_low_confidence"] = bool(ocr.texts) and ocr.mean_conf < LOW_CONFIDENCE_THRESHOLD
    return event
