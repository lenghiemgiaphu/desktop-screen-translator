"""The numbers-only ``translation_events`` row built from a pipeline run."""
import unittest
from types import SimpleNamespace

from core.pipeline_events import LOW_CONFIDENCE_THRESHOLD, translation_event
from core.telemetry import sanitize_payload
from core.translator import Source

UUID = "123e4567-e89b-42d3-a456-426614174000"


def res(source):
    return SimpleNamespace(source=source)


def ocr(texts, conf):
    return SimpleNamespace(texts=texts, mean_conf=conf)


def build(results, ocr_result=None, **kw):
    args = dict(target_lang_name="Vietnamese", context_domain="ide", ocr_ms=40, api_ms=60, latency_ms=100)
    args.update(kw)
    return translation_event(results, ocr_result, **args)


class TranslationEventTests(unittest.TestCase):
    def test_basic_fields_and_dominant_source(self):
        event = build([res(Source.GOOGLE), res(Source.GOOGLE), res(Source.GLOSSARY)], ocr(["a", "b", "c"], 90))
        self.assertEqual(event["source"], "google")
        self.assertEqual(event["line_count"], 3)
        self.assertTrue(event["glossary_hit"])
        self.assertEqual((event["ocr_ms"], event["api_ms"], event["latency_ms"]), (40, 60, 100))
        self.assertEqual(event["target_lang"], "vi")
        self.assertEqual(event["context_domain"], "ide")
        self.assertFalse(event["is_ocr_empty"])
        self.assertFalse(event["is_low_confidence"])

    def test_empty_ocr_is_recorded_without_a_source(self):
        event = build([], ocr([], 0.0))
        self.assertTrue(event["is_ocr_empty"])
        self.assertFalse(event["is_low_confidence"])      # nothing recognised is "empty", not "low confidence"
        self.assertEqual(event["line_count"], 0)
        self.assertNotIn("source", event)

    def test_low_confidence_threshold(self):
        self.assertTrue(build([res(Source.GOOGLE)], ocr(["x"], LOW_CONFIDENCE_THRESHOLD - 1))["is_low_confidence"])
        self.assertFalse(build([res(Source.GOOGLE)], ocr(["x"], LOW_CONFIDENCE_THRESHOLD))["is_low_confidence"])

    def test_text_only_jobs_have_no_ocr_flags(self):
        event = build([res(Source.CACHE)], None, ocr_ms=0)
        self.assertNotIn("is_ocr_empty", event)
        self.assertNotIn("is_low_confidence", event)

    def test_nothing_to_report_returns_none(self):
        self.assertIsNone(build([], None))
        self.assertIsNone(build([res(Source.EMPTY)], None))

    def test_unknown_language_falls_back_and_domain_defaults(self):
        event = build([res(Source.ERROR)], None, target_lang_name="Klingon", context_domain=None)
        self.assertEqual(event["target_lang"], "en")
        self.assertEqual(event["context_domain"], "general")

    def test_every_field_survives_the_sanitiser(self):
        """The builder and the allow-list must agree (otherwise metrics silently vanish)."""
        event = build([res(Source.GLOSSARY)], ocr(["a"], 50), context_domain="academic")
        event["render_ms"] = 7
        clean = sanitize_payload("translation_events", {**event, "device_uuid": UUID, "app_version": "2.2.0"})
        for key in event:
            self.assertIn(key, clean, key)

    def test_no_text_can_be_present(self):
        event = build([res(Source.GOOGLE)], ocr(["Secret OCR text"], 90))
        self.assertNotIn("Secret", repr(event))


if __name__ == "__main__":
    unittest.main()
