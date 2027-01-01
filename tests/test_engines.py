"""Translation engines: real HTTP against a local stub server, prompt/parse rules, key handling, redaction."""
import json
import logging
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from core import secrets
from core.engines import codes
from core.engines.azure import AzureEngine
from core.engines.base import (EngineContext, EngineError, ErrorKind, classify_exception,
                               clear_registered_secrets, kind_from_http_status, redact, register_secret)
from core.engines.deepl import DeepLEngine
from core.engines.chain import EngineRunner
from core.engines.google import GoogleEngine
from core.engines.google_cloud import MAX_CHARS, MAX_STRINGS, GoogleCloudEngine
from core.engines.libretranslate import LibreTranslateEngine
from core.engines.llm import (LLMEngine, UsageMeter, build_user_payload, estimate_tokens, parse_translations)
from core.engines.mymemory import MyMemoryEngine
from core.engines.offline import OfflineEngine, available_packs, delete_pack, install_pack, installed_packs


class StubServer:
    """Records requests and answers with whatever ``responder(path, headers, body)`` returns."""

    def __init__(self, responder):
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode("utf-8") if length else ""
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body,
                                       "method": self.command})
                status, payload, extra = responder(self.path, dict(self.headers), body)
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _serve

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=lambda: self.httpd.serve_forever(poll_interval=0.02), daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ErrorKindTests(unittest.TestCase):
    def test_http_status_mapping(self):
        self.assertEqual(kind_from_http_status(401), ErrorKind.AUTH)
        self.assertEqual(kind_from_http_status(403), ErrorKind.AUTH)
        self.assertEqual(kind_from_http_status(429), ErrorKind.RATE_LIMIT)
        self.assertEqual(kind_from_http_status(456), ErrorKind.QUOTA)
        self.assertEqual(kind_from_http_status(503), ErrorKind.NETWORK)
        self.assertEqual(kind_from_http_status(400), ErrorKind.BAD_RESPONSE)

    def test_exception_classification(self):
        self.assertEqual(classify_exception(EngineError("x", ErrorKind.QUOTA)), ErrorKind.QUOTA)
        self.assertEqual(classify_exception(RuntimeError("429 Too Many Requests")), ErrorKind.RATE_LIMIT)
        self.assertEqual(classify_exception(RuntimeError("Invalid API key")), ErrorKind.AUTH)
        self.assertEqual(classify_exception(ConnectionError("down")), ErrorKind.NETWORK)


class CodeMappingTests(unittest.TestCase):
    def test_provider_codes(self):
        self.assertEqual(codes.deepl_target("en"), "EN-US")
        self.assertEqual(codes.deepl_target("zh-CN"), "ZH-HANS")
        self.assertEqual(codes.deepl_target("vi"), "VI")
        self.assertEqual(codes.azure("zh-TW"), "zh-Hant")
        self.assertEqual(codes.to_app_code("ZH"), "zh-CN")
        self.assertEqual(codes.to_app_code("EN"), "en")
        self.assertEqual(codes.to_app_code("zh-Hant"), "zh-TW")
        self.assertEqual(codes.to_db_code("zh-CN"), "zh")


class GoogleEngineTests(unittest.TestCase):
    def test_batch_split_by_lines_and_per_line_fallback(self):
        calls = []

        def backend(text, s, t):
            calls.append(text)
            return text.upper()
        engine = GoogleEngine(backend)
        self.assertEqual(engine.translate_batch(["a", "b"], "auto", "vi"), ["A", "B"])
        self.assertEqual(len(calls), 1)

        def merged(text, s, t):          # the service merges the lines: count mismatch -> one request per line
            calls.append(text)
            return "x" if "\n" in text else text.upper()
        calls.clear()
        runner = EngineRunner(GoogleEngine(merged), sleep=lambda s: None)
        self.assertEqual([r.text for r in runner.run(["a", "b"], "auto", "vi", None)], ["A", "B"])
        self.assertEqual(len(calls), 3)

    def test_backend_errors_are_classified(self):
        def boom(*_):
            raise RuntimeError("429 too many requests")
        with self.assertRaises(EngineError) as ctx:
            GoogleEngine(boom).translate_batch(["a"], "auto", "vi")
        self.assertEqual(ctx.exception.kind, ErrorKind.RATE_LIMIT)


class WebEngineTests(unittest.TestCase):
    def test_deepl_request_and_response(self):
        def responder(path, headers, body):
            return 200, {"translations": [{"detected_source_language": "EN", "text": "Xin chào"},
                                          {"detected_source_language": "EN", "text": "Tạm biệt"}]}, None
        srv = StubServer(responder)
        try:
            engine = DeepLEngine("secret-key-123:fx", endpoint=srv.url + "/v2/translate")
            out = engine.translate_batch(["Hello", "Bye"], "auto", "vi",
                                         EngineContext(app_label="Chrome", domain="browser"))
            self.assertEqual([r.text for r in out], ["Xin chào", "Tạm biệt"])
            self.assertEqual(out[0].detected_lang, "en")
            sent = srv.requests[0]
            self.assertEqual({k.lower(): v for k, v in sent["headers"].items()}["authorization"], "DeepL-Auth-Key secret-key-123:fx")
            body = json.loads(sent["body"])
            self.assertEqual(body["target_lang"], "VI")
            self.assertNotIn("source_lang", body)
            self.assertIn("Chrome", body["context"])
        finally:
            srv.close()

    def test_deepl_free_key_uses_free_host(self):
        self.assertIn("api-free", DeepLEngine("abc:fx").url)
        self.assertNotIn("api-free", DeepLEngine("abc").url)

    def test_http_errors_become_classified_engine_errors(self):
        for status, kind in ((403, ErrorKind.AUTH), (456, ErrorKind.QUOTA), (429, ErrorKind.RATE_LIMIT),
                             (500, ErrorKind.NETWORK)):
            srv = StubServer(lambda p, h, b, s=status: (s, {"message": "nope"}, {"Retry-After": "2"}))
            try:
                with self.assertRaises(EngineError) as ctx:
                    DeepLEngine("k:fx", endpoint=srv.url).translate_batch(["x"], "auto", "vi")
                self.assertEqual(ctx.exception.kind, kind, status)
            finally:
                srv.close()

    def test_non_json_answer_is_bad_response(self):
        srv = StubServer(lambda p, h, b: (200, b"<html>captive portal</html>", None))
        try:
            with self.assertRaises(EngineError) as ctx:
                DeepLEngine("k", endpoint=srv.url).translate_batch(["x"], "auto", "vi")
            self.assertEqual(ctx.exception.kind, ErrorKind.BAD_RESPONSE)
        finally:
            srv.close()

    def test_unreachable_host_is_network_error(self):
        with self.assertRaises(EngineError) as ctx:
            DeepLEngine("k", endpoint="http://127.0.0.1:9/").translate_batch(["x"], "auto", "vi")
        self.assertEqual(ctx.exception.kind, ErrorKind.NETWORK)

    def test_deepl_missing_key_is_auth_error_without_network(self):
        engine = DeepLEngine("")
        self.assertFalse(engine.is_configured())
        with self.assertRaises(EngineError) as ctx:
            engine.translate_batch(["x"], "auto", "vi")
        self.assertEqual(ctx.exception.kind, ErrorKind.AUTH)

    def test_azure_request_and_response(self):
        def responder(path, headers, body):
            n = len(json.loads(body))
            return 200, [{"detectedLanguage": {"language": "zh-Hans"},
                          "translations": [{"text": f"T{i}", "to": "vi"}]} for i in range(n)], None
        srv = StubServer(responder)
        try:
            engine = AzureEngine("azkey", "southeastasia", srv.url)
            out = engine.translate_batch(["你好", "再见"], "auto", "vi")
            self.assertEqual([r.text for r in out], ["T0", "T1"])
            self.assertEqual(out[0].detected_lang, "zh-CN")
            req = srv.requests[0]
            self.assertIn("to=vi", req["path"])
            hdr = {k.lower(): v for k, v in req["headers"].items()}
            self.assertEqual(hdr["ocp-apim-subscription-key"], "azkey")
            self.assertEqual(hdr["ocp-apim-subscription-region"], "southeastasia")
        finally:
            srv.close()

    def test_azure_wrong_count_is_bad_response(self):
        srv = StubServer(lambda p, h, b: (200, [], None))
        try:
            with self.assertRaises(EngineError) as ctx:
                AzureEngine("k", "", srv.url).translate_batch(["a", "b"], "en", "vi")
            self.assertEqual(ctx.exception.kind, ErrorKind.BAD_RESPONSE)
        finally:
            srv.close()

    def google_cloud(self, responder, texts, source="auto", target="vi"):
        """(result or EngineError, recorded requests) of one call against the stub server."""
        srv = StubServer(responder)
        try:
            return GoogleCloudEngine("gc-key-123456", endpoint=srv.url + "/language/translate/v2").translate_batch(texts, source, target), srv.requests
        except EngineError as exc:
            return exc, srv.requests
        finally:
            srv.close()

    @staticmethod
    def google_cloud_echo(path, headers, body):
        return 200, {"data": {"translations": [{"translatedText": "T:" + q, "detectedSourceLanguage": "zh-CN"}
                                               for q in json.loads(body)["q"]]}}, None

    def test_google_cloud_request_and_response(self):
        out, requests = self.google_cloud(self.google_cloud_echo, ["Save & <b>", "再见"])
        self.assertEqual([(r.text, r.detected_lang) for r in out], [("T:Save & <b>", "zh-CN"), ("T:再见", "zh-CN")])
        self.assertEqual(json.loads(requests[0]["body"]), {"q": ["Save & <b>", "再见"], "target": "vi", "format": "text"})
        self.assertEqual({k.lower(): v for k, v in requests[0]["headers"].items()}["x-goog-api-key"], "gc-key-123456")
        self.assertNotIn("gc-key", requests[0]["path"])                             # a key in the URL could end up in a log
        _, requests = self.google_cloud(self.google_cloud_echo, ["Save"], source="en", target="zh-TW")
        body = json.loads(requests[0]["body"])
        self.assertEqual((body["source"], body["target"]), ("en", "zh-TW"))

    def test_google_cloud_splits_large_captures_and_keeps_the_order(self):
        for texts, sizes in (([f"line {i}" for i in range(MAX_STRINGS + 2)], [MAX_STRINGS, 2]),
                             (["a" * (MAX_CHARS - 1), "b", "c", "d" * (MAX_CHARS + 1), "e"], [2, 1, 1, 1])):
            out, requests = self.google_cloud(self.google_cloud_echo, texts)
            self.assertEqual([r.text for r in out], ["T:" + t for t in texts])
            self.assertEqual([len(json.loads(r["body"])["q"]) for r in requests], sizes)

    def test_google_cloud_errors_are_classified_by_what_google_says(self):
        def error(status, message):
            return lambda p, h, b: (status, {"error": {"code": status, "message": message}}, None)
        for status, message, kind in ((400, "API key not valid. Please pass a valid API key.", ErrorKind.AUTH),
                                      (403, "Cloud Translation API has not been used in project 1 before", ErrorKind.AUTH),
                                      (403, "Daily Limit Exceeded", ErrorKind.QUOTA),
                                      (403, "User Rate Limit Exceeded", ErrorKind.RATE_LIMIT),
                                      (400, "Invalid Value", ErrorKind.BAD_RESPONSE)):
            exc, _ = self.google_cloud(error(status, message), ["x"])
            self.assertEqual((message, exc.kind), (message, kind))
        for answer in ({}, [], {"data": {"translations": []}}, {"data": {"translations": [{"translatedText": " "}]}}):
            exc, _ = self.google_cloud(lambda p, h, b, a=answer: (200, a, None), ["x"])
            self.assertEqual(exc.kind, ErrorKind.BAD_RESPONSE)

    def test_google_cloud_without_a_key_asks_nobody(self):
        self.assertFalse(GoogleCloudEngine("  ").is_configured())
        with self.assertRaises(EngineError) as ctx:
            GoogleCloudEngine("").translate_batch(["x"], "auto", "vi")
        self.assertEqual(ctx.exception.kind, ErrorKind.AUTH)

    def test_libretranslate_batch_and_detection(self):
        def responder(path, headers, body):
            q = json.loads(body)["q"]
            return 200, {"translatedText": [x.upper() for x in q],
                         "detectedLanguage": [{"language": "en", "confidence": 90} for _ in q]}, None
        srv = StubServer(responder)
        try:
            out = LibreTranslateEngine(srv.url, "").translate_batch(["a", "b"], "auto", "vi")
            self.assertEqual([r.text for r in out], ["A", "B"])
            self.assertEqual(out[0].detected_lang, "en")
        finally:
            srv.close()

    def test_libretranslate_without_endpoint_is_unconfigured(self):
        self.assertFalse(LibreTranslateEngine("", "").is_configured())
        self.assertFalse(LibreTranslateEngine("ftp://x", "").is_configured())

    def test_mymemory_one_request_per_line_and_quota_detection(self):
        def responder(path, headers, body):
            return 200, {"responseData": {"translatedText": "xin chào"}, "responseStatus": 200}, None
        srv = StubServer(responder)
        try:
            engine = MyMemoryEngine(endpoint=srv.url + "/get")
            self.assertEqual(engine.translate_batch(["hello", "bye"], "en", "vi"), ["xin chào", "xin chào"])
            self.assertEqual(len(srv.requests), 2)
            self.assertIn("langpair=en%7Cvi", srv.requests[0]["path"])
            # the translator says "auto" for all Latin text; the service needs a language
            lines = ["Nobody has seen the captain", "Xyzzy", "Открыть файл", "Mở tệp"]
            self.assertEqual(engine.translate_batch(lines, "auto", "vi"), ["xin chào"] * 3 + ["Mở tệp"])
            self.assertEqual([r["path"].split("langpair=")[1] for r in srv.requests[2:]], ["en%7Cvi", "en%7Cvi", "ru%7Cvi"])
        finally:
            srv.close()
        srv = StubServer(lambda p, h, b: (200, {"responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL"},
                                                "responseStatus": 429}, None))
        try:
            with self.assertRaises(EngineError) as ctx:
                MyMemoryEngine(endpoint=srv.url).translate_batch(["x"], "en", "vi")
            self.assertEqual(ctx.exception.kind, ErrorKind.QUOTA)
        finally:
            srv.close()


class LLMPromptTests(unittest.TestCase):
    def test_payload_contains_context_and_glossary_but_nothing_else(self):
        ctx = EngineContext(app_label="VS Code", domain="ide", block_kind="ui",
                            glossary_terms=[("Branch", "Nhánh")] * 20)
        data = json.loads(build_user_payload(["Branch", "Commit"], "auto", "vi", ctx))
        self.assertEqual(data["target_language"], "Vietnamese")
        self.assertEqual(data["application"], "VS Code")
        self.assertEqual(data["domain"], "ide")
        self.assertEqual(data["lines"], ["Branch", "Commit"])
        self.assertLessEqual(len(data["glossary"]), 12)
        self.assertEqual(set(data), {"target_language", "source_language", "application", "domain", "text_kind",
                                     "glossary", "lines"})

    def test_parse_accepts_object_list_and_fences(self):
        self.assertEqual(parse_translations('{"translations": ["a", "b"]}', 2), ["a", "b"])
        self.assertEqual(parse_translations('["a", "b"]', 2), ["a", "b"])
        self.assertEqual(parse_translations('```json\n{"translations": ["a"]}\n```', 1), ["a"])
        self.assertEqual(parse_translations('Sure! {"translations": ["a"]} done', 1), ["a"])

    def test_parse_rejects_every_shape_mismatch(self):
        for raw in ('{"translations": ["a"]}', '{"translations": ["a", ""]}', '{"translations": [1, 2]}',
                    'not json', '{"other": 1}', '', '{"translations": "ab"}'):
            with self.assertRaises(EngineError) as ctx:
                parse_translations(raw, 2)
            self.assertEqual(ctx.exception.kind, ErrorKind.BAD_RESPONSE, raw)

    def test_token_estimate(self):
        self.assertGreater(estimate_tokens("你好世界"), 3)
        self.assertLess(estimate_tokens("a" * 35), 12)

    def test_usage_meter_cost(self):
        meter = UsageMeter()
        meter.add(1_000_000, 500_000)
        self.assertAlmostEqual(meter.cost(1.0, 5.0), 3.5)


class LLMEngineTests(unittest.TestCase):
    def test_anthropic_protocol(self):
        def responder(path, headers, body):
            n = len(json.loads(json.loads(body)["messages"][0]["content"])["lines"])
            return 200, {"content": [{"type": "text", "text": json.dumps({"translations": ["x"] * n})}],
                         "usage": {"input_tokens": 120, "output_tokens": 30}}, None
        srv = StubServer(responder)
        try:
            meter = UsageMeter()
            engine = LLMEngine("anthropic", srv.url, "some-model", "k-123456", meter=meter)
            out = engine.translate_batch(["a", "b"], "auto", "vi", EngineContext(domain="ide"))
            self.assertEqual(out, ["x", "x"])
            req = srv.requests[0]
            self.assertTrue(req["path"].endswith("/v1/messages"))
            self.assertEqual({k.lower(): v for k, v in req["headers"].items()}["x-api-key"], "k-123456")
            body = json.loads(req["body"])
            self.assertIn("DATA", body["system"])
            self.assertLessEqual(body["max_tokens"], 1500)
            self.assertEqual(meter.as_dict(), {"tokens_in": 120, "tokens_out": 30})
        finally:
            srv.close()

    def test_openai_protocol_and_shape_mismatch_falls_back_with_bad_response(self):
        srv = StubServer(lambda p, h, b: (200, {"choices": [{"message": {"content": '{"translations": ["only one"]}'}}],
                                                "usage": {"prompt_tokens": 5, "completion_tokens": 3}}, None))
        try:
            engine = LLMEngine("openai", srv.url, "m", "sk-test-key-0001")
            with self.assertRaises(EngineError) as ctx:
                engine.translate_batch(["a", "b"], "auto", "vi")
            self.assertEqual(ctx.exception.kind, ErrorKind.BAD_RESPONSE)
            self.assertTrue(srv.requests[0]["path"].endswith("/chat/completions"))
            self.assertEqual({k.lower(): v for k, v in srv.requests[0]["headers"].items()}["authorization"], "Bearer sk-test-key-0001")
        finally:
            srv.close()

    def test_configuration_rules_and_local_endpoint_privacy_flag(self):
        self.assertFalse(LLMEngine("openai", "https://api.example.com/v1", "m", "").is_configured())
        self.assertFalse(LLMEngine("openai", "https://api.example.com/v1", "", "key").is_configured())
        local = LLMEngine("openai", "http://localhost:11434/v1", "llama", "")
        self.assertTrue(local.is_configured())
        self.assertFalse(local.capabilities.sends_text_off_device)
        remote = LLMEngine("openai", "https://api.example.com/v1", "m", "key")
        self.assertTrue(remote.capabilities.sends_text_off_device)
        self.assertTrue(remote.capabilities.needs_key)

    def test_large_batches_are_split(self):
        calls = []

        def responder(path, headers, body):
            n = len(json.loads(json.loads(body)["messages"][0]["content"])["lines"])
            calls.append(n)
            return 200, {"content": [{"type": "text", "text": json.dumps({"translations": ["x"] * n})}]}, None
        srv = StubServer(responder)
        try:
            engine = LLMEngine("anthropic", srv.url, "m", "k-123456")
            out = engine.translate_batch([f"line {i}" for i in range(95)], "auto", "vi")
            self.assertEqual(len(out), 95)
            self.assertEqual(calls, [40, 40, 15])
        finally:
            srv.close()


class SecretsAndRedactionTests(unittest.TestCase):
    def setUp(self):
        clear_registered_secrets()

    def tearDown(self):
        secrets.reset_for_tests(None)
        clear_registered_secrets()

    def test_session_fallback_without_keyring(self):
        secrets.reset_for_tests(None)
        self.assertEqual(secrets.backend_name(), "session")
        self.assertFalse(secrets.set_secret("deepl", "abc-123456"))      # kept in memory only
        self.assertEqual(secrets.get_secret("deepl"), "abc-123456")
        secrets.set_secret("deepl", "")
        self.assertEqual(secrets.get_secret("deepl"), "")

    def test_keyring_is_used_when_present(self):
        class FakeKeyring:
            store = {}

            @classmethod
            def set_password(cls, service, name, value):
                cls.store[(service, name)] = value

            @classmethod
            def get_password(cls, service, name):
                return cls.store.get((service, name))

            @classmethod
            def delete_password(cls, service, name):
                cls.store.pop((service, name), None)
        secrets.reset_for_tests(FakeKeyring)
        self.assertTrue(secrets.set_secret("azure", "az-secret-999"))
        self.assertEqual(FakeKeyring.store[(secrets.SERVICE, "azure")], "az-secret-999")
        secrets._session.clear()
        self.assertEqual(secrets.get_secret("azure"), "az-secret-999")

    def test_a_registered_secret_never_survives_redact(self):
        secrets.reset_for_tests(None)
        secrets.set_secret("llm", "MyVerySecretToken42")
        self.assertNotIn("MyVerySecretToken42", redact("HTTP 401 for key MyVerySecretToken42"))
        self.assertNotIn("sk-abcdefghijklmnop", redact("bad key sk-abcdefghijklmnop"))
        self.assertNotIn("0123456789abcdef0123:fx", redact("key 0123456789abcdef0123:fx"))

    def test_engine_error_messages_do_not_contain_the_key(self):
        srv = StubServer(lambda p, h, b: (401, {"error": "invalid key TOPSECRETKEY123"}, None))
        try:
            register_secret("deepl", "TOPSECRETKEY123")
            with self.assertRaises(EngineError) as ctx:
                DeepLEngine("TOPSECRETKEY123", endpoint=srv.url).translate_batch(["x"], "auto", "vi")
            self.assertNotIn("TOPSECRETKEY123", str(ctx.exception))
        finally:
            srv.close()

    def test_keys_never_reach_the_log_or_config_sources(self):
        """Grep the shipped code: no module writes a key to config.json or logs one."""
        import pathlib
        root = pathlib.Path(__file__).resolve().parent.parent
        for path in list((root / "core").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"log\.\w+\([^)]*api_key", path.name)
            self.assertNotRegex(text, r"config\.update\([^)]*key=", path.name)
        records = []

        class Grab(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())
        handler = Grab()
        logging.getLogger("core").addHandler(handler)
        logging.getLogger("core").setLevel(logging.DEBUG)
        try:
            srv = StubServer(lambda p, h, b: (403, {"e": "no"}, None))
            try:
                with self.assertRaises(EngineError):
                    DeepLEngine("LOGLEAKCHECK99", endpoint=srv.url).translate_batch(["x"], "auto", "vi")
            finally:
                srv.close()
        finally:
            logging.getLogger("core").removeHandler(handler)
        self.assertFalse([r for r in records if "LOGLEAKCHECK99" in r])


class FakeArgos:
    """Stand-in for argostranslate.package / .translate."""

    class _Pkg:
        def __init__(self, f, t, size=0):
            self.from_code, self.to_code, self.package_size = f, t, size

        def download(self):
            return "/tmp/x.argosmodel"

    def __init__(self):
        self.installed = [self._Pkg("en", "vi", 90 * 1024 * 1024)]
        self.index = [self._Pkg("en", "vi", 90 * 1024 * 1024), self._Pkg("en", "fr", 80 * 1024 * 1024)]
        self.index_updated = False
        self.package = self
        self.translate_mod = self

    def get_installed_packages(self):
        return list(self.installed)

    def get_available_packages(self):
        return list(self.index)

    def update_package_index(self):
        self.index_updated = True

    def install_from_path(self, path):
        self.installed.append(self._Pkg("en", "fr", 80 * 1024 * 1024))

    def uninstall(self, pkg):
        self.installed = [p for p in self.installed if p is not pkg]

    def translate(self, text, f, t):
        return f"[{f}>{t}] {text}"

    def pair(self):
        return self.package, self.translate_mod


class OfflineEngineTests(unittest.TestCase):
    def test_translates_with_an_installed_pack(self):
        argos = FakeArgos().pair()
        engine = OfflineEngine(argos)
        self.assertTrue(engine.is_configured())
        self.assertEqual(engine.translate_batch(["Open"], "en", "vi"), ["[en>vi] Open"])
        self.assertEqual(engine.translate_batch(["Open"], "auto", "vi"), ["[en>vi] Open"])

    def test_missing_pack_is_a_clean_error_so_the_chain_falls_back(self):
        engine = OfflineEngine(FakeArgos().pair())
        with self.assertRaises(EngineError) as ctx:
            engine.translate_batch(["Open"], "en", "de")
        self.assertEqual(ctx.exception.kind, ErrorKind.BAD_RESPONSE)

    def test_without_argos_the_engine_is_unavailable_not_a_crash(self):
        engine = OfflineEngine(argos=None)
        engine._argos = None
        self.assertFalse(engine.is_configured())

    def test_pack_management_sizes_install_and_delete(self):
        fake = FakeArgos()
        mods = fake.pair()
        packs = available_packs(mods)
        self.assertTrue(fake.index_updated)
        self.assertEqual({(p.from_code, p.to_code): p.installed for p in packs},
                         {("en", "vi"): True, ("en", "fr"): False})
        self.assertAlmostEqual(packs[0].size_mb, 90.0, places=1)
        fr = next(p for p in packs if p.to_code == "fr")
        install_pack(fr, mods)
        self.assertEqual(len(installed_packs(mods)), 2)
        delete_pack(installed_packs(mods)[0], mods)
        self.assertEqual(len(installed_packs(mods)), 1)


class SilentServerTests(unittest.TestCase):
    """Servers that accept a connection and never answer, as after sleep or a change of network."""

    def test_google_threads_end_and_the_engine_works_again(self):
        import socket
        import time
        from unittest import mock

        import deep_translator.google as module

        from core.engines import google
        from core.engines.chain import MAX_ABANDONED, EngineChain
        srv = StubServer(lambda p, h, b: (200, b'<div class="result-container">Chao</div>', None))
        with socket.create_server(("127.0.0.1", 0)) as silent, mock.patch.object(google, "REQUEST_TIMEOUT_S", 1.5):
            engine = GoogleEngine()
            engine.timeout, engine.per_line_fallback, engine.rate = 0.02, False, 0
            chain = EngineChain([engine], use_breaker=False)
            with mock.patch.dict(module.BASE_URLS, GOOGLE_TRANSLATE=f"http://127.0.0.1:{silent.getsockname()[1]}/m"):
                for _ in range(MAX_ABANDONED + 1):
                    self.assertIsInstance(chain.translate_batch(["Hello"], "en", "vi")[0], EngineError)
            self.assertIn("not responding", str(chain.runners[0].last_error))
            deadline = time.monotonic() + 5
            while any(t.is_alive() for t in chain.runners[0]._abandoned) and time.monotonic() < deadline:
                time.sleep(0.05)
            engine.timeout = 5.0
            with mock.patch.dict(module.BASE_URLS, GOOGLE_TRANSLATE=srv.url):
                self.assertEqual(getattr(chain.translate_batch(["Hello"], "en", "vi")[0], "text", None), "Chao")
        srv.close()


if __name__ == "__main__":
    unittest.main()
