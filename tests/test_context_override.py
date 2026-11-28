"""Manual context-domain lock (the overlay's Auto / Academic / IDE ... dropdown)."""
import unittest

from core.context_detector import (DOMAIN_OVERRIDE_CHOICES, GENERAL, AppContext, classify,
                                   normalize_domain_override, resolve_context)
from core.glossary import Glossary
from core.translator import HybridTranslator, Source


class OverrideChoiceTests(unittest.TestCase):
    def test_choices_match_the_dropdown_order_of_the_spec(self):
        self.assertEqual([label for _d, label in DOMAIN_OVERRIDE_CHOICES],
                         ["Auto", "Academic", "IDE", "Office", "Browser", "Design", "Gaming", "General"])
        self.assertIsNone(DOMAIN_OVERRIDE_CHOICES[0][0])
        self.assertEqual([d for d, _l in DOMAIN_OVERRIDE_CHOICES][1:],
                         ["academic", "ide", "office", "browser", "design", "gaming", GENERAL])

    def test_normalisation(self):
        self.assertEqual(normalize_domain_override("Academic"), "academic")
        self.assertEqual(normalize_domain_override("  IDE "), "ide")
        for value in (None, "", "auto", "AUTO", "global", "nonsense", 5, ["ide"]):
            self.assertIsNone(normalize_domain_override(value), repr(value))


class ResolveContextTests(unittest.TestCase):
    CHROME = classify(r"C:\Program Files\Google\Chrome\chrome.exe", "Attention Is All You Need - Chrome")

    def test_no_override_returns_the_detected_context_untouched(self):
        self.assertIs(resolve_context(self.CHROME, None), self.CHROME)
        self.assertIs(resolve_context(self.CHROME, "auto"), self.CHROME)
        self.assertIs(resolve_context(self.CHROME, "bogus"), self.CHROME)

    def test_override_replaces_only_the_domain(self):
        locked = resolve_context(self.CHROME, "academic")
        self.assertEqual(locked.domain, "academic")
        self.assertEqual((locked.process_name, locked.window_title, locked.app_label),
                         (self.CHROME.process_name, self.CHROME.window_title, "Chrome"))
        self.assertEqual(locked.label, "Chrome (Academic)")
        self.assertEqual(self.CHROME.domain, "browser")           # frozen original is untouched

    def test_override_equal_to_detected_domain_is_a_noop(self):
        self.assertIs(resolve_context(self.CHROME, "browser"), self.CHROME)

    def test_missing_context_still_honours_the_override(self):
        self.assertEqual(resolve_context(None, "ide").domain, "ide")
        self.assertEqual(resolve_context(None, "ide").label, "IDE")
        self.assertEqual(resolve_context(None, None), AppContext())

    def test_general_is_a_real_lock_distinct_from_auto(self):
        self.assertEqual(resolve_context(self.CHROME, "general").domain, GENERAL)
        self.assertEqual(resolve_context(self.CHROME, "general").label, "Chrome")


class OverrideChangesTranslationTests(unittest.TestCase):
    """Locking a domain must actually change which glossary entry wins."""

    DATA = {
        "T1": {"en": "Model", "vi": "M\u00f4 h\u00ecnh", "context": "academic"},
        "T2": {"en": "Model", "vi": "Ng\u01b0\u1eddi m\u1eabu", "context": "design"},
    }

    def setUp(self):
        self.translator = HybridTranslator(Glossary(data=self.DATA), backend=lambda t, s, g: "unused")

    def translate(self, override):
        context = resolve_context(classify("chrome.exe", "paper"), override)
        result = self.translator.translate_texts(["Model"], "Vietnamese", context)[0]
        self.assertIs(result.source, Source.GLOSSARY)
        return result.translated

    def test_the_locked_domain_wins_the_disambiguation(self):
        self.assertEqual(self.translate("academic"), "M\u00f4 h\u00ecnh")
        self.assertEqual(self.translate("design"), "Ng\u01b0\u1eddi m\u1eabu")

    def test_without_a_lock_the_detected_browser_domain_matches_neither_entry(self):
        # both entries get the same -10 penalty, so the first one keeps winning: no surprise flip
        self.assertEqual(self.translate(None), "M\u00f4 h\u00ecnh")


if __name__ == "__main__":
    unittest.main()
