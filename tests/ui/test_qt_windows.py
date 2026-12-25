"""Settings, history, glossary and the first-run guide: what the redesigned windows let the user do."""
import re

import pytest
from PyQt5.QtWidgets import QAbstractButton, QApplication, QLabel, QMessageBox

from config import HOTKEY_KEYS, THEME_NAMES
from core import i18n
from core.history import HistoryStore
from tests.ui.test_qt_v3 import manager
from ui.form_kit import theme_of
from ui.glossary_dialog import COL_CTX, COL_ID, COL_SRC, GlossaryEntryEditor
from ui.history_window import HistoryWindow
from ui.onboarding import OnboardingWizard
from ui.settings_dialog import SettingsDialog
from ui.styles import PICTURES_DIR, windows_qss


@pytest.fixture
def vietnamese():
    i18n.set_language("vi")
    yield
    i18n.set_language("en")


# ------------------------------------------------------------------------------------ settings
def settings(qtbot, config, **kw):
    dialog = SettingsDialog(config, ["eng", "vie"], **kw)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_settings_search_keeps_only_the_pages_and_rows_that_match(qtbot, config):
    dialog = settings(qtbot, config)
    everything = dialog.nav.count()
    dialog.search.edit.setText("tesseract")
    shown = [i for i in range(everything) if not dialog.nav.item(i).isHidden()]
    assert 0 < len(shown) < everything and dialog.nav.currentRow() in shown
    assert dialog.tess_row.isVisible()
    dialog.search.edit.clear()
    assert all(not dialog.nav.item(i).isHidden() for i in range(everything))


def test_settings_search_works_without_vietnamese_accents(qtbot, config, vietnamese):
    dialog = settings(qtbot, config)
    dialog.search.edit.setText("lich su")
    assert any(not dialog.nav.item(i).isHidden() for i in range(dialog.nav.count()))
    dialog.search.edit.setText("zzzz")
    assert all(dialog.nav.item(i).isHidden() for i in range(dialog.nav.count()))


@pytest.mark.parametrize("theme", THEME_NAMES)
def test_theme_pictures_preview_and_are_saved(qtbot, config, theme):
    dialog = settings(qtbot, config)
    dialog.theme_picker.select(theme)
    assert theme_of(dialog.nav) == theme and dialog.values()["theme"] == theme


def test_the_tick_of_the_check_boxes_exists():
    for name in re.findall(r'url\("([^"]+)"\)', windows_qss()):
        assert name.startswith(PICTURES_DIR.as_posix()) and (PICTURES_DIR / name.rsplit("/", 1)[1]).is_file()


# ------------------------------------------------------------------------------------- history
@pytest.fixture
def history(qtbot, services, tmp_path):
    services.history = HistoryStore(tmp_path / "window_history.json", 20)
    for raw, translated, app in (("Save", "Lưu", "Word"), ("Open", "Mở", "Chrome"), ("Close", "Đóng", "Chrome")):
        services.history.add("Vietnamese", [{"raw": raw, "translated": translated, "pinyin": "", "source": "Google"}], app)
    services.config.update(save_history=True)
    window = HistoryWindow(services)
    qtbot.addWidget(window)
    window.show()
    return window


def test_history_shows_the_newest_capture_first(history):
    assert history.current_entry().lines[0].source == "Close"
    assert len(history.cards()) == 1 and history.off_notice.isHidden()


def test_delete_one_capture_and_undo(history, services):
    history.delete_current()
    assert [r["items"][0]["raw"] for r in services.history.load()].count("Close") == 0
    assert history.undo_btn.isVisible() and history.current_entry().lines[0].source == "Open"
    history.undo()
    assert len(services.history.load()) == 3 and history.undo_btn.isHidden()


def test_closing_the_history_forgets_what_was_deleted(history, services):
    history.delete_current()
    history.close()
    history.show()
    history.undo()
    assert len(services.history.load()) == 2


def test_clear_asks_first(history, services, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
    history.clear_all()
    assert len(services.history.load()) == 3
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    history.clear_all()
    assert services.history.load() == [] and history.empty.isVisible() and not history.clear_btn.isEnabled()


def test_history_search_empty_state_and_off_notice(history, services):
    history.search.edit.setText("dong")
    history.refresh()
    assert history.current_entry().lines[0].source == "Close"
    history.search.edit.setText("nothing like this")
    history.refresh()
    assert history.empty.isVisible() and history.body.isHidden()
    services.config.update(save_history=False)
    history.refresh()
    assert history.off_notice.isVisible()


def test_a_line_of_the_history_can_be_saved_to_the_glossary(history, services):
    before = len(services.glossary)
    card = history.cards()[0]
    card.save_requested.emit(None)
    assert len(services.glossary) == before + 1


def test_a_new_capture_does_not_replace_what_is_being_read(history, services):
    card = history.cards()[0]
    services.history.add("Vietnamese", [{"raw": "New", "translated": "Mới", "pinyin": "", "source": "Google"}], "Word")
    history._refresh_if_changed()
    assert history.current_entry().lines[0].source == "Close" and history.cards()[0] is card


def test_copy_all_and_theme_change(history):
    history.copy_all()
    assert "Đóng" in QApplication.clipboard().text()
    history.apply_theme("studio_dark")
    assert theme_of(history.list) == "studio_dark"


# ------------------------------------------------------------------------------------ glossary
def test_columns_can_be_chosen_and_the_texts_always_stay(qtbot, glossary, config):
    window = manager(qtbot, glossary, config)
    assert window.table.isColumnHidden(COL_ID)
    actions = window.build_column_menu().actions()
    assert not actions[COL_SRC].isEnabled()
    actions[COL_ID].setChecked(True)
    assert not window.table.isColumnHidden(COL_ID)


def test_reset_filters_shows_everything_again(qtbot, glossary, config):
    glossary.save_translation("Open", "en", "vi", "Mở", context="ide")
    window = manager(qtbot, glossary, config)
    assert window.clear_filters_btn.isHidden()
    window.search_edit.setText("zzz")
    window._refresh()
    assert window.table.rowCount() == 0 and not window.clear_filters_btn.isHidden()
    window.clear_filters()
    assert window.table.rowCount() == 1 and window.clear_filters_btn.isHidden()


def test_the_editor_takes_the_theme_of_its_window(qtbot, glossary, config):
    config.update(theme="studio_dark")
    window = manager(qtbot, glossary, config)
    editor = GlossaryEntryEditor(glossary, None, window)
    qtbot.addWidget(editor)
    assert theme_of(editor) == "studio_dark"


def test_glossary_contexts_and_headers_are_translated(qtbot, glossary, config, vietnamese):
    glossary.save_translation("Abstract", "en", "vi", "Tóm tắt", context="academic")
    window = manager(qtbot, glossary, config)
    assert window.table.item(0, COL_CTX).text() == "Học thuật"
    assert window.table.horizontalHeaderItem(COL_SRC).text() == "Văn bản gốc"


# ---------------------------------------------------------------------------------- first run
def wizard(qtbot, config, **kw):
    wiz = OnboardingWizard(config, None, "", [], **kw)
    qtbot.addWidget(wiz)
    wiz.show()
    return wiz


@pytest.mark.parametrize("key", [key for key, _label in HOTKEY_KEYS if key != "hotkey"])
def test_first_run_refuses_a_key_that_is_taken(qtbot, config, key):
    wiz = wizard(qtbot, config)
    wiz.next_btn.click()
    good = wiz.hotkey.combo()
    wiz.hotkey.set_combo(config.get(key))
    assert not wiz.next_btn.isEnabled() and wiz.conflict.text() and "hotkey" not in wiz.values()
    wiz.hotkey.set_combo(good)
    assert wiz.next_btn.isEnabled() and not wiz.conflict.text()


def test_first_run_says_why_an_empty_key_blocks(qtbot, config):
    wiz = wizard(qtbot, config)
    wiz.next_btn.click()
    wiz.hotkey.set_combo("")
    assert not wiz.next_btn.isEnabled() and wiz.conflict.text()


def test_look_again_finds_a_tesseract_installed_meanwhile(qtbot, config):
    answers = [(None, "", []), ("C:/t/tesseract.exe", "5.3", ["eng", "vie"])]
    wiz = wizard(qtbot, config, probe=lambda _path: answers.pop(0))
    wiz.look_again()
    assert not wiz.page_btn.isHidden()
    wiz.look_again()
    assert wiz.page_btn.isHidden() and "5.3" in wiz.tess_detail.text()
    assert "tesseract_path" not in wiz.values()


def test_only_a_chosen_file_that_works_is_stored(qtbot, config, monkeypatch):
    from ui import onboarding
    good = "C:/t/tesseract.exe"
    wiz = wizard(qtbot, config, probe=lambda path: (good, "5.3", ["eng"]) if path == good else (None, "", []))
    for path, stored in (("C:/t/other.exe", None), (good, good)):
        monkeypatch.setattr(onboarding.QFileDialog, "getOpenFileName", staticmethod(lambda *a, p=path: (p, "")))
        wiz.pick_tesseract()
        assert wiz.values().get("tesseract_path") == stored


# ----------------------------------------------------------------- study window, glossary tools
def test_the_study_window_is_dark_in_a_dark_theme_and_follows_a_change(qtbot, glossary, config):
    from ui.study_window import StudyWindow
    glossary.save_translation("Open", "en", "vi", "Mở")
    config.update(theme="studio_dark")
    window = StudyWindow(glossary, config)
    qtbot.addWidget(window)
    window.show()
    assert window.grab().toImage().pixelColor(3, 3).lightness() < 80
    window.apply_theme("academic_light")
    assert window.grab().toImage().pixelColor(3, 3).lightness() > 200 and window.daily.theme == "academic_light"


def glossary_tools(qtbot):
    from core.glossary_tools import ImportRow
    from ui.tools_dialogs import BulkEditDialog, DuplicatesDialog, FindReplaceDialog, ImportPreviewDialog
    pair = {"a": {"source_lang": "en", "translations": {"en": "Undo", "vi": "Hoàn tác"}},
            "b": {"source_lang": "en", "translations": {"en": "Undo", "vi": "Hủy bước"}}}
    rows = [ImportRow(line=1, source="Undo", source_lang="en", target="Hoàn tác", target_lang="vi", status="new")]
    dialogs = [DuplicatesDialog(pair, "studio_dark"), BulkEditDialog(2, "studio_dark"),
               FindReplaceDialog(pair, "studio_dark"), ImportPreviewDialog(rows, "studio_dark")]
    for dialog in dialogs:
        qtbot.addWidget(dialog)
    return dialogs


# ------------------------------------------------------------------------------------ language
ENGLISH_LEFTOVERS = re.compile(r"\b(the|this|never|add|edit|delete|search|copy|settings|hotkey|translation|save|merge|entries|conflict|import|close|cancel|apply)\b", re.I)


def test_no_english_sentence_is_left_in_the_vietnamese_windows(qtbot, config, glossary, history, vietnamese):
    windows = [settings(qtbot, config), manager(qtbot, glossary, config), wizard(qtbot, config), HistoryWindow(history.services),
               *glossary_tools(qtbot)]
    qtbot.addWidget(windows[3])
    left = {widget.text() for window in windows for kind in (QLabel, QAbstractButton) for widget in window.findChildren(kind)
            if ENGLISH_LEFTOVERS.search(widget.text()) and widget.text() not in {"Save", "Open", "Close"}}
    assert not left
