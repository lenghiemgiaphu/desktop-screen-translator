"""WP6: shared rate limiter, back-off with jitter, failure cache, error kinds, history duplicates."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from core.glossary import Glossary
from core.history import HistoryStore, parse_history_time
from core.engines.base import EngineError, ErrorKind, classify_exception
from core.engines.chain import MAX_ATTEMPTS
from core.engines.ratelimit import RateLimiter
from core.translator import FAILURE_CACHE_SECONDS, HybridTranslator, Source


class TooManyRequests(Exception):
    """Same class name and message as deep_translator's rate-limit error."""

    def __init__(self):
        super().__init__("Server Error: You made too many requests to the server. According to google, "
                         "you are allowed to make 5 requests per second")


class FakeTime:
    """Deterministic clock: sleep() advances it, nothing really waits."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def advance(self, seconds):
        self.now += seconds


class Backend:
    def __init__(self, ft, fail_first=0, error=TooManyRequests, always=False):
        self.ft, self.fail_first, self.error, self.always = ft, fail_first, error, always
        self.calls = []          # (time, text)

    def __call__(self, text, source, target):
        self.calls.append((self.ft.now, text))
        if self.always or len(self.calls) <= self.fail_first:
            raise self.error()
        return "\n".join("VI:" + line for line in text.split("\n"))


def make(backend, ft, **kw):
    kw.setdefault("rng", lambda: 0.5)                       # jitter factor 1.0 -> exact delays
    return HybridTranslator(Glossary(data={}), backend=backend, clock=ft.clock, sleep=ft.sleep, **kw)


class LimiterTests(unittest.TestCase):
    def test_requests_are_spaced_and_never_exceed_the_rate(self):
        ft = FakeTime()
        limiter = RateLimiter(rate=4, clock=ft.clock, sleep=ft.sleep)
        stamps = []
        for _ in range(20):
            limiter.acquire()
            stamps.append(ft.now)
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        self.assertTrue(all(g >= 0.25 - 1e-9 for g in gaps))
        for start in stamps:                                   # every half-open one-second window
            self.assertLessEqual(sum(1 for t in stamps if start <= t < start + 1.0), 4)

    def test_acquire_gives_up_when_the_wait_exceeds_the_budget(self):
        ft = FakeTime()
        limiter = RateLimiter(rate=1, clock=ft.clock, sleep=ft.sleep)
        self.assertTrue(limiter.acquire())
        self.assertFalse(limiter.acquire(max_wait=0.2))
        self.assertEqual(ft.sleeps, [])                        # it did not wait for nothing

    def test_a_batch_that_falls_back_to_lines_is_still_paced(self):
        ft = FakeTime()

        class Mismatch(Backend):
            def __call__(self, text, source, target):
                super().__call__(text, source, target)
                return "one line only" if "\n" in text else "VI:" + text
        be = Mismatch(ft)
        tr = make(be, ft)
        results = tr.translate_texts(["alpha one", "beta two", "gamma three"], "Vietnamese")
        self.assertTrue(all(r.source is Source.GOOGLE for r in results))
        times = [t for t, _ in be.calls]
        self.assertEqual(len(times), 4)                        # 1 batch + 3 lines
        self.assertTrue(all(b - a >= 0.25 - 1e-9 for a, b in zip(times, times[1:])))


class BackoffTests(unittest.TestCase):
    def test_rate_limit_is_retried_with_exponential_backoff_then_succeeds(self):
        ft = FakeTime()
        be = Backend(ft, fail_first=2)
        r = make(be, ft).translate_one("hello world", "Vietnamese")
        self.assertEqual((r.source, r.translated), (Source.GOOGLE, "VI:hello world"))
        self.assertEqual(len(be.calls), 3)
        backoffs = [s for s in ft.sleeps if s >= 0.5]
        self.assertEqual([round(b, 2) for b in backoffs], [0.6, 1.2])

    def test_jitter_scales_the_delay(self):
        ft = FakeTime()
        make(Backend(ft, fail_first=1), ft, rng=lambda: 1.0).translate_one("hello world", "Vietnamese")
        self.assertAlmostEqual(max(ft.sleeps), 0.9)             # 0.6 * (0.5 + 1.0)

    def test_gives_up_after_max_attempts_and_classifies_the_error(self):
        ft = FakeTime()
        be = Backend(ft, always=True)
        r = make(be, ft).translate_one("hello world", "Vietnamese")
        self.assertEqual(len(be.calls), MAX_ATTEMPTS)
        self.assertEqual((r.source, r.error_kind), (Source.ERROR, ErrorKind.RATE_LIMIT.value))
        self.assertTrue(r.error_message.startswith("Rate limited - retrying in"))
        self.assertNotIn("connection", r.error_message.lower())

    def test_total_wait_stays_inside_the_timeout_budget(self):
        ft = FakeTime()
        be = Backend(ft, always=True)
        tr = make(be, ft, timeout=1.0)
        start = ft.now
        tr.translate_one("hello world", "Vietnamese")
        self.assertLessEqual(ft.now - start, 1.0 + 0.3)
        self.assertLess(len(be.calls), MAX_ATTEMPTS + 1)

    def test_a_rate_limited_batch_does_not_fall_back_to_one_request_per_line(self):
        """v2.3 sent 1 + N requests after a 429, which made the limit worse."""
        ft = FakeTime()
        be = Backend(ft, always=True)
        results = make(be, ft).translate_texts([f"line number {i}" for i in range(8)], "Vietnamese")
        self.assertEqual(len(be.calls), MAX_ATTEMPTS)
        self.assertTrue(all(r.error_kind == ErrorKind.RATE_LIMIT.value for r in results))
        self.assertEqual(len(results), 8)

    def test_network_errors_still_trip_the_breaker_after_one_line(self):
        ft = FakeTime()
        be = Backend(ft, always=True, error=lambda: ConnectionError("no network"))
        results = make(be, ft).translate_texts(["aa bb", "cc dd", "ee ff"], "Vietnamese")
        self.assertEqual(len(be.calls), 2)                     # batch + the first line only
        self.assertTrue(all(r.error_kind == ErrorKind.NETWORK.value for r in results))
        self.assertIn("connection", results[0].error_message.lower())


class FailureCacheTests(unittest.TestCase):
    def test_failures_are_remembered_for_30_seconds(self):
        ft = FakeTime()
        be = Backend(ft, always=True)
        tr = make(be, ft)
        tr.translate_one("hello world", "Vietnamese")
        calls = len(be.calls)
        again = tr.translate_one("hello world", "Vietnamese")            # Re-scan / domain lock change
        self.assertEqual(len(be.calls), calls)                           # nothing was sent
        self.assertEqual(again.source, Source.ERROR)
        self.assertGreater(again.retry_after, 0)
        ft.advance(FAILURE_CACHE_SECONDS + 1)
        tr.translate_one("hello world", "Vietnamese")
        self.assertGreater(len(be.calls), calls)

    def test_a_new_capture_asks_again_after_a_network_failure_but_not_after_a_rate_limit(self):
        for error, sent_again in ((lambda: ConnectionError("no network"), True), (TooManyRequests, False)):
            ft = FakeTime()
            be = Backend(ft, always=True, error=error)
            tr = make(be, ft)
            tr.translate_one("hello world", "Vietnamese")
            calls = len(be.calls)
            tr.forget_network_failures()
            tr.translate_one("hello world", "Vietnamese")
            self.assertEqual(len(be.calls) > calls, sent_again)

    def test_other_target_language_is_not_blocked(self):
        ft = FakeTime()
        be = Backend(ft, fail_first=MAX_ATTEMPTS)
        tr = make(be, ft)
        self.assertEqual(tr.translate_one("hello world", "Vietnamese").source, Source.ERROR)
        self.assertEqual(tr.translate_one("hello world", "French").source, Source.GOOGLE)

    def test_retry_resends_only_the_failed_lines_and_bypasses_the_cache(self):
        ft = FakeTime()

        class Flaky(Backend):
            def __call__(self, text, source, target):
                self.calls.append((self.ft.now, text))
                if "bad" in text and not getattr(self, "healed", False):
                    raise TooManyRequests()
                return "\n".join("VI:" + line for line in text.split("\n"))
        be = Flaky(ft)
        tr = make(be, ft)
        first = tr.translate_texts(["good line", "bad line"], "Vietnamese")
        self.assertEqual([r.source for r in first], [Source.ERROR, Source.ERROR])   # the batch failed as a whole
        be.healed = True
        be.calls.clear()
        retried = tr.translate_texts([r.source_text for r in first if r.source is Source.ERROR], "Vietnamese",
                                     use_failure_cache=False)
        self.assertTrue(all(r.source is Source.GOOGLE for r in retried))
        self.assertEqual(len(be.calls), 1)

    def test_success_is_cached_and_not_confused_with_failure(self):
        ft = FakeTime()
        be = Backend(ft)
        tr = make(be, ft)
        tr.translate_one("hello world", "Vietnamese")
        self.assertEqual(tr.translate_one("hello world", "Vietnamese").source, Source.CACHE)
        self.assertEqual(len(be.calls), 1)


class ClassificationTests(unittest.TestCase):
    def test_kinds(self):
        self.assertIs(classify_exception(TooManyRequests()), ErrorKind.RATE_LIMIT)
        self.assertIs(classify_exception(RuntimeError("HTTP 429")), ErrorKind.RATE_LIMIT)
        self.assertIs(classify_exception(TimeoutError("timed out")), ErrorKind.NETWORK)
        self.assertIs(classify_exception(ConnectionError("x")), ErrorKind.NETWORK)
        self.assertIs(classify_exception(RuntimeError("empty translation")), ErrorKind.BAD_RESPONSE)
        self.assertIs(classify_exception(EngineError("x", ErrorKind.QUOTA)), ErrorKind.QUOTA)

    def test_a_used_up_quota_is_not_retried(self):
        ft = FakeTime()
        be = Backend(ft, always=True, error=lambda: ValueError("quota exceeded for this engine"))
        self.assertEqual(make(be, ft).translate_one("hello world", "Vietnamese").error_kind, ErrorKind.QUOTA.value)
        self.assertEqual(len(be.calls), 1)

    def test_empty_translation_is_a_bad_response(self):
        ft = FakeTime()

        class Empty(Backend):
            def __call__(self, text, source, target):
                self.calls.append((ft.now, text))
                return ""
        r = make(Empty(ft), ft).translate_one("hello world", "Vietnamese")
        self.assertEqual(r.error_kind, ErrorKind.BAD_RESPONSE.value)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.h = HistoryStore(Path(self._tmp.name) / "history.json")
        self.items = [{"raw": "History", "translated": "Lịch sử", "pinyin": "", "source": "Google"}]
        self.t0 = datetime(2026, 11, 29, 21, 17, 3)

    def test_identical_record_within_a_minute_is_not_added(self):
        self.assertTrue(self.h.add("Vietnamese", self.items, "Chrome (Office)", now=self.t0))
        self.assertFalse(self.h.add("Vietnamese", self.items, "Chrome", now=self.t0 + timedelta(seconds=5)))
        self.assertFalse(self.h.add("Vietnamese", self.items, "Chrome (Browser)", now=self.t0 + timedelta(seconds=60)))
        self.assertEqual(len(self.h.load()), 1)

    def test_after_a_minute_or_with_other_content_it_is_added(self):
        self.h.add("Vietnamese", self.items, "a", now=self.t0)
        self.assertTrue(self.h.add("Vietnamese", self.items, "a", now=self.t0 + timedelta(seconds=61)))
        changed = [{"raw": "History", "translated": "Lịch sử duyệt", "pinyin": "", "source": "Google"}]
        self.assertTrue(self.h.add("Vietnamese", changed, "a", now=self.t0 + timedelta(seconds=62)))
        self.assertTrue(self.h.add("English", self.items, "a", now=self.t0 + timedelta(seconds=63)))
        self.assertEqual(len(self.h.load()), 4)

    def test_time_is_stored_with_the_year(self):
        self.h.add("Vietnamese", self.items, "", now=self.t0)
        self.assertEqual(self.h.load()[0]["time"], "2026-11-29 21:17")

    def test_old_records_without_ts_never_block_a_new_one(self):
        self.h._write([{"time": "29/11 21:17", "target_lang": "Vietnamese", "context": "", "items": self.items}])
        self.assertTrue(self.h.add("Vietnamese", self.items, "", now=self.t0))

    def test_both_time_formats_are_parsed(self):
        self.assertEqual(parse_history_time("2026-11-29 21:17"), datetime(2026, 11, 29, 21, 17))
        today = datetime(2026, 11, 30, 9, 0)
        self.assertEqual(parse_history_time("29/11 21:17", today), datetime(2026, 11, 29, 21, 17))
        self.assertEqual(parse_history_time("02/12 08:00", today), datetime(2025, 12, 2, 8, 0))   # not in the future
        self.assertIsNone(parse_history_time("garbage"))


if __name__ == "__main__":
    unittest.main()
