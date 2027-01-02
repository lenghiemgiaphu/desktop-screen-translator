"""The five-mode bar over the frozen screenshot: it adds no step, never swallows a drag, and closes cleanly."""
import ast
from pathlib import Path

import pytest

pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtCore import QPoint, QRect, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QLabel  # noqa: E402

from core import i18n  # noqa: E402
from ui import capture_bar  # noqa: E402
from ui.snipper import SnippingWidget  # noqa: E402
from ui.styles import THEMES  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def snipper(qtbot, config, monkeypatch):
    widget = SnippingWidget(config)
    monkeypatch.setattr(widget, "_crop", lambda _rect: "image")          # the offscreen platform cannot grab a screen
    qtbot.addWidget(widget)
    widget.log = []
    widget.captured.connect(lambda _image, rect, context: widget.log.append(("captured", rect, context)))
    widget.mode_changed.connect(lambda m: widget.log.append(("changed", m)))
    widget.mode_started.connect(lambda m: widget.log.append(("started", m)))
    widget.command_picked.connect(lambda c: widget.log.append(("command", c)))
    yield widget
    widget.hide()


def drag(widget):
    start, end = QPoint(100, 300), QPoint(260, 380)
    QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, start)
    widget._end = end                                  # QTest.mouseMove only moves the cursor in Qt 5
    during = widget.bar.isVisible() if widget.bar else None
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, end)
    return during


def test_press_and_drag_works_at_once_like_before_the_bar(snipper):
    snipper.start("ctx")
    assert snipper.bar.mode == capture_bar.AREA and snipper.bar.isVisible()
    assert drag(snipper) is False                      # the bar leaves while the user drags
    assert snipper.log == [("captured", QRect(100, 300, 161, 81), "ctx")]
    assert not snipper.isVisible() and snipper._shots == []


def test_tab_and_arrows_change_the_mode_and_the_hint(snipper):
    snipper.start("ctx")
    first = snipper.hint.text()
    QTest.keyClick(snipper, Qt.Key_Tab)
    assert snipper.bar.mode == capture_bar.WATCH and snipper.hint.text() != first
    QTest.keyClick(snipper, Qt.Key_Left)
    QTest.keyClick(snipper, Qt.Key_Left)
    assert snipper.bar.mode == capture_bar.SELECTION
    assert snipper.isVisible()                         # only Enter or a click starts a mode without an area
    assert snipper.log == [("changed", "watch"), ("changed", "area"), ("changed", "area")]


def test_enter_or_a_click_starts_a_mode_without_an_area(snipper):
    snipper.start("ctx", mode=capture_bar.GUIDE)
    QTest.keyClick(snipper, Qt.Key_Return)
    assert snipper.log == [("started", "guide")] and not snipper.isVisible() and snipper._shots == []
    snipper.start("ctx")
    snipper.bar.buttons[capture_bar.SELECTION].click()
    assert snipper.log[-1] == ("started", "selection") and not snipper.isVisible()


def test_every_capture_starts_with_translate_an_area(snipper):
    snipper.start("ctx")
    snipper.bar.buttons[capture_bar.WATCH].click()
    QTest.keyClick(snipper, Qt.Key_Escape)
    assert not snipper.isVisible()
    snipper.start("ctx")
    assert snipper.bar.mode == capture_bar.AREA


def test_the_hotkey_again_goes_back_to_translate_an_area(snipper):
    snipper.start("ctx")
    snipper.bar.buttons[capture_bar.WATCH].click()
    snipper.start("ctx")
    assert snipper.bar.mode == capture_bar.AREA and snipper.log[-1] == ("changed", "area")


def test_without_the_bar_only_the_hint_is_shown(snipper):
    snipper.start("ctx", with_bar=False)
    assert snipper.bar is None and snipper.hint.isVisible()
    QTest.keyClick(snipper, Qt.Key_Tab)
    assert snipper.log == []
    drag(snipper)
    assert snipper.log[0][0] == "captured"


def keys_of(snipper):
    return [cap.text() for cap in snipper.hint.findChildren(QLabel, "KeyCap")]


def test_the_hotkey_during_a_selection_without_the_bar_brings_the_bar(snipper):
    """The guide waits for its area and the user presses F8: the next drag translates, so the screen must say so."""
    snipper.start("ctx", with_bar=False)
    assert keys_of(snipper) == ["Esc"]
    snipper.start("ctx", target_lang="Korean")
    assert snipper.bar.isVisible() and snipper.bar.mode == capture_bar.AREA and "Korean" in snipper.bar.language_btn.text()
    assert keys_of(snipper) == ["Tab", "Esc"] and snipper.log == [("changed", "area")]


def test_language_and_menu(snipper, qtbot):
    snipper.start("ctx")
    japanese = next(a for a in snipper.bar.language_menu.actions() if a.text() == "Japanese")
    with qtbot.waitSignal(snipper.language_picked) as got:
        japanese.trigger()
    assert got.args == ["Japanese"] and "Japanese" in snipper.bar.language_btn.text() and snipper.isVisible()
    snipper.bar.menu.actions()[1].trigger()
    assert snipper.log == [("command", "clipboard")] and not snipper.isVisible()


def test_every_menu_command_is_handled_by_the_controller():
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    handler = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_run_bar_command")
    keys = {k.value for d in ast.walk(handler) if isinstance(d, ast.Dict) for k in d.keys}
    assert keys == set(capture_bar.MENU_COMMANDS)


@pytest.mark.parametrize("lang", ["en", "vi"])
@pytest.mark.parametrize("theme", list(THEMES))
def test_the_bar_stays_on_its_screen(qtbot, theme, lang):
    i18n.set_language(lang)
    try:
        for screen in (QRect(0, 0, 1920, 1080), QRect(-1280, 40, 1280, 1024), QRect(1920, 0, 560, 800)):
            bar = capture_bar.CaptureBar(theme, "Chinese (Traditional)")
            qtbot.addWidget(bar)
            bar.place(screen)
            assert screen.contains(bar.geometry()), (screen, bar.geometry())
            assert all(b.accessibleName() and b.focusPolicy() == Qt.NoFocus for b in bar.buttons.values())
    finally:
        i18n.set_language("en")
