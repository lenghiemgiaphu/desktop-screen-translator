"""Glossary Manager and Database Manager: one window class, two stores.

* **Glossary mode** lists ``glossary.json`` (only what was stored with Save) and offers
  *Import from Database...*.
* **Database mode** lists the bundled ``database.json``, shows a banner and offers *Reset to bundled...*.

The window is a normal, non-modal top-level window (native title bar: double-click maximises,
Windows snap layouts work, F11 = full screen) built on ``PinnableWindow``: unpinned it behaves like
any other window, pinned it stays on top. What a row shows is decided in ``core.glossary_view``;
the schema rules (which keys are languages) live in ``core.glossary``.
"""
from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PyQt5.QtCore import QByteArray, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QShortcut,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import config as cfg_mod
from config import Config
from core import exporter
from core.context_detector import DOMAIN_LABELS, GLOBAL_CONTEXT
from core.glossary import (KIND_DATABASE, KIND_GLOSSARY, UNDETERMINED, Glossary, entry_languages, entry_pair,
                           entry_pinyin, parse_contexts)
from core.glossary_view import (DEFAULT_PREFER_TARGET, VIEW_AUTO, ViewRow, available_pairs, build_rows, chip_text,
                                context_label)
from core.langguess import detect_source_lang
from core.languages import LANG_MAP, lang_codes
from core.pronunciation import pinyin_available, to_pinyin
from core.undo import UndoStack
from ui.pinnable import PinnableWindow
from ui.tools_dialogs import BulkEditDialog, DuplicatesDialog, FindReplaceDialog, ImportPreviewDialog
from datetime import date as _date

from PyQt5.QtWidgets import QSplitter, QToolButton

from core import glossary_tools
from core.command_palette import Command
from core.i18n import tr
from ui.detail_panel import DetailPanel
from ui.illustrations import Illustration
from ui.palette_dialog import CommandPalette
from ui.styles import badge_qss, components_qss, glossary_qss

log = logging.getLogger(__name__)

DEFAULT_SOURCE_LANG = "en"
DEFAULT_TARGET_LANG = DEFAULT_PREFER_TARGET
SEARCH_DEBOUNCE_MS = 150
REFRESH_POLL_MS = 1000            # fallback: external edits of the JSON file
AUTO = ""                         # editor source language "Auto-detect"

DEFAULT_PREFER_SOURCE = "en"
CONTEXT_CHOICES = (("browser", "Browser"), ("ide", "IDE"), ("design", "Design"), ("office", "Office"),
                   ("gaming", "Gaming"), ("academic", "Academic"))
COLUMNS = ("ID", "Source", "Translation", "Pair", "Pinyin", "Context", "Added", "Uses", "Starred")
COL_ID, COL_SRC, COL_TGT, COL_PAIR, COL_PINYIN, COL_CTX, COL_ADDED, COL_USES, COL_STAR = range(9)


def language_choices() -> List[tuple]:
    """``[(label, code)]`` for every language code in LANG_MAP, plus ``und`` (undetermined)."""
    seen: Dict[str, str] = {}
    for name in LANG_MAP:
        seen.setdefault(lang_codes(name)["db"], name)
    items = [(f"{name} ({code})", code) for code, name in sorted(seen.items(), key=lambda kv: kv[1])]
    items.append(("Undetermined (?)", UNDETERMINED))
    return items


def gt_code_for(db_code: str) -> str:
    for name in LANG_MAP:
        codes = lang_codes(name)
        if codes["db"] == db_code:
            return codes["gt"]
    return db_code


# ------------------------------------------------------------------- entry editor
class GlossaryEntryEditor(QDialog):
    """Modal editor for one entry (add, edit or duplicate).

    Editing preserves every other language and metadata key (``update_entry`` only touches the
    keys returned by :meth:`values`), and clearing a field really clears it.
    """

    def __init__(self, glossary: Glossary, entry_id: Optional[str] = None, parent=None,
                 prefill: Optional[str] = None):
        super().__init__(parent)
        self.glossary = glossary
        self.entry_id = entry_id
        self.src_lang, self.tgt_lang = AUTO if not entry_id else DEFAULT_SOURCE_LANG, DEFAULT_TARGET_LANG
        self._extra_langs: Dict[str, str] = {}
        self._original_context = None
        self.setWindowTitle("Edit entry" if entry_id else "Add entry")
        self.setStyleSheet(glossary_qss())
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        form = QFormLayout()
        choices = language_choices()

        self.src_combo = QComboBox()
        self.src_combo.addItem("Auto-detect", AUTO)
        self.tgt_combo = QComboBox()
        for label, code in choices:
            self.src_combo.addItem(label, code)
            if code != UNDETERMINED:
                self.tgt_combo.addItem(label, code)
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("e.g. task manager")
        self.translation_edit = QLineEdit()
        self.translation_edit.setPlaceholderText("e.g. Trình quản lý tác vụ")
        self.pinyin_edit = QLineEdit()
        self.pinyin_edit.setPlaceholderText("e.g. rèn wù guǎn lǐ qì")
        self.pinyin_btn = QPushButton("Auto")
        self.pinyin_btn.setToolTip("Fill in the Pinyin of the Chinese text")
        self.pinyin_btn.setEnabled(pinyin_available())
        self.pinyin_btn.setAutoDefault(False)
        self.pinyin_btn.clicked.connect(self._auto_pinyin)
        pin_row = QHBoxLayout()
        pin_row.addWidget(self.pinyin_edit, stretch=1)
        pin_row.addWidget(self.pinyin_btn)

        form.addRow("Source language", self.src_combo)
        form.addRow("Source", self.source_edit)
        form.addRow("Translation language", self.tgt_combo)
        form.addRow("Translation", self.translation_edit)
        form.addRow("Pinyin", pin_row)

        self.context_list = QListWidget()                # checkable domains; none checked = Global
        self.context_list.setMaximumHeight(96)
        for value, label in CONTEXT_CHOICES:
            self._add_context_item(value, label)
        form.addRow("Context", self.context_list)

        self.note_edit = QPlainTextEdit()
        self.note_edit.setMaximumHeight(52)
        form.addRow("Note", self.note_edit)
        self.star_check = QCheckBox("Starred")
        form.addRow("", self.star_check)
        self.meta_label = QLabel("")
        form.addRow("", self.meta_label)
        root.addLayout(form)

        self.all_label = QLabel("All translations")
        self.all_table = QTableWidget(0, 2)
        self.all_table.setHorizontalHeaderLabels(["Language", "Text"])
        self.all_table.horizontalHeader().setStretchLastSection(True)
        self.all_table.setMaximumHeight(110)
        self.all_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        root.addWidget(self.all_label)
        root.addWidget(self.all_table)
        self.all_label.hide()
        self.all_table.hide()

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._select_lang(self.src_combo, AUTO)
        self._select_lang(self.tgt_combo, DEFAULT_TARGET_LANG)
        source_id = entry_id or prefill
        if source_id:
            self._load_entry(source_id, duplicate=not entry_id)

    # ---------------------------------------------------------------- helpers
    def _add_context_item(self, value: str, label: str) -> QListWidgetItem:
        item = QListWidgetItem(label)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Unchecked)
        item.setData(Qt.UserRole, value)
        self.context_list.addItem(item)
        return item

    @staticmethod
    def _select_lang(combo: QComboBox, code: str) -> None:
        index = combo.findData(code)
        if index < 0:
            combo.addItem(code, code)                    # a language code the list does not know
            index = combo.findData(code)
        combo.setCurrentIndex(max(index, 0))

    def _set_contexts(self, raw) -> None:
        wanted = parse_contexts(raw)
        known = {self.context_list.item(i).data(Qt.UserRole) for i in range(self.context_list.count())}
        for value in sorted(wanted - known):             # e.g. "physics": never silently dropped
            self._add_context_item(value, DOMAIN_LABELS.get(value, value.title()))
        for i in range(self.context_list.count()):
            item = self.context_list.item(i)
            item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in wanted else Qt.Unchecked)

    def _checked_contexts(self) -> List[str]:
        return [self.context_list.item(i).data(Qt.UserRole) for i in range(self.context_list.count())
                if self.context_list.item(i).checkState() == Qt.Checked]

    def _load_entry(self, entry_id: str, duplicate: bool = False) -> None:
        entry = self.glossary.get_entry(entry_id)
        if entry is None:
            return
        src_lang, src_text, tgt_lang, tgt_text = entry_pair(entry, prefer_target=DEFAULT_TARGET_LANG)
        self.src_lang, self.tgt_lang = src_lang or DEFAULT_SOURCE_LANG, tgt_lang or DEFAULT_TARGET_LANG
        self._select_lang(self.src_combo, self.src_lang)
        self._select_lang(self.tgt_combo, self.tgt_lang)
        self.source_edit.setText(src_text)
        self.translation_edit.setText(tgt_text)
        self.pinyin_edit.setText(entry_pinyin(entry))
        self._original_context = entry.get("context")
        self._set_contexts(self._original_context)
        self.note_edit.setPlainText(str(entry.get("note", "") or ""))
        self.star_check.setChecked(entry.get("starred") is True)
        if not duplicate:
            created, updated, uses = entry.get("created", ""), entry.get("updated", ""), entry.get("uses", "")
            if created or uses != "":
                self.meta_label.setText(f"Added {created}   Updated {updated}   Used {uses}x")
        langs = entry_languages(entry)
        self._extra_langs = {k: v for k, v in langs.items() if k not in (self.src_lang, self.tgt_lang)}
        if self._extra_langs and not duplicate:          # more than two languages: show them all
            self.all_label.show()
            self.all_table.show()
            self.all_table.setRowCount(len(langs))
            for row, (code, text) in enumerate(langs.items()):
                self.all_table.setItem(row, 0, QTableWidgetItem(code))
                self.all_table.setItem(row, 1, QTableWidgetItem(text))

    def _auto_pinyin(self) -> None:
        han = self.source_edit.text() if self.src_combo.currentData() in ("zh", "zh-CN") else self.translation_edit.text()
        text = to_pinyin(han) if han else ""
        if not text:
            text = to_pinyin(self.source_edit.text()) or to_pinyin(self.translation_edit.text())
        self.pinyin_edit.setText(text or "")

    # ----------------------------------------------------------------- result
    def values(self) -> dict:
        source = self.source_edit.text().strip()
        src_lang = self.src_combo.currentData()
        if not src_lang:                                  # Auto-detect
            src_lang = detect_source_lang(source).code
        checked = self._checked_contexts()
        if not checked:
            context = GLOBAL_CONTEXT
        elif len(checked) == 1 and len(parse_contexts(self._original_context)) <= 1:
            context = checked[0]
        else:
            context = checked
        return {
            "source": source,
            "translation": self.translation_edit.text().strip(),
            "pinyin": self.pinyin_edit.text().strip(),
            "context": context,
            "src_lang": src_lang,
            "tgt_lang": self.tgt_combo.currentData(),
            "note": self.note_edit.toPlainText().strip(),
            "starred": self.star_check.isChecked(),
        }

    def accept(self) -> None:
        vals = self.values()
        if not vals["source"] or not vals["translation"]:
            QMessageBox.warning(self, "Invalid entry", "Source and translation must not be empty.")
            return
        if vals["src_lang"] == vals["tgt_lang"]:
            QMessageBox.warning(self, "Invalid entry", "Source and translation language must differ.")
            return
        super().accept()


class DatabasePickerDialog(QDialog):
    """Pick entries of the bundled Database to copy into the Glossary ("Import from Database...")."""

    def __init__(self, database: Glossary, config: Config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import from Database")
        self.setStyleSheet(glossary_qss(config.get("theme")))
        self.setMinimumSize(480, 420)
        root = QVBoxLayout(self)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search source or translation...")
        self.search_edit.textChanged.connect(self._filter)
        root.addWidget(self.search_edit)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for row in build_rows(database.list_entries()):
            item = QListWidgetItem(f"{row.src_text}  \u2192  {row.tgt_text}   [{row.context}]")
            item.setData(Qt.UserRole, row.entry_id)
            self.list.addItem(item)
        root.addWidget(self.list, stretch=1)
        bottom = QHBoxLayout()
        self.select_all_btn = QPushButton("Select all")
        self.select_all_btn.setAutoDefault(False)
        self.select_all_btn.clicked.connect(self.list.selectAll)
        bottom.addWidget(self.select_all_btn)
        bottom.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        root.addLayout(bottom)

    def _filter(self) -> None:
        needle = self.search_edit.text().strip().lower()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().lower())

    def selected_ids(self) -> List[str]:
        return [item.data(Qt.UserRole) for item in self.list.selectedItems() if not item.isHidden()]


# ------------------------------------------------------------------ the window
class GlossaryManagerWindow(PinnableWindow, QWidget):
    """Non-modal manager window for ONE store (``mode`` = ``"glossary"`` | ``"database"``)."""

    store_changed = pyqtSignal()          # bridge: the store's listener may run on a worker thread

    def __init__(self, glossary: Glossary, config: Config, parent=None, mode: Optional[str] = None,
                 database: Optional[Glossary] = None, speech=None, bundled_path: Optional[Path] = None):
        super().__init__(parent)
        self.glossary, self.config, self.database, self.speech = glossary, config, database, speech
        self.mode = mode or getattr(glossary, "kind", KIND_GLOSSARY)
        self.bundled_path = Path(bundled_path) if bundled_path else cfg_mod.BASE_DIR / "database.json"
        self._header_key = f"{self.mode}_header_state"
        self.undo_stack: UndoStack = UndoStack()
        self._rows: List[ViewRow] = []
        self.setObjectName("ManagerWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        name = "Database Manager" if self.mode == KIND_DATABASE else "Glossary Manager"
        self.setWindowTitle(f"{name} \u2013 Contextual UI Screen Translator")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint |
                            Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet(glossary_qss(config.get("theme")) + components_qss(config.get("theme")))
        self.setMinimumSize(720, 460)
        self.resize(900, 560)
        self._build_ui()
        self.init_pinnable(config, f"{self.mode}_geometry", self.pin_btn, popup=False)
        self.store_changed.connect(self._refresh_soon)
        self._poll = QTimer(self)
        self._poll.setInterval(REFRESH_POLL_MS)
        self._poll.timeout.connect(self._poll_store)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(50)
        self._refresh_timer.timeout.connect(self._refresh)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self._refresh)
        self._header_timer = QTimer(self)
        self._header_timer.setSingleShot(True)
        self._header_timer.setInterval(400)
        self._header_timer.timeout.connect(self._save_header_state)
        self._restore_header_state()
        self._connect_header_signals()
        self._shortcuts()
        self._refresh()

    # --------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)

        top = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search every language and pinyin...")
        self.search_edit.textChanged.connect(lambda _t: self._search_timer.start())
        self.filter_combo = QComboBox()
        self.filter_combo.addItem("All contexts", "")
        self.filter_combo.addItem("Global", GLOBAL_CONTEXT)
        for value, label in CONTEXT_CHOICES:
            self.filter_combo.addItem(label, value)
        self.filter_combo.currentIndexChanged.connect(lambda _i: self._refresh())
        self.view_combo = QComboBox()
        self.view_combo.setToolTip("View as: one row per entry, or only entries that have a given language pair")
        self.view_combo.addItem("View as: Auto", VIEW_AUTO)
        self.view_combo.currentIndexChanged.connect(lambda _i: self._refresh())
        self.pin_btn = QPushButton("\U0001F4CC")
        self.pin_btn.setObjectName("PinBtn")
        self.pin_btn.setAutoDefault(False)
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.clicked.connect(lambda: self.set_pinned(not self.pinned))
        self.star_chip = QPushButton(tr("mgr.starred"))
        self.today_chip = QPushButton(tr("mgr.today"))
        for chip in (self.star_chip, self.today_chip):
            chip.setCheckable(True)
            chip.setAutoDefault(False)
            chip.setObjectName("FilterChip")
            chip.toggled.connect(lambda _c: self._refresh())
        self.compact_cb = QCheckBox(tr("mgr.compact"))
        self.compact_cb.toggled.connect(lambda c: self._set_density(c))
        self.details_btn = QPushButton(tr("mgr.details"))
        self.details_btn.setCheckable(True)
        self.details_btn.setChecked(True)
        self.details_btn.setAutoDefault(False)
        self.details_btn.toggled.connect(lambda on: self.detail.setVisible(on))
        self.tools_btn = QPushButton("Tools")
        self.tools_btn.setAutoDefault(False)
        tools = QMenu(self)
        tools.addAction(tr("mgr.duplicates"), self.find_duplicates)
        tools.addAction(tr("mgr.bulk"), self.bulk_edit)
        tools.addAction(tr("mgr.replace"), self.find_replace)
        tools.addSeparator()
        tools.addAction("Command palette (Ctrl+K)", self.open_palette)
        self.tools_btn.setMenu(tools)
        top.addWidget(self.search_edit, stretch=1)
        top.addWidget(self.star_chip)
        top.addWidget(self.today_chip)
        top.addWidget(self.filter_combo)
        top.addWidget(self.view_combo)
        top.addWidget(self.compact_cb)
        top.addWidget(self.details_btn)
        top.addWidget(self.tools_btn)
        top.addWidget(self.pin_btn)
        root.addLayout(top)

        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.reset_btn = QPushButton("Reset to bundled...")
        self.reset_btn.setAutoDefault(False)
        self.reset_btn.clicked.connect(lambda: self.reset_to_bundled())
        banner_row = QHBoxLayout()
        banner_row.addWidget(self.banner, stretch=1)
        banner_row.addWidget(self.reset_btn)
        self.banner_box = QWidget()
        self.banner_box.setLayout(banner_row)
        banner_row.setContentsMargins(0, 0, 0, 0)
        if self.mode == KIND_DATABASE:
            self.banner.setText(tr("mgr.banner_db"))
            self.banner.setObjectName("Banner")
        self.banner_box.setVisible(self.mode == KIND_DATABASE)
        root.addWidget(self.banner_box)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)       # every column can be resized by hand
        header.setStretchLastSection(True)
        header.setMinimumSectionSize(60)
        header.setSectionsMovable(True)                            # drag to reorder
        for col, width in ((COL_ID, 80), (COL_SRC, 190), (COL_TGT, 190), (COL_PAIR, 90), (COL_PINYIN, 130),
                           (COL_CTX, 100), (COL_ADDED, 90), (COL_USES, 60)):
            self.table.setColumnWidth(col, width)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Interactive)   # row heights too
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        # Qt's default sort indicator is DESCENDING on column 0, which listed the newest entry first and
        # made "row 0" mean the last id. Start with the id column ascending (a saved header state
        # still wins: it is restored afterwards).
        header.setSortIndicator(COL_ID, Qt.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.itemDoubleClicked.connect(lambda _item: self.edit_selected())
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.detail = DetailPanel(speak=(lambda text, lang: self.speech.speak(text, lang)) if self.speech else None)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.table)
        self.splitter.addWidget(self.detail)
        self.splitter.setStretchFactor(0, 4)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(True)
        root.addWidget(self.splitter, stretch=1)
        self.empty_box = QWidget()
        empty_lay = QVBoxLayout(self.empty_box)
        empty_lay.setAlignment(Qt.AlignCenter)
        self.empty_art = Illustration("glossary", self.config.get("theme"))
        self.empty_title = QLabel(tr("mgr.empty_title"))
        self.empty_title.setObjectName("DetailTitle")
        self.empty_hint = QLabel(tr("mgr.empty_hint"))
        self.empty_hint.setObjectName("DetailMeta")
        self.empty_import = QPushButton(tr("mgr.import_db"))
        self.empty_import.setAutoDefault(False)
        self.empty_import.clicked.connect(lambda: self.import_from_database())
        for w in (self.empty_art, self.empty_title, self.empty_hint, self.empty_import):
            empty_lay.addWidget(w, alignment=Qt.AlignCenter)
        self.empty_box.setVisible(False)
        root.addWidget(self.empty_box, stretch=1)

        bar = QHBoxLayout()

        def button(text: str, slot: Callable, tip: str = "") -> QPushButton:
            btn = QPushButton(text)
            btn.setAutoDefault(False)                              # Enter in the search box must not press it
            btn.setDefault(False)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda: slot())
            bar.addWidget(btn)
            return btn
        self.add_btn = button("Add", self.add_entry)
        self.edit_btn = button("Edit", self.edit_selected, "Edit (Enter or double-click)")
        self.dup_btn = button("Duplicate", self.duplicate_selected)
        self.delete_btn = button("Delete", self.delete_selected, "Delete (Del)")
        self.delete_btn.setObjectName("DangerBtn")
        self.undo_btn = button("Undo", self.undo, "Ctrl+Z")
        self.redo_btn = button("Redo", self.redo, "Ctrl+Y")
        bar.addStretch()
        self.import_db_btn = button("Import from Database...", self.import_from_database,
                                    "Copy selected entries of the bundled database into your glossary")
        self.import_db_btn.setVisible(self.mode == KIND_GLOSSARY and self.database is not None)
        self.import_btn = button("Import...", self.import_file)
        self.export_btn = QPushButton("Export")
        self.export_btn.setAutoDefault(False)
        self.export_btn.setToolTip("Exports the selected rows, else the filtered view, else everything")
        menu = QMenu(self)
        for label, kind in (("Anki CSV", "csv"), ("Markdown", "md"), ("JSON", "json")):
            menu.addAction(label, lambda k=kind: self.export_rows(k))
        self.export_btn.setMenu(menu)
        bar.addWidget(self.export_btn)
        self.copy_btn = button("Copy", self.copy_selected, "Copy the selected rows (Ctrl+C)")
        root.addLayout(bar)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Status")
        root.addWidget(self.status_label)

    def _shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        def shortcut(keys, slot, context=Qt.WindowShortcut, widget=None) -> None:
            QShortcut(QKeySequence(keys), widget or self, activated=slot).setContext(context)
        shortcut(Qt.Key_Return, self.edit_selected, Qt.WidgetShortcut, self.table)
        shortcut(Qt.Key_Enter, self.edit_selected, Qt.WidgetShortcut, self.table)
        shortcut(Qt.Key_Delete, self.delete_selected, Qt.WidgetShortcut, self.table)
        shortcut("Ctrl+Z", self.undo)
        shortcut("Ctrl+Y", self.redo)
        shortcut("Ctrl+Shift+Z", self.redo)
        shortcut("Ctrl+C", self.copy_selected, Qt.WidgetShortcut, self.table)
        shortcut(Qt.Key_F11, self.toggle_fullscreen)

    # ---------------------------------------------------------- window events
    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()                                      # Esc leaves full screen, never closes
            return
        super().keyPressEvent(event)

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.glossary.add_listener(self._on_store_event)
        self._poll.start()
        self._refresh()

    def hideEvent(self, event) -> None:
        self.glossary.remove_listener(self._on_store_event)
        self._poll.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self.save_geometry()
        self._save_header_state()
        super().closeEvent(event)

    # ------------------------------------------------------------ live refresh
    def _on_store_event(self) -> None:
        self.store_changed.emit()                                  # may be called from a worker thread

    def _refresh_soon(self) -> None:
        self._refresh_timer.start()

    def _poll_store(self) -> None:
        try:
            self.glossary.refresh_if_changed()
        except Exception:  # noqa: BLE001
            log.debug("refresh_if_changed failed", exc_info=True)

    # ------------------------------------------------------------------ table
    def _refresh(self) -> None:
        entries = self.glossary.list_entries()
        view = self.view_combo.currentData() or VIEW_AUTO
        self._fill_pairs(entries)
        view = self.view_combo.currentData() or VIEW_AUTO
        self._rows = build_rows(entries, view=view, search=self.search_edit.text(),
                                context_filter=self.filter_combo.currentData() or "")
        if self.star_chip.isChecked():
            self._rows = [r for r in self._rows if r.starred]
        if self.today_chip.isChecked():
            today = _date.today().isoformat()
            self._rows = [r for r in self._rows if str(r.created or "").startswith(today)]
        selected = set(self.selected_ids())
        self.table.setSortingEnabled(False)                        # never fill a sorting table
        self.table.setRowCount(len(self._rows))
        for r, row in enumerate(self._rows):
            cells = (row.entry_id, row.src_text, row.tgt_text, row.pair, row.pinyin, row.context,
                     row.created, row.uses, "\u2605" if row.starred else "")
            for col, value in enumerate(cells):
                item = QTableWidgetItem()
                item.setData(Qt.DisplayRole, value if isinstance(value, int) else (value or ""))
                item.setData(Qt.UserRole, row.entry_id)            # the id lives here, not in the row number
                if col in (COL_SRC, COL_TGT):
                    item.setToolTip(f"{chip_text(row.src_lang if col == COL_SRC else row.tgt_lang)}")
                if col == COL_PAIR and UNDETERMINED in (row.src_lang, row.tgt_lang):
                    item.setToolTip("Language not determined - edit the entry to set it")
                self.table.setItem(r, col, item)
            if row.entry_id in selected:
                self.table.selectRow(r)
        self.table.setSortingEnabled(True)                         # re-applies the current sort indicator
        self.status_label.setText(tr("mgr.entries", shown=len(self._rows), total=len(entries)))
        no_entries = not entries and self.mode == KIND_GLOSSARY
        self.splitter.setVisible(not no_entries)
        self.empty_box.setVisible(no_entries)
        self.empty_import.setVisible(self.database is not None)
        self._update_buttons()
        self._update_detail()

    def _on_selection_changed(self) -> None:
        self._update_buttons()
        self._update_detail()                                      # the side panel follows the selection

    def _update_detail(self) -> None:
        eid = self._current_id()
        self.detail.show_entry(eid, self.glossary.get_entry(eid)) if eid else self.detail.clear()

    def _set_density(self, compact: bool) -> None:
        self.table.verticalHeader().setDefaultSectionSize(22 if compact else 30)
        self.table.setStyleSheet("QTableWidget { font-size: 8.5pt; }" if compact else "")

    # ------------------------------------------------------------- power tools
    def find_duplicates(self) -> None:
        dialog = DuplicatesDialog(self.glossary.snapshot(), self.config.get("theme"), self)
        if not dialog.groups or dialog.exec_() != QDialog.Accepted:
            return
        merged = dialog.result_snapshot()
        self._mutate(lambda: self.glossary.restore(merged))

    def bulk_edit(self) -> None:
        ids = self.selected_ids()
        if not ids:
            self.status_label.setText("Select entries first")
            return
        dialog = BulkEditDialog(len(ids), self.config.get("theme"), self)
        if dialog.exec_() != QDialog.Accepted:
            return
        new_snapshot, changed = glossary_tools.apply_bulk(self.glossary.snapshot(), ids, **dialog.options())
        if self._mutate(lambda: self.glossary.restore(new_snapshot)):
            self.status_label.setText(f"{changed} entries changed")

    def find_replace(self) -> None:
        dialog = FindReplaceDialog(self.glossary.snapshot(), self.config.get("theme"), self.selected_ids(), self)
        if dialog.exec_() != QDialog.Accepted:
            return
        changes = dialog.checked_changes()
        if not changes:
            return
        new_snapshot = glossary_tools.apply_changes(self.glossary.snapshot(), changes)
        if self._mutate(lambda: self.glossary.restore(new_snapshot)):
            self.status_label.setText(f"{len(changes)} replacement(s) applied")

    def palette_commands(self) -> List[Command]:
        return [Command("add", tr("mgr.add"), "new entry", ""), Command("edit", tr("mgr.edit"), "", "Enter"),
                Command("delete", tr("mgr.delete"), "remove", "Del"), Command("duplicate", tr("mgr.duplicate"), "copy entry"),
                Command("import", tr("mgr.import"), "csv xlsx anki tmx file"),
                Command("export_csv", tr("palette.export_csv"), "anki quizlet"),
                Command("export_md", tr("palette.export_md"), "markdown"), Command("export_json", tr("palette.export_json"), ""),
                Command("undo", tr("mgr.undo"), "", "Ctrl+Z"), Command("redo", tr("mgr.redo"), "", "Ctrl+Y"),
                Command("duplicates", tr("mgr.duplicates"), "merge conflicts"), Command("bulk", tr("mgr.bulk"), "tags context star"),
                Command("replace", tr("mgr.replace"), "find replace"), Command("pin", tr("palette.pin"), "keep on top")]

    def entry_commands(self, query: str) -> List[Command]:
        """Entries matching the query (typing a word in the palette jumps to that row)."""
        q = query.strip().casefold()
        if len(q) < 2:
            return []
        out = []
        for row in self._rows:
            if q in f"{row.src_text} {row.tgt_text} {row.pinyin}".casefold():
                out.append(Command(f"entry:{row.entry_id}", f"{row.src_text}  →  {row.tgt_text}", f"{row.src_text} {row.tgt_text} {row.pinyin}"))
            if len(out) >= 8:
                break
        return out

    def open_palette(self) -> None:
        dialog = CommandPalette(self.palette_commands, self.config.get("theme"), self.config.get("effects"), self,
                                extra_provider=self.entry_commands)
        dialog.open_centered(self)
        dialog.finished.connect(lambda _r, d=dialog: self._run_command(d.chosen.id) if d.chosen else None)
        self._palette = dialog

    def _run_command(self, cid: str) -> None:
        if cid.startswith("entry:"):
            target = cid.split(":", 1)[1]
            for r in range(self.table.rowCount()):
                item = self.table.item(r, COL_ID)
                if item is not None and item.data(Qt.UserRole) == target:
                    self.table.selectRow(r)
                    self.table.scrollToItem(item)
                    break
            return
        {"add": self.add_entry, "edit": self.edit_selected, "delete": self.delete_selected,
         "duplicate": self.duplicate_selected, "import": self.import_file, "undo": self.undo, "redo": self.redo,
         "export_csv": lambda: self.export_rows("csv"), "export_md": lambda: self.export_rows("md"),
         "export_json": lambda: self.export_rows("json"), "duplicates": self.find_duplicates, "bulk": self.bulk_edit,
         "replace": self.find_replace, "pin": lambda: self.set_pinned(not self.pinned)}.get(cid, lambda: None)()

    def _fill_pairs(self, entries) -> None:
        wanted = [(f"View as: {chip_text(s)} \u2192 {chip_text(t)}  ({n})", f"{s}>{t}")
                  for s, t, n in available_pairs(entries)]
        current = [(self.view_combo.itemText(i), self.view_combo.itemData(i)) for i in range(1, self.view_combo.count())]
        if current == wanted:
            return
        keep = self.view_combo.currentData()
        blocked = self.view_combo.blockSignals(True)
        while self.view_combo.count() > 1:
            self.view_combo.removeItem(1)
        for label, data in wanted:
            self.view_combo.addItem(label, data)
        self.view_combo.setCurrentIndex(max(self.view_combo.findData(keep), 0))
        self.view_combo.blockSignals(blocked)

    def selected_ids(self) -> List[str]:
        ids: List[str] = []
        for index in self.table.selectionModel().selectedRows():
            item = self.table.item(index.row(), COL_ID)
            if item is not None and item.data(Qt.UserRole) not in ids:
                ids.append(item.data(Qt.UserRole))
        return ids

    def _current_id(self) -> Optional[str]:
        ids = self.selected_ids()
        if ids:
            return ids[0]
        item = self.table.item(self.table.currentRow(), COL_ID) if self.table.currentRow() >= 0 else None
        return item.data(Qt.UserRole) if item is not None else None

    def _update_buttons(self) -> None:
        has = bool(self.selected_ids())
        for btn in (self.edit_btn, self.dup_btn, self.delete_btn, self.copy_btn):
            btn.setEnabled(has)
        self.undo_btn.setEnabled(self.undo_stack.can_undo)
        self.redo_btn.setEnabled(self.undo_stack.can_redo)

    # ---------------------------------------------------------------- editing
    def _mutate(self, change: Callable[[], object]):
        """Run an edit with an undo snapshot; failed edits leave no undo step behind."""
        before = self.glossary.snapshot()
        try:
            result = change()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Not saved", str(exc))
            return None
        self.undo_stack.push(before)
        self._refresh()
        return result if result is not None else True

    def add_entry(self, prefill: Optional[str] = None) -> None:
        editor = GlossaryEntryEditor(self.glossary, None, self, prefill=prefill)
        if editor.exec_() != QDialog.Accepted:
            return
        vals = editor.values()

        def change():
            outcome = self.glossary.save_translation(
                vals["source"], vals["src_lang"], vals["tgt_lang"], vals["translation"],
                context=vals["context"], pinyin=vals["pinyin"], origin="manual")
            if outcome.action != "skipped":
                self.glossary.update_entry(outcome.entry_id, note=vals["note"], starred=vals["starred"])
            return outcome
        outcome = self._mutate(change)
        if outcome not in (None, True) and outcome.action == "skipped":
            self.status_label.setText("Already stored with the same context - nothing was added")

    def duplicate_selected(self) -> None:
        entry_id = self._current_id()
        if entry_id:
            self.add_entry(prefill=entry_id)

    def edit_selected(self) -> None:
        entry_id = self._current_id()
        if not entry_id:
            return
        editor = GlossaryEntryEditor(self.glossary, entry_id, self)
        if editor.exec_() != QDialog.Accepted:
            return
        vals = editor.values()
        fields = {vals["src_lang"]: vals["source"], vals["tgt_lang"]: vals["translation"],
                  "pinyin": vals["pinyin"],               # an empty string clears it
                  "context": vals["context"], "note": vals["note"], "starred": vals["starred"],
                  "src_lang": vals["src_lang"]}
        self._mutate(lambda: self.glossary.update_entry(entry_id, **fields))

    def delete_selected(self) -> None:
        ids = self.selected_ids()
        if not ids:
            return
        text = f"Delete entry {ids[0]}?" if len(ids) == 1 else f"Delete {len(ids)} entries?"
        if QMessageBox.question(self, "Delete", text, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        self._mutate(lambda: self.glossary.delete_many(ids))

    def toggle_star(self) -> None:
        for entry_id in self.selected_ids():
            entry = self.glossary.get_entry(entry_id) or {}
            self._mutate(lambda e=entry_id, v=entry.get("starred") is not True: self.glossary.update_entry(e, starred=v))

    def undo(self) -> None:
        snapshot = self.undo_stack.undo(self.glossary.snapshot())
        if snapshot is not None:
            self._restore(snapshot)

    def redo(self) -> None:
        snapshot = self.undo_stack.redo(self.glossary.snapshot())
        if snapshot is not None:
            self._restore(snapshot)

    def _restore(self, snapshot: dict) -> None:
        try:
            self.glossary.restore(snapshot)
        except OSError as exc:
            QMessageBox.warning(self, "Not saved", str(exc))
        self._refresh()

    # ------------------------------------------------------------ import / export
    def import_from_database(self) -> None:
        if self.database is None:
            return
        picker = DatabasePickerDialog(self.database, self.config, self)
        if picker.exec_() != QDialog.Accepted or not picker.selected_ids():
            return
        counts = self._mutate(lambda: self.glossary.import_entries(self.database, picker.selected_ids()))
        if isinstance(counts, dict):
            self.status_label.setText(f"Imported from database: {counts['added']} added, "
                                      f"{counts['updated']} updated, {counts['skipped']} already there")

    def import_file(self) -> None:
        """Import with a preview and a per-row report; nothing is written until the user confirms."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("mgr.import"), "", "Glossary files (*.json *.csv *.tsv *.txt *.xlsx *.tmx *.tbx);;All files (*)")
        if not path:
            return
        try:
            rows = glossary_tools.parse_file(path, (DEFAULT_PREFER_SOURCE, self._target_default()))
        except Exception as exc:  # noqa: BLE001 - show the reason, never crash
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        rows = glossary_tools.preview(self.glossary, rows)
        if not rows:
            QMessageBox.information(self, tr("mgr.import"), "The file has no usable rows.")
            return
        dialog = ImportPreviewDialog(rows, self.config.get("theme"), self)
        if dialog.exec_() != QDialog.Accepted:
            return
        before = self.glossary.snapshot()
        report = glossary_tools.commit(self.glossary, rows, dialog.overwrite_lines())
        self.undo_stack.push(before)
        self._refresh()
        extra = f"; {len(report.errors)} problem(s)" if report.errors else ""
        self.status_label.setText(f"Imported: {report.added} added, {report.updated} updated, "
                                  f"{report.overwritten} overwritten, {report.skipped} skipped{extra}")

    def _target_default(self) -> str:
        return lang_codes(self.config.get("last_target_lang"))["db"]

    def _rows_to_export(self) -> List[ViewRow]:
        selected = set(self.selected_ids())
        if selected:
            return [r for r in self._rows if r.entry_id in selected]
        return list(self._rows) or build_rows(self.glossary.list_entries())

    def _vocab_rows(self, rows: List[ViewRow]):
        return [exporter.VocabRow(front=r.src_text, back=r.tgt_text, pinyin=r.pinyin, context_tag=r.context)
                for r in rows if r.src_text and r.tgt_text]

    def export_rows(self, kind: str) -> Optional[Path]:
        rows = self._vocab_rows(self._rows_to_export())
        if not rows:
            self.status_label.setText("Nothing to export")
            return None
        names = {"csv": ("glossary_anki.csv", "CSV (*.csv)"), "md": ("glossary_notes.md", "Markdown (*.md)"),
                 "json": ("glossary_export.json", "JSON (*.json)")}
        default, flt = names[kind]
        path, _ = QFileDialog.getSaveFileName(self, "Export", default, flt)
        if not path:
            return None
        try:
            if kind == "csv":
                exporter.export_anki_csv(rows, path)
            elif kind == "md":
                exporter.export_markdown_notes(rows, path)
            else:
                Path(path).write_text(json.dumps([r.__dict__ for r in rows], ensure_ascii=False, indent=2),
                                      encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Export failed", str(exc))
            return None
        self.status_label.setText(f"Exported {len(rows)} rows to {path}")
        return Path(path)

    def copy_selected(self) -> None:
        rows = self._vocab_rows([r for r in self._rows if r.entry_id in set(self.selected_ids())])
        if rows:
            QApplication.clipboard().setText(exporter.rows_to_tsv(rows))
            self.status_label.setText(f"Copied {len(rows)} rows")

    def speak_selected(self) -> None:
        ids = self.selected_ids()
        row = next((r for r in self._rows if ids and r.entry_id == ids[0]), None)
        if row is not None and self.speech is not None and getattr(self.speech, "available", False):
            self.speech.speak(row.tgt_text, gt_code_for(row.tgt_lang))

    # ------------------------------------------------------------- database mode
    def reset_to_bundled(self) -> bool:
        """Database mode: replace database.json with the bundled copy (a backup is kept; undoable)."""
        if self.mode != KIND_DATABASE:
            return False
        if QMessageBox.question(self, "Reset to bundled",
                                "Replace ALL entries with the bundled database? Your changes are lost "
                                "(a backup is kept as database.json.bak1, and Undo restores them).",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return False
        try:
            data = json.loads(self.bundled_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Reset failed", f"Could not read the bundled database: {exc}")
            return False
        return bool(self._mutate(lambda: self.glossary.restore(data)))

    # ---------------------------------------------------------- context menu
    def _context_menu(self, pos) -> None:
        if not self.selected_ids():
            return
        menu = QMenu(self)
        menu.addAction("Edit", self.edit_selected)
        menu.addAction("Delete", self.delete_selected)
        menu.addAction("Copy", self.copy_selected)
        speak = menu.addAction("Speak", self.speak_selected)
        speak.setEnabled(self.speech is not None and getattr(self.speech, "available", False))
        menu.addAction("Star / unstar", self.toggle_star)
        menu.exec_(self.table.viewport().mapToGlobal(pos))

    # ----------------------------------------------------------- header state
    def _connect_header_signals(self) -> None:
        header = self.table.horizontalHeader()
        header.sectionResized.connect(lambda *_a: self._header_timer.start())
        header.sectionMoved.connect(lambda *_a: self._header_timer.start())
        header.sortIndicatorChanged.connect(lambda *_a: self._header_timer.start())

    def _restore_header_state(self) -> None:
        raw = self.config.get(self._header_key) or ""
        if raw:
            try:
                self.table.horizontalHeader().restoreState(QByteArray(base64.b64decode(raw)))
            except Exception:  # noqa: BLE001 - a bad state must never stop the window opening
                log.debug("could not restore header state", exc_info=True)

    def _save_header_state(self) -> None:
        state = bytes(self.table.horizontalHeader().saveState())
        encoded = base64.b64encode(state).decode("ascii")
        if encoded != (self.config.get(self._header_key) or ""):
            try:
                self.config.update(**{self._header_key: encoded})
            except Exception:  # noqa: BLE001
                log.debug("could not save header state", exc_info=True)


# Backwards-compatible name (v2.3 / earlier part of v2.4 called it a dialog)
GlossaryManagerDialog = GlossaryManagerWindow
