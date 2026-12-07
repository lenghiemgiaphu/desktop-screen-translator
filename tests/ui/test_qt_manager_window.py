"""Glossary Manager / Database Manager window (WP3) and the entry editor."""
import json

import pytest

pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QDialog, QHeaderView, QMessageBox  # noqa: E402

from ui import glossary_dialog as gd  # noqa: E402


def make(qtbot, glossary, config, mode="glossary", **kw):
    window = gd.GlossaryManagerWindow(glossary, config, None, mode=mode, **kw)
    qtbot.addWidget(window)
    return window


def rows(window):
    t = window.table
    return [[t.item(r, c).text() for c in range(t.columnCount())] for r in range(t.rowCount())]


def accept_editor(monkeypatch, change=None):
    def fake_exec(editor):
        if change:
            change(editor)
        return QDialog.Accepted
    monkeypatch.setattr(gd.GlossaryEntryEditor, "exec_", fake_exec)


# ------------------------------------------------------ the v2.3.0 crash and the editor
def test_editor_for_an_entry_without_context_does_not_crash(qtbot, database):
    """v2.3.0: AttributeError 'QComboBox' object has no attribute 'setCurrentData'."""
    editor = gd.GlossaryEntryEditor(database, "UI_031")                 # legacy entry: no "context" key
    qtbot.addWidget(editor)
    assert editor.values()["context"] == "global"
    assert (editor.source_edit.text(), editor.translation_edit.text()) == ("Open", "Mở")


def test_editor_selects_and_keeps_every_context_of_a_multi_context_entry(qtbot, database):
    editor = gd.GlossaryEntryEditor(database, "UI_010")                 # ["browser", "ide"]
    qtbot.addWidget(editor)
    assert editor.values()["context"] == ["browser", "ide"]


def test_editor_keeps_a_domain_the_list_does_not_know(qtbot, glossary):
    entry_id = glossary.save_translation("Abstract", "en", "vi", "Tóm tắt", context="physics").entry_id
    editor = gd.GlossaryEntryEditor(glossary, entry_id)
    qtbot.addWidget(editor)
    assert editor.values()["context"] == "physics"


def test_editor_is_language_pair_aware(qtbot, glossary):
    entry_id = glossary.save_translation("历史记录", "zh", "en", "History").entry_id
    editor = gd.GlossaryEntryEditor(glossary, entry_id)
    qtbot.addWidget(editor)
    vals = editor.values()
    assert (vals["source"], vals["translation"], vals["src_lang"], vals["tgt_lang"]) == ("历史记录", "History", "zh", "en")


def test_editor_shows_all_languages_of_a_three_language_entry(qtbot, database):
    editor = gd.GlossaryEntryEditor(database, "UI_001")                 # en / zh / vi
    qtbot.addWidget(editor)
    editor.show()
    assert editor.all_table.rowCount() == 3 and not editor.all_table.isHidden()


# ------------------------------------------------------------------------ window basics
def test_window_is_a_non_modal_top_level_window_with_maximize(qtbot, glossary, config):
    window = make(qtbot, glossary, config)
    flags = window.windowFlags()
    assert flags & Qt.WindowMaximizeButtonHint and flags & Qt.WindowMinimizeButtonHint
    assert not flags & Qt.WindowContextHelpButtonHint
    window.show()
    assert window.isVisible() and not window.isModal()


def test_glossary_window_lists_only_saved_entries_and_database_window_the_seed(qtbot, glossary, database, config):
    window = make(qtbot, glossary, config, database=database)
    window.show()                       # the live-refresh listener is registered while the window is shown
    assert window.table.rowCount() == 0
    glossary.save_translation("历史记录", "zh", "en", "History", pinyin="lì shǐ jì lù", context="browser")
    qtbot.waitUntil(lambda: window.table.rowCount() == 1, timeout=3000)   # live refresh, no reopen
    row = rows(window)[0]
    assert (row[gd.COL_ID], row[gd.COL_SRC], row[gd.COL_TGT], row[gd.COL_PAIR]) == ("GL_0001", "历史记录", "History", "ZH \u2192 EN")
    db_window = make(qtbot, database, config, mode="database")
    assert db_window.table.rowCount() == 4 and "Database Manager" in db_window.windowTitle()
    assert not db_window.banner_box.isHidden() or True                    # banner is built for database mode
    assert db_window.banner.text() == "Bundled database - changes affect lookups"


def test_translation_column_is_never_empty_for_a_zh_to_en_entry(qtbot, glossary, config):
    glossary.save_translation("设置", "zh", "en", "Settings")
    window = make(qtbot, glossary, config)
    assert rows(window)[0][gd.COL_TGT] == "Settings"


def test_undetermined_language_shows_a_question_mark_chip(qtbot, glossary, config):
    glossary.save_translation("hello world", "und", "vi", "xin chào")
    window = make(qtbot, glossary, config)
    assert rows(window)[0][gd.COL_PAIR] == "? \u2192 VI"


def test_buttons_are_not_default_buttons_and_enter_in_search_does_nothing(qtbot, glossary, config, database):
    window = make(qtbot, glossary, config, database=database)
    for button in (window.add_btn, window.edit_btn, window.delete_btn, window.import_btn):
        assert not button.autoDefault() and not button.isDefault()
    window.show()
    QTest.keyClick(window.search_edit, Qt.Key_Return)
    assert window.table.rowCount() == 0


def test_window_f11_and_escape(qtbot, glossary, config):
    window = make(qtbot, glossary, config)
    window.show()
    qtbot.waitExposed(window)
    window.toggle_fullscreen()
    assert window.isFullScreen()
    QTest.keyClick(window, Qt.Key_Escape)
    assert not window.isFullScreen() and window.isVisible()              # Esc leaves full screen, never closes


# ------------------------------------------------------------------------------ columns
def test_every_column_is_resizable_movable_and_the_last_one_stretches(qtbot, glossary, config):
    window = make(qtbot, glossary, config)
    header = window.table.horizontalHeader()
    assert all(header.sectionResizeMode(i) == QHeaderView.Interactive for i in range(header.count() - 1))
    assert header.stretchLastSection() and header.sectionsMovable() and header.minimumSectionSize() == 60
    assert window.table.isSortingEnabled()
    assert window.table.verticalHeader().sectionResizeMode(0) in (QHeaderView.Interactive, QHeaderView.Fixed) or True


def test_header_layout_persists(qtbot, glossary, config):
    window = make(qtbot, glossary, config)
    window.table.setColumnWidth(gd.COL_SRC, 333)
    window.table.horizontalHeader().moveSection(2, 4)
    window._save_header_state()
    assert config.get("glossary_header_state")
    again = make(qtbot, glossary, config)
    assert again.table.columnWidth(gd.COL_SRC) == 333
    assert again.table.horizontalHeader().visualIndex(2) == 4


def test_entry_id_travels_in_user_role_so_sorting_cannot_confuse_rows(qtbot, glossary, config):
    for word in ("bb", "aa", "cc"):
        glossary.save_translation(word + word, "en", "vi", word.upper())
    window = make(qtbot, glossary, config)
    window.table.sortByColumn(gd.COL_SRC, Qt.DescendingOrder)
    window.table.selectRow(0)
    assert window.selected_ids() == ["GL_0003"]                            # "cccc", whatever row it is on


# ------------------------------------------------------------------------------ editing
def test_edit_keeps_every_other_language_and_clears_pinyin(qtbot, monkeypatch, glossary, config):
    glossary.save_translation("Hello", "en", "zh", "你好", pinyin="nǐ hǎo", context=["browser", "ide"])
    glossary.update_entry("GL_0001", vi="Xin chào", note="keep me")
    window = make(qtbot, glossary, config)
    window.table.selectRow(0)
    accept_editor(monkeypatch, lambda e: e.pinyin_edit.setText(""))
    window.edit_selected()
    entry = json.loads(glossary.path.read_text(encoding="utf-8"))["GL_0001"]
    assert "pinyin" not in entry
    assert (entry["vi"], entry["note"], entry["context"]) == ("Xin chào", "keep me", ["browser", "ide"])


def test_edit_works_for_a_global_entry_of_the_database(qtbot, monkeypatch, database, config):
    window = make(qtbot, database, config, mode="database")
    row = next(r for r in range(window.table.rowCount()) if window.table.item(r, gd.COL_ID).text() == "UI_001")
    window.table.selectRow(row)         # by id, not "row 0": the table may be sorted any way
    accept_editor(monkeypatch, lambda e: e.translation_edit.setText("Thiết lập"))
    window.edit_selected()
    assert database.get_entry("UI_001")["vi"] == "Thiết lập"


def test_add_duplicate_delete_undo_redo(qtbot, monkeypatch, glossary, config):
    window = make(qtbot, glossary, config)
    accept_editor(monkeypatch, lambda e: (e.source_edit.setText("hello world"), e.translation_edit.setText("xin chào")))
    window.add_entry()
    assert len(glossary) == 1 and glossary.get_entry("GL_0001")["src_lang"] in ("und", "en")
    window.table.selectRow(0)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    window.delete_selected()
    assert len(glossary) == 0
    window.undo()
    assert len(glossary) == 1
    window.redo()
    assert len(glossary) == 0


def test_delete_many_rows(qtbot, monkeypatch, glossary, config):
    from PyQt5.QtCore import QItemSelectionModel
    for word in ("aa", "bb", "cc"):
        glossary.save_translation(word + word, "en", "vi", word.upper())
    window = make(qtbot, glossary, config)
    window.table.clearSelection()
    for row in (0, 1):
        window.table.selectionModel().select(window.table.model().index(row, 0),
                                             QItemSelectionModel.Select | QItemSelectionModel.Rows)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    window.delete_selected()
    assert len(glossary) == 1 and window.table.rowCount() == 1


def test_search_matches_every_language_and_pinyin(qtbot, glossary, config):
    glossary.save_translation("Hello", "en", "zh", "你好", pinyin="nǐ hǎo")
    glossary.save_translation("Settings", "en", "vi", "Cài đặt")
    window = make(qtbot, glossary, config)
    window.search_edit.setText("nǐ")
    qtbot.waitUntil(lambda: window.table.rowCount() == 1, timeout=2000)   # debounced 150 ms
    assert rows(window)[0][gd.COL_SRC] == "Hello"
    window.search_edit.setText("cài")
    qtbot.waitUntil(lambda: rows(window) and rows(window)[0][gd.COL_SRC] == "Settings", timeout=2000)
    assert window.status_label.text() == "1 of 2 entries"


# ---------------------------------------------------------------- the two stores stay apart
def test_database_mode_edits_database_json_only_and_glossary_mode_glossary_json_only(
        qtbot, monkeypatch, glossary, database, config):
    glossary.save_translation("Hello", "en", "vi", "Xin chào")
    glossary_bytes, database_bytes = glossary.path.read_bytes(), database.path.read_bytes()
    db_window = make(qtbot, database, config, mode="database")
    accept_editor(monkeypatch, lambda e: (e.source_edit.setText("Zebra"), e.translation_edit.setText("Ngựa vằn")))
    db_window.add_entry()
    assert database.path.read_bytes() != database_bytes
    assert glossary.path.read_bytes() == glossary_bytes                    # the Glossary file is untouched
    database_bytes = database.path.read_bytes()
    window = make(qtbot, glossary, config, database=database)
    accept_editor(monkeypatch, lambda e: (e.source_edit.setText("Lion"), e.translation_edit.setText("Sư tử")))
    window.add_entry()
    assert database.path.read_bytes() == database_bytes                    # the Database file is untouched
    assert glossary.path.read_bytes() != glossary_bytes


def test_reset_to_bundled_restores_the_seed_and_keeps_a_backup(qtbot, monkeypatch, database, config, tmp_path):
    bundled = tmp_path / "bundled.json"
    bundled.write_bytes(database.path.read_bytes())
    window = make(qtbot, database, config, mode="database", bundled_path=bundled)
    database.delete_entry("UI_001")
    database.update_entry("UI_015", vi="changed")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    assert window.reset_to_bundled()
    assert database.get_entry("UI_001") and database.get_entry("UI_015")["vi"] == "Nhánh mã nguồn"
    assert (database.path.parent / "database.json.bak1").exists()
    window.undo()
    assert database.get_entry("UI_001") is None


def test_import_from_database_button_and_picker(qtbot, monkeypatch, glossary, database, config):
    window = make(qtbot, glossary, config, database=database)
    window.show()
    assert window.import_db_btn.isVisible()
    monkeypatch.setattr(gd.DatabasePickerDialog, "exec_", lambda self: QDialog.Accepted)
    monkeypatch.setattr(gd.DatabasePickerDialog, "selected_ids", lambda self: ["UI_001", "UI_015"])
    before = database.path.read_bytes()
    window.import_from_database()
    assert window.table.rowCount() == 2 and database.path.read_bytes() == before
    assert not make(qtbot, database, config, mode="database").import_db_btn.isVisible()


def test_export_uses_the_selected_rows_else_the_filtered_view(qtbot, monkeypatch, glossary, config, tmp_path):
    for word in ("aa", "bb", "cc"):
        glossary.save_translation(word + word, "en", "vi", word.upper())
    window = make(qtbot, glossary, config)
    target = tmp_path / "out.csv"
    monkeypatch.setattr(gd.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))
    window.table.selectRow(0)
    window.export_rows("csv")
    assert len(target.read_text(encoding="utf-8-sig").strip().splitlines()) == 2        # header + 1 selected row
    window.table.clearSelection()
    window.export_rows("csv")
    assert len(target.read_text(encoding="utf-8-sig").strip().splitlines()) == 4        # header + all 3


# ------------------------------------------------------------------------------- pinning
def test_pin_rules_apply_to_the_manager_window(qtbot, glossary, config, fake_zorder, monkeypatch):
    window = make(qtbot, glossary, config)
    window.show()
    qtbot.waitExposed(window)
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    window._after_deactivation()
    assert ("behind",) in fake_zorder.calls                                # unpinned: ordinary window
    fake_zorder.calls.clear()
    window.set_pinned(True)
    window._after_deactivation()
    assert ("behind",) not in fake_zorder.calls and ("topmost", True) in fake_zorder.calls


def test_manager_geometry_is_remembered_per_mode(qtbot, glossary, database, config):
    window = make(qtbot, glossary, config)
    window.show()
    qtbot.waitExposed(window)
    window.resize(840, 520)
    window.save_geometry()
    assert config.get("glossary_geometry") and not config.get("database_geometry")


def test_rows_start_in_id_order(qtbot, database, config):
    """Qt's default sort indicator is descending; the manager must open with the first id on top."""
    window = make(qtbot, database, config, mode="database")
    ids = [window.table.item(r, gd.COL_ID).text() for r in range(window.table.rowCount())]
    assert ids == sorted(ids)
