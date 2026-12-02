"""Qt-free engine of Contextual UI Screen Translator.

Everything in this package is plain Python so it can be unit-tested and
benchmarked headlessly (no display, no PyQt5).
"""
from .telemetry import TelemetryDispatcher, sanitize_payload  # noqa: F401 (re-export)

__all__ = ["TelemetryDispatcher", "sanitize_payload"]
