"""Unit tests for the privacy-first telemetry pipeline (``core/telemetry.py``).

Two groups:

* the allow-list *validator* (unknown keys dropped, enums/tokens/ranges enforced,
  free text can never pass), and the privacy regressions found in the pre-release
  audit (paths and OCR text inside exception messages / tracebacks);
* the dispatcher (round trip, opt-out discards the queue, runtime re-enable,
  bounded shutdown). The transport is injected, so no network is touched.
"""
import threading
import time
import unittest

from core.telemetry import (TelemetryDispatcher, _default_post, exception_payload, format_frames,
                            sanitize_payload)

UUID = "123e4567-e89b-42d3-a456-426614174000"
URL = "https://example.supabase.co/rest/v1"


def _raise_from_windows_file(message: str):
    """An exception whose traceback names a Windows source path (what a frozen .exe reports)."""
    code = compile("def boom():\n    raise ValueError(%r)\nboom()\n" % message,
                   r"C:\Users\nguyenvan.a\AppData\Local\Temp\_MEI123\app\overlay.py", "exec")
    try:
        exec(code, {})  # noqa: S102 - test helper
    except ValueError as exc:
        return exc
    raise AssertionError("did not raise")


class SanitizePayloadTests(unittest.TestCase):
    def test_allowlist_keeps_only_known_valid_fields(self):
        out = sanitize_payload("translation_events", {
            "source": "google", "latency_ms": 100, "ocr_ms": 40, "api_ms": 50, "render_ms": 9,
            "line_count": 3, "glossary_hit": True, "is_ocr_empty": False, "is_low_confidence": True,
            "context_domain": "ide", "target_lang": "vi", "device_uuid": UUID, "app_version": "2.2.0",
        })
        self.assertEqual(set(out), {"source", "latency_ms", "ocr_ms", "api_ms", "render_ms", "line_count",
                                    "glossary_hit", "is_ocr_empty", "is_low_confidence",
                                    "context_domain", "target_lang", "device_uuid", "app_version"})

    def test_unknown_keys_are_dropped(self):
        out = sanitize_payload("translation_events",
                               {"source": "google", "secret": "password", "text": "sensitive"})
        self.assertEqual(out, {"source": "google"})

    def test_client_cannot_send_a_timestamp(self):
        # ``ts`` is stamped by the database (now()); a forged time must not pass.
        self.assertEqual(sanitize_payload("session_events", {"event": "start", "ts": "1999-01-01"}),
                         {"event": "start"})

    def test_unknown_table_and_non_dict_yield_empty(self):
        self.assertEqual(sanitize_payload("users", {"source": "google"}), {})
        self.assertEqual(sanitize_payload("translation_events", "not a dict"), {})

    def test_enums_reject_anything_else(self):
        for bad in ("Google", "Local DB", "google; drop table", "", "x" * 500):
            self.assertEqual(sanitize_payload("translation_events", {"source": bad}), {}, bad)
        self.assertEqual(sanitize_payload("feature_events", {"feature": "my secret feature"}), {})
        self.assertEqual(sanitize_payload("translation_events", {"context_domain": "C:\\Users\\bob"}), {})

    def test_free_text_cannot_travel_in_detail_or_reason(self):
        for text in ("OCR TEXT: password=hunter2", "C:\\Users\\bob", "a" * 200, "Hello World", ""):
            self.assertEqual(sanitize_payload("feature_events", {"feature": "pin_toggle", "detail": text}),
                             {"feature": "pin_toggle"}, text)
            self.assertEqual(sanitize_payload("session_events", {"event": "stop", "reason": text}),
                             {"event": "stop"}, text)
        self.assertEqual(sanitize_payload("feature_events", {"feature": "domain_lock", "detail": "ide"}),
                         {"feature": "domain_lock", "detail": "ide"})

    def test_nested_structures_are_dropped_not_stringified(self):
        self.assertEqual(sanitize_payload("feature_events", {"feature": {"a": {"b": "secret"}}}), {})
        self.assertEqual(sanitize_payload("translation_events", {"source": ["google"]}), {})

    def test_bool_coercion_is_strict(self):
        self.assertEqual(sanitize_payload("translation_events", {"glossary_hit": "false"}),
                         {"glossary_hit": False})
        self.assertEqual(sanitize_payload("translation_events", {"glossary_hit": 1}), {"glossary_hit": True})
        self.assertEqual(sanitize_payload("translation_events", {"glossary_hit": "maybe"}), {})
        self.assertEqual(sanitize_payload("translation_events", {"glossary_hit": 7}), {})

    def test_integers_are_bounded(self):
        out = sanitize_payload("translation_events", {"latency_ms": 10 ** 30, "ocr_ms": -5, "line_count": True,
                                                      "api_ms": "123", "render_ms": float("nan")})
        self.assertEqual(out, {"latency_ms": 600000, "api_ms": 123})

    def test_device_id_and_version_must_be_well_formed(self):
        self.assertEqual(sanitize_payload("session_events", {"event": "start", "device_uuid": "x" * 500}),
                         {"event": "start"})
        self.assertEqual(sanitize_payload("session_events", {"event": "start", "device_uuid": UUID,
                                                             "app_version": "../../etc"}),
                         {"event": "start", "device_uuid": UUID})

    def test_target_lang_is_a_code_not_a_name(self):
        self.assertEqual(sanitize_payload("translation_events", {"target_lang": "vi"}), {"target_lang": "vi"})
        self.assertEqual(sanitize_payload("translation_events", {"target_lang": "zh-CN"}),
                         {"target_lang": "zh-CN"})
        self.assertEqual(sanitize_payload("translation_events", {"target_lang": "Vietnamese"}), {})


class ErrorPayloadPrivacyTests(unittest.TestCase):
    """Regression tests for the audit's P0: error events leaked paths and OCR text."""

    SECRET = "cannot parse line 'So tai khoan 0123456789 Nguyen Van A'"

    def test_message_text_never_reaches_the_payload(self):
        exc = _raise_from_windows_file(self.SECRET)
        payload = exception_payload(type(exc), exc.__traceback__)
        blob = repr(payload) + repr(sanitize_payload("error_events", {**payload, "message": self.SECRET}))
        self.assertNotIn("0123456789", blob)
        self.assertNotIn("Nguyen", blob)
        self.assertNotIn("message", sanitize_payload("error_events", {**payload, "message": self.SECRET}))

    def test_directories_and_user_name_never_reach_the_payload(self):
        exc = _raise_from_windows_file("x")
        payload = sanitize_payload("error_events", exception_payload(type(exc), exc.__traceback__))
        self.assertEqual(payload["error_type"], "ValueError")
        self.assertIn("overlay.py:", payload["stack"])
        for leak in ("C:", "Users", "nguyenvan", "AppData", "\\", "/"):
            self.assertNotIn(leak, payload["stack"], leak)

    def test_raw_traceback_text_collapses_to_nothing(self):
        raw = ('Traceback (most recent call last):\n'
               '  File "C:\\Users\\bob\\app.py", line 3, in <module>\n'
               "ValueError: password=hunter2\n")
        self.assertEqual(sanitize_payload("error_events", {"error_type": "ValueError", "stack": raw}),
                         {"error_type": "ValueError"})

    def test_format_frames_limits_depth(self):
        exc = _raise_from_windows_file("x")
        self.assertLessEqual(len(format_frames(exc.__traceback__, limit=1).splitlines()), 1)

    def test_error_type_must_look_like_a_class_name(self):
        self.assertEqual(sanitize_payload("error_events", {"error_type": "Boom: my secret text"}), {})


class DispatcherTests(unittest.TestCase):
    def _dispatcher(self, transport, **kw):
        return TelemetryDispatcher(URL, "key", UUID, "2.2.0", transport=transport, **kw)

    def test_round_trip_delivers_sanitised_payload(self):
        sent = []
        d = self._dispatcher(lambda url, payload: sent.append((url, payload)))
        d.start()
        d.emit("translation_events", {"source": "glossary", "latency_ms": 12, "text": "LEAK"})
        self.assertTrue(d.flush(2))
        d.stop()
        self.assertEqual(len(sent), 1)
        url, payload = sent[0]
        self.assertEqual(url, URL + "/translation_events")
        self.assertEqual(payload["device_uuid"], UUID)
        self.assertEqual(payload["app_version"], "2.2.0")
        self.assertNotIn("text", payload)
        self.assertNotIn("ts", payload)

    def test_not_configured_is_a_noop(self):
        for args in (("", "", UUID), (URL, "", UUID), (URL, "key", "not-a-uuid"),
                     ("http://evil.example/rest/v1", "key", UUID), ("file:///etc/passwd", "key", UUID)):
            d = TelemetryDispatcher(*args, "2.2.0", transport=lambda u, p: self.fail("must not send"))
            self.assertFalse(d.enabled, args)
            d.start()
            d.emit("feature_events", {"feature": "pin_toggle"})
            d.stop()

    def test_default_transport_refuses_non_https(self):
        for url in ("http://evil.example/x", "file:///etc/passwd", "ftp://x/y"):
            with self.assertRaises(ValueError):
                _default_post(url, {})

    def test_disabled_by_user_sends_nothing(self):
        d = self._dispatcher(lambda u, p: self.fail("must not send"), enabled=False)
        d.start()
        d.emit("feature_events", {"feature": "pin_toggle"})
        self.assertTrue(d.flush(0.2))
        d.stop()

    def test_queue_full_drops_new_events_and_counts_them(self):
        d = self._dispatcher(lambda u, p: None, maxsize=2)       # never started: nothing drains
        for _ in range(5):
            d.emit("feature_events", {"feature": "pin_toggle"})
        self.assertEqual(d.dropped, 3)

    def test_opt_out_discards_queued_events(self):
        """Audit P1: events queued before opting out used to be sent anyway."""
        started, gate, sent = threading.Event(), threading.Event(), []

        def transport(url, payload):
            started.set()
            gate.wait(3)
            sent.append(payload["feature"])

        d = self._dispatcher(transport)
        d.start()
        d.emit("feature_events", {"feature": "pin_toggle"})          # in flight, cannot be recalled
        self.assertTrue(started.wait(2))
        for _ in range(4):
            d.emit("feature_events", {"feature": "domain_lock"})     # queued behind it
        d.set_enabled(False)
        gate.set()
        time.sleep(0.5)
        d.stop()
        self.assertNotIn("domain_lock", sent)
        self.assertLessEqual(len(sent), 1)

    def test_runtime_enable_starts_the_worker(self):
        """Audit P2: enabling telemetry in Settings did nothing until the next launch."""
        sent = []
        d = self._dispatcher(lambda u, p: sent.append(p), enabled=False)
        d.start()                                   # no-op while disabled
        d.set_enabled(True)
        d.emit("feature_events", {"feature": "history_open"})
        self.assertTrue(d.flush(2))
        d.stop()
        self.assertEqual(len(sent), 1)

    def test_shutdown_is_bounded_when_the_network_hangs(self):
        """Audit P1: exit used to block ~5 s per hung request."""
        d = self._dispatcher(lambda u, p: time.sleep(5))
        d.start()
        for _ in range(3):
            d.emit("feature_events", {"feature": "pin_toggle"})
        t0 = time.monotonic()
        d.stop(timeout=0.5)
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertFalse(d.enabled)

    def test_flush_reports_timeout(self):
        d = self._dispatcher(lambda u, p: time.sleep(1))
        d.start()
        d.emit("feature_events", {"feature": "pin_toggle"})
        self.assertFalse(d.flush(0.1))
        d.stop(timeout=0.1)

    def test_transport_errors_never_propagate(self):
        def boom(url, payload):
            raise OSError("offline")

        d = self._dispatcher(boom)
        d.start()
        d.emit("feature_events", {"feature": "pin_toggle"})
        self.assertTrue(d.flush(2))
        d.stop()


if __name__ == "__main__":
    unittest.main()
