"""P0.3 - plain-http endpoints: an API key or recognised text must never travel unencrypted to a remote host."""
import unittest

from core import netpolicy
from core.engines.libretranslate import LibreTranslateEngine
from core.engines.llm import LLMEngine
from core.engines.azure import AzureEngine
from core.engines import registry


class EndpointPolicyTests(unittest.TestCase):
    def test_https_always_allowed(self):
        for url in ("https://api.example.com/v1", "https://10.0.0.5:8443", "HTTPS://Example.COM"):
            self.assertTrue(netpolicy.endpoint_allowed(url), url)

    def test_http_allowed_only_for_loopback(self):
        for url in ("http://localhost:11434/v1", "http://127.0.0.1:5000", "http://[::1]:8080/x", "http://127.0.0.2"):
            self.assertTrue(netpolicy.endpoint_allowed(url), url)
        for url in ("http://example.com", "http://8.8.8.8", "http://192.168.1.10:5000", "http://10.1.2.3"):
            self.assertFalse(netpolicy.endpoint_allowed(url), url)

    def test_lookalike_hosts_are_not_loopback(self):
        for url in ("http://localhost.evil.com", "http://localhost@evil.com", "http://127.0.0.1.evil.com",
                    "http://evil.com/localhost", "http://evil.com#@localhost", "http://localhost:99999999"):
            self.assertFalse(netpolicy.endpoint_allowed(url), url)

    def test_lan_needs_the_explicit_toggle_and_ip_literal(self):
        self.assertFalse(netpolicy.endpoint_allowed("http://192.168.1.10:5000"))
        self.assertTrue(netpolicy.endpoint_allowed("http://192.168.1.10:5000", allow_lan=True))
        self.assertTrue(netpolicy.endpoint_allowed("http://10.0.0.7", allow_lan=True))
        self.assertTrue(netpolicy.endpoint_allowed("http://[fd00::1]", allow_lan=True))
        self.assertFalse(netpolicy.endpoint_allowed("http://printer.local", allow_lan=True))   # names can be re-pointed
        self.assertFalse(netpolicy.endpoint_allowed("http://8.8.8.8", allow_lan=True))

    def test_other_schemes_and_garbage_rejected(self):
        for url in ("", "ftp://localhost", "file:///etc/passwd", "localhost:5000", "javascript:alert(1)", "http://", "   "):
            self.assertFalse(netpolicy.endpoint_allowed(url), repr(url))

    def test_problem_text(self):
        self.assertEqual(netpolicy.endpoint_problem("https://x.org"), "")
        self.assertIn("localhost", netpolicy.endpoint_problem("http://example.com"))
        self.assertIn("LAN", netpolicy.endpoint_problem("http://192.168.0.2"))
        self.assertIn("https", netpolicy.endpoint_problem("nonsense"))


class EnginesUsePolicyTests(unittest.TestCase):
    def test_llm_refuses_remote_http_even_with_a_key(self):
        self.assertFalse(LLMEngine("openai", "http://api.example.com/v1", "m", "sk-key").is_configured())
        self.assertTrue(LLMEngine("openai", "https://api.example.com/v1", "m", "sk-key").is_configured())
        self.assertTrue(LLMEngine("openai", "http://localhost:11434/v1", "llama", "").is_configured())

    def test_llm_lookalike_is_not_treated_as_local(self):
        e = LLMEngine("openai", "http://localhost.evil.com/v1", "m", "")
        self.assertFalse(e.is_configured())
        self.assertTrue(e.capabilities.sends_text_off_device)

    def test_llm_lan_toggle(self):
        self.assertFalse(LLMEngine("openai", "http://192.168.1.5:1234/v1", "m", "k").is_configured())
        self.assertTrue(LLMEngine("openai", "http://192.168.1.5:1234/v1", "m", "k", allow_lan_http=True).is_configured())

    def test_libretranslate(self):
        self.assertFalse(LibreTranslateEngine("http://libre.example.com", "k").is_configured())
        self.assertTrue(LibreTranslateEngine("https://libre.example.com", "k").is_configured())
        self.assertTrue(LibreTranslateEngine("http://127.0.0.1:5000").is_configured())
        self.assertFalse(LibreTranslateEngine("http://192.168.1.9:5000").is_configured())
        self.assertTrue(LibreTranslateEngine("http://192.168.1.9:5000", allow_lan_http=True).is_configured())

    def test_azure_endpoint(self):
        self.assertFalse(AzureEngine("key", "region", "http://evil.example.com").is_configured())
        self.assertTrue(AzureEngine("key", "region", "https://api.cognitive.microsofttranslator.com").is_configured())

    def test_registry_keeps_and_parses_the_lan_toggle(self):
        clean = registry.sanitize_engine_settings({"llm": {"endpoint": "http://192.168.1.5:1234/v1", "allow_lan_http": True}})
        self.assertTrue(registry._truthy(clean["llm"]["allow_lan_http"]))
        self.assertFalse(registry._truthy("false"))
        self.assertFalse(registry._truthy(None))
        eng = registry.build_engine("libretranslate", {"libretranslate": {"endpoint": "http://192.168.1.5:5000", "allow_lan_http": "True"}})
        self.assertTrue(eng.is_configured())
        eng = registry.build_engine("libretranslate", {"libretranslate": {"endpoint": "http://192.168.1.5:5000"}})
        self.assertFalse(eng.is_configured())


class TelemetryEndpointTests(unittest.TestCase):
    def test_telemetry_rejects_lookalike_localhost(self):
        from core import telemetry
        self.assertTrue(telemetry._valid_endpoint("https://x.supabase.co/rest/v1/events"))
        self.assertTrue(telemetry._valid_endpoint("http://localhost:54321/rest/v1/events"))
        self.assertFalse(telemetry._valid_endpoint("http://localhost.evil.com/rest"))
        self.assertFalse(telemetry._valid_endpoint("http://example.com"))


if __name__ == "__main__":
    unittest.main()
