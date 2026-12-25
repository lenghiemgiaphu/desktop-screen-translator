"""v3.1 (Qt-free): digit guard, cache key, web context, translation memory + templates, corrections, packs,
sensitive contexts, profiles, selection capture."""
import contextlib
import hashlib
import json
import logging
import tempfile
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

import config as cfg
from core import corrections as corr
from core import placeholders as ph
from core import packs as pk
from core import selection as sel
from core import web_context as wc
from core.context_detector import AppContext, classify
from core.engines.base import Capabilities, TranslationEngine
from core.engines.chain import EngineChain
from core.glossary import Glossary
from core.sensitive import match_sensitive, resolve_profile, sanitize_app_profiles
from core.text_utils import numeric_tokens
from core.tm import MAX_ROWS, TranslationMemory
from core.translator import BLOCKED_SENSITIVE, HybridTranslator, Source
from core.engines.ratelimit import RateLimiter


class Backend:
    def __init__(self):
        self.calls = []

    def __call__(self, text, source, target):
        self.calls.append(text)
        return "\n".join("VI:" + line for line in text.split("\n"))


def make(glossary=None, **kw):
    backend = kw.pop("backend", None) or Backend()
    kw.setdefault("limiter", RateLimiter(rate=10000))
    return HybridTranslator(Glossary(data=glossary or {}), backend=backend, **kw), backend


# ------------------------------------------------------------------------------------ P0.2
class DigitGuardTests(unittest.TestCase):
    DATA = {"1": {"en": "Step 1", "vi": "Bước 1"}, "2": {"en": "Page 1", "vi": "Trang 1"},
            "3": {"en": "Python 3.11", "vi": "Python 3.11"}, "4": {"en": "Save", "vi": "Lưu"},
            "5": {"en": "Close tab", "vi": "Đóng thẻ"}}

    def setUp(self):
        self.g = Glossary(data=self.DATA)

    def test_different_number_is_rejected(self):
        for query in ("Step 2", "Page 12", "Python 3.12", "Step 11"):
            self.assertIsNone(self.g.lookup(query, "vi"), query)

    def test_same_number_matches(self):
        self.assertEqual(self.g.lookup("Step 1", "vi").translated, "Bước 1")
        self.assertEqual(self.g.lookup("Python 3.11", "vi").translated, "Python 3.11")

    def test_shortcut_is_stripped_before_matching(self):
        self.assertEqual(self.g.lookup("Close tab  Ctrl+W", "vi").translated, "Đóng thẻ")
        self.assertEqual(self.g.lookup("Save   Ctrl+1", "vi").translated, "Lưu")

    def test_numeric_tokens(self):
        self.assertEqual(numeric_tokens("Page 12 of 30"), ("12", "30"))
        self.assertEqual(numeric_tokens("Ｓｔｅｐ　１２"), ("12",))              # full-width digits
        self.assertEqual(numeric_tokens("第三页"), ("3",))
        self.assertEqual(numeric_tokens("十二个"), ("12",))
        self.assertEqual(numeric_tokens("Python 3.12"), ("3.12",))
        self.assertEqual(numeric_tokens("Ctrl+T"), ())

    def test_cjk_numeral_terms(self):
        g = Glossary(data={"1": {"zh": "第三页", "vi": "Trang 3"}})
        self.assertEqual(g.lookup("第三页", "vi").translated, "Trang 3")
        self.assertIsNone(g.lookup("第四页", "vi"))

    def test_term_hints_do_not_build_a_wrong_constraint(self):
        hints = self.g.term_hints(["Go to Page 1.5 now", "Step 12"], "vi")
        self.assertEqual(hints, [])

    def test_template_entries_skip_the_guard(self):
        g = Glossary(data={"1": {"en": "Page 1", "vi": "Trang 1", "template": True}})
        self.assertIsNotNone(g.lookup("Page 2", "vi"))

    def test_index_gives_the_same_answer_as_a_full_scan(self):
        import random
        from core import glossary as gm
        rnd = random.Random(5)
        words = "save open file edit view tools help branch commit push pull merge page step".split()

        def text():
            t = " ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3)))
            return t + (" " + str(rnd.randint(1, 30)) if rnd.random() < 0.3 else "")
        data = {f"U{i}": {"en": text(), "vi": "x", "context": rnd.choice(["", "ide", ["ide", "office"]])} for i in range(800)}
        g = Glossary(data=data)

        def scan(query_text, domain):
            query = gm.normalize_for_match(query_text)
            best, best_key = None, (-1, -1, -1)
            qn = numeric_tokens(query)
            for t in g._terms:
                if "vi" not in t.translations or (not t.template and t.nums != qn):
                    continue
                if 200 * min(len(query), len(t.norm)) < g.threshold * (len(query) + len(t.norm)):
                    continue
                base = gm.ratio(query, t.norm)
                if base < g.threshold:
                    continue
                adj = max(0, min(100, base + gm.context_adjustment(t.contexts, domain)))
                if adj < g.threshold:
                    continue
                key = (adj, base, int(bool(t.contexts) and domain in t.contexts))
                if key > best_key:
                    best_key, best = key, (t.entry_id, adj, base)
            return best
        for _ in range(150):
            q, dom = text(), rnd.choice(["general", "ide", "office"])
            got = g.lookup(q, "vi", dom)
            self.assertEqual((got.entry_id, got.score, got.base_score) if got else None, scan(q, dom), q)


# ------------------------------------------------------------------------------------ P0.3
class CacheKeyTests(unittest.TestCase):
    def test_same_text_in_two_domains_is_cached_separately(self):
        tr, be = make()
        ide, office = AppContext(domain="ide"), AppContext(domain="office")
        tr.translate_texts(["hello world"], "Vietnamese", ide)
        r = tr.translate_texts(["hello world"], "Vietnamese", office)[0]
        self.assertIs(r.source, Source.GOOGLE)
        self.assertEqual(len(be.calls), 2)
        self.assertIs(tr.translate_texts(["hello world"], "Vietnamese", ide)[0].source, Source.CACHE)

    def test_changing_the_engine_chain_drops_old_answers(self):
        tr, _ = make()
        tr.translate_texts(["hello world"], "Vietnamese")
        self.assertEqual(len(tr.cache), 1)
        tr.chain = None
        self.assertEqual(len(tr.cache), 0)

    def test_fingerprint_follows_the_engine_order(self):
        class E(TranslationEngine):
            capabilities = Capabilities()

            def __init__(self, i):
                self.id = self.label = i

            def translate_batch(self, texts, s, t, c=None):
                return [f"{self.id}:{x}" for x in texts]
        tr, _ = make()
        tr.chain = EngineChain([E("a"), E("b")], use_timeout_thread=False)
        first = tr.engine_fingerprint()
        tr.chain = EngineChain([E("b"), E("a")], use_timeout_thread=False)
        self.assertNotEqual(first, tr.engine_fingerprint())

    def test_cached_result_keeps_engine_label_and_language(self):
        class E(TranslationEngine):
            id, label = "deepl", "DeepL"
            capabilities = Capabilities()

            def translate_batch(self, texts, s, t, c=None):
                from core.engines.base import EngineResult
                return [EngineResult("T:" + x, "zh-CN") for x in texts]
        tr, _ = make()
        tr.chain = EngineChain([E()], use_timeout_thread=False)
        tr.translate_texts(["你好世界"], "Vietnamese")
        r = tr.translate_texts(["你好世界"], "Vietnamese")[0]
        self.assertEqual((r.source, r.engine, r.engine_label, r.detected_lang), (Source.CACHE, "deepl", "DeepL", "zh-CN"))


# ------------------------------------------------------------------------------------ A1
class WebContextTests(unittest.TestCase):
    CASES = [
        ("chrome.exe", "2401.01234v2 - Google Chrome", "", "academic"),
        ("chrome.exe", "arXiv:2401.01234 - Google Chrome", "", "academic"),
        ("chrome.exe", "Attention is all you need", "https://arxiv.org/abs/1706.03762", "academic"),
        ("msedge.exe", "repo: thing · GitHub - Personal - Microsoft\u200b Edge", "", "ide"),
        ("firefox.exe", "python - How to x - Stack Overflow - Mozilla Firefox", "", "ide"),
        ("chrome.exe", "Home", "https://scholar.google.co.uk/scholar?q=x", "academic"),
        ("chrome.exe", "Q3 budget - Google Docs - Google Chrome", "", "office"),
        ("brave.exe", "Landing page - Figma - Brave", "", "design"),
        ("chrome.exe", "Word of the day - Google Chrome", "", "browser"),             # no false positive
        ("chrome.exe", "Evil", "https://evilgithub.com/x", "browser"),                  # suffix needs a dot boundary
        ("notepad.exe", "GitHub notes", "", "general"),                                 # built-in web rules: browsers only
        ("code.exe", "x", "", "ide"),
    ]

    def test_titles_and_hosts(self):
        for exe, title, host, domain in self.CASES:
            self.assertEqual(wc.resolve(exe, title, host).context.domain, domain, (exe, title, host))

    def test_classify_runs_web_rules_for_browsers(self):
        self.assertEqual(classify("chrome.exe", "2401.01234v2 - Google Chrome").domain, "academic")
        self.assertEqual(classify("chrome.exe", "Inbox - Google Chrome").domain, "browser")

    def test_precedence(self):
        user_web = [wc.SiteRule("host", "github.com", "design", "Mine")]
        app_rules = {"chrome.exe": "office"}
        r = wc.resolve("chrome.exe", "x", "github.com", user_rules=user_web, app_rules=app_rules)
        self.assertEqual((r.context.domain, r.source), ("design", wc.SRC_USER_WEB))              # user web rule first
        r = wc.resolve("chrome.exe", "x", "github.com", app_rules=app_rules)
        self.assertEqual((r.context.domain, r.source), ("office", wc.SRC_USER_APP))              # then user app rules
        r = wc.resolve("chrome.exe", "x", "github.com")
        self.assertEqual((r.context.domain, r.source), ("ide", wc.SRC_BUILTIN_WEB))              # then built-in web rules
        r = wc.resolve("chrome.exe", "x", "")
        self.assertEqual((r.context.domain, r.source), ("browser", wc.SRC_PROCESS))              # then the process list
        r = wc.resolve("unknownhost.exe", "Visual Studio Code", "")
        self.assertEqual((r.context.domain, r.source), ("ide", wc.SRC_TITLE_HINT))               # then title hints

    def test_site_label_is_display_only(self):
        ctx = wc.resolve("chrome.exe", "x", "github.com").context
        self.assertEqual(ctx.label, "Chrome - GitHub (IDE)")
        self.assertEqual(ctx.site_label, "GitHub")

    def test_browser_title_suffixes(self):
        for title, expected in [("Page - Google Chrome", "Page"), ("Page - Google Chrome - Work", "Page"),
                                ("Page - Mozilla Firefox", "Page"), ("Page - Personal - Microsoft\u200b Edge", "Page - Personal"),
                                ("Page \u2014 Brave", "Page"), ("Plain title", "Plain title")]:
            self.assertEqual(wc.split_browser_title(title)[0], expected, title)

    def test_hostname_only_drops_everything_but_the_host(self):
        self.assertEqual(wc.hostname_only("https://user:pw@GitHub.com:8443/a/b?token=1#x"), "github.com")
        self.assertEqual(wc.hostname_only("github.com/a/b"), "github.com")
        self.assertEqual(wc.hostname_only("search terms here"), "")
        self.assertEqual(wc.hostname_only("localhost"), "")

    def test_regex_looking_patterns_are_plain_text_for_title_rules_and_dropped_for_host_rules(self):
        from core.web_context import sanitize_web_rules
        self.assertEqual(sanitize_web_rules([{"kind": "title_contains", "pattern": "(a+)+", "domain": "ide"}]),
                         [{"kind": "title_contains", "pattern": "(a+)+", "domain": "ide"}])
        self.assertEqual(sanitize_web_rules([{"kind": "host", "pattern": "(a+)+", "domain": "ide"}]), [])
        self.assertEqual(sanitize_web_rules([{"kind": "regex-like", "pattern": "x", "domain": "ide"}]), [])

    def test_user_rules_are_plain_text_and_bounded(self):
        raw = [{"kind": "regex", "pattern": "(a+)+$", "domain": "ide"},
               {"kind": "title_contains", "pattern": "x" * 81, "domain": "ide"},
               {"kind": "title_contains", "pattern": "ok", "domain": "nonsense"},
               {"kind": "host", "pattern": "https://Example.com/path", "domain": "ide"},
               {"kind": "host", "pattern": "example.com", "domain": "ide"}]
        self.assertEqual(wc.sanitize_web_rules(raw), [{"kind": "host", "pattern": "example.com", "domain": "ide"}])
        many = [{"kind": "title_contains", "pattern": f"p{i}", "domain": "ide"} for i in range(500)]
        self.assertEqual(len(wc.sanitize_web_rules(many)), wc.MAX_RULES)

    def test_host_wildcard(self):
        self.assertTrue(wc.host_matches("scholar.google.com", "scholar.google.*"))
        self.assertTrue(wc.host_matches("scholar.google.co.uk", "scholar.google.*"))
        self.assertFalse(wc.host_matches("scholar.google.evil.example.org", "scholar.google.*"))

    def test_uia_host_reader_with_fakes(self):
        from core.web_host import HostReader
        now = [0.0]
        calls = []

        def reader(hwnd):
            calls.append(hwnd)
            return "https://arxiv.org/abs/2401.1?secret=1"
        r = HostReader(reader, clock=lambda: now[0])
        self.assertEqual(r.read_host("chrome.exe", 7), "arxiv.org")
        self.assertEqual(r.read_host("chrome.exe", 7), "arxiv.org")
        self.assertEqual(len(calls), 1)                                  # cached for 2 s per window
        now[0] = 3.0
        r.read_host("chrome.exe", 7)
        self.assertEqual(len(calls), 2)
        self.assertEqual(r.read_host("notepad.exe", 7), "")             # only for known browsers
        self.assertEqual(r.read_host("chrome.exe", 0), "")

    def test_uia_host_reader_timeout_and_errors(self):
        import threading
        from core.web_host import HostReader
        gate = threading.Event()
        slow = HostReader(lambda h: (gate.wait(2), "github.com")[1], timeout=0.05)
        self.assertEqual(slow.read_host("chrome.exe", 1), "")
        gate.set()

        def boom(h):
            raise RuntimeError("https://secret.example/x")
        self.assertEqual(HostReader(boom).read_host("chrome.exe", 2), "")

    def test_no_title_or_host_reaches_logs_telemetry_or_the_llm_payload_by_default(self):
        from core.engines.llm import build_user_payload
        from core.pipeline_events import translation_event
        secret_title = "SECRET-TITLE-9f3a Dashboard"
        ctx = wc.resolve("chrome.exe", secret_title + " - Google Chrome", "secret-host-1b2c.example.com").context
        tr, _ = make()
        # 1. the LLM payload carries the domain only
        engine_ctx = tr._engine_context(["hello"], "vi", ctx)
        payload = build_user_payload(["hello"], "auto", "vi", engine_ctx)
        # 2. telemetry: only enums / numbers
        results = tr.translate_texts(["hello world"], "Vietnamese", ctx)
        event = json.dumps(translation_event(results, None, target_lang_name="Vietnamese", context_domain=ctx.domain,
                                             ocr_ms=1, api_ms=1, latency_ms=2))
        # 3. logs written while translating with that context
        with self.assertLogs(level="DEBUG") as captured:
            logging.getLogger("probe").debug("probe")
            tr.translate_texts(["another line"], "Vietnamese", ctx)
        logs = "\n".join(captured.output)
        for text in (payload, event, logs):
            for needle in ("SECRET-TITLE", "secret-host", "Dashboard", "1b2c"):
                self.assertNotIn(needle, text)
        self.assertEqual(json.loads(event)["context_domain"], "browser")

    def test_site_label_goes_to_ai_only_when_the_setting_is_on(self):
        ctx = wc.resolve("chrome.exe", "x", "github.com").context
        tr, _ = make()
        self.assertNotIn("GitHub", tr._engine_context(["a"], "vi", ctx).app_label)
        tr.share_site_with_ai = True
        self.assertIn("GitHub", tr._engine_context(["a"], "vi", ctx).app_label)


# ------------------------------------------------------------------------------------ A2
class PlaceholderTests(unittest.TestCase):
    def test_parse_and_restore(self):
        p = ph.parse("3 files changed")
        self.assertEqual((p.template, p.values, p.kinds), ("{0} files changed", ("3",), ("int",)))
        self.assertEqual(ph.restore("Đã đổi {0} tệp", ["12"]), "Đã đổi 12 tệp")
        p = ph.parse("Uploading report_2026.pdf...")
        self.assertEqual((p.template, p.kinds), ("Uploading {0}...", ("file",)))
        p = ph.parse("Python 3.12.1 on 2026-12-05 at 10:30")
        self.assertEqual(p.kinds, ("version", "datetime", "time"))
        self.assertEqual(ph.parse("Win32 API").values, ())               # digits glued to letters are not slots

    def test_alignment_numbers_files_versions_and_reordering(self):
        self.assertEqual(ph.align(ph.parse("3 files changed"), "Đã thay đổi 3 tệp"), "Đã thay đổi {0} tệp")
        self.assertEqual(ph.align(ph.parse("Open report.pdf v1.2.3"), "Mở v1.2.3 report.pdf"), "Mở {1} {0}")
        self.assertEqual(ph.align(ph.parse("Copy 5 items to a.txt"), "Sao chép tới a.txt 5 mục"), "Sao chép tới {1} {0} mục")

    def test_ambiguity_and_localised_digits_learn_nothing(self):
        self.assertIsNone(ph.align(ph.parse("3 of 3"), "3 trên 3"))                    # equal values: which is which?
        self.assertIsNone(ph.align(ph.parse("3.5 GB free"), "Còn trống 3,5 GB"))        # localised separator
        self.assertIsNone(ph.align(ph.parse("3 files"), "Đã thay đổi 3 tệp và 3 thư mục"))  # appears twice
        self.assertIsNone(ph.align(ph.parse("3 files"), "Đã đổi ba tệp"))               # digit vanished
        self.assertIsNone(ph.align(ph.parse("3 files"), "Đã đổi 3 tệp (tổng 7)"))        # an extra number of its own
        self.assertIsNone(ph.align(ph.parse("Page 1"), "Trang 12"))                      # value only inside a longer number

    def test_code_math_and_long_lines_are_not_templated(self):
        for text in ("self.x = 5", "for i in range(10):", "x \u2264 5", "a" * 81, "line one\nline 2", "set {0} now"):
            self.assertFalse(ph.templatable(text), text)
        self.assertTrue(ph.templatable("3 files changed"))

    def test_russian_plural_categories(self):
        self.assertEqual([ph.plural_category("ru", n) for n in (1, 2, 5, 11, 21, 22, 25, 111)],
                         ["one", "few", "many", "many", "one", "few", "many", "many"])
        self.assertEqual(ph.plural_category("vi", 5), "other")
        self.assertEqual(ph.plural_key("ru", ph.parse("5 files")), "many")
        self.assertEqual(ph.plural_key("vi", ph.parse("5 files")), "")


class TranslationMemoryTests(unittest.TestCase):
    def test_learn_then_answer_another_number(self):
        tm = TranslationMemory(None)
        self.assertTrue(tm.learn("3 files changed", "VI:3 files changed", "vi", "ide", "google"))
        hit = tm.lookup("12 files changed", "vi", "ide")
        self.assertEqual((hit.text, hit.engine), ("VI:12 files changed", "google"))
        self.assertIsNone(tm.lookup("12 files changed", "vi", "office"))               # domain class is part of the key
        self.assertIsNone(tm.lookup("12 files changed", "fr", "ide"))

    def test_russian_plural_forms_do_not_mix(self):
        tm = TranslationMemory(None)
        tm.learn("2 files", "2 файла", "ru", "general")
        self.assertIsNone(tm.lookup("5 files", "ru", "general"))                       # few != many
        self.assertEqual(tm.lookup("3 files", "ru", "general").text, "3 файла")

    def test_wording_for_zero_or_one_is_never_reused_for_other_numbers(self):
        cases = [("fr", "5 selected", "5 fichiers sélectionnés", "1 selected"), ("de", "1 selected", "1 Datei ausgewählt", "7 selected"),
                 ("vi", "Exit code 1", "Mã thoát 1 (lỗi)", "Exit code 0"), ("vi", "Results: 0", "Không có kết quả nào (0)", "Results: 15"),
                 ("fr", "2.5 selected", "2.5 sélectionnés", "1.5 selected"), ("vi", "100% done", "Đã xong 100%", "40% done")]
        for lang, source, answer, other in cases:
            tm = TranslationMemory(None)
            self.assertTrue(tm.learn(source, answer, lang, "general"), source)
            self.assertEqual(tm.lookup(source, lang, "general").text, answer)
            self.assertIsNone(tm.lookup(other, lang, "general"), (lang, source, other))
        tm = TranslationMemory(None)
        tm.learn("5 selected", "5 fichiers sélectionnés", "fr", "general")
        self.assertEqual(tm.lookup("12 selected", "fr", "general").text, "12 fichiers sélectionnés")      # still reused

    def test_values_glued_to_cjk_text_are_learned(self):
        cases = [("zh-CN", "3 files changed", "3个文件已更改", "8 files changed", "8个文件已更改"),
                 ("ja", "Page 2 of 9", "9ページ中2ページ目", "Page 3 of 7", "7ページ中3ページ目"),
                 ("ko", "3 files changed", "파일 3개가 변경됨", "8 files changed", "파일 8개가 변경됨"),
                 ("ja", "Open report.pdf", "report.pdfを開く", "Open notes.txt", "notes.txtを開く"),
                 ("zh-CN", "3 files changed", "更改了（3）个文件", "8 files changed", "更改了（8）个文件")]     # punctuation kept as sent
        for lang, source, answer, other, expected in cases:
            tm = TranslationMemory(None)
            self.assertTrue(tm.learn(source, answer, lang, "general"), answer)
            self.assertEqual(tm.lookup(other, lang, "general").text, expected)

    def test_a_korean_particle_after_a_value_teaches_nothing(self):
        for answer in ("report.pdf를 열기", "report.pdf을 열기", "report.pdf로 이동"):         # the particle depends on the value's sound
            self.assertFalse(TranslationMemory(None).learn("Open report.pdf", answer, "ko", "general"), answer)
        self.assertTrue(TranslationMemory(None).learn("Open report.pdf", "report.pdf을(를) 엽니다", "ko", "general"))

    def test_a_file_name_followed_by_cjk_text_is_a_slot(self):
        self.assertEqual(ph.parse("report.pdfを開く").template, "{0}を開く")                    # the name itself is never stored
        self.assertEqual(ph.parse("a.cô").values, ())

    def test_old_machine_templates_are_dropped_once_and_user_rows_kept(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tm.sqlite"
            with contextlib.closing(TranslationMemory(path)) as tm:
                tm.learn("5 files", "5 tệp", "vi", "ide")
                tm.learn("7 items", "7 mục", "vi", "ide", status="user")
                tm.learn("Save", "Lưu", "vi", "ide")
                tm._conn.execute("PRAGMA user_version = 0")                                      # a file written by 4.0.2
            for _ in range(2):
                with contextlib.closing(TranslationMemory(path)) as tm:
                    self.assertEqual([tm.lookup(t, "vi", "ide") is not None for t in ("8 items", "Save")], [True, True])
                    self.assertEqual(tm.lookup("8 files", "vi", "ide") is not None, _ == 1)
                    tm.learn("5 files", "5 tệp", "vi", "ide")                                     # learned again: must survive

    def test_second_line_makes_zero_engine_calls(self):
        tm = TranslationMemory(None)
        tr, be = make(tm=tm)
        first = tr.translate_texts(["3 files changed"], "Vietnamese")[0]
        self.assertIs(first.source, Source.GOOGLE)
        self.assertEqual(len(be.calls), 1)
        second = tr.translate_texts(["12 files changed"], "Vietnamese")[0]
        self.assertEqual((second.translated, second.badge, second.source), ("VI:12 files changed", "Memory", Source.CACHE))
        self.assertEqual(len(be.calls), 1)                                              # ZERO new engine calls
        self.assertEqual(tm.stats()["answered"], 1)

    def test_memory_sits_after_the_glossary_and_before_the_cache(self):
        tm = TranslationMemory(None)
        tr, be = make({"1": {"en": "3 files changed", "vi": "GLOSSARY"}}, tm=tm)
        tm.learn("3 files changed", "MEMORY", "vi", "general", status="user")
        self.assertEqual(tr.translate_one("3 files changed", "Vietnamese").translated, "GLOSSARY")
        tm.learn("7 items", "VI:7 items", "vi", "general")
        tr.cache.put(tr._cache_key("7 items", "vi", "general"), "CACHED")
        self.assertEqual(tr.translate_one("7 items", "Vietnamese").badge, "Memory")

    def test_code_and_math_lines_are_never_remembered(self):
        tm = TranslationMemory(None)
        self.assertFalse(tm.learn("x = 5", "x = 5", "vi", "general"))
        self.assertFalse(tm.learn("a \u2264 b", "a \u2264 b", "vi", "general"))
        self.assertEqual(len(tm), 0)

    def test_user_rows_beat_machine_rows(self):
        tm = TranslationMemory(None)
        tm.learn("Save all", "machine", "vi", "ide")
        tm.learn("Save all", "user", "vi", "ide", status="user")
        tm.learn("Save all", "machine again", "vi", "ide")
        self.assertEqual(tm.lookup("Save all", "vi", "ide").text, "user")

    def test_eviction_keeps_the_cap_and_drops_least_used(self):
        tm = TranslationMemory(None, max_rows=100)
        tm.learn("Keep me", "giữ", "vi", "ide", status="user")
        for i in range(250):
            tm.learn(f"term{chr(97 + i % 26)}{chr(97 + (i // 26) % 26)} item", f"t{i}", "vi", "ide")
        self.assertLessEqual(len(tm), 100)
        self.assertIsNotNone(tm.lookup("Keep me", "vi", "ide"))
        self.assertEqual(MAX_ROWS, 50_000)

    def test_persistence_and_corruption_recovery(self):
        # Every TranslationMemory on a real file is closed before the temp folder goes: on Windows an open SQLite
        # handle makes the folder removal (and moving a damaged file aside) fail with WinError 32.
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tm.sqlite"
            tm = TranslationMemory(path)
            tm.learn("3 files changed", "đổi 3 tệp", "vi", "ide")
            tm.close()
            with contextlib.closing(TranslationMemory(path)) as again:
                self.assertEqual(again.lookup("9 files changed", "vi", "ide").text, "đổi 9 tệp")
            path.write_bytes(b"this is not a database" * 50)
            with contextlib.closing(TranslationMemory(path)) as fresh:
                self.assertTrue(fresh.recovered)
                self.assertEqual(len(fresh), 0)
            self.assertTrue((Path(d) / "tm.sqlite.corrupt").exists())                   # moved aside, never deleted

    def test_a_failed_connect_releases_the_file_handle(self):
        """Root cause of the Windows failure: the half-open connection kept the damaged file locked."""
        conn = mock.MagicMock()
        conn.execute.side_effect = sqlite3.DatabaseError("file is not a database")
        with mock.patch("core.tm.sqlite3.connect", return_value=conn):
            with self.assertRaises(sqlite3.DatabaseError):
                TranslationMemory(None)                      # in-memory: no recovery path, the error propagates
        conn.close.assert_called_once()

    def test_lookup_is_fast_on_50k_rows(self):
        import time
        tm = TranslationMemory(None)
        rows = [(f"k{i}", f"s{i} x", f"t{i}", "", "vi", "ide", "g", "machine", 0, 1.0, 1.0) for i in range(50_000)]
        tm._conn.executemany("INSERT INTO tm VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        tm.learn("3 files changed", "đổi 3 tệp", "vi", "ide")
        t = time.perf_counter()
        for i in range(100):
            tm.lookup(f"{i} files changed", "vi", "ide")
        self.assertLess((time.perf_counter() - t) / 100 * 1000, 2.0)                    # < 2 ms per lookup

    def test_no_engine_value_is_stored(self):
        with tempfile.TemporaryDirectory() as d:
            tm = TranslationMemory(Path(d) / "tm.sqlite")
            tm.learn("Uploading secret_plan.pdf...", "Đang tải secret_plan.pdf...", "vi", "general")
            tm.close()
            raw = (Path(d) / "tm.sqlite").read_bytes() + (Path(d) / "tm.sqlite-wal").read_bytes() \
                if (Path(d) / "tm.sqlite-wal").exists() else (Path(d) / "tm.sqlite").read_bytes()
            self.assertNotIn(b"secret_plan", raw)                                       # only the template is stored


# ------------------------------------------------------------------------------------ A6
class SensitiveTests(unittest.TestCase):
    def test_matching(self):
        procs, titles = ["1password.exe"], ["bitwarden"]
        self.assertEqual(match_sensitive("C:\\x\\1Password.exe", "", procs, titles), "process")
        self.assertEqual(match_sensitive("chrome.exe", "Bitwarden Vault - Chrome", procs, titles), "title")
        self.assertIsNone(match_sensitive("chrome.exe", "Inbox", procs, titles))
        self.assertIsNone(match_sensitive("chrome.exe", "Bitwarden", [], []))             # lists are user-editable

    def test_defaults_are_visible_and_removable_in_config(self):
        self.assertIn("1password.exe", cfg.DEFAULTS["sensitive_processes"])
        out = cfg.sanitize({"sensitive_processes": []})
        self.assertEqual(out["sensitive_processes"], [])
        self.assertTrue(out["sensitive_guard"])

    def test_a_sensitive_match_writes_nothing_and_calls_no_online_engine(self):
        online = {"calls": 0}

        class Online(TranslationEngine):
            id, label = "online", "Online"
            capabilities = Capabilities(offline=False)

            def translate_batch(self, texts, s, t, c=None):
                online["calls"] += 1
                return list(texts)
        with tempfile.TemporaryDirectory() as d:
            tm_path = Path(d) / "tm.sqlite"
            tm = TranslationMemory(tm_path)
            try:                                              # close before the folder is removed (WinError 32)
                tr, be = make(tm=tm)
                tr.chain = EngineChain([Online()], use_timeout_thread=False)
                ctx = AppContext("1password.exe", "x", "general", "1Password", sensitive=True)
                res = tr.translate_texts(["3 files changed", "hello world"], "Vietnamese", ctx)
                self.assertTrue(all(r.source is Source.ERROR and r.error_kind == BLOCKED_SENSITIVE for r in res))
                self.assertIn("sensitive", res[0].error_message)
                self.assertEqual((online["calls"], be.calls, len(tm)), (0, [], 0))        # no engine, no memory write
                tr2, be2 = make(tm=tm)
                tr2.translate_texts(["3 files changed"], "Vietnamese", AppContext(sensitive=True))
                self.assertEqual((be2.calls, len(tm)), ([], 0))
            finally:
                tm.close()

    def test_an_offline_engine_still_answers_in_a_sensitive_app(self):
        class Local(TranslationEngine):
            id, label = "offline", "Offline"
            capabilities = Capabilities(offline=True)

            def translate_batch(self, texts, s, t, c=None):
                return ["LOCAL:" + x for x in texts]

        class Online(Local):
            id, label = "online", "Online"
            capabilities = Capabilities(offline=False)

            def translate_batch(self, texts, s, t, c=None):
                raise AssertionError("an online engine was called")
        tm = TranslationMemory(None)
        tr, _ = make(tm=tm)
        tr.chain = EngineChain([Online(), Local()], use_timeout_thread=False)
        r = tr.translate_texts(["hello world"], "Vietnamese", AppContext(sensitive=True))[0]
        self.assertEqual(r.translated, "LOCAL:hello world")
        self.assertEqual(len(tm), 0)

    def test_profiles(self):
        raw = {"Acrobat.exe": {"target_lang": "Vietnamese", "engines": ["offline"], "ocr_engine": "windows",
                               "compact": True, "domain": "academic", "evil": 1},
               "bad.exe": {"target_lang": "Klingon"}, "x": "not a dict"}
        prof = sanitize_app_profiles(raw, {"academic", "ide"})
        self.assertEqual(prof, {"acrobat.exe": {"target_lang": "Vietnamese", "engines": ["offline"],
                                                "ocr_engine": "windows", "compact": True, "domain": "academic"}})
        self.assertEqual(resolve_profile("C:\\a\\Acrobat.exe", prof)["domain"], "academic")
        self.assertEqual(resolve_profile("notepad.exe", prof), {})

    def test_config_round_trip_of_new_keys(self):
        out = cfg.sanitize({"web_rules": [{"kind": "host", "pattern": "x.org", "domain": "ide"}], "tm_persist": "bogus",
                            "web_context_uia": "yes", "selection_hotkey": "ctrl+shift+f9"})
        self.assertEqual(out["tm_persist"], "auto")
        self.assertFalse(out["web_context_uia"])
        self.assertEqual(out["web_rules"][0]["pattern"], "x.org")
        self.assertNotEqual(out["selection_hotkey"], "ctrl+shift+f9")                     # clashes with the clipboard hotkey


# ------------------------------------------------------------------------------------ A4
class CorrectionsTests(unittest.TestCase):
    def test_first_second_and_mixed_corrections(self):
        c = corr.Corrections(None)
        self.assertEqual(c.record_translation_fix("Branch", "Nhánh", "ide", "vi").action, "counted")
        self.assertEqual(c.record_translation_fix("Branch", "nhánh ", "ide", "vi").action, "suggest")     # same fix twice
        self.assertEqual(c.record_translation_fix("Branch", "Nhánh", "ide", "vi").action, "counted")      # 3rd: no repeat nag
        m = corr.Corrections(None)
        for fix in ("A", "B", "C", "D"):
            self.assertEqual(m.record_translation_fix("Run", fix, "ide", "vi").action, "counted")        # always different

    def test_domains_and_languages_are_separate(self):
        c = corr.Corrections(None)
        c.record_translation_fix("Branch", "Nhánh", "ide", "vi")
        self.assertEqual(c.record_translation_fix("Branch", "Nhánh", "office", "vi").action, "counted")
        self.assertEqual(c.record_translation_fix("Branch", "Nhánh", "ide", "fr").action, "counted")

    def test_never_for_this_term(self):
        c = corr.Corrections(None)
        c.record_translation_fix("Branch", "Nhánh", "ide", "vi")
        c.never_suggest("Branch", "ide", "vi")
        self.assertEqual(c.record_translation_fix("Branch", "Nhánh", "ide", "vi").action, "never")
        self.assertTrue(c.is_never("Branch", "ide", "vi"))

    def test_ocr_fix_is_exact_and_never_damages_a_longer_line(self):
        c = corr.Corrections(None)
        self.assertTrue(c.record_ocr_fix("Sav e", "Save"))
        self.assertFalse(c.record_ocr_fix("abc", "abd"))                                  # shorter than 4 characters
        self.assertFalse(c.record_ocr_fix("Save", "save"))                                 # not really different
        out = c.apply_ocr_fixes(["sav  e", "Please Sav e it", "Sav e now", "Save"])
        self.assertEqual(out, [("Save", "sav  e"), ("Please Sav e it", None), ("Sav e now", None), ("Save", None)])

    def test_ocr_fix_undo_and_list(self):
        c = corr.Corrections(None)
        c.record_ocr_fix("C1ose tab", "Close tab")
        self.assertEqual(c.list_ocr_fixes(), [("C1ose tab", "Close tab")])
        self.assertTrue(c.undo_ocr_fix("c1ose tab"))
        self.assertEqual(c.apply_ocr_fixes(["C1ose tab"]), [("C1ose tab", None)])

    def test_persistence_corruption_and_clear(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "corrections.json"
            c = corr.Corrections(path)
            c.record_translation_fix("Branch", "Nhánh", "ide", "vi")
            c.record_ocr_fix("Sav e", "Save")
            again = corr.Corrections(path)
            self.assertEqual(again.record_translation_fix("Branch", "Nhánh", "ide", "vi").action, "suggest")
            self.assertEqual(again.apply_ocr_fixes(["Sav e"])[0][0], "Save")
            self.assertNotIn("Branch", path.read_text(encoding="utf-8"))                   # counters are keyed by a hash
            path.write_text("{ broken", encoding="utf-8")
            broken = corr.Corrections(path)
            self.assertTrue(broken.recovered)
            self.assertTrue((Path(d) / "corrections.json.corrupt").exists())
            broken.record_ocr_fix("Sav e", "Save")
            broken.clear()
            self.assertEqual(broken.stats(), {"corrections": 0, "never": 0, "ocr_fixes": 0})


# ------------------------------------------------------------------------------------ A5
def make_pack(entries=None, **manifest):
    m = pk.Manifest(id=manifest.pop("id", "demo-pack"), name="Demo", domain="ide", source_lang="en", target_langs=["vi"],
                    license="MIT", **manifest)
    return pk.build_pack(m, entries or {"P_1": {"en": "Commit", "vi": "Ghi nhận", "context": "ide"}})


class PackTests(unittest.TestCase):
    def test_round_trip_and_checksum(self):
        pack = pk.parse_pack(make_pack())
        self.assertEqual((pack.manifest.id, len(pack.entries), pack.entries["P_1"]["pack"]), ("demo-pack", 1, "demo-pack"))

    def test_rejections(self):
        good = json.loads(make_pack())

        def with_(**changes):
            d = json.loads(json.dumps(good))
            for k, v in changes.items():
                d["manifest"][k] = v
            return json.dumps(d).encode()
        for raw, why in [(b"not json", "json"), (b"[]", "shape"), (b"x" * (pk.MAX_FILE_BYTES + 1), "size"),
                         (with_(id="Bad Id!"), "id"), (with_(domain="nope"), "domain"), (with_(version="x"), "version"),
                         (with_(min_app_version="99.0.0"), "min version"), (with_(entries_sha256="0" * 64), "checksum"),
                         (with_(entries_sha256="zz"), "checksum format")]:
            with self.assertRaises(pk.PackError, msg=why):
                pk.parse_pack(raw)
        tampered = make_pack().replace("Ghi nhận".encode(), "Xóa hết".encode())
        with self.assertRaises(pk.PackError):
            pk.parse_pack(tampered)

    def test_malformed_and_duplicate_and_oversized_entries(self):
        with self.assertRaises(pk.PackError):
            pk.parse_pack(make_pack({"P_1": {"en": "only source"}}))
        raw = json.loads(make_pack())
        raw["entries"] = {f"P_{i}": {"en": f"t{i}", "vi": "x"} for i in range(pk.MAX_ENTRIES + 1)}
        with self.assertRaises(pk.PackError):
            pk.parse_pack(json.dumps(raw).encode())
        pack = pk.parse_pack(make_pack({"P_1": {"en": "a" * 5000, "vi": "b", "evil": "x", "app": "chrome.exe"}}))
        self.assertEqual(len(pack.entries["P_1"]["en"]), pk.MAX_TEXT)
        self.assertNotIn("evil", pack.entries["P_1"])
        self.assertNotIn("app", pack.entries["P_1"])                                       # known keys only

    def test_lookup_order_glossary_then_packs_then_database(self):
        with tempfile.TemporaryDirectory() as d:
            store = pk.PackStore(Path(d))
            store.commit(make_pack({"P_1": {"en": "Commit", "vi": "FROM-PACK"}}, id="pack-a"))
            store.commit(make_pack({"P_1": {"en": "Commit", "vi": "FROM-PACK-B"}}, id="pack-b"))
            stores = [Glossary(data={"1": {"en": "Commit", "vi": "FROM-DB"}}, kind="database")]
            stores += store.stores(["pack-b", "pack-a"])
            tr = HybridTranslator(stores, backend=Backend(), limiter=RateLimiter(rate=10000))
            r = tr.translate_one("Commit", "Vietnamese")
            self.assertEqual((r.translated, r.badge.split(" ")[0]), ("FROM-PACK-B", "Pack"))   # user order inside packs
            user = Glossary(data={"1": {"en": "Commit", "vi": "FROM-USER"}}, kind="glossary")
            tr = HybridTranslator([stores[0], user] + stores[1:], backend=Backend(), limiter=RateLimiter(rate=10000))
            self.assertEqual(tr.translate_one("Commit", "Vietnamese").translated, "FROM-USER")
            tr = HybridTranslator(stores[:1], backend=Backend(), limiter=RateLimiter(rate=10000))
            self.assertEqual(tr.translate_one("Commit", "Vietnamese").translated, "FROM-DB")

    def test_import_never_touches_the_user_files(self):
        with tempfile.TemporaryDirectory() as d:
            gl_path, db_path = Path(d) / "glossary.json", Path(d) / "database.json"
            gl_path.write_text(json.dumps({"GL_0001": {"en": "Commit", "vi": "MINE"}}), encoding="utf-8")
            db_path.write_text(json.dumps({"UI_001": {"en": "Open", "vi": "Mở"}}), encoding="utf-8")
            before = (hashlib.sha256(gl_path.read_bytes()).hexdigest(), hashlib.sha256(db_path.read_bytes()).hexdigest())
            store = pk.PackStore(Path(d) / "packs")
            pack = pk.parse_pack(make_pack({"P_1": {"en": "Commit", "vi": "THEIRS"}}))
            prev = pk.preview_import(pack, Glossary(gl_path, kind="glossary"), None)
            self.assertEqual(prev.conflicts, [("Commit", "MINE", "THEIRS")])
            self.assertEqual((prev.entries, prev.license, prev.reviewed), (1, "MIT", False))
            store.commit(make_pack({"P_1": {"en": "Commit", "vi": "THEIRS"}}))
            after = (hashlib.sha256(gl_path.read_bytes()).hexdigest(), hashlib.sha256(db_path.read_bytes()).hexdigest())
            self.assertEqual(before, after)

    def test_update_replaces_and_remove(self):
        with tempfile.TemporaryDirectory() as d:
            store = pk.PackStore(Path(d))
            store.commit(make_pack(version="1.0"))
            store.commit(make_pack({"P_1": {"en": "Commit", "vi": "v2"}}, version="2.0"))
            self.assertEqual(store.installed()["demo-pack"].manifest.version, "2.0")
            (Path(d) / "junk.cutpack.json").write_text("garbage")                          # ignored, not deleted
            self.assertEqual(list(store.installed()), ["demo-pack"])
            self.assertTrue(store.remove("demo-pack"))
            self.assertFalse(store.remove("../escape"))

    def test_export_as_pack_strips_personal_data(self):
        g = Glossary(data={"GL_0001": {"en": "Commit", "vi": "Ghi nhận", "context": "ide", "app": "chrome.exe", "uses": 9,
                                       "note": "my private note", "starred": True, "created": "2026-01-01T00:00:00",
                                       "example": "I commit all day", "due": "2026-12-12", "interval": 6, "ease": 2.5,
                                       "tags": ["git"]},
                                "GL_0002": {"en": "Other", "vi": "Khác", "context": "office"}}, kind="glossary")
        m = pk.Manifest(id="mine", name="Mine", domain="ide")
        raw = pk.export_glossary_as_pack(g, m, domain="ide")
        text = raw.decode("utf-8")
        for needle in ("chrome.exe", "private note", "uses", "created", "example", "due", "interval", "ease", "starred"):
            self.assertNotIn(needle, text)
        pack = pk.parse_pack(raw)
        self.assertEqual(len(pack.entries), 1)
        with_notes = pk.parse_pack(pk.export_glossary_as_pack(g, m, domain="ide", keep_notes=True))
        self.assertEqual(next(iter(with_notes.entries.values()))["note"], "my private note")

    def test_starter_packs_validate_and_are_flagged_unreviewed(self):
        folder = Path(__file__).resolve().parents[1] / "starter_packs"
        files = sorted(folder.glob("*" + pk.PACK_SUFFIX))
        self.assertGreaterEqual(len(files), 3)
        for f in files:
            pack = pk.parse_pack(f.read_bytes())
            self.assertFalse(pack.manifest.reviewed, f.name)
            self.assertIn("NOT reviewed", pack.manifest.description)
            self.assertGreaterEqual(len(pack.entries), 20, f.name)


# ------------------------------------------------------------------------------------ A3
class FakePlatform:
    """Scriptable stand-in for the Win32 layer with a fake clock."""

    def __init__(self, **kw):
        self.t = 0.0
        self.own_elevated = kw.get("own_elevated", False)
        self.fg = kw.get("fg", sel.Foreground(1, "notepad.exe", "x", False))
        self.uia = kw.get("uia")
        self.held = list(kw.get("held", []))           # modifier polls: how long keys stay down (seconds)
        self.held_until = kw.get("held_until", 0.0)
        self.selected = kw.get("selected", "chosen text")
        self.copy_works = kw.get("copy_works", True)
        self.copy_delay = kw.get("copy_delay", 0.0)
        self.clip = kw.get("clip", "OLD CLIPBOARD")
        self.seq = 10
        self.backup = kw.get("backup", sel.ClipboardBackup(((13, b"OLD"),)))
        self.log = []
        self._copy_at = None

    def foreground(self): return self.fg
    def uia_selection(self): return self.uia
    def now(self): return self.t

    def sleep(self, s):
        self.t += s
        if self._copy_at is not None and self.t >= self._copy_at:
            self.clip, self.seq, self._copy_at = self.selected, self.seq + 1, None

    def modifiers_down(self, keys): return frozenset(keys) if self.t < self.held_until else frozenset()
    def release_modifiers(self, keys): self.log.append(("release", sorted(keys))); self.held_until = 0.0
    def clipboard_sequence(self): return self.seq
    def clipboard_backup(self): return self.backup

    def clipboard_restore(self, backup):
        self.log.append("restore")
        self.clip, self.seq = "OLD CLIPBOARD", self.seq + 1

    def send_copy(self):
        self.log.append("copy")
        if self.copy_works:
            self._copy_at = self.t + self.copy_delay

    def clipboard_text(self): return self.clip


class SelectionTests(unittest.TestCase):
    def test_uia_first_without_touching_the_clipboard(self):
        p = FakePlatform(uia=sel.UiaSelection("  hello  "))
        r = sel.grab_selection(p)
        self.assertEqual((r.status, r.text, r.via), (sel.Status.OK, "hello", "uia"))
        self.assertEqual(p.log, [])

    def test_password_field_is_refused(self):
        r = sel.grab_selection(FakePlatform(uia=sel.UiaSelection("hunter2", True)))
        self.assertEqual(r.status, sel.Status.PASSWORD)

    def test_copy_fallback_waits_for_modifiers_and_restores_the_clipboard(self):
        p = FakePlatform(held_until=0.15)
        r = sel.grab_selection(p)
        self.assertEqual((r.status, r.text, r.via), (sel.Status.OK, "chosen text", "copy"))
        self.assertEqual(p.log, ["copy", "restore"])                       # keys released by the user: no synthetic key-up
        self.assertEqual(p.clip, "OLD CLIPBOARD")

    def test_stuck_modifiers_are_released_before_ctrl_c(self):
        p = FakePlatform(held_until=99.0)
        r = sel.grab_selection(p)
        self.assertTrue(r.ok)
        self.assertEqual(p.log[0], ("release", ["ctrl", "shift"]))
        self.assertLess(p.log.index(("release", ["ctrl", "shift"])), p.log.index("copy"))

    def test_stale_clipboard_text_is_never_returned(self):
        p = FakePlatform(copy_works=False, clip="STALE TEXT FROM BEFORE")
        r = sel.grab_selection(p)
        self.assertEqual(r.status, sel.Status.EMPTY)
        self.assertNotIn("restore", p.log)                                  # nothing changed, nothing to restore

    def test_slow_application_within_the_timeout(self):
        self.assertTrue(sel.grab_selection(FakePlatform(copy_delay=0.2)).ok)
        self.assertEqual(sel.grab_selection(FakePlatform(copy_delay=0.5)).status, sel.Status.EMPTY)

    def test_huge_clipboard_skips_the_copy_fallback(self):
        p = FakePlatform(backup=sel.ClipboardBackup((), too_big=True))
        self.assertEqual(sel.grab_selection(p).status, sel.Status.CLIPBOARD_SKIPPED)
        self.assertNotIn("copy", p.log)

    def test_elevated_foreground_is_refused_unless_we_are_elevated_too(self):
        fg = sel.Foreground(2, "regedit.exe", "", True)
        self.assertEqual(sel.grab_selection(FakePlatform(fg=fg)).status, sel.Status.ELEVATED)
        self.assertTrue(sel.grab_selection(FakePlatform(fg=fg, own_elevated=True)).ok)

    def test_sensitive_foreground_is_refused_before_anything_is_sent(self):
        p = FakePlatform()
        r = sel.grab_selection(p, is_sensitive=lambda fg: fg.process == "notepad.exe")
        self.assertEqual(r.status, sel.Status.SENSITIVE)
        self.assertEqual(p.log, [])

    def test_uia_only_mode_never_sends_keys(self):
        p = FakePlatform()
        self.assertEqual(sel.grab_selection(p, allow_copy=False).status, sel.Status.EMPTY)
        self.assertEqual(p.log, [])

    def test_long_selection_is_capped(self):
        r = sel.grab_selection(FakePlatform(uia=sel.UiaSelection("a" * 9000)))
        self.assertEqual(len(r.text), sel.MAX_CHARS)

    def test_placement_near_the_cursor_and_at_edges(self):
        screens = [(0, 0, 1920, 1080), (1920, 0, 1280, 1024)]
        self.assertEqual(sel.place_near_cursor((100, 100), (445, 300), screens), (112, 118))
        x, y = sel.place_near_cursor((1900, 1060), (445, 300), screens)
        self.assertTrue(x + 445 <= 1920 and y + 300 <= 1080 and x >= 0 and y >= 0)         # flipped inside the screen
        x, y = sel.place_near_cursor((2000, 500), (445, 300), screens)
        self.assertTrue(1920 <= x and x + 445 <= 3200)                                      # stays on the second monitor
        x, y = sel.place_near_cursor((3190, 1000), (445, 300), screens)
        self.assertTrue(x + 445 <= 3200 and y + 300 <= 1024)


class StuckBrowserTests(unittest.TestCase):
    def test_a_browser_that_never_answers_costs_one_thread_and_one_wait(self):
        import threading

        from core.web_host import HostReader
        release, asked = threading.Event(), []

        def stuck(hwnd):
            asked.append(hwnd)
            release.wait(5)
            return "https://example.com/x"
        clock = [0.0]
        reader = HostReader(stuck, clock=lambda: clock[0], timeout=0.02)
        for hwnd in (1, 2, 1, 2):
            clock[0] += 10                                       # the cache is always too old
            self.assertEqual(reader.read_host("chrome.exe", hwnd), "")
        self.assertEqual(asked, [1])
        release.set()
        reader._thread.join(5)
        clock[0] += 10
        reader.timeout = 5
        self.assertEqual(reader.read_host("chrome.exe", 2), "example.com")


if __name__ == "__main__":
    unittest.main()
