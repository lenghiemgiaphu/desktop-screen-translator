"""Repository hygiene and static contracts that need neither Qt nor a display.

These guard the things a reviewer (or an attacker reading the repo) would notice:
leaked credentials, user data in the tree, debug prints, hard-coded theme colours,
and Qt threading rules that cannot be unit-tested without a GUI.
"""
import ast
import fnmatch
import importlib.util
import re
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"__pycache__", ".git", "dist", "build", ".pytest_cache", "venv", ".venv"}


def project_files(*suffixes):
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and not (set(path.relative_to(ROOT).parts) & SKIP_DIRS):
            if not suffixes or path.suffix in suffixes:
                yield path


# Everything the app writes into its data directory. When it runs from source that directory IS the repository
# (config.data_dir() -> BASE_DIR), so each of these can end up beside the code: none may be committed.
RUNTIME_NAMES = frozenset({
    "config.json", "history.json", "glossary.json", "corrections.json", "study_log.json",
    "app.log", "session.lock", "capture.png", ".env"})
RUNTIME_PATTERNS = ("*.sqlite", "*.sqlite-wal", "*.sqlite-shm", "*.sqlite-journal", "*.corrupt", "*.tmp",
                    "*.bak1", "*.bak2", "*.bak3", "app.log.*", "glossary.sync-base*.json")
RUNTIME_DIRS = frozenset({"backups", "packs", "offline_models"})          # folders of <data_dir> (not starter_packs)


def is_runtime_file(relative: Path) -> bool:
    name = relative.name
    if name in RUNTIME_NAMES or any(fnmatch.fnmatch(name, pat) for pat in RUNTIME_PATTERNS):
        return True
    return len(relative.parts) > 1 and relative.parts[0] in RUNTIME_DIRS


def files_that_would_be_committed():
    """Tracked + untracked-but-not-ignored files when this is a git checkout, else every file on disk.

    A developer who ran the app from source legitimately has *ignored* runtime files (app.log, config.json);
    those must not fail the test. An unpacked zip has no .git, so there every file counts.
    """
    if (ROOT / ".git").exists():
        try:
            out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                 cwd=str(ROOT), capture_output=True, timeout=30, check=True).stdout
            return [ROOT / n for n in out.decode("utf-8").split("\0") if n and (ROOT / n).is_file()]
        except (OSError, subprocess.SubprocessError):
            pass
    return list(project_files())


def png_size(path: Path):
    data = path.read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SecretsAndStrayFilesTests(unittest.TestCase):
    TOKEN_PATTERNS = (r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}",      # JWT (Supabase keys)
                      r"sb_secret_[A-Za-z0-9_-]{10,}", r"sbp_[0-9a-f]{20,}",
                      r"AKIA[0-9A-Z]{16}", r"ghp_[A-Za-z0-9]{30,}",
                      r"C:\\Users\\(?!<|\*|%|nguyenvan|bob|me\\)[A-Za-z0-9._-]+\\")  # a real user's profile path

    def test_no_credentials_or_personal_paths_in_tracked_files(self):
        for path in project_files(".py", ".md", ".sql", ".json", ".txt", ".yml", ".spec", ".ini"):
            if path.parts[-2] == "tests" and path.name == "test_repo_hygiene.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in self.TOKEN_PATTERNS:
                self.assertIsNone(re.search(pattern, text), f"{path.relative_to(ROOT)} matches {pattern}")

    def test_no_user_data_or_artifacts_in_the_tree(self):
        found = [str(p.relative_to(ROOT)) for p in files_that_would_be_committed()
                 if is_runtime_file(p.relative_to(ROOT))]
        self.assertEqual(found, [], "runtime files in the tree: delete them (they are user data) and keep them in .gitignore")

    def test_runtime_file_detector_knows_every_store(self):
        for name in ("tm.sqlite", "tm.sqlite-wal", "tm.sqlite-shm", "study_log.json", "corrections.json",
                     "tm.sqlite.corrupt", "config.json.bak1", "app.log.1", "backups/x.zip", "packs/p.cutpack.json",
                     "offline_models/en-vi/model.bin"):
            self.assertTrue(is_runtime_file(Path(name)), name)
        for name in ("database.json", "starter_packs/starter-git-vscode.cutpack.json", "data/uict/uict_draft.jsonl",
                     "study/example_data/x.json", "docs/benchmark_results.json"):
            self.assertFalse(is_runtime_file(Path(name)), name)

    def test_assets_are_real_images(self):
        """A 1x4 px 'screenshot' once shipped in assets/; every PNG must be a plausible image."""
        for path in (ROOT / "assets").rglob("*.png"):
            size = png_size(path)
            self.assertIsNotNone(size, f"{path.name} is not a PNG")
            self.assertGreaterEqual(min(size), 16, f"{path.name} is {size[0]}x{size[1]} px")
            self.assertNotRegex(path.name, r"^Screenshot \d{4}-", f"{path.name}: rename it or delete it")

    def test_gitignore_covers_user_data_and_build_output(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
        for entry in ("config.json", "history.json", "session.lock", "dist/", "build/", ".env", "__pycache__/"):
            self.assertIn(entry, ignore)
        def covered(entry: str) -> bool:
            return entry in ignore or any(fnmatch.fnmatch(entry, tok) for tok in ignore if not tok.startswith(("#", "!")))

        for name in sorted(RUNTIME_NAMES):
            self.assertTrue(covered(name), f".gitignore does not cover the runtime file {name}")
        for pattern in RUNTIME_PATTERNS:
            self.assertTrue(covered(pattern), f".gitignore does not cover the pattern {pattern}")
        for folder in sorted(RUNTIME_DIRS):
            self.assertIn(f"/{folder}/", ignore, f".gitignore does not cover the data folder {folder}/")

    def test_no_crlf_line_endings(self):
        crlf = [str(p.relative_to(ROOT)) for p in project_files(".py", ".md", ".sql", ".txt", ".yml", ".spec")
                if b"\r\n" in p.read_bytes()]
        self.assertEqual(crlf, [])

    def test_requirements_have_no_duplicates_and_are_bounded(self):
        for name in ("requirements.txt", "requirements-dev.txt"):
            lines = [ln.strip() for ln in (ROOT / name).read_text(encoding="utf-8").splitlines()
                     if ln.strip() and not ln.startswith(("#", "-r"))]
            names = [re.split(r"[<>=!~]", ln)[0].lower() for ln in lines]
            self.assertEqual(len(names), len(set(names)), name)
            for ln in lines:
                self.assertIn("<", ln, f"{name}: {ln} has no upper bound")
        runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertIn("rapidfuzz", runtime)                       # build.spec imports it explicitly
        self.assertIn("pyinstaller", (ROOT / "requirements-dev.txt").read_text(encoding="utf-8").lower())


class DocumentationTruthTests(unittest.TestCase):
    """The privacy page must list exactly what the code can send."""

    def test_privacy_doc_lists_every_field_and_enum_value(self):
        from core import telemetry
        doc = (ROOT / "docs" / "PRIVACY_AND_TELEMETRY.md").read_text(encoding="utf-8")
        for table, fields in telemetry._FIELDS.items():
            self.assertIn(f"`{table}`", doc)
            for field in fields:
                self.assertIn(f"`{field}`", doc, field)
        for values in telemetry._ENUMS.values():
            for value in values:
                self.assertIn(f"`{value}`", doc, value)

    def test_readme_has_no_hardcoded_exact_test_count(self):
        readme = (ROOT / "DESCRIPTION.md").read_text(encoding="utf-8")
        self.assertNotRegex(readme, r"\b(27[0-9]|28[0-9]|3[0-4][0-9]) (unit )?tests\b")

    def test_readme_documents_every_hotkey_setting(self):
        readme = (ROOT / "DESCRIPTION.md").read_text(encoding="utf-8")
        for key in ("hotkey", "retranslate_hotkey", "clipboard_hotkey", "save_history", "telemetry_enabled"):
            self.assertIn(f"`{key}`", readme)

    def test_file_tree_in_readme_matches_the_repository(self):
        readme = (ROOT / "DESCRIPTION.md").read_text(encoding="utf-8")
        for path in list((ROOT / "core").glob("*.py")) + list((ROOT / "ui").glob("*.py")):
            if path.name != "__init__.py":
                self.assertIn(path.name, readme, path.name)
        for path in (ROOT / "scripts").glob("*.py"):
            self.assertIn(path.name, readme, path.name)


class DocumentLinkTests(unittest.TestCase):
    def test_relative_markdown_links_and_referenced_docs_exist(self):
        link = re.compile(r"\]\((?!https?:|mailto:|#)([^)#\s]+)")
        mentioned = re.compile(r"`((?:docs|data|study|scripts|experiments)/[A-Za-z0-9_./-]+\.(?:md|json|py|jsonl))`")
        broken = []
        for path in project_files(".md"):
            text = path.read_text(encoding="utf-8")
            for target in link.findall(text):
                if not (path.parent / target).exists():
                    broken.append(f"{path.relative_to(ROOT)} -> {target}")
            if path.name in ("QUESTIONS.md", "SCREENSHOT_PROTOCOL.md", "README.md"):
                for target in mentioned.findall(text):
                    if "<" not in target and "*" not in target and not (ROOT / target).exists():
                        broken.append(f"{path.relative_to(ROOT)} mentions {target}")
        self.assertEqual(broken, [])


class CodeHygieneTests(unittest.TestCase):
    def test_no_debug_prints_or_todo_markers_in_the_app(self):
        for path in list((ROOT / "core").rglob("*.py")) + list((ROOT / "ui").glob("*.py")) + [ROOT / "config.py"]:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            prints = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
                      and isinstance(n.func, ast.Name) and n.func.id == "print"]
            self.assertEqual(prints, [], f"{path.name}: print() at {prints}")
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"\b(TODO|FIXME|XXX|HACK)\b", path.name)

    def test_no_process_internal_markers_in_public_code(self):
        for path in project_files(".py", ".md"):
            if path.name == "test_repo_hygiene.py":
                continue
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"(?i)\bbatch \d/\d\b", str(path))

    def test_widgets_do_not_hard_code_theme_colours(self):
        """Colours live in ui/styles.py (both themes). The snipper's dim overlay is theme independent."""
        for path in (ROOT / "ui").glob("*.py"):
            if path.name in ("styles.py", "snipper.py"):
                continue
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"#[0-9a-fA-F]{6}\b", path.name)

    def test_core_never_imports_qt(self):
        for path in (ROOT / "core").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                for name in names:
                    self.assertFalse(name.startswith(("PyQt5", "PyQt6", "PySide")), f"{path.name}: {name}")


class QtContractTests(unittest.TestCase):
    """Threading/telemetry rules for GUI code, checked statically because CI has no display."""

    # Methods that do not exist on Qt classes but are easy to assume (the v2.3.0 crash was
    # QComboBox.setCurrentData). Cheap guard; the real check is the offscreen tests in tests/ui.
    NON_EXISTENT_QT_METHODS = {"setCurrentData": "use setCurrentIndex(findData(value))",
                               "currentUserData": "use currentData()"}

    def test_clicked_signals_never_feed_emit_directly(self):
        """``clicked`` passes a ``checked`` bool; ``emit`` of a typed signal would receive it."""
        for path in list((ROOT / "ui").glob("*.py")) + [ROOT / "main.py"]:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "connect"
                        and node.args and isinstance(node.args[0], ast.Attribute) and node.args[0].attr == "emit"
                        and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "clicked"):
                    self.fail(f"{path.name}:{node.lineno} clicked.connect(...emit) passes the checked bool")

    def test_no_calls_to_qt_methods_that_do_not_exist(self):
        for path in list((ROOT / "ui").glob("*.py")) + [ROOT / "main.py"]:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, self.NON_EXISTENT_QT_METHODS,
                                     f"{path.name}:{node.lineno} {node.func.attr}() does not exist in Qt")

    def test_feature_events_only_carry_a_short_detail_token(self):
        tree = ast.parse((ROOT / "ui" / "overlay.py").read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == "_emit_feature"]
        self.assertGreaterEqual(len(calls), 4)
        for call in calls:
            self.assertEqual({k.arg for k in call.keywords} - {"detail"}, set(), ast.dump(call)[:80])

    def test_worker_signals_are_created_without_a_qt_parent(self):
        tree = ast.parse((ROOT / "ui" / "overlay.py").read_text(encoding="utf-8"))
        ctor = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id == "WorkerSignals"]
        self.assertEqual(len(ctor), 1)
        self.assertEqual(ctor[0].args, [])
        self.assertEqual(ctor[0].keywords, [])

    def test_hotkey_callbacks_only_emit_signals(self):
        """keyboard calls back on its hook thread; touching widgets there is a Qt violation."""
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        body = source[source.index("def _hotkey_actions"):source.index("def unregister_hotkey")]
        for signal in ("snip_requested.emit", "retranslate_requested.emit", "clipboard_requested.emit"):
            self.assertIn(signal, body)
        self.assertNotIn("self.do_retranslate,", body)
        self.assertNotIn("self.do_translate_clipboard)", body)

    def test_rescan_keeps_the_popup_out_of_the_grab_without_a_fixed_sleep(self):
        """v2.4: hide (or exclude from capture) -> wait until really hidden -> DwmFlush -> grab."""
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        body = source[source.index("def do_rescan"):source.index("def do_translate_clipboard")]
        self.assertLess(body.index("exclude_from_capture(overlay, True)"), body.index("capture_rect(rect)"))
        self.assertLess(body.index("overlay.hide()"), body.index("capture_rect(rect)"))
        self.assertLess(body.index("_wait_until_hidden(overlay)"), body.index("capture_rect(rect)"))
        self.assertNotIn("singleShot(120", source)
        wait = source[source.index("def _wait_until_hidden"):source.index("def do_rescan")]
        self.assertIn("dwm_flush()", wait)

    def test_error_hook_never_sends_the_exception_message(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        hook = re.sub(r"#.*", "", source[source.index("def _install_excepthooks"):source.index("def open_settings")])
        self.assertIn("exception_payload(", hook)
        self.assertNotIn("str(exc_value)", hook)
        self.assertNotIn("format_exception", hook)

    def test_check_command_redacts_identifiers(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("redacted(config.values)", source)
        self.assertNotIn("{config.values}", source)

    def test_tts_never_builds_a_shell_command_from_text(self):
        tree = ast.parse((ROOT / "ui" / "tts.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "shell":
                        self.assertIsInstance(kw.value, ast.Constant)
                        self.assertIs(kw.value.value, False)                       # never shell=True
                self.assertNotIn(ast.unparse(node.func), ("os.system", "os.popen", "subprocess.call",
                                                           "subprocess.run", "subprocess.check_output"))
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                self.assertFalse([n for n in names if n.startswith("PyQt")], "ui/tts.py must stay Qt-free")
        source = (ROOT / "ui" / "tts.py").read_text(encoding="utf-8")
        self.assertNotIn('"-Command"', source)                  # only -EncodedCommand of a constant script

    def test_tts_telemetry_only_carries_source_or_target(self):
        tree = ast.parse((ROOT / "ui" / "overlay.py").read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == "_emit_feature" and n.args and ast.unparse(n.args[0]) == "'tts_play'"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(ast.unparse(calls[0].keywords[0].value), "kind")      # a label, never the text
        from core import telemetry
        self.assertIn("tts_play", telemetry._ENUMS["feature"])
        self.assertEqual(telemetry.sanitize_payload("feature_events", {"feature": "tts_play", "detail": "source"}),
                         {"feature": "tts_play", "detail": "source"})
        self.assertEqual(telemetry.sanitize_payload("feature_events", {"feature": "tts_play", "detail": "Hello world"}),
                         {"feature": "tts_play"})

    def test_speech_engine_is_shared_and_stopped_on_exit(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertEqual(main.count("SpeechEngine("), 1)                     # one instance for every capture
        shutdown = main[main.index("def shutdown"):]
        self.assertLess(shutdown.index("speech.stop"), shutdown.index("waitForDone"))
        overlay = (ROOT / "ui" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn("speak_requested.connect(self.on_speak)", overlay)
        self.assertIn("def closeEvent", overlay)

    def test_uncaught_exceptions_are_logged_to_the_local_log(self):
        """Without this a failing button handler in the windowed .exe fails silently."""
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        hook = main[main.index("def _install_excepthooks"):main.index("def open_settings")]
        self.assertIn("log.critical(", hook)


class ReleaseZipTests(unittest.TestCase):
    def test_release_zip_uses_forward_slashes_and_leaves_out_junk(self):
        module = load_script("make_release_zip")
        with tempfile.TemporaryDirectory() as d:
            out = module.build_zip(Path(d) / "release.zip")
            self.assertEqual(module.verify_zip(out), [])
            with zipfile.ZipFile(out) as zf:
                names = zf.namelist()
        self.assertTrue(all("\\" not in n for n in names))
        self.assertTrue(all(n.startswith("contextual-ui-translator/") for n in names))
        self.assertIn("contextual-ui-translator/core/telemetry.py", names)
        self.assertIn("contextual-ui-translator/supabase/schema.sql", names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".pyc", ".log"))])

    def test_verify_zip_flags_backslashes_and_user_data(self):
        module = load_script("make_release_zip")
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                bad_entry = zipfile.ZipInfo("core/telemetry.py")
                bad_entry.filename = "core\\telemetry.py"
                zf.writestr(bad_entry, "x")
                zf.writestr("proj/config.json", "{}")
            problems = module.verify_zip(bad)
        self.assertEqual(len(problems), 2)


if __name__ == "__main__":
    unittest.main()
