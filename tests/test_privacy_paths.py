"""What leaves the application: no connection for restricted applications, no screen text in the log or in a report.

The network tests use the real engines. ``NoNetwork`` replaces name resolution and ``connect``, so an attempt is recorded
and refused before anything is sent; ``test_the_guard_sees_an_ordinary_translation`` proves that it would notice one.
"""
import io
import logging
import socket
import unittest
from unittest import mock

import config as cfg
from core import diagnostics
from core.context_detector import AppContext
from core.engines.azure import AzureEngine
from core.engines.base import (Capabilities, EngineError, ErrorKind, TranslationEngine, classify_exception, failure_label,
                               public_message)
from core.engines.chain import EngineChain
from core.engines.deepl import DeepLEngine
from core.engines.google import GoogleEngine
from core.engines.google_cloud import GoogleCloudEngine
from core.engines.libretranslate import LibreTranslateEngine
from core.engines.llm import LLMEngine
from core.engines.mymemory import MyMemoryEngine
from core.engines.offline import OfflineEngine
from core.engines.registry import DEFAULT_ORDER, ENGINE_IDS, build_chain, is_default_chain, sanitize_engine_list
from core.glossary import Glossary
from core.tm import TranslationMemory
from core.translator import BLOCKED_NO_ENGINE, BLOCKED_PROFILE, BLOCKED_SENSITIVE, HybridTranslator, Source

SECRET = "Mr Nguyen owes 5000"
VAULT = AppContext("keepass.exe", "vault", "general", "KeePass", sensitive=True)
NOTEPAD = AppContext("notepad.exe", "note", "general", "Notepad")


class NoNetwork:
    """Records and refuses every attempt to resolve a name or to connect."""

    def __enter__(self):
        self.attempts = []

        def refuse(*args, **kwargs):
            self.attempts.append(args)
            raise OSError("network blocked by the test")
        self._patches = [mock.patch.object(socket, "getaddrinfo", refuse), mock.patch.object(socket.socket, "connect", refuse),
                         mock.patch.object(socket.socket, "connect_ex", refuse)]
        for patch in self._patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in self._patches:
            patch.stop()


class FakeArgos:
    """An installed offline pack."""

    class _Pack:
        from_code, to_code = "en", "vi"

    class _Packages:
        @staticmethod
        def get_installed_packages():
            return [FakeArgos._Pack]

    class _Translate:
        @staticmethod
        def translate(text, source, target):
            return "offline:" + text

    modules = (_Packages, _Translate)


def online_engines():
    return [GoogleEngine(), MyMemoryEngine(), LibreTranslateEngine("https://translate.example"), DeepLEngine("k" * 24),
            AzureEngine("k" * 24, "westeurope"), GoogleCloudEngine("k" * 24),
            LLMEngine("anthropic", "https://llm.example/v1/messages", "model", "k" * 24)]


def translator(engines=None, **kw):
    """``engines=None`` is the default setup (only Google)."""
    chain = None if engines is None else EngineChain(engines, sleep=lambda s: None)
    return HybridTranslator(Glossary(data={"UI_1": {"en": "Save", "vi": "Lưu"}}), chain=chain, sleep=lambda s: None, **kw)


class NoConnectionTests(unittest.TestCase):
    def translate(self, tr, context, **kw):
        with NoNetwork() as net:
            results = tr.translate_texts([SECRET, "Save", "Second private line"], "Vietnamese", context, **kw)
        return net.attempts, results

    def test_the_guard_sees_an_ordinary_translation(self):
        for engines in (None, *([e] for e in online_engines())):
            tr = translator(engines)
            with NoNetwork() as net:
                tr.translate_texts(["你好世界"], "Vietnamese", NOTEPAD)                 # MyMemory needs a known source language
            self.assertTrue(net.attempts, engines and engines[0].id)

    def test_every_engine_is_covered(self):
        self.assertEqual({e.id for e in online_engines()} | {"offline"}, set(ENGINE_IDS))

    def test_a_sensitive_application_never_connects(self):
        for engines in (None, online_engines()):
            for use_failure_cache in (True, False):                                 # a capture and the Retry button
                attempts, res = self.translate(translator(engines), VAULT, use_failure_cache=use_failure_cache)
                self.assertEqual(attempts, [])
                self.assertEqual([r.error_kind for r in res], [BLOCKED_SENSITIVE, "", BLOCKED_SENSITIVE])
                self.assertEqual(res[1].translated, "Lưu")

    def test_a_sensitive_application_uses_the_offline_engine_only(self):
        memory = TranslationMemory(None)
        self.addCleanup(memory.close)
        attempts, res = self.translate(translator([*online_engines(), OfflineEngine(FakeArgos.modules)], tm=memory), VAULT)
        self.assertEqual((attempts, [r.engine for r in res]), ([], ["offline", "", "offline"]))
        self.assertEqual(len(memory), 0)

    def test_an_application_limited_to_offline_never_connects(self):
        attempts, res = self.translate(translator(), NOTEPAD, engines=["offline"])
        self.assertEqual((attempts, res[0].error_kind), ([], BLOCKED_PROFILE))
        attempts, res = self.translate(translator(online_engines()), NOTEPAD, engines=["offline"])
        self.assertEqual((attempts, res[0].error_kind), ([], BLOCKED_PROFILE))
        attempts, res = self.translate(translator([*online_engines(), OfflineEngine(FakeArgos.modules)]), NOTEPAD, engines=["offline"])
        self.assertEqual((attempts, res[0].engine), ([], "offline"))

    def test_with_every_engine_switched_off_nothing_connects(self):
        """Up to 4.1.0 this setting was treated like the default setup, so Google was still used."""
        order = sanitize_engine_list([dict(e, enabled=False) for e in DEFAULT_ORDER])
        self.assertFalse(any(e["enabled"] for e in order))
        self.assertFalse(is_default_chain(order))
        tr = translator()
        tr.chain = build_chain(order, {})
        attempts, res = self.translate(tr, NOTEPAD)
        self.assertEqual((attempts, res[0].error_kind, res[1].translated), ([], BLOCKED_NO_ENGINE, "Lưu"))
        self.assertIn("engines are off", res[0].error_message)
        self.assertEqual(self.translate(tr, VAULT)[1][0].error_kind, BLOCKED_SENSITIVE)
        self.assertTrue(is_default_chain(sanitize_engine_list([])))                    # no list at all is still the default

    def test_a_failing_offline_engine_does_not_fall_back_to_an_online_one(self):
        class Broken(FakeArgos._Translate):
            @staticmethod
            def translate(text, source, target):
                raise RuntimeError(text)
        for context, limit in ((VAULT, None), (NOTEPAD, ["offline"])):
            tr = translator([OfflineEngine((FakeArgos._Packages, Broken)), *online_engines()])
            attempts, res = self.translate(tr, context, engines=limit)
            self.assertEqual((attempts, res[0].source), ([], Source.ERROR))


class ConnectTimeout(Exception):
    """The message of ``requests`` when the computer is offline."""

    def __init__(self, text):
        super().__init__("HTTPSConnectionPool(host='translate.google.com', port=443): Max retries exceeded with url: "
                         f"/m?tl=vi&sl=auto&q={text.replace(' ', '+')} (Caused by ConnectTimeoutError())")


class TranslationNotFound(Exception):
    """Same attributes and text as ``deep_translator.exceptions.TranslationNotFound``."""

    def __init__(self, text):
        self.val, self.message = text, "No translation was found using the current translator. Try another translator?"
        super().__init__()

    def __str__(self):
        return f"{self.val} --> {self.message}"


class LogTests(unittest.TestCase):
    def setUp(self):
        self.buffer = io.StringIO()
        handler = logging.StreamHandler(self.buffer)
        root = logging.getLogger()
        level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        self.addCleanup(root.setLevel, level)
        self.addCleanup(root.removeHandler, handler)

    def assert_nothing_leaked(self, results):
        seen = self.buffer.getvalue() + " ".join(r.error + r.error_message for r in results)
        for word in ("Nguyen", "5000", "private"):
            self.assertNotIn(word, seen)

    def test_a_failed_request_does_not_log_the_text(self):
        for error in (ConnectTimeout, TranslationNotFound):
            def backend(text, source, target):
                raise error(text)
            for tr in (translator(backend=backend), translator([GoogleEngine(backend)])):
                results = tr.translate_texts([SECRET, "Second private line"], "Vietnamese")
                self.assertTrue(all(r.source is Source.ERROR for r in results))
                self.assert_nothing_leaked(results)
        self.assertIn(f"error={ConnectTimeout.__name__}", self.buffer.getvalue())     # still enough to find the cause

    def test_the_offline_engine_does_not_log_the_text(self):
        class Broken(FakeArgos._Translate):
            @staticmethod
            def translate(text, source, target):
                raise RuntimeError(text)
        self.assert_nothing_leaked(translator([OfflineEngine((FakeArgos._Packages, Broken))]).translate_texts([SECRET], "Vietnamese"))

    def test_the_label_keeps_the_http_status_but_not_the_answer(self):
        error = EngineError(f"HTTP 503 {SECRET}", ErrorKind.NETWORK)
        self.assertEqual(failure_label(error), "kind=network, error=EngineError, http=503")


class ClassificationTests(unittest.TestCase):
    def test_the_text_on_the_screen_does_not_decide_the_kind_of_error(self):
        """"Error 403" on the screen must not look like a rejected API key, which pauses an engine for ten minutes."""
        for text in ("Error 403 Forbidden", "HTTP 429 quota exceeded", "Save"):
            self.assertIs(classify_exception(ConnectTimeout(text)), ErrorKind.NETWORK, text)
            self.assertIs(classify_exception(TranslationNotFound(text)), ErrorKind.BAD_RESPONSE, text)

    def test_the_real_library_errors_have_the_expected_shape(self):
        exceptions = __import__("deep_translator.exceptions", fromlist=["x"])
        for error in (exceptions.TranslationNotFound(SECRET), exceptions.NotValidLength(SECRET, 0, 5), exceptions.NotValidPayload(SECRET)):
            self.assertNotIn("Nguyen", public_message(error))


class FailureScopeTests(unittest.TestCase):
    class Engine(TranslationEngine):
        rate = 0

        def __init__(self, ident, fails, offline=False):
            self.id = self.label = ident
            self.fails, self.capabilities = fails, Capabilities(offline=offline)

        def translate_batch(self, texts, source, target, context=None):
            if self.fails:
                raise EngineError("down", ErrorKind.NETWORK)
            return [f"{self.id}:{t}" for t in texts]

    def test_a_failure_in_a_restricted_application_does_not_block_another_one(self):
        for limits in ({"engines": ["offline"]}, {"context": VAULT}):
            tr = translator([self.Engine("google", False), self.Engine("offline", True, offline=True)])
            self.assertIs(tr.translate_texts([SECRET], "Vietnamese", **limits)[0].source, Source.ERROR)
            self.assertGreater(tr.translate_texts([SECRET], "Vietnamese", **limits)[0].retry_after, 0)       # remembered there
            self.assertEqual(tr.translate_texts([SECRET], "Vietnamese")[0].engine, "google")

    def test_new_engine_settings_forget_old_failures(self):
        tr = translator([self.Engine("google", True)])
        tr.translate_texts([SECRET], "Vietnamese")
        tr.chain = EngineChain([self.Engine("google", False)])
        self.assertIs(tr.translate_texts([SECRET], "Vietnamese")[0].source, Source.GOOGLE)


class DiagnosticsTests(unittest.TestCase):
    OLD_LOG = f"""2026-12-24 01:01:49,549 INFO app: running; OCR languages: eng; hotkey: f8
2026-12-24 01:02:00,001 INFO core.translator: batch translation failed ({SECRET}
Second private line --> No translation was found); falling back to per-line
2026-12-24 01:02:00,002 INFO core.engines.chain: engine google failed (network: HTTPSConnectionPool: url: /m?q=Mr+Nguyen (x)); trying the next one
2026-12-24 01:02:00,003 INFO core.engines.chain: engine google failed, kind=network, error=ConnectTimeout
2026-12-24 01:02:00,004 ERROR ui.workers: pipeline job 3 failed
Traceback (most recent call last):
  File "ui/workers.py", line 60, in run
    raise ValueError(text)
ValueError: {SECRET}"""

    def test_a_report_never_quotes_the_screen_even_with_an_old_log(self):
        report = diagnostics.build_report({}, app_version="1", log_tail=self.OLD_LOG.splitlines(),
                                          traceback_text=self.OLD_LOG.split("failed\n")[-1])
        for word in ("Nguyen", "5000", "private"):
            self.assertNotIn(word, report)
        for kept in ("running; OCR languages: eng; hotkey: f8", "engine google failed, kind=network, error=ConnectTimeout",
                     'File "ui/workers.py", line 60', "ValueError: <message removed>", "pipeline job 3 failed"):
            self.assertIn(kept, report)

    def test_the_rules_of_the_user_are_only_counted(self):
        values = dict(cfg.DEFAULTS, app_profiles={"clinic.exe": {"engines": ["offline"]}}, web_rules=[{"host": "clinic.example"}],
                      sensitive_titles=["clinic"], sensitive_processes=["clinic.exe"], custom_domains={"clinic": {}},
                      study_geometry={"screen": "clinic"})
        report = diagnostics.build_report(values, app_version="1")
        self.assertNotIn("clinic", report)
        self.assertIn("  hotkey: f8", report)                                        # not a secret, and needed to help


if __name__ == "__main__":
    unittest.main()
