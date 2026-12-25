"""Engine chain: fallback order, circuit breaker, back-off, validation, and the HybridTranslator integration."""
import threading
import unittest

from core.engines.base import (Capabilities, EngineContext, EngineError, EngineResult, ErrorKind,
                               TranslationEngine)
from core.engines.chain import (AUTH_COOLDOWN, BREAKER_COOLDOWN, BREAKER_THRESHOLD, CircuitBreaker,
                                EngineChain, run_with_timeout)
from core.engines.google import GoogleEngine
from core.engines.registry import (DEFAULT_ORDER, build_chain, is_default_chain, sanitize_engine_list,
                                   sanitize_engine_settings)
from core.glossary import Glossary
from core.translator import HybridTranslator, Source


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class Fake(TranslationEngine):
    def __init__(self, engine_id, behaviour, rate=0.0, configured=True, label=None):
        self.id = engine_id
        self.label = label or engine_id.title()
        self.rate = rate
        self.behaviour = behaviour          # callable(texts, source, target, context) -> list | raises
        self.calls = []
        self._configured = configured
        self.capabilities = Capabilities()

    def is_configured(self):
        return self._configured

    def translate_batch(self, texts, source, target, context=None):
        self.calls.append((list(texts), source, target, context))
        return self.behaviour(texts, source, target, context)


def ok(prefix):
    return lambda texts, s, t, c: [f"{prefix}:{x}" for x in texts]


def fail(kind, message="boom"):
    def behaviour(texts, s, t, c):
        raise EngineError(message, kind)
    return behaviour


def make_chain(*engines, clock=None):
    clock = clock or Clock()
    return EngineChain(engines, clock=clock, sleep=clock.sleep, rng=lambda: 0.5, use_timeout_thread=False), clock


class FallbackTests(unittest.TestCase):
    def test_first_working_engine_wins_and_is_named(self):
        a, b = Fake("a", ok("A")), Fake("b", ok("B"))
        chain, _ = make_chain(a, b)
        out = chain.translate_batch(["x", "y"], "auto", "vi")
        self.assertEqual([(o.text, o.engine_id) for o in out], [("A:x", "a"), ("A:y", "a")])
        self.assertEqual(b.calls, [])

    def test_failure_falls_through_to_the_next_engine_in_order(self):
        a, b, c = Fake("a", fail(ErrorKind.NETWORK)), Fake("b", ok("B")), Fake("c", ok("C"))
        chain, _ = make_chain(a, b, c)
        out = chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual((out[0].text, out[0].engine_id, out[0].engine_label), ("B:x", "b", "B"))
        self.assertEqual(c.calls, [])

    def test_unconfigured_engines_are_skipped_without_a_call(self):
        a, b = Fake("a", ok("A"), configured=False), Fake("b", ok("B"))
        chain, _ = make_chain(a, b)
        self.assertEqual(chain.translate_batch(["x"], "auto", "vi")[0].engine_id, "b")
        self.assertEqual(a.calls, [])

    def test_all_fail_returns_an_error_per_line_with_the_real_kind(self):
        chain, _ = make_chain(Fake("a", fail(ErrorKind.NETWORK)), Fake("b", fail(ErrorKind.QUOTA)))
        out = chain.translate_batch(["x", "y"], "auto", "vi")
        self.assertEqual(len(out), 2)
        self.assertTrue(all(isinstance(o, EngineError) for o in out))
        self.assertEqual(out[0].kind, ErrorKind.QUOTA)

    def test_no_engines_at_all_is_a_network_style_error_not_a_crash(self):
        chain, _ = make_chain()
        out = chain.translate_batch(["x"], "auto", "vi")
        self.assertIsInstance(out[0], EngineError)

    def test_context_and_languages_reach_the_engine(self):
        a = Fake("a", ok("A"))
        chain, _ = make_chain(a)
        ctx = EngineContext(app_label="Code", domain="ide", glossary_terms=[("Branch", "Nhánh")])
        chain.translate_batch(["Branch"], "zh-CN", "vi", ctx)
        self.assertEqual(a.calls[0][1:3], ("zh-CN", "vi"))
        self.assertIs(a.calls[0][3], ctx)

    def test_wrong_number_of_translations_counts_as_bad_response_and_falls_back(self):
        a = Fake("a", lambda texts, s, t, c: ["only one"])
        b = Fake("b", ok("B"))
        chain, _ = make_chain(a, b)
        self.assertEqual(chain.translate_batch(["x", "y"], "auto", "vi")[0].engine_id, "b")

    def test_empty_translation_counts_as_bad_response(self):
        a = Fake("a", lambda texts, s, t, c: ["fine", "  "])
        chain, _ = make_chain(a, Fake("b", ok("B")))
        self.assertEqual(chain.translate_batch(["x", "y"], "auto", "vi")[1].engine_id, "b")

    def test_detected_language_is_carried(self):
        a = Fake("a", lambda texts, s, t, c: [EngineResult("T", "zh-CN") for _ in texts])
        chain, _ = make_chain(a)
        self.assertEqual(chain.translate_batch(["你"], "auto", "vi")[0].detected_lang, "zh-CN")


class BreakerTests(unittest.TestCase):
    def test_circuit_opens_after_repeated_failures_and_skips_the_engine(self):
        a, b = Fake("a", fail(ErrorKind.NETWORK)), Fake("b", ok("B"))
        chain, clock = make_chain(a, b)
        for _ in range(BREAKER_THRESHOLD):
            chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(len(a.calls), BREAKER_THRESHOLD)
        chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(len(a.calls), BREAKER_THRESHOLD, "open circuit: engine must not be called")

    def test_half_open_trial_after_cooldown_and_recovery(self):
        state = {"down": True}

        def flaky(texts, s, t, c):
            if state["down"]:
                raise EngineError("down", ErrorKind.NETWORK)
            return ["A:" + x for x in texts]
        a, b = Fake("a", flaky), Fake("b", ok("B"))
        chain, clock = make_chain(a, b)
        for _ in range(BREAKER_THRESHOLD):
            chain.translate_batch(["x"], "auto", "vi")
        clock.now += BREAKER_COOLDOWN + 1
        state["down"] = False
        out = chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(out[0].engine_id, "a")
        self.assertTrue(chain.runner("a").breaker.allow())

    def test_failed_half_open_trial_doubles_the_cooldown(self):
        breaker = CircuitBreaker(Clock())
        clock = breaker.clock
        for _ in range(BREAKER_THRESHOLD):
            breaker.failure(ErrorKind.NETWORK)
        first = breaker.remaining()
        clock.now += first + 1
        breaker.failure(ErrorKind.NETWORK)           # trial fails
        self.assertGreater(breaker.remaining(), first * 1.9)

    def test_auth_error_pauses_the_engine_for_a_long_time_immediately(self):
        a, b = Fake("a", fail(ErrorKind.AUTH)), Fake("b", ok("B"))
        chain, clock = make_chain(a, b)
        chain.translate_batch(["x"], "auto", "vi")
        chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(len(a.calls), 1)
        self.assertGreater(chain.runner("a").breaker.remaining(), AUTH_COOLDOWN - 1)

    def test_reset_breakers_reenables_engines(self):
        a, b = Fake("a", fail(ErrorKind.AUTH)), Fake("b", ok("B"))
        chain, _ = make_chain(a, b)
        chain.translate_batch(["x"], "auto", "vi")
        chain.reset_breakers()
        chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(len(a.calls), 2)

    def test_success_resets_the_failure_count(self):
        breaker = CircuitBreaker(Clock())
        breaker.failure(ErrorKind.NETWORK)
        breaker.failure(ErrorKind.NETWORK)
        breaker.success()
        breaker.failure(ErrorKind.NETWORK)
        self.assertTrue(breaker.allow())


class RateLimitTests(unittest.TestCase):
    def test_rate_limit_backs_off_then_succeeds_on_the_same_engine(self):
        attempts = {"n": 0}

        def limited_once(texts, s, t, c):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise EngineError("429", ErrorKind.RATE_LIMIT)
            return ["A:" + x for x in texts]
        a = Fake("a", limited_once)
        a.timeout = 30.0
        chain, clock = make_chain(a)
        out = chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(out[0].engine_id, "a")
        self.assertEqual(attempts["n"], 2)
        self.assertEqual(len(clock.slept), 1)
        self.assertGreater(clock.slept[0], 0)

    def test_persistent_rate_limit_falls_back_and_is_bounded(self):
        a = Fake("a", fail(ErrorKind.RATE_LIMIT))
        a.timeout = 60.0
        chain, clock = make_chain(a, Fake("b", ok("B")))
        out = chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(out[0].engine_id, "b")
        self.assertEqual(len(a.calls), 3)                 # MAX_ATTEMPTS

    def test_backoff_that_does_not_fit_the_time_budget_is_not_slept(self):
        a = Fake("a", fail(ErrorKind.RATE_LIMIT))
        a.timeout = 0.1
        chain, clock = make_chain(a, Fake("b", ok("B")))
        chain.translate_batch(["x"], "auto", "vi")
        self.assertEqual(clock.slept, [])

    def test_pacing_between_requests(self):
        a = Fake("a", ok("A"), rate=2.0)
        chain, clock = make_chain(a)
        chain.translate_batch(["x"], "auto", "vi")
        chain.translate_batch(["x"], "auto", "vi")
        self.assertAlmostEqual(sum(clock.slept), 0.5, places=3)


class TimeoutTests(unittest.TestCase):
    def test_a_stuck_call_is_abandoned_with_a_network_error(self):
        gate = threading.Event()
        engine = Fake("a", lambda *args: gate.wait(5))
        engine.timeout = 0.05
        out = EngineChain([engine]).translate_batch(["x"], "auto", "vi")
        gate.set()
        self.assertEqual(out[0].kind, ErrorKind.NETWORK)
        self.assertIn("timed out", str(out[0]))

    def test_exceptions_propagate(self):
        with self.assertRaises(ValueError):
            run_with_timeout(lambda: (_ for _ in ()).throw(ValueError("x")), 1.0)


class RegistryTests(unittest.TestCase):
    def test_default_order_enables_only_google(self):
        self.assertEqual([e["id"] for e in DEFAULT_ORDER if e["enabled"]], ["google"])
        self.assertTrue(is_default_chain(DEFAULT_ORDER))

    def test_sanitize_engine_list(self):
        raw = [{"id": "deepl", "enabled": True}, {"id": "nope", "enabled": True}, {"id": "deepl"},
               {"id": "google", "enabled": 1}, "garbage"]
        out = sanitize_engine_list(raw)
        self.assertEqual([e["id"] for e in out][:2], ["deepl", "google"])
        self.assertEqual(len({e["id"] for e in out}), len(out))
        self.assertTrue(out[0]["enabled"])
        self.assertEqual(len(out), len(DEFAULT_ORDER))
        self.assertEqual(sanitize_engine_list(None), DEFAULT_ORDER)

    def test_engine_settings_never_hold_keys(self):
        out = sanitize_engine_settings({"deepl": {"api_key": "SECRET", "endpoint": "x"}, "bogus": {"endpoint": "y"},
                                        "llm": {"model": "m", "key": "k"}})
        self.assertEqual(out, {"deepl": {"endpoint": "x"}, "llm": {"model": "m"}})

    def test_build_chain_only_includes_enabled_engines_without_optional_packages(self):
        order = sanitize_engine_list([{"id": "google", "enabled": True}, {"id": "offline", "enabled": True},
                                      {"id": "deepl", "enabled": True}])
        chain = build_chain(order, {})
        self.assertEqual([e.id for e in chain.engines], ["google", "offline", "deepl"])
        self.assertFalse(chain.runner("deepl").engine.is_configured())     # no key: skipped at runtime


class HybridIntegrationTests(unittest.TestCase):
    def make(self, *engines, data=None):
        glossary = Glossary(data=data or {}, kind="database")
        chain, clock = make_chain(*engines)
        return HybridTranslator(glossary, chain=chain, clock=clock, sleep=clock.sleep), chain

    def test_badge_names_the_engine_that_answered(self):
        a, b = Fake("deepl", fail(ErrorKind.QUOTA), label="DeepL"), Fake("offline", ok("O"), label="Offline (Argos)")
        tr, _ = self.make(a, b)
        res = tr.translate_texts(["Open the file"], "Vietnamese")[0]
        self.assertIs(res.source, Source.GOOGLE)
        self.assertEqual((res.engine, res.badge), ("offline", "Offline (Argos)"))

    def test_glossary_still_wins_before_any_engine_is_called(self):
        a = Fake("a", ok("A"))
        tr, _ = self.make(a, data={"UI_1": {"en": "Settings", "vi": "Cài đặt"}})
        res = tr.translate_texts(["Settings"], "Vietnamese")[0]
        self.assertIs(res.source, Source.GLOSSARY)
        self.assertEqual(a.calls, [])

    def test_cache_hit_does_not_call_an_engine_again(self):
        a = Fake("a", ok("A"))
        tr, _ = self.make(a)
        tr.translate_texts(["Hello there"], "Vietnamese")
        res = tr.translate_texts(["Hello there"], "Vietnamese")[0]
        self.assertIs(res.source, Source.CACHE)
        self.assertEqual(len(a.calls), 1)

    def test_glossary_terms_become_hard_constraints_for_the_engine(self):
        a = Fake("a", ok("A"))
        tr, _ = self.make(a, data={"UI_1": {"en": "Branch", "vi": "Nhánh mã nguồn", "context": "ide"},
                                   "UI_2": {"en": "Branch", "vi": "Chi nhánh", "context": "office"}})
        from core.context_detector import AppContext
        tr.translate_texts(["Delete the branch named main"], "Vietnamese",
                           AppContext("code.exe", "x", "ide", "VS Code"))
        ctx = a.calls[0][3]
        self.assertEqual(ctx.app_label, "VS Code")
        self.assertEqual(ctx.domain, "ide")
        self.assertIn(("Branch", "Nhánh mã nguồn"), ctx.glossary_terms)
        self.assertNotIn(("Branch", "Chi nhánh"), ctx.glossary_terms, "other-domain term must not be forced")

    def test_error_results_carry_the_kind_and_a_specific_message(self):
        tr, _ = self.make(Fake("a", fail(ErrorKind.AUTH)))
        res = tr.translate_texts(["Hello there"], "Vietnamese")[0]
        self.assertIs(res.source, Source.ERROR)
        self.assertEqual(res.error_kind, "auth")
        self.assertIn("API key", res.error_message)

    def test_detected_language_from_engine_sets_src_lang(self):
        a = Fake("a", lambda texts, s, t, c: [EngineResult("Hi", "zh-CN") for _ in texts])
        tr, _ = self.make(a)
        res = tr.translate_texts(["你好"], "Vietnamese")[0]
        self.assertEqual((res.detected_lang, res.src_lang), ("zh-CN", "zh"))

    def test_offline_heuristic_fills_the_language_when_the_engine_does_not(self):
        tr, _ = self.make(Fake("a", ok("A")))
        res = tr.translate_texts(["こんにちは"], "Vietnamese")[0]
        self.assertEqual(res.detected_lang, "ja")

    def test_the_default_setup_is_a_chain_with_only_google(self):
        tr = HybridTranslator(Glossary(data={}, kind="database"), backend=lambda t, s, g: "L:" + t)
        self.assertIsNone(tr.chain)
        res = tr.translate_texts(["Hello there"], "Vietnamese")[0]
        self.assertEqual((res.translated, res.badge, res.engine), ("L:Hello there", "Google", "google"))


class PartialResultTests(unittest.TestCase):
    """An engine may translate some lines and fail on others."""

    @staticmethod
    def picky(bad, calls):
        """A Google-like service: a batch with a line it cannot translate fails as a whole."""
        def backend(text, source, target):
            calls.append(text)
            if any(line in bad for line in text.split("\n")):
                raise RuntimeError("No translation was found")
            return "\n".join("G:" + line for line in text.split("\n"))
        return GoogleEngine(backend)

    def test_one_untranslatable_line_does_not_spoil_the_others(self):
        calls = []
        chain, _ = make_chain(self.picky({"b"}, calls))
        out = chain.translate_batch(["a", "b", "c"], "auto", "vi")
        self.assertEqual((out[0].text, out[1].kind, out[2].text), ("G:a", ErrorKind.BAD_RESPONSE, "G:c"))
        self.assertEqual(calls, ["a\nb\nc", "a", "b", "c"])

    def test_only_the_missing_lines_go_to_the_next_engine(self):
        second = Fake("b", ok("B"))
        chain, _ = make_chain(self.picky({"b"}, []), second)
        out = chain.translate_batch(["a", "b", "c"], "auto", "vi")
        self.assertEqual([(o.engine_id, o.text) for o in out], [("google", "G:a"), ("b", "B:b"), ("google", "G:c")])
        self.assertEqual(second.calls[0][0], ["b"])

    def test_an_empty_line_in_a_batch_keeps_the_rest(self):
        first = Fake("a", lambda texts, s, t, c: ["A:x", " "])
        chain, _ = make_chain(first, Fake("b", ok("B")))
        self.assertEqual([o.text for o in chain.translate_batch(["x", "y"], "auto", "vi")], ["A:x", "B:y"])

    def test_the_line_by_line_fallback_is_paced(self):
        chain, clock = make_chain(self.picky({"b"}, []))
        chain.translate_batch(["a", "b", "c"], "auto", "vi")
        self.assertEqual([round(s, 2) for s in clock.slept], [0.25] * 3)

    def test_other_engines_are_never_asked_line_by_line(self):
        first = Fake("deepl", lambda texts, s, t, c: ["merged"])
        chain, _ = make_chain(first, Fake("b", ok("B")))
        chain.translate_batch(["x", "y"], "auto", "vi")
        self.assertEqual(len(first.calls), 1)


class RetryTests(unittest.TestCase):
    def failing(self, kind, **kw):
        state = {"down": True}

        def behaviour(texts, s, t, c):
            if state["down"]:
                raise EngineError("x", kind)
            return ["A:" + x for x in texts]
        engine, clock = Fake("a", behaviour), Clock()
        chain = EngineChain([engine], clock=clock, sleep=clock.sleep, use_timeout_thread=False, **kw)
        for _ in range(BREAKER_THRESHOLD):
            chain.translate_batch(["x"], "auto", "vi")
        state["down"] = False
        return chain, engine

    def test_retry_asks_an_engine_that_is_paused_after_errors(self):
        chain, engine = self.failing(ErrorKind.BAD_RESPONSE)
        self.assertIsInstance(chain.translate_batch(["x"], "auto", "vi")[0], EngineError)
        self.assertEqual(chain.translate_batch(["x"], "auto", "vi", retry=True)[0].text, "A:x")
        self.assertEqual(chain.translate_batch(["x"], "auto", "vi")[0].text, "A:x")                 # the pause is over

    def test_retry_does_not_repeat_a_rejected_key(self):
        chain, engine = self.failing(ErrorKind.AUTH)
        chain.translate_batch(["x"], "auto", "vi", retry=True)
        self.assertEqual(len(engine.calls), 1)

    def test_engines_paused_by_a_dead_network_are_asked_when_nothing_else_can_answer(self):
        state = {"down": True}

        def offline(texts, s, t, c):
            if state["down"]:
                raise EngineError("no route", ErrorKind.NETWORK)
            return ["ok"] * len(texts)
        a, b = Fake("a", offline), Fake("b", offline)
        chain, _ = make_chain(a, b, Fake("key", fail(ErrorKind.AUTH)))
        for _ in range(BREAKER_THRESHOLD + 1):
            chain.translate_batch(["x"], "auto", "vi")
        self.assertFalse(chain.runner("a").breaker.allow())
        state["down"] = False                                                                       # the network is back at once
        self.assertEqual(chain.translate_batch(["x"], "auto", "vi")[0].engine_id, "a")

    def test_the_default_setup_is_never_paused(self):
        chain, _ = self.failing(ErrorKind.NETWORK, use_breaker=False)
        self.assertEqual(chain.translate_batch(["x"], "auto", "vi")[0].text, "A:x")


if __name__ == "__main__":
    unittest.main()
