"""Architectural invariants of the project."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def imported_modules(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                yield node.module
            else:                                   # ``from .. import ui``
                for alias in node.names:
                    yield alias.name


def core_files():
    """Every module of ``core/``, sub-packages (``core/engines``, ``core/ocr``) included."""
    return sorted((ROOT / "core").rglob("*.py"))


class QtFreeCoreTests(unittest.TestCase):
    def test_the_scan_reaches_the_sub_packages(self):
        folders = {path.parent.name for path in core_files()}
        self.assertLessEqual({"core", "engines", "ocr"}, folders)

    def test_core_never_imports_qt(self):
        for path in core_files():
            for module in imported_modules(path):
                self.assertFalse(module.startswith(("PyQt", "PySide")), f"{path.relative_to(ROOT)} imports {module}")

    def test_config_and_theme_engine_are_qt_free(self):
        for path in (ROOT / "config.py", ROOT / "ui" / "styles.py"):
            for module in imported_modules(path):
                self.assertFalse(module.startswith("PyQt5"), f"{path.name} imports {module}")

    def test_core_does_not_depend_on_the_ui_layer(self):
        for path in core_files():
            for module in imported_modules(path):
                self.assertFalse(module == "ui" or module.startswith("ui."), f"{path.relative_to(ROOT)} imports {module}")

    def test_widgets_use_theme_tokens_not_hardcoded_colours(self):
        import re
        hex_colour = re.compile(r"#[0-9A-Fa-f]{6}\b")
        for name in ("overlay.py", "settings_dialog.py"):
            source = (ROOT / "ui" / name).read_text(encoding="utf-8")
            self.assertIsNone(hex_colour.search(source), f"ui/{name} contains a hardcoded colour")


if __name__ == "__main__":
    unittest.main()
