"""Hover translate: the block under the cursor, cheap engines by default, a per-minute cap on the LLM."""
import threading
import unittest
from types import SimpleNamespace

import config
from core import hover, i18n
from core.engines.base import Capabilities, TranslationEngine
from core.engines.chain import EngineChain
from core.glossary import KIND_DATABASE, Glossary
from core.translator import BLOCKED_PROFILE, HybridTranslator, Source


def block(text, x, y, w, h):
    return SimpleNamespace(text=text, bbox=(x, y, w, h))


class BlockAtTests(unittest.TestCase):
    def test_the_block_containing_the_cursor_wins_not_the_longest_line(self):
        # three lines in a strip; the cursor is on "Save", the LONGEST text is another line (the old behaviour picked it)
        blocks = [block("Open a recent file from the list below", 0, 0, 300, 20),
                  block("Save", 0, 30, 40, 20),
                  block("Settings and preferences for this editor", 0, 60, 300, 20)]
        self.assertEqual(hover.block_at(blocks, (10, 40)).text, "Save")
        self.assertEqual(max((b.text for b in blocks), key=len), "Settings and preferences for this editor")   # the old pick

    def test_overlapping_boxes_choose_the_smallest_then_reading_order(self):
        outer, inner = block("Toolbar", 0, 0, 200, 40), block("Run", 20, 10, 30, 20)
        self.assertEqual(hover.block_at([outer, inner], (25, 15)).text, "Run")
        a, b = block("A", 0, 0, 10, 10), block("B", 0, 0, 10, 10)
        self.assertEqual(hover.block_at([a, b], (5, 5)).text, "A")

    def test_the_nearest_block_within_the_tolerance_is_used_otherwise_nothing(self):
        blocks = [block("Near", 100, 0, 40, 20), block("Far", 400, 0, 40, 20)]
        self.assertEqual(hover.block_at(blocks, (95, 10), 12.0).text, "Near")             # 5 px left of "Near"
        self.assertIsNone(hover.block_at(blocks, (250, 10), 12.0))                         # nothing close: no guess
        self.assertIsNone(hover.block_at([], (0, 0)))

    def test_boundaries_are_inside_and_empty_text_is_ignored(self):
        b = block("Edge", 10, 10, 20, 20)
        self.assertIs(hover.block_at([b], (10, 10)), b)
        self.assertIs(hover.block_at([b], (30, 30)), b)
        self.assertIsNone(hover.block_at([block("  ", 0, 0, 50, 50)], (5, 5)))

    def test_distance_to_rect(self):
        self.assertEqual(hover.distance_to_rect((10, 10, 10, 10), (15, 15)), 0.0)
        self.assertEqual(hover.distance_to_rect((10, 10, 10, 10), (5, 15)), 5.0)
        self.assertAlmostEqual(hover.distance_to_rect((10, 10, 10, 10), (7, 6)), 5.0)

    def test_cursor_in_image_scales_with_the_display_ratio(self):
        self.assertEqual(hover.cursor_in_image((500, 300), (400, 280), 1.0), (100.0, 20.0))
        self.assertEqual(hover.cursor_in_image((500, 300), (400, 280), 1.5), (150.0, 30.0))
        self.assertEqual(hover.cursor_in_image((500, 300), (400, 280), 0), (100.0, 20.0))      # a bad ratio falls back to 1

    def test_hover_line_with_and_without_boxes(self):
        with_boxes = SimpleNamespace(blocks=[block(" Save ", 0, 0, 40, 20), block("Quit", 0, 30, 40, 20)], texts=["Save", "Quit"])
        self.assertEqual(hover.hover_line(with_boxes, (5, 5)), "Save")
        self.assertIsNone(hover.hover_line(with_boxes, (300, 300)))
        one = SimpleNamespace(blocks=[], texts=["Only line"])
        many = SimpleNamespace(blocks=[], texts=["First", "Second"])
        self.assertEqual(hover.hover_line(one, (0, 0)), "Only line")
        self.assertIsNone(hover.hover_line(many, (0, 0)))                      # several lines and no boxes: do not guess
        self.assertIsNone(hover.hover_line(SimpleNamespace(blocks=[], texts=[]), (0, 0)))

    def test_real_ocr_blocks_have_the_xywh_bbox_this_module_assumes(self):
        from core.ocr_engine import OcrBlock, OcrLine, OcrWord
        words = [OcrWord(text="Save", left=10, top=20, width=30, height=12, conf=90)] if "conf" in OcrWord.__dataclass_fields__ \
            else None
        if words is None:
            self.skipTest("OcrWord signature differs")
        blk = OcrBlock("Save", [OcrLine(words)], "item")
        self.assertEqual(blk.bbox, (10, 20, 30, 12))
        self.assertIs(hover.block_at([blk], (20, 25)), blk)


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class MinuteCapTests(unittest.TestCase):
    def test_rolling_window(self):
        clock = FakeClock()
        cap = hover.MinuteCap(3, 60.0, clock)
        self.assertEqual([cap.try_acquire() for _ in range(5)], [True, True, True, False, False])
        clock.t += 59.9
        self.assertFalse(cap.try_acquire())
        clock.t += 0.2                                   # the first three are now older than 60 s
        self.assertEqual([cap.try_acquire() for _ in range(4)], [True, True, True, False])
        self.assertEqual(cap.used(), 3)

    def test_zero_limit_never_allows(self):
        self.assertFalse(hover.MinuteCap(0).try_acquire())

    def test_threads_never_exceed_the_limit(self):
        cap = hover.MinuteCap(10, 60.0, FakeClock())
        got = []

        def worker():
            for _ in range(20):
                got.append(cap.try_acquire())
        threads = [threading.Thread(target=worker) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sum(got), 10)


class BudgetTests(unittest.TestCase):
    def test_default_is_cheap_engines_only_and_never_metered_or_llm(self):
        budget = hover.HoverBudget()
        for _ in range(20):
            engines = budget.engines()
            self.assertEqual(engines, hover.CHEAP_ENGINES)
            for forbidden in ("llm", "deepl", "azure", "google_cloud"):
                self.assertNotIn(forbidden, engines)

    def test_llm_needs_the_explicit_setting_and_is_capped_per_minute(self):
        clock = FakeClock()
        budget = hover.HoverBudget(allow_llm=True, per_minute=2, clock=clock)
        self.assertEqual([("llm" in budget.engines()) for _ in range(4)], [True, True, False, False])
        clock.t += 61
        self.assertIn("llm", budget.engines())
        self.assertNotIn("deepl", budget.engines())

    def test_turning_the_setting_off_takes_effect_at_once_and_the_count_is_kept(self):
        clock = FakeClock()
        budget = hover.HoverBudget(True, 5, clock)
        budget.engines()
        budget.configure(False, 5)
        self.assertEqual(budget.engines(), hover.CHEAP_ENGINES)
        budget.configure(True, 5)
        self.assertEqual(budget.cap.used(), 1)
        budget.configure(True, 9)                                   # a new limit starts a new window
        self.assertEqual(budget.cap.limit, 9)

    def test_cheap_and_metered_lists_are_disjoint_and_name_real_engines(self):
        from core.engines.registry import ENGINE_IDS
        self.assertFalse(set(hover.CHEAP_ENGINES) & set(hover.METERED_ENGINES))
        self.assertTrue(set(hover.CHEAP_ENGINES + hover.METERED_ENGINES + (hover.LLM_ENGINE,)) <= set(ENGINE_IDS))
        self.assertEqual(set(ENGINE_IDS), set(hover.CHEAP_ENGINES + hover.METERED_ENGINES + (hover.LLM_ENGINE,)))


class Recorder(TranslationEngine):
    def __init__(self, engine_id, log):
        self.id, self.label, self.log = engine_id, engine_id, log
        self.capabilities = Capabilities(offline=engine_id == "offline")

    def translate_batch(self, texts, s, t, c=None):
        self.log.append(self.id)
        return [f"{self.id}:{x}" for x in texts]


def make_translator(log, ids=("llm", "deepl", "google")):
    tr = HybridTranslator([Glossary(data={}, kind=KIND_DATABASE)], backend=None, tm=None)
    tr.chain = EngineChain([Recorder(i, log) for i in ids], use_timeout_thread=False)
    return tr


class TranslatorEngineRestrictionTests(unittest.TestCase):
    def test_engines_argument_skips_engines_outside_the_list_even_if_they_come_first(self):
        log = []
        tr = make_translator(log)                                    # chain order: llm, deepl, google
        res = tr.translate_texts(["Hello unseen phrase"], "Vietnamese", engines=hover.CHEAP_ENGINES)[0]
        self.assertEqual(log, ["google"])
        self.assertTrue(res.ok)
        self.assertIs(res.source, Source.GOOGLE)

    def test_without_the_argument_the_chain_is_unchanged(self):
        log = []
        make_translator(log).translate_texts(["Hello unseen phrase"], "Vietnamese")
        self.assertEqual(log, ["llm"])

    def test_with_llm_allowed_the_chain_order_decides(self):
        log = []
        make_translator(log).translate_texts(["Hello unseen phrase"], "Vietnamese", engines=hover.CHEAP_ENGINES + ("llm",))
        self.assertEqual(log, ["llm"])

    def test_hover_engines_are_narrowed_by_the_profile_never_widened(self):
        self.assertEqual(hover.restrict(hover.CHEAP_ENGINES, ["offline", "deepl"]), ("offline",))
        self.assertEqual(hover.restrict(hover.CHEAP_ENGINES, ["deepl"]), ())
        for no_limit in (None, []):
            self.assertEqual(hover.restrict(hover.CHEAP_ENGINES, no_limit), hover.CHEAP_ENGINES)

    def test_no_allowed_engine_sends_nothing_and_says_why(self):
        for engines in ((), ("offline",)):
            log = []
            res = make_translator(log).translate_texts(["Hello unseen phrase"], "Vietnamese", engines=engines)[0]
            self.assertEqual((log, res.source, res.error_kind), ([], Source.ERROR, BLOCKED_PROFILE))
            self.assertIn("profile", res.error_message)

    def test_a_restricted_app_does_not_get_the_cached_answer_of_an_excluded_engine(self):
        log = []
        tr = make_translator(log)
        tr.translate_texts(["Hello unseen phrase"], "Vietnamese")
        res = tr.translate_texts(["Hello unseen phrase"], "Vietnamese", engines=("google",))[0]
        self.assertEqual((log, res.engine), (["llm", "google"], "google"))
        self.assertIs(tr.translate_texts(["Hello unseen phrase"], "Vietnamese", engines=("google",))[0].source, Source.CACHE)


class DefaultGoogleRestrictionTests(unittest.TestCase):
    """Only Google enabled = no chain: the single-backend path must obey the profile too."""

    def setUp(self):
        self.calls = []
        self.tr = HybridTranslator([Glossary(data={"E1": {"en": "Save", "vi": "Lưu"}}, kind=KIND_DATABASE)], tm=None,
                                   backend=lambda text, s, t: self.calls.append(text) or "X")

    def test_an_offline_only_profile_never_reaches_google(self):
        res = self.tr.translate_texts(["Private unseen phrase", "Save"], "Vietnamese", engines=("offline",))
        self.assertEqual(self.calls, [])
        self.assertEqual((res[0].error_kind, res[1].translated), (BLOCKED_PROFILE, "Lưu"))      # local answers still work

    def test_the_block_is_not_remembered_for_other_applications(self):
        self.tr.translate_texts(["Shared phrase"], "Vietnamese", engines=("offline",))
        self.assertTrue(self.tr.translate_texts(["Shared phrase"], "Vietnamese")[0].ok)

    def test_a_profile_that_lists_google_and_no_profile_still_translate(self):
        self.tr.translate_texts(["First phrase"], "Vietnamese", engines=("offline", "google"))
        self.tr.translate_texts(["Second phrase"], "Vietnamese")
        self.assertEqual(self.calls, ["First phrase", "Second phrase"])

    def test_a_glossary_hit_never_reaches_an_engine(self):
        log = []
        tr = make_translator(log)
        tr.glossaries[0] = Glossary(data={"E1": {"en": "Save", "vi": "Lưu", "context": "global"}}, kind=KIND_DATABASE)
        res = tr.translate_texts(["Save"], "Vietnamese", engines=hover.CHEAP_ENGINES)[0]
        self.assertEqual((res.translated, log), ("Lưu", []))


class HoverConfigTests(unittest.TestCase):
    def test_defaults_are_off_and_bounded(self):
        self.assertIs(config.DEFAULTS["hover_allow_llm"], False)
        s = config.sanitize({})
        self.assertIs(s["hover_allow_llm"], False)
        self.assertEqual(s["hover_llm_per_minute"], 6)

    def test_values_are_validated(self):
        s = config.sanitize({"hover_allow_llm": "yes", "hover_llm_per_minute": 9999})
        self.assertIs(s["hover_allow_llm"], False)                    # only a real bool counts
        self.assertEqual(s["hover_llm_per_minute"], 6)                # out of 1-60: the default, like every other integer setting
        self.assertEqual(config.sanitize({"hover_llm_per_minute": 0})["hover_llm_per_minute"], 6)
        self.assertEqual(config.sanitize({"hover_llm_per_minute": 60})["hover_llm_per_minute"], 60)
        self.assertEqual(config.sanitize({"hover_llm_per_minute": "12"})["hover_llm_per_minute"], 6)   # a string is not an int
        self.assertIs(config.sanitize({"hover_allow_llm": True})["hover_allow_llm"], True)

    def test_settings_strings_exist_in_both_languages(self):
        for key in ("set.hover_llm", "set.hover_llm_cap"):
            self.assertTrue(i18n.EN[key].strip())
            self.assertTrue(i18n.VI[key].strip())


if __name__ == "__main__":
    unittest.main()
