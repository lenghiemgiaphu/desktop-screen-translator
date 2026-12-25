"""The Vietnamese UI is complete: same keys, same placeholders, no untranslated strings, no hard-coded user-facing literals."""
import ast
import re
import unittest
from pathlib import Path

from core import i18n

ROOT = Path(__file__).resolve().parent.parent
# Identical in English and Vietnamese on purpose (acronyms and a label the whole Vietnamese UI also writes in English).
SAME_ON_PURPOSE = {"ctx.col_ocr", "set.ocr", "gl.pinyin", "ok"}
# Literals that stay in the source on purpose: product / vendor names, config-syntax examples, key names, the product name in titles.
ALLOWED_LITERALS = {"Anthropic", "OpenAI-compatible", "tag1, tag2", "acrobat.exe = academic\nwinword.exe = office",
                    "medical = Medical, 12, 8     (name = Label, boost, penalty)",
                    "{} \u2013 Contextual UI Screen Translator", "{}  (Space)", "{}  (Enter)"}
CALLS = {"QPushButton", "QLabel", "QCheckBox", "QRadioButton", "QGroupBox", "QToolButton", "QAction"}
METHODS = {"setText", "setToolTip", "setWindowTitle", "setPlaceholderText", "setTitle", "setStatusTip", "addItem", "addRow",
           "setAccessibleName", "setAccessibleDescription", "addAction", "setLabelText", "addTab", "notify"}
BOX = {"information", "warning", "question", "critical"}


def placeholders(text: str):
    return set(re.findall(r"\{(\w*)\}", text))


def literal_text(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def hardcoded_literals(path: Path):
    out = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
        if name in CALLS:
            args = node.args[:1]
        elif name in BOX and isinstance(f, ast.Attribute) and getattr(f.value, "id", "") == "QMessageBox":
            args = node.args[1:3]
        elif name in METHODS:
            args = node.args[1:2] if name == "addTab" else node.args[:1]
        else:
            continue
        for a in args:
            text = literal_text(a)
            if text is not None and re.search(r"[A-Za-z]{2,}", text) and text not in ALLOWED_LITERALS:
                out.append((path.name, a.lineno, text))
    return out


class CatalogueTests(unittest.TestCase):
    def test_english_and_vietnamese_have_exactly_the_same_keys(self):
        self.assertEqual(sorted(set(i18n.EN) ^ set(i18n.VI)), [])

    def test_placeholders_match_between_languages(self):
        bad = [k for k in i18n.EN if placeholders(i18n.EN[k]) != placeholders(i18n.VI[k])]
        self.assertEqual(bad, [])

    def test_no_empty_strings(self):
        self.assertEqual([k for k, v in {**i18n.EN, **{"vi:" + k: v for k, v in i18n.VI.items()}}.items() if not str(v).strip()], [])

    def test_vietnamese_is_translated_except_the_listed_acronyms(self):
        same = {k for k in i18n.EN if i18n.EN[k] == i18n.VI[k]}
        self.assertEqual(same - SAME_ON_PURPOSE, set(), "untranslated Vietnamese strings (add a translation or list it with a reason)")

    def test_every_tr_key_used_in_the_code_exists(self):
        missing = []
        for folder in ("ui", "core"):
            for path in (ROOT / folder).glob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                            and isinstance(node.args[0].value, str):
                        f = node.func
                        if (isinstance(f, ast.Name) and f.id == "tr") or (isinstance(f, ast.Attribute) and f.attr == "tr"
                                                                          and getattr(f.value, "id", "") in ("i18n", "self")):
                            if node.args[0].value not in i18n.EN:
                                missing.append(f"{path.name}:{node.lineno} {node.args[0].value}")
        self.assertEqual(missing, [])

    def test_translating_with_values_never_leaves_a_placeholder(self):
        for lang in ("en", "vi"):
            i18n.set_language(lang)
            try:
                for key, text in i18n.CATALOGS[lang].items():
                    values = {name: "X" for name in placeholders(text) if name.isidentifier()}   # "{0}" in a quoted example is text
                    if values:
                        self.assertNotRegex(i18n.tr(key, **values), r"\{\w+\}", key)
            finally:
                i18n.set_language("en")


class TrSignatureTests(unittest.TestCase):
    def test_a_placeholder_named_key_does_not_collide_with_the_key_argument(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("hover.hint", key="Alt"), "Hold Alt and point at text")
        i18n.set_language("vi")
        try:
            self.assertEqual(i18n.tr("hover.hint", key="Alt"), "Giữ Alt và trỏ vào chữ")
        finally:
            i18n.set_language("en")


class NoHardCodedTextTests(unittest.TestCase):
    def test_popup_toolbar_and_dialogs_have_no_user_facing_literals_left(self):
        found = []
        for path in sorted((ROOT / "ui").glob("*.py")):
            found.extend(hardcoded_literals(path))
        self.assertEqual(found, [], "move these strings into core/i18n.py (EN and VI) and use tr(...)")

    def test_the_scanner_does_see_a_hard_coded_string(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.py"
            p.write_text('b = QPushButton("Hello there")\nQMessageBox.warning(self, "Title here", "Body text")\n', encoding="utf-8")
            self.assertEqual(len(hardcoded_literals(p)), 3)


class PopupAtMinimumWidthTests(unittest.TestCase):
    """Layout in both languages at the popup's minimum width (needs PyQt5: UNVERIFIED where it was written)."""

    @classmethod
    def setUpClass(cls):
        try:
            import PyQt5.QtWidgets  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("PyQt5 not installed: layout check UNVERIFIED here")

    def test_toolbar_labels_fit_in_both_languages(self):
        import os
        import sys
        if sys.platform == "win32" and os.path.isdir(r"C:\Windows\Fonts"):
            os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        sys.path.insert(0, str(ROOT / "scripts"))
        from PyQt5.QtWidgets import QApplication, QPushButton
        import make_screenshots as ms
        from core.context_detector import AppContext
        from ui.controls import ElidedButton
        from ui.overlay import MIN_POPUP_SIZE, MultiLineOverlay
        app = QApplication.instance() or QApplication([])
        for lang in ("en", "vi"):
            i18n.set_language(lang)
            ws = ms.Workspace("academic_light")
            try:
                ctx = AppContext("chrome.exe", "Settings - Google Chrome", "browser", "Chrome (Browser)")
                overlay = MultiLineOverlay(ws.services, texts=list(ms.OVERLAY_LINES), context=ctx)
                overlay.resize(MIN_POPUP_SIZE[0], 520)
                overlay.show()
                for _ in range(3):
                    app.processEvents()
                self.assertLessEqual(overlay.width(), MIN_POPUP_SIZE[0] + 2, lang)
                for btn in overlay.findChildren(QPushButton):
                    if isinstance(btn, ElidedButton):
                        continue                                # shortened with "…" on purpose; the tooltip has it all
                    if btn.isVisible() and btn.text().strip() and btn.parent() is not None:
                        need = btn.fontMetrics().horizontalAdvance(btn.text())
                        self.assertLessEqual(need, btn.width(), f"{lang}: '{btn.text()}' is clipped ({need} > {btn.width()})")
                        self.assertLessEqual(btn.mapTo(overlay, btn.rect().topRight()).x(), overlay.width(),
                                             f"{lang}: '{btn.text()}' sticks out of the popup")
                overlay.close()
            finally:
                ws.close()
                i18n.set_language("en")


if __name__ == "__main__":
    unittest.main()
