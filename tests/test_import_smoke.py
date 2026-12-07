"""Every Qt-free module imports with ALL optional dependencies (and PyQt5) missing: the app must start and
degrade gracefully without keyring, Argos, RapidOCR, WinRT, genanki, openpyxl, UI Automation ..."""
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCKED = ["PyQt5", "keyring", "argostranslate", "rapidocr_onnxruntime", "rapidocr", "winrt", "genanki", "openpyxl",
           "uiautomation", "onnxruntime", "deep_translator", "keyboard", "pypinyin"]


class ImportSmokeTests(unittest.TestCase):
    def test_core_modules_import_without_optional_packages(self):
        modules = sorted(
            ".".join(p.relative_to(ROOT).with_suffix("").parts)
            for pattern in ("core/*.py", "core/engines/*.py", "core/ocr/*.py") for p in ROOT.glob(pattern)
            if p.name != "__init__.py")
        modules += ["config", "ui.styles", "ui.icon_data", "ui.dwm"]
        code = textwrap.dedent(f"""
            import importlib, sys
            BLOCKED = {BLOCKED!r}
            class Block:
                def find_spec(self, name, path=None, target=None):
                    if name.split(".")[0] in BLOCKED:
                        raise ImportError("blocked for the smoke test: " + name)
            sys.meta_path.insert(0, Block())
            failed = []
            for name in {modules!r}:
                try:
                    importlib.import_module(name)
                except Exception as exc:
                    failed.append(name + ": " + type(exc).__name__ + ": " + str(exc)[:120])
            print("\\n".join(failed))
            sys.exit(1 if failed else 0)
        """)
        proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_an_engine_chain_works_with_zero_optional_dependencies(self):
        code = textwrap.dedent(f"""
            import sys
            class Block:
                def find_spec(self, name, path=None, target=None):
                    if name.split(".")[0] in {BLOCKED!r}:
                        raise ImportError(name)
            sys.meta_path.insert(0, Block())
            from core.engines.google import GoogleEngine
            from core.engines.chain import EngineChain
            from core.engines.registry import build_chain, sanitize_engine_list
            from core.glossary import Glossary
            from core.translator import HybridTranslator
            tr = HybridTranslator(Glossary(data={{}}, kind="database"),
                                  chain=EngineChain([GoogleEngine(lambda t, s, g: "X:" + t)], use_timeout_thread=False))
            r = tr.translate_texts(["Hello there"], "Vietnamese")[0]
            assert r.translated == "X:Hello there", r
            chain = build_chain(sanitize_engine_list([{{"id": "offline", "enabled": True}}, {{"id": "deepl", "enabled": True}}]), {{}})
            out = chain.translate_batch(["x"], "auto", "vi")
            assert isinstance(out[0], Exception)            # nothing configured / installed: a clean error, no crash
            print("ok")
        """)
        proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=60)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, "ok"), proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
