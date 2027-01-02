"""v3.0 UI layer: key capture, palette, toast, skeleton, study window, settings, onboarding, lens, overlay v3,
manager tools. Offscreen (QT_QPA_PLATFORM=offscreen); skipped when PyQt5 / pytest-qt are missing."""
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtCore import QRect, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QPushButton  # noqa: E402

from core.command_palette import Command  # noqa: E402
from core.translator import Source, TranslationResult  # noqa: E402
from ui.styles import THEMES  # noqa: E402


# ------------------------------------------------------------------------------------- key capture
def test_key_capture_records_a_combination_and_rejects_unsafe_ones(qtbot):
    from ui.key_capture import KeyCapture
    box = KeyCapture("")
    qtbot.addWidget(box)
    seen = []
    box.combo_changed.connect(seen.append)
    QTest.keyClick(box, Qt.Key_F8, Qt.ControlModifier | Qt.ShiftModifier)
    assert box.combo() == "ctrl+shift+f8"
    QTest.keyClick(box, Qt.Key_A)                       # a bare letter would hijack typing: ignored
    assert box.combo() == "ctrl+shift+f8"
    QTest.keyClick(box, Qt.Key_F9)                      # a bare F-key is fine
    assert box.combo() == "f9"
    QTest.keyClick(box, Qt.Key_Backspace)
    assert box.combo() == ""
    assert seen[-1] == ""


def test_key_capture_conflict_property(qtbot):
    from ui.key_capture import KeyCapture
    box = KeyCapture("f8")
    qtbot.addWidget(box)
    box.set_conflict("already used")
    assert box.property("conflict") is True
    box.set_conflict("")
    assert box.property("conflict") is False


# ------------------------------------------------------------------------------------------ palette
def test_palette_filters_with_the_keyboard_and_returns_the_choice(qtbot):
    from ui.palette_dialog import CommandPalette
    cmds = [Command("rescan", "Re-scan"), Command("save", "Save results"), Command("pin", "Toggle pin")]
    dialog = CommandPalette(lambda: cmds, "academic_light", "off")
    qtbot.addWidget(dialog)
    dialog.open_centered()
    QTest.keyClicks(dialog.input, "pin")
    assert dialog._shown[0].id == "pin"
    QTest.keyClick(dialog.input, Qt.Key_Return)
    assert dialog.chosen.id == "pin"


def test_palette_escape_closes_without_a_choice(qtbot):
    from ui.palette_dialog import CommandPalette
    dialog = CommandPalette(lambda: [Command("a", "Alpha")], "studio_dark", "off")
    qtbot.addWidget(dialog)
    dialog.open_centered()
    QTest.keyClick(dialog, Qt.Key_Escape)
    assert dialog.chosen is None


# ---------------------------------------------------------------------------------- toast / skeleton
def test_toast_shows_then_hides(qtbot):
    from PyQt5.QtWidgets import QWidget
    from ui.toast import Toast
    host = QWidget()
    host.resize(300, 200)
    qtbot.addWidget(host)
    host.show()
    toast = Toast(host, effects="off")
    toast.show_message("Saved 3", ms=50)
    assert toast.isVisible() and toast.text() == "Saved 3"
    qtbot.waitUntil(lambda: not toast.isVisible(), timeout=2000)


def test_skeleton_timer_runs_only_while_visible(qtbot):
    from ui.skeleton import SkeletonCard
    card = SkeletonCard("academic_light")
    qtbot.addWidget(card)
    assert not card._timer.isActive()
    card.show()
    assert card._timer.isActive()
    card.hide()
    assert not card._timer.isActive()


@pytest.mark.parametrize("theme", list(THEMES))
def test_illustrations_paint_in_every_theme(qtbot, theme):
    from ui.illustrations import KINDS, Illustration
    for kind in KINDS:
        widget = Illustration(kind, theme)
        qtbot.addWidget(widget)
        image = widget.grab().toImage()
        assert not image.isNull()
        assert any(image.pixel(x, y) >> 24 for x in range(0, widget.width(), 6) for y in range(0, widget.height(), 6))


# ------------------------------------------------------------------------------------------ study
def seeded_glossary(glossary):
    for src, tgt, ctx in (("Open", "Mở", "global"), ("Close", "Đóng", "global"), ("Save", "Lưu", "global"),
                          ("Branch", "Nhánh", "ide"), ("Commit", "Cam kết", "ide")):
        glossary.save_translation(src, "en", "vi", tgt, context=ctx)
    return glossary


def test_study_window_is_usable_with_the_keyboard_only(qtbot, config, glossary, tmp_path):
    from ui.study_window import StudyWindow
    seeded_glossary(glossary)
    today = date(2026, 3, 1)
    win = StudyWindow(glossary, config, speech=None, data_dir=tmp_path, clock=lambda: today)
    qtbot.addWidget(win)
    win.show()
    assert win.session.remaining == 5
    first = win._current.entry_id
    QTest.keyClick(win, Qt.Key_Space)                    # reveal
    assert win._revealed and win.answer.text()
    QTest.keyClick(win, Qt.Key_3)                        # Good
    entry = glossary.get_entry(first)
    assert entry["due"] == (today + timedelta(days=1)).isoformat() and entry["reps"] == 1
    assert win.session.remaining == 4
    assert win.log.rows and win.log.rows[0]["n"] == 1


def test_study_buttons_say_when_the_card_returns(qtbot, config, glossary, tmp_path):
    from ui.study_window import StudyWindow
    glossary.save_translation("Branch", "en", "vi", "Nhánh", context="ide")
    (entry_id, _entry), = glossary.entries()
    today = date(2026, 3, 1)

    def shown():
        win = StudyWindow(glossary, config, speech=SimpleNamespace(available=True), data_dir=tmp_path, clock=lambda: today)
        qtbot.addWidget(win)
        win.show()
        assert win.domain.isVisible() and win.speak_btn.isVisible()
        win.mode_combo.setCurrentIndex(win.mode_combo.findData("translation_to_term"))
        assert not win.speak_btn.isVisible()                 # the sound of the term is the answer here
        win.reveal()
        assert win.speak_btn.isVisible()
        return [b.text().split("\n")[1] for b in win.grade_btns.values()], win.pace.isVisible()

    assert shown() == (["again today", "1 day", "1 day", "1 day"], True)
    glossary.update_entry(entry_id, due=today.isoformat(), interval=6, ease=2.5, reps=2, example="Delete the branch")
    assert shown() == (["again today", "14 days", "15 days", "16 days"], False)


def test_study_failed_card_comes_back_and_session_finishes(qtbot, config, glossary, tmp_path):
    from ui.study_window import StudyWindow
    seeded_glossary(glossary)
    win = StudyWindow(glossary, config, data_dir=tmp_path, clock=lambda: date(2026, 3, 1))
    qtbot.addWidget(win)
    win.show()
    QTest.keyClick(win, Qt.Key_Space)
    QTest.keyClick(win, Qt.Key_1)                        # Again
    assert win.session.remaining == 5                    # re-queued
    for _ in range(20):
        if win.session.finished:
            break
        QTest.keyClick(win, Qt.Key_Space)
        QTest.keyClick(win, Qt.Key_3)
    assert win.session.finished
    # 5 distinct cards, 6 answers (the failed card was asked twice): the summary counts REVIEWS
    assert win.session.total == 5 and win.session.summary.reviewed == 6
    assert win.empty.isVisible() and "6 reviews" in win.empty.text() and "83%" in win.empty.text()


def test_study_daily_limits_apply(qtbot, config, glossary, tmp_path):
    from ui.study_window import StudyWindow
    seeded_glossary(glossary)
    config.update(study_new_per_day=2)
    win = StudyWindow(glossary, config, data_dir=tmp_path, clock=lambda: date(2026, 3, 1))
    qtbot.addWidget(win)
    assert win.session.remaining == 2


def test_study_quiz_and_stats_tabs(qtbot, config, glossary, tmp_path):
    from ui.study_window import StudyWindow
    seeded_glossary(glossary)
    win = StudyWindow(glossary, config, data_dir=tmp_path, clock=lambda: date(2026, 3, 1))
    qtbot.addWidget(win)
    win.show()
    win.tabs.setCurrentIndex(1)
    assert len(win._quiz) >= 4
    q = win._quiz[0]
    QTest.keyClick(win, Qt.Key_1 + q.correct_index)
    assert win._quiz_score == 1 and win.quiz_next.isVisible()
    win.tabs.setCurrentIndex(2)
    assert win.stat_labels["cards"].text() == "5"
    assert win.forecast.values


# ---------------------------------------------------------------------------------------- settings
def test_settings_values_round_trip_and_keep_secrets_out(qtbot, config, monkeypatch):
    from core import secrets
    from ui.settings_dialog import SettingsDialog
    secrets.reset_for_tests(None)
    dialog = SettingsDialog(config, ["eng", "vie"])
    qtbot.addWidget(dialog)
    values = dialog.values()
    for key in ("theme", "hotkey", "effects", "ocr_engine", "translation_engines", "engine_settings", "sync_folder",
                "custom_domains", "app_rules", "unpinned_behavior", "telemetry_enabled"):
        assert key in values
    dialog.engine_list.setCurrentRow([dialog.engine_list.item(i).data(Qt.UserRole)
                                      for i in range(dialog.engine_list.count())].index("deepl"))
    dialog.f_key.setText("SUPERSECRETKEY123")
    dialog.f_key.textEdited.emit("SUPERSECRETKEY123")
    dialog.accept()
    assert "SUPERSECRETKEY123" not in json.dumps(dialog.values())
    assert secrets.get_secret("deepl") == "SUPERSECRETKEY123"
    secrets.reset_for_tests(None)


def test_settings_blocks_duplicate_hotkeys_and_shows_the_conflict_live(qtbot, config, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    from ui.settings_dialog import SettingsDialog
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    dialog = SettingsDialog(config, ["eng"])
    qtbot.addWidget(dialog)
    dialog.hotkey_edits["retranslate_hotkey"].set_combo(dialog.hotkey_edits["hotkey"].combo())
    assert dialog.conflict_labels["retranslate_hotkey"].text()
    dialog.accept()
    assert shown and not dialog.result()


def test_settings_engines_are_reorderable_and_enable_flags_are_saved(qtbot, config):
    from ui.settings_dialog import SettingsDialog
    dialog = SettingsDialog(config, ["eng"])
    qtbot.addWidget(dialog)
    item = dialog.engine_list.takeItem(1)
    dialog.engine_list.insertItem(0, item)
    item.setCheckState(Qt.Checked)
    engines = dialog.values()["translation_engines"]
    assert engines[0]["id"] == item.data(Qt.UserRole) and engines[0]["enabled"] is True


def test_settings_reset_section_restores_defaults(qtbot, config):
    from ui.settings_dialog import SettingsDialog
    config.update(effects="off", popup_opacity=90, compact_mode=True)
    dialog = SettingsDialog(config, ["eng"])
    qtbot.addWidget(dialog)
    assert dialog.values()["effects"] == "off"
    dialog.nav.setCurrentRow(0)
    dialog.reset_btn.click()
    v = dialog.values()
    assert (v["effects"], v["popup_opacity"], v["compact_mode"]) == ("full", 100, False)


def test_settings_custom_domain_and_rule_parsing(qtbot, config):
    from ui.settings_dialog import SettingsDialog
    dialog = SettingsDialog(config, ["eng"])
    qtbot.addWidget(dialog)
    dialog.domains_edit.setPlainText("medical = Medical, 12, 8")
    dialog.rules_edit.setPlainText("Acrobat.exe = medical")
    v = dialog.values()
    assert v["custom_domains"]["medical"] == {"label": "Medical", "boost": 12, "penalty": 8}
    assert v["app_rules"] == {"acrobat.exe": "medical"}


# ----------------------------------------------------------------------------------------- onboarding
def test_onboarding_walks_four_steps_and_never_pre_ticks_telemetry(qtbot, config):
    from ui.onboarding import OnboardingWizard
    wiz = OnboardingWizard(config, "C:/t/tesseract.exe", "5.3", ["eng", "vie"])
    qtbot.addWidget(wiz)
    assert not wiz.telemetry.isChecked()
    for _ in range(3):
        wiz.next_btn.click()
    assert wiz.stack.currentIndex() == 3
    wiz.telemetry.setChecked(True)
    wiz.next_btn.click()
    v = wiz.values()
    assert v["onboarding_done"] is True and v["telemetry_enabled"] is True and v["hotkey"]


# ---------------------------------------------------------------------------------------------- lens
def test_lens_overlay_paints_items_is_click_through_and_dismisses(qtbot):
    from PIL import Image
    from ui.lens import LensOverlay
    lens = LensOverlay()
    qtbot.addWidget(lens)
    n = lens.show_items([((10, 10, 120, 24), "Xin chào")], Image.new("RGB", (300, 100), (240, 240, 240)),
                        QRect(50, 50, 300, 100))
    assert n == 1 and lens.isVisible()
    assert lens.testAttribute(Qt.WA_TransparentForMouseEvents)
    assert lens.grab().toImage().pixelColor(15, 15).alpha() > 0
    seen = []
    lens.dismissed.connect(lambda: seen.append(1))
    QTest.keyClick(lens, Qt.Key_Escape)
    assert seen and not lens.isVisible()


# ----------------------------------------------------------------------------------------- overlay v3
def results():
    return [TranslationResult("Open", "Mở", Source.GLOSSARY, origin="glossary", clean_source="Open", clean_translated="Mở", src_lang="en"),
            TranslationResult("Close", "Đóng", Source.GOOGLE, clean_source="Close", clean_translated="Đóng", src_lang="en"),
            TranslationResult("Quit", "Thoát", Source.GOOGLE, clean_source="Quit", clean_translated="Thoát", src_lang="en")]


def make_overlay(qtbot, services):
    from ui.overlay import MultiLineOverlay
    overlay = MultiLineOverlay(services, texts=["Open", "Close", "Quit"])
    qtbot.addWidget(overlay)
    overlay.show()
    qtbot.waitUntil(lambda: not overlay.loading, timeout=3000)
    return overlay


def test_selection_scopes_save_and_export_to_the_selected_cards(qtbot, services, glossary):
    overlay = make_overlay(qtbot, services)
    cards = overlay._cards()
    assert len(cards) == 3
    overlay.on_card_clicked(cards[1], Qt.NoModifier)
    assert [c.selected for c in cards] == [False, True, False]
    overlay.on_card_clicked(cards[2], Qt.ControlModifier)
    assert len(overlay.selected_cards()) == 2
    assert "selected" in overlay.save_all_btn.text().lower()
    overlay.save_all()
    stored = {e.get("en") for _i, e in glossary.list_entries()}
    assert stored == {"Close", "Quit"}
    overlay.on_card_clicked(cards[0], Qt.ShiftModifier)          # range from the anchor (card 2)
    assert len(overlay.selected_cards()) == 3
    overlay.clear_selection()
    assert not overlay.selected_cards()


def test_compact_mode_renders_single_line_cards_and_is_remembered(qtbot, services):
    overlay = make_overlay(qtbot, services)
    overlay.set_compact(True)
    assert services.config.get("compact_mode") is True
    qtbot.waitUntil(lambda: all(c.compact for c in overlay._cards()), timeout=2000)
    card = overlay._cards()[0]
    assert card.pinyin_label is None
    assert card.trans_label.text() and card.btn_copy_trans


def test_palette_commands_and_run_command(qtbot, services):
    overlay = make_overlay(qtbot, services)
    ids = {c.id for c in overlay.palette_commands()}
    assert {"rescan", "save", "export_csv", "pin", "compact", "lens", "theme", "settings", "study"} <= ids
    got = []
    overlay.command_requested.connect(got.append)
    overlay.run_command("study")
    overlay.run_command("pin")
    assert got == ["study"] and overlay.pinned


def test_opacity_applies_only_when_unpinned(qtbot, services):
    from PyQt5.QtWidgets import QApplication
    if QApplication.platformName() == "offscreen":
        pytest.skip("Qt offscreen platform plugin ignores window opacity")
    services.config.update(popup_opacity=90, effects="full")
    overlay = make_overlay(qtbot, services)
    assert overlay.windowOpacity() == pytest.approx(0.9, abs=0.02)
    overlay.set_pinned(True)
    assert overlay.windowOpacity() == pytest.approx(1.0)

def test_glossary_hit_is_highlighted_and_error_text_is_specific(qtbot, services):
    from ui.overlay import ResultCard
    hit = results()[0]
    hit.entry_context = "ide"
    card = ResultCard.from_result(hit, "IDE", "academic_light")
    qtbot.addWidget(card)
    assert card.trans_label.property("hit") is True and "ide" in card.trans_label.toolTip()
    err = TranslationResult("Open", "", Source.ERROR, error="429", error_kind="rate_limit", retry_after=3)
    card = ResultCard.from_result(err, "", "academic_light")
    qtbot.addWidget(card)
    assert "Rate limited" in card.trans_label.text()


def test_free_height_goes_below_the_cards_not_into_them(qtbot, services):
    """A short error card used to take half of a tall window, with its text pulled apart."""
    overlay = make_overlay(qtbot, services)
    overlay.results = [TranslationResult(text, "", Source.ERROR, error="429", error_kind="rate_limit", retry_after=7)
                       for text in ("Many learners are school pupils who practise at home. Sending video to a server is a", "barrier.")]
    overlay.render_results()
    overlay.resize(700, 720)
    overlay.show()
    qtbot.waitUntil(lambda: overlay._cards()[0].height() < 400)            # laid out: a new widget is 480 px tall
    for card in overlay._cards():
        assert card.height() <= card.heightForWidth(card.width()) + 2


def test_more_menu_exists_on_successful_cards_only(qtbot):
    from ui.overlay import ResultCard
    ok = ResultCard.from_result(results()[1], "", "academic_light")
    bad = ResultCard.from_result(TranslationResult("x", "", Source.ERROR, error="boom", error_kind="network"), "", "academic_light")
    qtbot.addWidget(ok)
    qtbot.addWidget(bad)
    assert ok.more_btn is not None and bad.more_btn is None


def test_hover_actions_hide_until_hover_or_focus(qtbot):
    from ui.overlay import ResultCard
    card = ResultCard.from_result(results()[1], "", "academic_light", hover_actions=True)
    qtbot.addWidget(card)
    assert all(b.property("idle") for b in card.findChildren(QPushButton))
    card._set_actions_idle(False)
    assert not any(b.property("idle") for b in card.findChildren(QPushButton))


# ------------------------------------------------------------------------------------- manager tools
def manager(qtbot, glossary, config):
    from ui import glossary_dialog as gd
    window = gd.GlossaryManagerWindow(glossary, config, None, mode="glossary")
    qtbot.addWidget(window)
    window.show()
    return window


def test_empty_glossary_shows_the_empty_state_and_hides_the_table(qtbot, glossary, config):
    window = manager(qtbot, glossary, config)
    assert window.empty_box.isVisible() and not window.splitter.isVisible()
    glossary.save_translation("Open", "en", "vi", "Mở")
    window._refresh()
    assert window.splitter.isVisible() and not window.empty_box.isVisible()


def test_detail_panel_follows_the_selection(qtbot, glossary, config):
    glossary.save_translation("Open", "en", "vi", "Mở", context="ide")
    window = manager(qtbot, glossary, config)
    window.table.selectRow(0)
    assert window.detail.title.text() == "Open"
    assert window.detail.contexts.text() == "Programming"


def test_star_and_today_filters(qtbot, glossary, config):
    glossary.save_translation("Open", "en", "vi", "Mở")
    glossary.save_translation("Close", "en", "vi", "Đóng")
    eid = next(i for i, e in glossary.list_entries() if e["en"] == "Close")
    glossary.update_entry(eid, starred=True)
    window = manager(qtbot, glossary, config)
    assert window.table.rowCount() == 2
    window.star_chip.setChecked(True)
    assert window.table.rowCount() == 1
    window.star_chip.setChecked(False)
    window.today_chip.setChecked(True)
    assert window.table.rowCount() == 2


def test_entry_search_in_the_palette_jumps_to_the_row(qtbot, glossary, config):
    glossary.save_translation("Open", "en", "vi", "Mở")
    glossary.save_translation("Branch", "en", "vi", "Nhánh")
    window = manager(qtbot, glossary, config)
    cmds = window.entry_commands("branch")
    assert cmds and cmds[0].id.startswith("entry:")
    window._run_command(cmds[0].id)
    assert window.selected_ids() == [cmds[0].id.split(":", 1)[1]]


def test_bulk_edit_through_the_manager_is_one_undoable_step(qtbot, glossary, config, monkeypatch):
    from ui import glossary_dialog as gd
    glossary.save_translation("Open", "en", "vi", "Mở")
    glossary.save_translation("Close", "en", "vi", "Đóng")
    window = manager(qtbot, glossary, config)
    window.table.selectAll()

    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def exec_(self):
            return gd.QDialog.Accepted

        def options(self):
            return {"context": "ide", "add_tags": ["ui"], "remove_tags": [], "starred": True}
    monkeypatch.setattr(gd, "BulkEditDialog", FakeDialog)
    window.bulk_edit()
    entries = [e for _i, e in glossary.list_entries()]
    assert all(e["context"] == "ide" and e["tags"] == ["ui"] and e["starred"] for e in entries)
    window.undo()
    assert all(e.get("context") != "ide" for _i, e in glossary.list_entries())
