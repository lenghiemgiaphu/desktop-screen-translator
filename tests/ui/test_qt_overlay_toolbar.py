"""Popup toolbar (WP2), pin / z-order / resize (WP4), Re-scan (WP5), Retry (WP6)."""
import pytest

pytest.importorskip("PyQt5.QtWidgets")

from PIL import Image, ImageDraw  # noqa: E402
from PyQt5.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PyQt5.QtGui import QFocusEvent, QGuiApplication, QMouseEvent  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from core.context_detector import AppContext  # noqa: E402
from core.rescan import MODE_SMART  # noqa: E402
from core.translator import Source  # noqa: E402
from ui.overlay import MultiLineOverlay  # noqa: E402
from ui.pinnable import grip_rects, resized_rect  # noqa: E402
from ui.styles import THEMES  # noqa: E402


def make(qtbot, services, **kw):
    overlay = MultiLineOverlay(services, **kw)
    qtbot.addWidget(overlay)
    return overlay


def page(text=True):
    img = Image.new("RGB", (200, 100), "white")
    if text:
        ImageDraw.Draw(img).rectangle((10, 10, 150, 40), fill="black")
    return img


# ---------------------------------------------------------------------------- WP2: toolbar
def test_toolbar_is_one_row_and_save_is_right_aligned(qtbot, services, monkeypatch):
    overlay = make(qtbot, services, texts=["Settings", "hello world"])
    overlay.show()
    qtbot.waitExposed(overlay)
    if overlay.windowHandle() is not None and hasattr(overlay.windowHandle(), "startSystemResize"):
        monkeypatch.setattr(overlay.windowHandle(), "startSystemResize", lambda _edges: False)
    overlay.resize(445,300)
    bar = overlay.action_toolbar
    buttons = [overlay.ctx_pill, overlay.rescan_btn, overlay.save_all_btn]
    centers = [b.mapTo(bar, b.rect().center()).y() for b in buttons]
    assert max(centers) - min(centers) <= 3                              # one row
    lefts = [b.mapTo(bar, QPoint(0, 0)).x() for b in buttons]
    assert lefts == sorted(lefts)                                        # where it comes from, Re-scan, Save
    save_right = overlay.save_all_btn.mapTo(bar, QPoint(overlay.save_all_btn.width(), 0)).x()
    assert bar.width() - 16 <= save_right <= bar.width() - 10            # right edge, clear of the resize corner
    assert overlay.save_all_btn.objectName() == "SaveAllBtn"


@pytest.mark.parametrize("theme", list(THEMES))
def test_toolbar_fits_at_the_minimum_width_in_both_themes(qtbot, services, config, theme):
    config.update(theme=theme)
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.resize(360, 300)
    overlay.show()
    qtbot.waitExposed(overlay)
    assert overlay.width() == 360                                        # the toolbar did not force growth
    bar = overlay.action_toolbar
    assert bar.minimumSizeHint().width() <= bar.width()
    for b in (overlay.ctx_pill, overlay.rescan_btn, overlay.save_all_btn):
        right = b.mapTo(bar, QPoint(b.width(), 0)).x()
        assert 0 <= b.mapTo(bar, QPoint(0, 0)).x() and right <= bar.width()


def test_the_first_translation_starts_near_the_top(qtbot, services):
    """The point of the 4.2 layout: one header line, then the result (it used to start 199 px down)."""
    overlay = make(qtbot, services, texts=["Settings", "hello world"], context=AppContext(domain="browser"))
    overlay.show()
    qtbot.waitExposed(overlay)
    assert overlay._cards()[0].trans_label.mapTo(overlay, QPoint(0, 0)).y() <= 70
    assert not overlay.status_line.isVisible()                           # no room is kept for an empty status
    overlay.show_status("hello")
    assert overlay.status_line.isVisible()


def test_only_one_row_shows_its_buttons_and_focus_moves_it(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings", "hello world"])
    overlay.show()
    qtbot.waitExposed(overlay)
    first, second = overlay._cards()
    assert (first.active, second.active) == (True, False)
    assert second.btn_copy_trans.testAttribute(Qt.WA_TransparentForMouseEvents)       # a blank button cannot be hit by a tap
    height, width = second.height(), second.btn_copy_trans.width()
    QApplication.sendEvent(second.btn_copy_trans, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason))
    assert (first.active, second.active) == (False, True)
    assert not second.btn_copy_trans.testAttribute(Qt.WA_TransparentForMouseEvents)
    QApplication.processEvents()
    assert (second.height(), second.btn_copy_trans.width()) == (height, width)        # nothing moves under the mouse


def test_the_saved_mark_stays_visible_on_an_inactive_row(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings", "hello world"])
    first, second = overlay._cards()
    first.save_btn.click()
    second.set_active(True)
    overlay._on_card_activated(second)
    assert not first.active and first.save_btn.property("idle") is False


def test_nothing_was_lost_with_the_old_toolbar(qtbot, services):
    """Export, history, glossary, domain and the other ways to re-scan are in the header menu."""
    overlay = make(qtbot, services, texts=["Settings"])
    submenus = [a.menu() for a in overlay.menu.actions() if a.menu()]
    assert submenus == [overlay.rescan_menu, overlay.export_menu, overlay.domain_menu]
    assert [a.text() for a in overlay.rescan_menu.actions()] == [
        "Re-scan same snapshot (re-run OCR)", "Re-scan live screen", "Select a new area..."]
    assert {"History", "Glossary", "Compact view", "Open Settings"} <= {a.text() for a in overlay.menu.actions()}
    ide = next(a for a in overlay.domain_menu.actions() if a.data() == "ide")
    ide.trigger()
    assert overlay.domain_override == "ide" and ide.isChecked()
    overlay.act_history.trigger()
    assert overlay.history_mode and not overlay.history_btn.isHidden()
    overlay.history_btn.click()
    assert not overlay.history_mode


def test_language_names_follow_the_ui_language_and_english_still_works(qtbot, services, config):
    from core import i18n
    i18n.set_language("vi")
    try:
        overlay = make(qtbot, services, texts=["Settings"])
        assert overlay.lang_combo.currentText() == "Tiếng Việt"
        overlay._commit_language("Tiếng Nhật")
        assert (overlay.target_lang, config.get("last_target_lang")) == ("Japanese", "Japanese")   # stored in English
        overlay._commit_language("kor")
        assert (overlay.target_lang, overlay.lang_combo.currentText()) == ("Korean", "Tiếng Hàn")
    finally:
        i18n.set_language("en")


def test_save_twice_does_not_duplicate_and_reports_already_saved(qtbot, services, glossary):
    overlay = make(qtbot, services, texts=["Settings", "hello world"])
    first = overlay.save_all()
    assert (first.added, first.label) == (2, "Saved 2")
    assert overlay.save_all_btn.text() == "Saved 2"
    second = overlay.save_all()
    assert (second.added, second.skipped, second.label) == (0, 2, "Already saved")
    assert len(glossary) == 2


def test_save_label_shows_the_pending_count_and_resets(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings", "hello world"])
    assert overlay.save_all_btn.text() == "Save all (2)"
    overlay.save_all()
    overlay.update_save_state()                                          # what the 1.6 s timer does
    assert overlay.save_all_btn.text() == "Save"
    assert overlay.save_all_btn.isEnabled()


def test_ctrl_s_saves(qtbot, services, glossary):
    """Ctrl+S is a window shortcut. A synthetic key press only reaches a QShortcut when the OS has made the
    window ACTIVE, which the offscreen platform does not do reliably, so the wiring is tested through the
    shortcut object itself (the real key press is in docs/MANUAL_QA.md)."""
    from PyQt5.QtWidgets import QShortcut
    overlay = make(qtbot, services, texts=["hello world"])
    shortcuts = [s for s in overlay.findChildren(QShortcut) if s.key().toString() == "Ctrl+S"]
    assert len(shortcuts) == 1 and shortcuts[0].context() == Qt.WindowShortcut
    shortcuts[0].activated.emit()
    assert len(glossary) == 1


def test_save_is_disabled_while_loading_in_history_and_without_results(qtbot, services):
    services.translator.backend = lambda t, s, g: (_ for _ in ()).throw(ConnectionError("down"))
    overlay = make(qtbot, services, texts=["hello world"])
    assert not overlay.save_all_btn.isEnabled()                          # only an error card
    assert not overlay.export_menu.isEnabled()
    history = make(qtbot, services, start_in_history=True)
    assert not history.save_all_btn.isEnabled()


def test_every_successful_card_has_a_save_button_and_errors_do_not(qtbot, services, glossary):
    glossary.save_translation("Open", "en", "vi", "Mở tệp")
    overlay = make(qtbot, services, texts=["Open", "Settings", "hello world"])
    cards = overlay._cards()
    assert [c.result.source for c in cards] == [Source.GLOSSARY, Source.GLOSSARY, Source.GOOGLE]
    assert all(c.save_btn is not None for c in cards)
    assert cards[0].save_btn.accessibleName() == "Saved"                    # already in the Glossary at render time
    cards[1].save_btn.click()                                            # a Local DB card
    assert cards[1].save_btn.accessibleName() == "Saved"
    assert glossary.contains("en", "Settings", "vi", "global")


def test_export_emits_exactly_the_shown_successful_results_in_order(qtbot, services):
    calls = []

    def backend(text, source, target):
        calls.append(text)
        return "VI:" + text
    services.translator.backend = backend
    overlay = make(qtbot, services, texts=["Settings", "hello world", "good morning"])
    overlay.results[2] = type(overlay.results[2])("bad line", "", Source.ERROR, error="x")      # one failed card
    payloads = []
    overlay.export_requested.connect(payloads.append)
    overlay.export_results("csv")
    (payload,) = payloads
    assert payload["kind"] == "csv"
    assert [(r.front, r.back) for r in payload["rows"]] == [("Settings", "Cài đặt"), ("hello world", "VI:hello world")]
    assert payload["file_name"].startswith("scan_") and payload["file_name"].endswith(".csv")
    assert len(payload["records"]) == 2


def test_export_to_the_clipboard_is_a_tab_separated_table(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.export_results("clipboard")
    text = QGuiApplication.clipboard().text()
    assert text.splitlines()[0] == "Front\tBack\tPinyin\tContext_Tag"
    assert "Settings\tCài đặt" in text


def test_export_menu_has_the_four_choices(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings"])
    assert [a.text() for a in overlay.export_menu.actions()] == [
        "Anki / Quizlet CSV", "Markdown vocabulary sheet", "JSON (full fields)", "Copy all as table (tab-separated)"]


def test_glossary_entry_emits_a_signal_without_a_bool(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings"])
    with qtbot.waitSignal(overlay.glossary_requested, timeout=1000):
        overlay.act_glossary.trigger()


def test_construction_does_not_emit_pin_telemetry(qtbot, services, recording_telemetry, fake_zorder):
    overlay = make(qtbot, services, texts=["Settings"])
    assert not [e for e in recording_telemetry.events if e[1].get("feature") == "pin_toggle"]
    overlay.show()
    overlay.set_pinned(True)
    assert [e[1].get("detail") for e in recording_telemetry.events if e[1].get("feature") == "pin_toggle"] == ["on"]


def test_one_telemetry_event_per_bulk_save(qtbot, services, recording_telemetry):
    overlay = make(qtbot, services, texts=["Settings", "hello world"], context=AppContext(domain="browser"))
    overlay.save_all()
    saves = [e for e in recording_telemetry.events if e[1].get("feature") == "save_to_glossary"]
    assert len(saves) == 1 and saves[0][1] == {"feature": "save_to_glossary", "detail": "browser"}


def test_status_line_clears_itself(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show_status("hello", ms=20)
    assert overlay.status_line.text() == "hello"
    qtbot.waitUntil(lambda: overlay.status_line.text() == "", timeout=2000)


# -------------------------------------------------------------------- WP4: pin and z-order
def test_unpinned_popup_goes_behind_when_another_window_takes_focus(qtbot, services, fake_zorder, monkeypatch):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    monkeypatch.setattr(overlay, "isActiveWindow", lambda: False)
    overlay._after_deactivation()
    assert ("behind",) in fake_zorder.calls


def test_pinned_popup_never_goes_behind(qtbot, services, fake_zorder, monkeypatch):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    overlay.set_pinned(True)
    monkeypatch.setattr(overlay, "isActiveWindow", lambda: False)
    fake_zorder.calls.clear()
    overlay._after_deactivation()
    assert ("behind",) not in fake_zorder.calls
    assert ("topmost", True) in [c for c in fake_zorder.calls] or overlay.pinned


def test_pin_toggle_does_not_recreate_the_window_or_change_flags(qtbot, services, fake_zorder):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    flags, wid = overlay.windowFlags(), int(overlay.winId())
    overlay.set_pinned(True)
    overlay.set_pinned(False)
    assert overlay.windowFlags() == flags and int(overlay.winId()) == wid
    assert not (flags & Qt.WindowStaysOnTopHint)                          # z-order is done with SetWindowPos


def test_unpin_while_inactive_goes_behind_immediately(qtbot, services, fake_zorder, monkeypatch):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    overlay.set_pinned(True)
    monkeypatch.setattr(overlay, "isActiveWindow", lambda: False)
    fake_zorder.calls.clear()
    overlay.set_pinned(False)
    assert ("behind",) in fake_zorder.calls


def test_unpinned_stay_on_top_setting_is_honoured(qtbot, services, fake_zorder, config, monkeypatch):
    config.update(unpinned_behavior="ontop")
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    monkeypatch.setattr(overlay, "isActiveWindow", lambda: False)
    overlay._after_deactivation()
    assert ("behind",) not in fake_zorder.calls


def test_bring_to_front_makes_an_unpinned_popup_temporarily_topmost(qtbot, services, fake_zorder):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.bring_to_front()
    assert fake_zorder.calls and fake_zorder.calls[0] == ("topmost", True)


def test_escape_closes_only_an_unpinned_popup(qtbot, services, fake_zorder):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    overlay.set_pinned(True)
    QTest.keyClick(overlay, Qt.Key_Escape)
    assert overlay.isVisible()
    overlay.set_pinned(False)
    QTest.keyClick(overlay, Qt.Key_Escape)
    assert not overlay.isVisible()


# ---------------------------------------------------------------------- WP4: resize / persist
def test_resized_rect_logic_is_pure_and_respects_the_minimum():
    from PyQt5.QtCore import QRect
    start = QRect(100, 100, 445, 300)
    right_bottom = resized_rect(start, int(Qt.RightEdge) | int(Qt.BottomEdge), QPoint(40, 30), 360, 140)
    assert (right_bottom.width(), right_bottom.height()) == (485, 330)
    left = resized_rect(start, int(Qt.LeftEdge), QPoint(-50, 0), 360, 140)
    assert (left.left(), left.width()) == (50, 495)
    tiny = resized_rect(start, int(Qt.LeftEdge) | int(Qt.TopEdge), QPoint(900, 900), 360, 140)
    assert (tiny.width(), tiny.height()) == (360, 140)
    assert len(grip_rects(445, 300)) == 8


def test_eight_edge_zones_with_the_right_cursors(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.resize(445, 300)
    overlay.grips.layout()
    cursors = {g.edges: g.cursor().shape() for g in overlay.grips.grips}
    assert len(cursors) == 8
    assert cursors[int(Qt.LeftEdge)] == Qt.SizeHorCursor and cursors[int(Qt.TopEdge)] == Qt.SizeVerCursor
    assert cursors[int(Qt.RightEdge) | int(Qt.BottomEdge)] == Qt.SizeFDiagCursor
    assert cursors[int(Qt.RightEdge) | int(Qt.TopEdge)] == Qt.SizeBDiagCursor


def test_dragging_the_bottom_right_corner_resizes_the_popup(qtbot, services, monkeypatch):
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    if overlay.windowHandle() is not None and hasattr(overlay.windowHandle(), "startSystemResize"):
        monkeypatch.setattr(overlay.windowHandle(), "startSystemResize", lambda _edges: False)
    overlay.resize(445, 300)
    overlay.grips.layout()
    grip = next(g for g in overlay.grips.grips if g.edges == int(Qt.RightEdge) | int(Qt.BottomEdge))
    before = overlay.size()
    QTest.mousePress(grip, Qt.LeftButton, Qt.NoModifier, QPoint(3, 3))
    # QTest.mouseMove() only moves the OS cursor (QCursor.setPos) in Qt 5: it delivers no MouseMove event to the
    # widget, so the move is sent explicitly.
    target = QPoint(43, 33)
    QApplication.sendEvent(grip, QMouseEvent(QEvent.MouseMove, QPointF(target), QPointF(grip.mapToGlobal(target)),
                                             Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(grip, Qt.LeftButton, Qt.NoModifier, QPoint(43, 33))
    assert overlay.width() > before.width() and overlay.height() > before.height()
    assert overlay.width() >= 360 and overlay.height() >= 140


def test_popup_size_survives_a_restart(qtbot, services, config):
    first = make(qtbot, services, texts=["Settings"])
    first.show()
    qtbot.waitExposed(first)
    first.resize(500, 333)
    first.sized_by_user = True                       # what a press on a resize zone sets, see the next test
    first.save_geometry()
    assert config.get("popup_geometry")
    second = make(qtbot, services, texts=["Settings"])
    assert (second.width(), second.height()) == (500, 333)


def test_only_a_size_that_the_user_dragged_is_remembered(qtbot, services, config):
    """4.3.0 also stored the automatic height: after a capture of one line, every later popup had room for one line only."""
    first = make(qtbot, services, texts=["Settings"])
    first.show()
    qtbot.waitExposed(first)
    qtbot.waitUntil(lambda: bool(first.results))
    first.close()
    assert config.get("popup_geometry") == {}
    many = make(qtbot, services, texts=[f"Entry {word}" for word in "one two three four five six".split()])
    many.show()
    qtbot.waitUntil(lambda: bool(many.results))
    assert many.height() > first.height()
    QTest.mousePress(many.grips.grips[0], Qt.LeftButton)
    QTest.mouseRelease(many.grips.grips[0], Qt.LeftButton)
    assert many.sized_by_user


def test_a_popup_with_a_remembered_size_stays_on_the_screen_and_beside_the_capture(qtbot, services, config):
    screen = QApplication.primaryScreen()
    avail = screen.availableGeometry()
    config.update(popup_geometry={screen.name() or "primary": [0, 0, 380, avail.height() - 60]})
    rect = QRect(avail.right() - 200, avail.bottom() - 40, 190, 30)
    popup = make(qtbot, services, texts=["Settings"], rect=rect)
    assert popup.height() == avail.height() - 60
    assert avail.contains(popup.geometry()) and not popup.geometry().intersects(rect)


# ------------------------------------------------------------------------------ WP5: re-scan
def test_rescan_updates_the_same_window_and_keeps_its_state(qtbot, services, fake_zorder):
    overlay = make(qtbot, services, rect=None, image=page(), context=AppContext(domain="browser"))
    overlay.show()
    qtbot.waitExposed(overlay)
    overlay.set_pinned(True)
    overlay.set_domain_override("ide")
    overlay.resize(480, 360)
    geometry, lock, pinned = overlay.geometry(), overlay.domain_override, overlay.pinned
    overlay.rescan_live(page(), MODE_SMART)
    assert overlay.isVisible() and overlay.pinned == pinned
    assert (overlay.domain_override, overlay.geometry()) == (lock, geometry)
    assert overlay.status_line.text().startswith("Re-scanned")


def test_smart_rescan_falls_back_to_the_snapshot_when_the_live_grab_is_blank(qtbot, services):
    overlay = make(qtbot, services, image=page())
    assert overlay.snapshot_image is not None
    overlay.rescan_live(page(text=False), MODE_SMART)                    # the menu closed: blank page
    assert "area changed" in overlay.status_line.text()
    assert overlay.results                                               # translated from the snapshot


def test_live_grab_without_text_retries_with_the_snapshot(qtbot, services):
    overlay = make(qtbot, services, image=page())
    assert overlay.snapshot_image is not None
    answers = iter([[], ["hello world"]])

    class Ocr:
        def recognize(self, _img):
            from types import SimpleNamespace
            return SimpleNamespace(texts=next(answers), mean_conf=90.0)
    services.ocr = Ocr()
    overlay.rescan_live(page(), "live")                                  # the live OCR finds nothing ...
    assert overlay.results                                               # ... so the snapshot is read again
    assert "area changed" in overlay.status_line.text()


def test_rescan_is_disabled_without_a_capture_and_works_for_clipboard_text(qtbot, services):
    history = make(qtbot, services, start_in_history=True)
    assert not history.rescan_btn.isEnabled()
    clip = make(qtbot, services, texts=["hello world"])
    assert clip.rescan_btn.isEnabled() and "stored text" in clip.rescan_btn.toolTip()
    before = clip.job_id
    clip.request_rescan(MODE_SMART)
    assert clip.job_id == before + 1                                     # re-translated, no screen grab


def test_rescan_menu_offers_the_three_modes(qtbot, services):
    overlay = make(qtbot, services, texts=["Settings"])
    assert [a.text() for a in overlay.rescan_menu.actions()] == [
        "Re-scan same snapshot (re-run OCR)", "Re-scan live screen", "Select a new area..."]


# ----------------------------------------------------------------------- WP6: retry card
def test_retry_resends_only_the_failed_lines(qtbot, services):
    sent = []
    state = {"down": True}

    def backend(text, source, target):
        sent.append(text)
        if state["down"] and "bad" in text:
            raise ConnectionError("down")
        return "VI:" + text
    services.translator.backend = backend
    overlay = make(qtbot, services, texts=["hello world", "bad line"])
    assert [r.source for r in overlay.results] == [Source.GOOGLE, Source.ERROR]
    failed_card = overlay._cards()[1]
    assert failed_card.retry_btn is not None and overlay._cards()[0].retry_btn is None
    state["down"] = False
    sent.clear()
    failed_card.retry_btn.click()
    assert all(r.ok for r in overlay.results)
    assert sent == ["bad line"]


@pytest.mark.parametrize("name", ["Vietnamese", "Chinese (Simplified)"])
def test_the_language_box_shows_the_whole_name(qtbot, services, name):
    from ui.overlay import LanguageBox
    overlay = make(qtbot, services, texts=["Settings"])
    overlay.show()
    qtbot.waitExposed(overlay)
    overlay._commit_language(name)
    qtbot.wait(10)
    edit = overlay.lang_combo.lineEdit()
    assert edit.text() == name and edit.cursorPosition() == 0        # a name that is too long loses its end, not its start
    needed = edit.fontMetrics().horizontalAdvance(name) + LanguageBox.ARROW_AND_MARGINS
    assert overlay.lang_combo.width() == needed                      # no gap between the name and the arrow
    assert overlay.lang_combo.view().minimumWidth() > edit.fontMetrics().horizontalAdvance("Chinese (Simplified)")
    assert overlay.lang_combo.geometry().right() < overlay.pin_btn.geometry().left()


def test_an_icon_has_a_picture_for_the_scale_of_every_monitor(qtbot, monkeypatch):
    from types import SimpleNamespace
    from ui import icons
    screens = [SimpleNamespace(devicePixelRatio=lambda r=ratio: r) for ratio in (1.0, 2.0)]
    monkeypatch.setattr(icons, "QApplication", SimpleNamespace(instance=lambda: SimpleNamespace(screens=lambda: screens)))
    sizes = {size.width() for size in icons.icon("pin", "academic_light", 16).availableSizes()}
    assert sizes == {16, 32}
