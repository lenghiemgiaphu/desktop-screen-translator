"""Regression tests for the bugs found in the pre-release audit (non-telemetry).

Each test names the failure it prevents, so the file doubles as a changelog of
what was broken, how it was reproduced, and that it stays fixed.
"""
import csv
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import config
from core import glossary as glossary_module
from core.engines import chain as chain_module
from core.exporter import VocabRow, csv_safe, export_anki_csv, export_markdown_notes
from core.glossary import Glossary


class GlossaryConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "database.json"
        self.path.write_text(json.dumps({"UI_001": {"en": "Open", "vi": "Mở", "context": "global"}}),
                             encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def test_reload_racing_with_save_does_not_lose_the_new_entry(self):
        """Audit P1: reload() read the file outside the lock; a save() from another thread in
        between was overwritten by the stale copy and then lost from disk for good."""
        g = Glossary(self.path)
        real_load = json.load
        fired = []

        def racing_load(fh, *a, **k):
            data = real_load(fh, *a, **k)            # reload() has now read the OLD file
            if not fired:
                fired.append(True)
                worker = threading.Thread(target=lambda: g.add_entry("Save As", "en", "vi", "Lưu thành"))
                worker.start()
                worker.join(0.3)                      # blocks on the lock now; finishes after the swap
            return data

        os.utime(self.path, (1, 1))                   # force refresh_if_changed() to reload
        with mock.patch.object(glossary_module.json, "load", racing_load):
            g.refresh_if_changed()
        for _ in range(50):                           # let the writer thread finish
            if "Save As" in self.path.read_text(encoding="utf-8"):
                break
            threading.Event().wait(0.02)
        g.add_entry("Close", "en", "vi", "Đóng")      # the next ordinary save must keep both
        disk = self.path.read_text(encoding="utf-8")
        self.assertIn("Save As", disk)
        self.assertIn("Close", disk)
        self.assertEqual(len(g), 3)

    def test_non_object_json_keeps_the_in_memory_glossary(self):
        g = Glossary(self.path)
        self.path.write_text("[]", encoding="utf-8")
        os.utime(self.path, (2, 2))
        g.refresh_if_changed()
        self.assertEqual(len(g), 1)                   # not wiped; the next save cannot destroy the data

    def test_unreadable_file_keeps_the_in_memory_glossary(self):
        g = Glossary(self.path)
        self.path.write_text("{ truncated", encoding="utf-8")
        os.utime(self.path, (3, 3))
        g.refresh_if_changed()
        self.assertEqual(len(g), 1)


class ExportSecurityTests(unittest.TestCase):
    def test_csv_formula_injection_is_neutralised(self):
        """Audit P1: OCR text such as =HYPERLINK(...) became a live spreadsheet formula."""
        for payload in ('=HYPERLINK("http://evil.example","x")', "@SUM(1+1)", "-2+3+cmd|' /C calc'!A0",
                        "+cmd|' /C calc'!A0", "\tcmd", "\rcmd"):
            self.assertTrue(csv_safe(payload).startswith("'"), payload)

    def test_normal_text_and_numbers_are_untouched(self):
        for value in ("hello", "Mở", "+84 912 345 678", "-5", "(3.5)", "", "a=b"):
            self.assertEqual(csv_safe(value), value)

    def test_exported_csv_has_no_live_formulas_and_keeps_the_bom(self):
        rows = [VocabRow("=1+1", "ok"), VocabRow("@evil", "ok"), VocabRow("fine", "=cmd")]
        with tempfile.TemporaryDirectory() as d:
            path = export_anki_csv(rows, Path(d) / "a.csv")
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
            with open(path, encoding="utf-8-sig", newline="") as fh:
                cells = [c for row in csv.reader(fh) for c in row]
        for cell in cells:
            self.assertNotRegex(cell, r"^[=@+\-]")  # every dangerous prefix was quoted

    def test_markdown_escapes_html_links_and_table_breakers(self):
        rows = [VocabRow("<script>alert(1)</script>", "[x](http://e.example) | `code`")]
        with tempfile.TemporaryDirectory() as d:
            text = export_markdown_notes(rows, Path(d) / "n.md", title="T <b>").read_text(encoding="utf-8")
        self.assertNotIn("<script>", text)
        self.assertNotIn("[x](", text)                       # no live link ...
        self.assertIn("\\[x\\]", text)                        # ... the brackets are escaped
        self.assertNotIn("<b>", text)
        self.assertIn("\\|", text)


class DataDirAndConfigTests(unittest.TestCase):
    def test_frozen_build_uses_appdata_not_the_exe_folder(self):
        """Audit P1: next to the .exe is read-only under Program Files -> silent data loss / crash."""
        with tempfile.TemporaryDirectory() as appdata:
            env = {"APPDATA": appdata}
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(sys, "frozen", True, create=True):
                os.environ.pop("CUT_DATA_DIR", None)
                path = config.data_dir()
            self.assertEqual(path, Path(appdata) / config.DATA_DIR_NAME)
            self.assertTrue(path.is_dir())

    def test_unwritable_data_dir_falls_back_instead_of_crashing(self):
        with mock.patch.dict(os.environ, {"CUT_DATA_DIR": "/proc/definitely/not/writable"}):
            path = config.data_dir()
        self.assertTrue(path.is_dir())

    def test_env_supabase_key_is_never_written_to_config_json(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"CUT_SUPABASE_URL": "https://x.supabase.co/rest/v1", "CUT_SUPABASE_KEY": "SECRETKEY"}
            with mock.patch.dict(os.environ, env):
                cfg = config.Config(Path(d) / "config.json")
                cfg.update(theme="studio_dark")
                self.assertEqual(cfg.get("supabase_anon_key"), "SECRETKEY")      # active in memory
            stored = (Path(d) / "config.json").read_text(encoding="utf-8")
        self.assertNotIn("SECRETKEY", stored)
        self.assertNotIn("x.supabase.co", stored)

    def test_save_leaves_no_temp_files_behind_on_failure(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = config.Config(Path(d) / "config.json")
            cfg.values["theme"] = object()                  # not JSON serialisable
            cfg.save()
            self.assertEqual([p.name for p in Path(d).iterdir() if p.suffix == ".tmp"], [])

    def test_telemetry_is_opt_in_by_default(self):
        self.assertIs(config.DEFAULTS["telemetry_enabled"], False)
        self.assertIs(config.DEFAULTS["telemetry_prompted"], False)
        self.assertIs(config.DEFAULTS["save_history"], True)

    def test_redacted_hides_identifiers(self):
        shown = config.redacted({"device_uuid": "abc", "supabase_anon_key": "k", "supabase_url": "https://u",
                                 "theme": "studio_dark"})
        self.assertNotIn("abc", repr(shown))
        self.assertNotIn("https://u", repr(shown))
        self.assertEqual(shown["theme"], "studio_dark")

    def test_default_clipboard_hotkey_does_not_steal_paste_as_plain_text(self):
        self.assertNotEqual(config.DEFAULTS["clipboard_hotkey"], "ctrl+shift+v")

    def test_bundled_tesseract_is_found_and_tessdata_is_configured(self):
        with tempfile.TemporaryDirectory() as d:
            base_dir = Path(d).resolve()
            exe = base_dir / "tesseract" / "tesseract.exe"
            (exe.parent / "tessdata").mkdir(parents=True)
            exe.write_text("")
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "_MEIPASS", str(base_dir), create=True), \
                    mock.patch.dict(os.environ, {}, clear=False):
                self.assertEqual(Path(config.find_tesseract("")).resolve(), exe)
                self.assertEqual(
                    Path(config.configure_tessdata(str(exe))).resolve(),
                    exe.parent / "tessdata",
                )
                self.assertEqual(
                    Path(os.environ["TESSDATA_PREFIX"]).resolve(),
                    exe.parent / "tessdata",
                )
        self.assertIsNone(config.configure_tessdata(""))



class StuckTranslationRequestTests(unittest.TestCase):
    def test_stuck_requests_are_capped(self):
        """Audit P3: every timeout leaked a thread; a dead network could pile up hundreds."""
        gate, stuck = threading.Event(), []
        try:
            for _ in range(chain_module.MAX_ABANDONED):
                with self.assertRaises(TimeoutError):
                    chain_module.run_with_timeout(lambda: gate.wait(5), 0.05, abandoned=stuck)
            with self.assertRaises(TimeoutError) as ctx:        # fails fast now, no new thread
                chain_module.run_with_timeout(lambda: "never runs", 5, abandoned=stuck)
            self.assertIn("not responding", str(ctx.exception))
            self.assertEqual(chain_module.run_with_timeout(lambda: "runs", 5, abandoned=[]), "runs")      # another engine
        finally:
            gate.set()

    def test_normal_calls_and_errors_still_work(self):
        self.assertEqual(chain_module.run_with_timeout(lambda x: x * 2, 1, 21), 42)
        with self.assertRaises(KeyError):
            chain_module.run_with_timeout(lambda: {}["x"], 1)


if __name__ == "__main__":
    unittest.main()
