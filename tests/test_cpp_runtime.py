"""The C++ runtime is chosen before PyQt5 is loaded, and an old one never reaches ctranslate2."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import cpp_runtime
from core.engines import local_model

ROOT = Path(__file__).resolve().parent.parent


class OrderTests(unittest.TestCase):
    def test_main_chooses_the_runtime_before_pyqt5_is_imported(self):
        code = ("import sys, main\nfrom core import cpp_runtime\nseen = []\n"
                "cpp_runtime.prefer_current = lambda: seen.append('PyQt5' in sys.modules)\n"
                "sys.argv = ['main.py', '--version']\nmain.main()\nassert seen == [False], seen\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)


class OldRuntimeTests(unittest.TestCase):
    def test_versions(self):
        for version, old in (((14, 26), True), ((14, 39), True), ((14, 40), False), ((14, 44), False), (None, False)):
            with mock.patch.object(cpp_runtime, "loaded_path", lambda: Path("x.dll")), \
                    mock.patch.object(cpp_runtime, "file_version", lambda _p, v=version: v):
                self.assertEqual(cpp_runtime.too_old(), old, version)

    def test_an_old_runtime_switches_the_engine_off_instead_of_crashing(self):
        with mock.patch.object(cpp_runtime, "too_old", lambda: True):
            self.assertFalse(local_model.runtime_available())
            with self.assertRaises(RuntimeError), tempfile.TemporaryDirectory() as folder:
                local_model.LocalModel(Path(folder))


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsTests(unittest.TestCase):
    def test_qt_keeps_the_runtime_that_was_loaded_first(self):
        try:
            import PyQt5  # noqa: F401
        except ImportError:
            self.skipTest("PyQt5 missing")
        code = ("from core import cpp_runtime as c\nc.prefer_current()\nimport PyQt5.QtWidgets\n"
                "best = max(c.file_version(p) for p in c.candidates())\n"
                "assert c.file_version(c.loaded_path()) == best, (c.loaded_path(), best)\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
