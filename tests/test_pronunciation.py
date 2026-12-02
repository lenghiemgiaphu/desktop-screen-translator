"""Automatic Pinyin (``core/pronunciation.py``) and its integration in the translator.

``pypinyin`` is an optional runtime dependency, so most tests inject a tiny fake module that mimics
its documented behaviour (``pinyin(text, style=Style.TONE, errors="default")`` returns one
single-item list per Han character and one item per run of other characters). Tests that need the
real library are skipped when it is not installed.
"""
import contextlib
import importlib.util
import sys
import types
import unittest
from unittest import mock

from core import pronunciation
from core.context_detector import AppContext
from core.glossary import Glossary
from core.pronunciation import guess_tts_lang, pinyin_for_pair, to_pinyin
from core.text_utils import chinese_side, has_han, pinyin_side
from core.translator import HybridTranslator, LRUCache, Source

SYLLABLES = {"你": "nǐ", "好": "hǎo", "打": "dǎ", "开": "kāi", "保": "bǎo", "存": "cún", "世": "shì", "界": "jiè"}


def fake_pinyin(text, style=None, errors="default", **_kw):
    """Behaves like pypinyin: Han -> one syllable each; a run of anything else -> one chunk."""
    out, chunk = [], ""
    for ch in text:
        if ch in SYLLABLES:
            if chunk:
                out.append([chunk]); chunk = ""
            out.append([SYLLABLES[ch]])
        else:
            chunk += ch
    if chunk:
        out.append([chunk])
    return out


def fake_module(func=fake_pinyin):
    module = types.ModuleType("pypinyin")
    module.pinyin = func
    module.Style = types.SimpleNamespace(TONE="TONE")
    return module


@contextlib.contextmanager
def with_pypinyin(module):
    """Make ``core.pronunciation`` see ``module`` (``None`` = not installed)."""
    with mock.patch.object(pronunciation, "_pypinyin", module):
        yield


def real_pypinyin_installed() -> bool:
    return importlib.util.find_spec("pypinyin") is not None


class ToPinyinTests(unittest.TestCase):
    def test_tone_marked_output_for_chinese(self):
        with with_pypinyin(fake_module()):
            self.assertEqual(to_pinyin("你好"), "nǐ hǎo")
            self.assertEqual(to_pinyin("打开"), "dǎ kāi")

    def test_non_chinese_returns_empty_without_touching_the_library(self):
        boom = mock.Mock(side_effect=AssertionError("must not be called"))
        with with_pypinyin(fake_module(boom)):
            for text in ("Hello", "", "   ", "Xin chào", "こんにちは", "한국어", "123 +-"):
                self.assertEqual(to_pinyin(text), "", repr(text))
        boom.assert_not_called()

    def test_non_string_input_is_safe(self):
        with with_pypinyin(fake_module()):
            for bad in (None, 5, b"\xe4\xbd\xa0", ["你"]):
                self.assertEqual(to_pinyin(bad), "")

    def test_mixed_text_keeps_the_non_chinese_fragments(self):
        with with_pypinyin(fake_module()):
            self.assertEqual(to_pinyin("Save 保存 (Ctrl+S)"), "Save bǎo cún (Ctrl+S)")

    def test_punctuation_is_not_detached_by_spaces(self):
        with with_pypinyin(fake_module()):
            self.assertEqual(to_pinyin("你好，世界。"), "nǐ hǎo， shì jiè。")
            self.assertEqual(to_pinyin("你好!"), "nǐ hǎo!")

    def test_pypinyin_is_called_with_tone_style_and_default_errors(self):
        spy = mock.Mock(side_effect=fake_pinyin)
        with with_pypinyin(fake_module(spy)):
            to_pinyin("你好")
        _, kwargs = spy.call_args
        self.assertEqual(kwargs["style"], "TONE")
        self.assertEqual(kwargs["errors"], "default")

    def test_missing_library_degrades_to_empty(self):
        with with_pypinyin(None):
            self.assertEqual(to_pinyin("你好"), "")
            self.assertFalse(pronunciation.pinyin_available())

    def test_import_failure_is_handled_and_cached(self):
        with mock.patch.object(pronunciation, "_pypinyin", pronunciation._UNSET), \
                mock.patch.dict(sys.modules, {"pypinyin": None}):          # `import pypinyin` -> ImportError
            self.assertEqual(to_pinyin("你好"), "")
            self.assertIsNone(pronunciation._pypinyin)                    # remembered, not retried every call

    def test_library_errors_never_propagate(self):
        def broken(*a, **k):
            raise RuntimeError("dictionary corrupted")
        with with_pypinyin(fake_module(broken)):
            self.assertEqual(to_pinyin("你好"), "")

    @unittest.skipUnless(real_pypinyin_installed(), "pypinyin is not installed in this environment")
    def test_real_library(self):
        with with_pypinyin(pronunciation._UNSET):                          # force a real import
            self.assertEqual(to_pinyin("你好"), "nǐ hǎo")
            self.assertEqual(to_pinyin("打开"), "dǎ kāi")
            self.assertEqual(to_pinyin("Hello"), "")
            self.assertIn("nǐ", to_pinyin("OK 你好"))
            self.assertTrue(any(c in to_pinyin("保存") for c in "ǎ"))


class HelperTests(unittest.TestCase):
    def test_has_han(self):
        self.assertTrue(has_han("你好"))
        self.assertTrue(has_han("Open 打开"))
        self.assertFalse(has_han("Hello こんにちは 한국어"))

    def test_chinese_side_and_pinyin_side_agree(self):
        self.assertEqual(chinese_side("你好", "Hello"), "source")
        self.assertEqual(chinese_side("Hello", "你好"), "translation")
        self.assertIsNone(chinese_side("Hello", "Xin chào"))
        for raw, trans in (("你好", "Hello"), ("Hello", "你好"), ("a", "b")):
            self.assertEqual(pinyin_side(raw, trans, "x"), chinese_side(raw, trans))
        self.assertIsNone(pinyin_side("你好", "Hello", ""))                # no Pinyin -> no side

    def test_pinyin_for_pair_preserves_curated_values(self):
        with with_pypinyin(fake_module()):
            self.assertEqual(pinyin_for_pair("Open", "打开", "dǎkāi (manual)"), "dǎkāi (manual)")
            self.assertEqual(pinyin_for_pair("Open", "打开", "   "), "dǎ kāi")     # blank counts as missing

    def test_pinyin_for_pair_annotates_the_chinese_side(self):
        with with_pypinyin(fake_module()):
            self.assertEqual(pinyin_for_pair("Open", "打开"), "dǎ kāi")          # translation is Chinese
            self.assertEqual(pinyin_for_pair("打开", "Open"), "dǎ kāi")          # source is Chinese
            self.assertEqual(pinyin_for_pair("你好", "打开"), "nǐ hǎo")          # source wins, as in the card
            self.assertEqual(pinyin_for_pair("Open", "Mở"), "")


class GuessTtsLangTests(unittest.TestCase):
    def test_scripts(self):
        cases = {"你好世界": "zh-CN", "こんにちは": "ja", "カタカナ": "ja", "한국어 텍스트": "ko",
                 "Tệp mới": "vi", "Lưu thành": "vi", "Hello": "en", "": "en"}
        for text, expected in cases.items():
            self.assertEqual(guess_tts_lang(text), expected, text)

    def test_japanese_with_kanji_is_japanese_not_chinese(self):
        self.assertEqual(guess_tts_lang("日本語のテキスト"), "ja")

    def test_default_is_configurable_and_used_for_other_scripts(self):
        self.assertEqual(guess_tts_lang("Bonjour", default="fr"), "fr")
        self.assertEqual(guess_tts_lang("Привет", default="en"), "en")
        self.assertEqual(guess_tts_lang(None), "en")


class TranslatorPinyinTests(unittest.TestCase):
    """HybridTranslator fills ``TranslationResult.pinyin`` on every path (glossary, Google, cache)."""

    def setUp(self):
        patcher = with_pypinyin(fake_module())
        patcher.__enter__()
        self.addCleanup(patcher.__exit__, None, None, None)
        self.calls = []

        def backend(text, source, target):
            self.calls.append((text, source, target))
            return {"Hello": "你好", "你好": "Hello", "打开": "Open"}.get(text, "Mở")
        self.backend = backend

    def make(self, entries=None):
        glossary = Glossary(data=entries or {})
        return HybridTranslator(glossary, backend=self.backend, cache=LRUCache())

    ctx = AppContext(process_name="app.exe", window_title="t", domain="general")

    # ---- glossary path
    def test_glossary_preserves_manual_pinyin(self):
        tr = self.make({"UI_1": {"en": "Open", "zh": "打开", "pinyin": "dǎkāi (curated)", "context": "global"}})
        result = tr.translate_one("Open", "Chinese (Simplified)", self.ctx)
        self.assertIs(result.source, Source.GLOSSARY)
        self.assertEqual(result.pinyin, "dǎkāi (curated)")

    def test_glossary_fills_missing_pinyin_for_a_chinese_translation(self):
        tr = self.make({"UI_1": {"en": "Open", "zh": "打开", "context": "global"}})
        result = tr.translate_one("Open", "Chinese (Simplified)", self.ctx)
        self.assertIs(result.source, Source.GLOSSARY)
        self.assertEqual((result.translated, result.pinyin), ("打开", "dǎ kāi"))

    def test_glossary_fills_missing_pinyin_for_a_chinese_source(self):
        tr = self.make({"UI_1": {"en": "Open", "zh": "打开", "vi": "Mở", "context": "global"}})
        result = tr.translate_one("打开", "Vietnamese", self.ctx)
        self.assertIs(result.source, Source.GLOSSARY)
        self.assertEqual((result.translated, result.pinyin), ("Mở", "dǎ kāi"))

    def test_glossary_decorations_do_not_leak_into_pinyin(self):
        tr = self.make({"UI_1": {"en": "Open", "zh": "打开", "context": "global"}})
        result = tr.translate_one("Open...  Ctrl+O", "Chinese (Simplified)", self.ctx)
        self.assertIn("(Ctrl+O)", result.translated)
        self.assertEqual(result.pinyin, "dǎ kāi")

    def test_non_chinese_glossary_hit_has_no_pinyin(self):
        tr = self.make({"UI_1": {"en": "Open", "vi": "Mở", "context": "global"}})
        self.assertEqual(tr.translate_one("Open", "Vietnamese", self.ctx).pinyin, "")

    # ---- Google path
    def test_google_en_to_zh(self):
        result = self.make().translate_one("Hello", "Chinese (Simplified)", self.ctx)
        self.assertIs(result.source, Source.GOOGLE)
        self.assertEqual((result.translated, result.pinyin), ("你好", "nǐ hǎo"))

    def test_google_zh_to_en_and_vi_annotate_the_source(self):
        for target in ("English", "Vietnamese"):
            result = self.make().translate_one("你好", target, self.ctx)
            self.assertIs(result.source, Source.GOOGLE)
            self.assertEqual(result.pinyin, "nǐ hǎo", target)

    def test_google_non_chinese_pair_has_no_pinyin(self):
        self.assertEqual(self.make().translate_one("Save", "Vietnamese", self.ctx).pinyin, "")

    # ---- cache path
    def test_cache_hit_keeps_pinyin_for_both_directions(self):
        for text, target in (("Hello", "Chinese (Simplified)"), ("你好", "English"), ("你好", "Vietnamese")):
            tr = self.make()
            first = tr.translate_one(text, target, self.ctx)
            second = tr.translate_one(text, target, self.ctx)
            self.assertIs(first.source, Source.GOOGLE)
            self.assertIs(second.source, Source.CACHE)
            self.assertEqual(second.pinyin, "nǐ hǎo", (text, target))
            self.assertEqual(second.pinyin, first.pinyin)

    def test_batch_mixes_all_paths(self):
        tr = self.make({"UI_1": {"en": "Open", "zh": "打开", "context": "global"}})
        tr.translate_one("Hello", "Chinese (Simplified)", self.ctx)            # warm the cache
        results = tr.translate_texts(["Open", "Hello", "Save"], "Chinese (Simplified)", self.ctx)
        self.assertEqual([r.source for r in results], [Source.GLOSSARY, Source.CACHE, Source.GOOGLE])
        self.assertEqual([r.pinyin for r in results], ["dǎ kāi", "nǐ hǎo", ""])   # "Save" -> "Mở": not Chinese

    def test_missing_library_does_not_break_translation(self):
        with with_pypinyin(None):
            result = self.make().translate_one("Hello", "Chinese (Simplified)", self.ctx)
        self.assertEqual((result.translated, result.pinyin), ("你好", ""))
        self.assertTrue(result.ok)

    def test_history_items_carry_the_generated_pinyin(self):
        result = self.make().translate_one("Hello", "Chinese (Simplified)", self.ctx)
        self.assertEqual(result.to_history_item()["pinyin"], "nǐ hǎo")


class SaveToGlossaryTests(unittest.TestCase):
    """``+ Save`` stores the generated Pinyin in the user's glossary (never in the bundled file)."""

    def test_add_entry_persists_pinyin_in_the_user_file(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "database.json"
            path.write_text("{}", encoding="utf-8")
            glossary = Glossary(path)
            entry_id = glossary.add_entry("Hello", "en", "zh", "你好", pinyin="nǐ hǎo")
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved[entry_id]["pinyin"], "nǐ hǎo")
        self.assertEqual(saved[entry_id]["zh"], "你好")

    def test_saving_does_not_overwrite_curated_pinyin(self):
        glossary = Glossary(data={"UI_1": {"en": "Hello", "zh": "你好", "pinyin": "curated"}})
        glossary.add_entry("Hello", "en", "vi", "Xin chào", pinyin="auto")
        self.assertEqual(dict(glossary.entries())["UI_1"]["pinyin"], "curated")

    def test_overlay_saves_through_the_shared_service_which_passes_the_pinyin(self):
        """v2.4: every Save button goes through core.save_service.save_results (one code path)."""
        import ast
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        overlay = ast.parse((root / "ui" / "overlay.py").read_text(encoding="utf-8"))
        names = {n.func.id for n in ast.walk(overlay) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertIn("save_results", names)
        service = (root / "core" / "save_service.py").read_text(encoding="utf-8")
        self.assertIn("result.pinyin", service)


if __name__ == "__main__":
    unittest.main()
