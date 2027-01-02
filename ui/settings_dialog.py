"""Settings: a search box, a left navigation and pages of titled cards (``ui/form_kit.py``), live theme preview, per-section reset, key capture fields with instant conflicts, engine list with drag-to-reorder,
Test connection (off the GUI thread) and API keys kept in the Windows Credential Manager (never in config.json).

Contract kept from earlier versions: ``SettingsDialog(config, installed_langs)`` and ``values() -> dict``.
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Optional

from PyQt5.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                             QShortcut, QSlider, QStackedWidget, QVBoxLayout, QWidget)

import config as cfg_mod
from config import HOTKEY_KEYS, Config, find_tesseract, normalize_hotkey
from core import secrets
from core.context_detector import sanitize_app_rules, sanitize_custom_domains
from core.engines.base import EngineError
from core.engines.registry import ENGINE_LABELS, build_engine, offline_store, sanitize_engine_list
from core.i18n import LANGUAGES, tr
from core.languages import OCR_PACKS, PREFERRED_OCR_LANGS, display_name
from core.netpolicy import endpoint_problem, host_of
from core.ocr_packs import damaged_packs
from ui.context_settings import ContextPage
from ui.form_kit import (CONTROL_WIDTH, Combo, Group, Page, SearchBox, SettingRow, Spin, Switch, ThemePicker, button, dress,
                         theme_label)
from ui.icons import icon
from ui.key_capture import KeyCapture, hotkey_label
from ui.offline_models_panel import OfflineModelsPanel
from ui.styles import THEME_LABELS

# (title, icon) in the order of the list at the left
NAV = (("set.appearance", "palette"), ("set.hotkeys", "keyboard"), ("fk.page_ocr", "scan_text"), ("set.engines", "globe"),
       ("set.glossary", "book"), ("set.context", "layers"), ("set.privacy", "shield"), ("set.advanced", "settings"))
KEYED_ENGINES = ("deepl", "azure", "google_cloud", "llm", "libretranslate")


def ocr_language_label(code: str) -> str:
    """"vie" -> "Tiếng Việt". A pack that is not one of the target languages keeps its Tesseract name."""
    name = next((n for n, pack in OCR_PACKS.items() if pack == code), "")
    return display_name(name) if name else code


class _TestSignals(QObject):
    done = pyqtSignal(str, bool, str)        # engine id, ok, message


class _TestJob(QRunnable):
    """Translate one word with an engine, off the GUI thread."""

    def __init__(self, engine_id: str, engine, signals: _TestSignals):
        super().__init__()
        self.engine_id, self.engine, self.signals = engine_id, engine, signals

    def run(self) -> None:
        try:
            sample = self.engine.test_connection()
            self.signals.done.emit(self.engine_id, True, sample)
        except EngineError as exc:
            self.signals.done.emit(self.engine_id, False, f"{exc.kind.value}: {exc}"[:160])
        except Exception as exc:  # noqa: BLE001
            self.signals.done.emit(self.engine_id, False, type(exc).__name__)


class SettingsDialog(QDialog):
    rerun_wizard_requested = pyqtSignal()
    check_updates_requested = pyqtSignal()
    diagnostics_requested = pyqtSignal()
    env_check_requested = pyqtSignal()
    open_backups_requested = pyqtSignal()
    clear_memory_requested = pyqtSignal()
    clear_corrections_requested = pyqtSignal()

    def __init__(self, config: Config, installed_langs: List[str], parent=None,
                 ocr_availability: Optional[Dict[str, bool]] = None):
        super().__init__(parent)
        self.config = config
        self.installed = [l for l in PREFERRED_OCR_LANGS if l in installed_langs]
        self.ocr_availability = ocr_availability or {}
        self._pending_keys: Dict[str, str] = {}
        self._reset_fns: Dict[int, callable] = {}
        self._test_signals = _TestSignals()
        self._test_signals.done.connect(self._on_test_done)
        self._keys_before_test: Dict[str, str] = {}
        self.setWindowTitle(f"{tr('set.title')} \u2013 Contextual UI Screen Translator")
        self.setMinimumSize(780, 540)
        self.resize(900, 660)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setContentsMargins(12, 12, 8, 0)            # the scroll bar keeps clear of the edge of the window
        body.setSpacing(12)
        side = QVBoxLayout()
        side.setSpacing(8)
        self.search = SearchBox(tr("fk.find_setting"))
        self.search.setFixedWidth(196)
        self.search.edit.textChanged.connect(self._filter)
        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        self.nav.setFixedWidth(196)
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setAccessibleName(tr("st.settings_sections"))
        self.no_match = QLabel(tr("fk.no_setting"))
        self.no_match.setObjectName("Status")
        self.no_match.setWordWrap(True)
        self.no_match.hide()
        side.addWidget(self.search)
        side.addWidget(self.no_match)
        side.addWidget(self.nav, stretch=1)
        self.pages = QStackedWidget()
        # The privacy page reads the engine list, so it is built after the engines page.
        for (key, _picture), builder in zip(NAV, (self._page_appearance, self._page_hotkeys, self._page_ocr, self._page_engines,
                                                  self._page_glossary, self._page_context, self._page_privacy, self._page_advanced)):
            page = builder()
            self.nav.addItem(tr(key))
            self.pages.addWidget(page)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda _i: self._update_reset_button())
        body.addLayout(side)
        body.addWidget(self.pages, stretch=1)
        outer.addLayout(body, stretch=1)

        line = QFrame()
        line.setObjectName("Line")
        line.setFixedHeight(1)
        outer.addWidget(line)
        foot = QHBoxLayout()
        foot.setContentsMargins(12, 10, 12, 10)
        self.reset_btn = button(tr("set.reset_section"), lambda: self._reset_fns.get(self.pages.currentIndex(), lambda: None)(), "Flat")
        foot.addWidget(self.reset_btn)
        foot.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("fk.save"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        foot.addWidget(buttons)
        outer.addLayout(foot)
        QShortcut(QKeySequence.Find, self, activated=self.search.edit.setFocus)
        self._apply_theme(config.get("theme"))
        self.nav.setCurrentRow(0)
        self.nav.setFocus()

    # ------------------------------------------------------------------ helpers
    def _apply_theme(self, theme: str) -> None:
        dress(self, theme)
        for row, (_key, picture) in enumerate(NAV):
            self.nav.item(row).setIcon(icon(picture, theme, 18))
        self.search.refresh_icon()

    def _filter(self, query: str) -> None:
        """Keep the pages and rows that match; jump to the first page with a match when the current one has none."""
        hits = [self.pages.widget(i).filter(query) > 0 for i in range(self.pages.count())]
        for i, hit in enumerate(hits):
            self.nav.item(i).setHidden(not hit)
        self.no_match.setVisible(not any(hits))
        self.pages.setVisible(any(hits))
        if any(hits) and not hits[max(self.nav.currentRow(), 0)]:
            self.nav.setCurrentRow(hits.index(True))

    def _update_reset_button(self) -> None:
        self.reset_btn.setEnabled(self.pages.currentIndex() in self._reset_fns)

    @staticmethod
    def _default(key: str):
        return cfg_mod.DEFAULTS[key]

    # --------------------------------------------------------------- Appearance
    def _page_appearance(self) -> QWidget:
        c = self.config
        self.theme_picker = ThemePicker(c.get("theme"))
        self.theme_picker.changed.connect(self._apply_theme)                                       # live preview
        self.accent_cb = Switch(c.get("use_accent_colour"))
        self.language_combo = Combo([("auto", tr("set.language_auto")), *LANGUAGES.items()], c.get("ui_language"))
        self.effects_combo = Combo([(value, tr(f"set.effects_{value}")) for value in ("full", "reduced", "off")], c.get("effects"))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(85, 100)
        self.opacity_slider.setValue(c.get("popup_opacity"))
        self.opacity_slider.setAccessibleName(tr("set.opacity"))
        self.opacity_label = QLabel(f"{self.opacity_slider.value()} %")
        self.opacity_label.setMinimumWidth(38)
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_label.setText(f"{v} %"))
        opacity = QWidget()
        opacity.setObjectName("Plain")
        opacity.setFixedWidth(CONTROL_WIDTH)
        row = QHBoxLayout(opacity)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.opacity_slider)
        row.addWidget(self.opacity_label)
        self.compact_cb = Switch(c.get("compact_mode"))
        self.hover_actions_cb = Switch(c.get("hover_actions"))
        self.unpinned_combo = Combo([("behind", tr("fk.unpinned_behind")), ("ontop", tr("st.stay_on_top"))], c.get("unpinned_behavior"))
        self.autohide_spin = Spin(0, 600, c.get("auto_hide_seconds"), tr("fk.never"))
        page = Page(tr("set.appearance"), (
            Group(tr("set.theme"), (
                SettingRow("", self.theme_picker, below=True, keywords=" ".join((tr("set.theme"), *map(theme_label, THEME_LABELS)))),
                SettingRow(tr("set.accent"), self.accent_cb, tr("fk.accent_hint")),
                SettingRow(tr("set.language"), self.language_combo, tr("fk.language_hint")))),
            Group(tr("fk.group_popup"), (
                SettingRow(tr("popup.compact"), self.compact_cb, tr("fk.compact_hint")),
                SettingRow(tr("fk.hover_buttons"), self.hover_actions_cb, tr("st.show_card_buttons_only")),
                SettingRow(tr("st.unpinned_popup"), self.unpinned_combo, tr("fk.unpinned_hint")),
                SettingRow(tr("set.auto_hide"), self.autohide_spin, tr("fk.auto_hide_hint")),
                SettingRow(tr("set.opacity"), opacity),
                SettingRow(tr("set.effects"), self.effects_combo, tr("fk.effects_hint")))),
        ))

        def reset() -> None:
            self.theme_picker.select(self._default("theme"))
            self.accent_cb.setChecked(False)
            self.effects_combo.setCurrentIndex(self.effects_combo.findData("full"))
            self.opacity_slider.setValue(100)
            self.compact_cb.setChecked(False)
            self.hover_actions_cb.setChecked(False)
            self.unpinned_combo.setCurrentIndex(self.unpinned_combo.findData("behind"))
            self.autohide_spin.setValue(0)
            self.language_combo.setCurrentIndex(0)
        self._reset_fns[0] = reset
        return page

    # ------------------------------------------------------------------ Hotkeys
    def _page_hotkeys(self) -> QWidget:
        c = self.config
        self.hotkey_edits: Dict[str, KeyCapture] = {}
        self.conflict_labels: Dict[str, QLabel] = {}
        keys = Group(tr("fk.group_keys"))
        for key, _english in HOTKEY_KEYS:
            edit = KeyCapture(str(c.get(key) or ""))
            edit.combo_changed.connect(lambda _c: self._check_hotkey_conflicts())
            self.hotkey_edits[key] = edit
            note = QLabel("")
            note.setObjectName("ConflictText")
            self.conflict_labels[key] = note
            field = QWidget()
            field.setObjectName("Plain")
            field.setFixedWidth(CONTROL_WIDTH)
            column = QVBoxLayout(field)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(3)
            column.addWidget(edit)
            column.addWidget(note)
            edit.setAccessibleName(hotkey_label(key))
            keys.add(SettingRow(hotkey_label(key), field, tr(f"hk.{key}_hint"), keywords=tr("set.hotkeys")))
        self.hover_cb = Switch(c.get("hover_translate"))
        self.hover_mod = Combo([(m, m.upper()) for m in ("alt", "ctrl", "shift")], c.get("hover_modifier"))
        self.hover_llm_cb = Switch(c.get("hover_allow_llm"))
        self.hover_llm_spin = Spin(1, 60, int(c.get("hover_llm_per_minute")))
        self.watch_keys_cb = Switch(c.get("watch_allow_keys"))
        self.sel_uia_cb = Switch(c.get("selection_uia_only"))
        self.backend_combo = Combo([(value, tr(f"fk.backend_{value}")) for value in ("auto", "native", "keyboard")], c.get("hotkey_backend"))

        def hover_changed() -> None:                          # a setting that has no effect right now cannot be changed
            self.hover_mod.setEnabled(self.hover_cb.isChecked())
            self.hover_llm_cb.setEnabled(self.hover_cb.isChecked())
            self.hover_llm_spin.setEnabled(self.hover_cb.isChecked() and self.hover_llm_cb.isChecked())
        self.hover_cb.toggled.connect(lambda _on: hover_changed())
        self.hover_llm_cb.toggled.connect(lambda _on: hover_changed())
        hover_changed()
        page = Page(tr("set.hotkeys"), (
            keys,
            Group(tr("fk.group_hover"), (
                SettingRow(tr("fk.hover"), self.hover_cb, tr("fk.hover_hint")),
                SettingRow(tr("st.hover_key"), self.hover_mod),
                SettingRow(tr("fk.hover_llm"), self.hover_llm_cb, tr("fk.hover_llm_hint")),
                SettingRow(tr("set.hover_llm_cap"), self.hover_llm_spin))),
            Group(tr("tray.watch"), (
                SettingRow(tr("fk.watch_keys"), self.watch_keys_cb, tr("fk.watch_keys_hint")),)),
            Group(tr("tray.selection"), (
                SettingRow(tr("fk.uia_only"), self.sel_uia_cb, tr("sel.note")),)),
            Group(tr("set.advanced"), (
                SettingRow(tr("set.hotkey_backend"), self.backend_combo, tr("fk.backend_hint")),)),
        ))
        self._check_hotkey_conflicts()

        def reset() -> None:
            for key, _label in HOTKEY_KEYS:
                self.hotkey_edits[key].set_combo(self._default(key))
            self.backend_combo.setCurrentIndex(0)
            self.hover_cb.setChecked(False)
            self.hover_mod.setCurrentIndex(0)
            self.hover_llm_cb.setChecked(False)
            self.hover_llm_spin.setValue(6)
            self.watch_keys_cb.setChecked(False)
            self.sel_uia_cb.setChecked(False)
        self._reset_fns[1] = reset
        return page

    def _check_hotkey_conflicts(self) -> None:
        combos = {k: e.combo() for k, e in self.hotkey_edits.items()}
        seen: Dict[str, str] = {}
        for key, combo in combos.items():
            note = ""
            if combo and combo in seen:
                note = tr("set.conflict", other=hotkey_label(seen[combo]))
            elif combo:
                seen[combo] = key
            self.conflict_labels[key].setText(note)
            self.conflict_labels[key].setVisible(bool(note))
            self.hotkey_edits[key].set_conflict(note)

    # ---------------------------------------------------------------------- OCR
    def _page_ocr(self) -> QWidget:
        c = self.config
        labels = {"auto": tr("set.ocr_auto"), "tesseract": "Tesseract", "windows": "Windows OCR", "onnx": "RapidOCR (ONNX)"}
        self.engine_combo = Combo([(value, label if value == "auto" or self.ocr_availability.get(value, True)
                                    else tr("fk.not_installed", name=label)) for value, label in labels.items()], c.get("ocr_engine"))
        self.group_cb = Switch(c.get("auto_group_paragraphs"))
        self.invert_cb = Switch(c.get("dark_mode_auto_invert"))
        self.ready_cb = Switch(c.get("ocr_keep_ready"))
        chosen = c.get("ocr_languages") or self.installed
        self.lang_boxes: Dict[str, QCheckBox] = {}
        damaged = damaged_packs(find_tesseract(c.get("tesseract_path")) or "", self.installed)
        packs = QWidget()
        packs.setObjectName("Plain")
        grid = QGridLayout(packs)
        grid.setContentsMargins(0, 0, 0, 0)
        for i, lang in enumerate(self.installed):
            name = ocr_language_label(lang)
            box = QCheckBox(tr("fk.pack_damaged", name=name) if lang in damaged else name)
            box.setToolTip(lang)
            box.setChecked(lang in chosen)
            self.lang_boxes[lang] = box
            grid.addWidget(box, i // 3, i % 3)
        self.tess_edit = QLineEdit(c.get("tesseract_path"))
        self.tess_edit.setPlaceholderText(tr("st.leave_empty_to_auto"))
        self.tess_edit.setAccessibleName(tr("fk.tesseract_path"))
        path = QWidget()
        path.setObjectName("Plain")
        row = QHBoxLayout(path)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.tess_edit, stretch=1)
        row.addWidget(button(tr("st.browse"), self._browse))
        self.tess_row = SettingRow(tr("fk.tesseract_path"), path, " ", below=True, keywords="tesseract")
        self.tess_edit.textChanged.connect(self._refresh_status)
        self._refresh_status()
        page = Page(tr("fk.page_ocr"), (
            Group(tr("fk.group_recognition"), (
                SettingRow(tr("set.ocr_engine"), self.engine_combo, tr("fk.ocr_engine_hint")),
                SettingRow(tr("fk.merge_lines"), self.group_cb, tr("fk.merge_lines_hint")),
                SettingRow(tr("fk.invert"), self.invert_cb, tr("fk.invert_hint")),
                SettingRow(tr("fk.keep_ready"), self.ready_cb, tr("fk.keep_ready_hint")))),
            Group(tr("st.ocr_languages"), (
                SettingRow("", packs, tr("fk.ocr_packs_hint") if self.installed else tr("st.no_supported_packs_found"), below=True,
                           keywords=" ".join((tr("st.ocr_languages"), *self.installed, *map(ocr_language_label, self.installed)))),)),
            Group("Tesseract", (self.tess_row,)),
        ))

        def reset() -> None:
            self.engine_combo.setCurrentIndex(0)
            self.group_cb.setChecked(True)
            self.invert_cb.setChecked(True)
            self.ready_cb.setChecked(True)
            for b in self.lang_boxes.values():
                b.setChecked(True)
        self._reset_fns[2] = reset
        return page

    # ------------------------------------------------------- Translation engines
    def _page_engines(self) -> QWidget:
        c = self.config
        panel = QWidget()
        panel.setObjectName("Plain")
        row = QHBoxLayout(panel)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.engine_list = QListWidget()
        self.engine_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.engine_list.setDefaultDropAction(Qt.MoveAction)
        self.engine_list.setAccessibleName(tr("set.engines"))
        for item in sanitize_engine_list(c.get("translation_engines")):
            self._add_engine(item)
        self.engine_list.setFixedWidth(200)
        self.engine_list.setMinimumHeight(260)
        self.engine_list.currentRowChanged.connect(lambda _r: self._show_engine())
        row.addWidget(self.engine_list)

        detail = QWidget()
        detail.setObjectName("Plain")
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        self.engine_title = QLabel("")
        self.engine_title.setObjectName("DetailTitle")
        dl.addWidget(self.engine_title)
        self.engine_privacy = QLabel("")
        self.engine_privacy.setWordWrap(True)
        self.engine_privacy.setObjectName("Status")
        dl.addWidget(self.engine_privacy)
        self.offline_panel = OfflineModelsPanel(offline_store())
        self.offline_panel.installed.connect(self._use_offline)
        self.finished.connect(lambda _r: self.offline_panel.stop_all())
        dl.addWidget(self.offline_panel)
        settings = c.get("engine_settings")
        self.f_key = QLineEdit()
        self.f_key.setEchoMode(QLineEdit.Password)
        self.f_key.setAccessibleName(tr("set.engine_key"))
        self.f_key.textEdited.connect(self._key_edited)
        self.f_endpoint, self.f_model, self.f_region, self.f_email = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.f_protocol = Combo([("anthropic", "Anthropic"), ("openai", "OpenAI-compatible")])
        self.f_max_tokens, self.f_price_in, self.f_price_out = QLineEdit(), QLineEdit(), QLineEdit()
        self._engine_fields = {"key": self.f_key, "endpoint": self.f_endpoint, "model": self.f_model,
                               "region": self.f_region, "email": self.f_email, "protocol": self.f_protocol,
                               "max_tokens": self.f_max_tokens, "price_in": self.f_price_in,
                               "price_out": self.f_price_out}
        self._engine_rows = {}
        for name in ("key", "endpoint", "model", "protocol", "region", "email", "max_tokens", "price_in", "price_out"):
            label = tr("set.engine_key") if name == "key" else tr(f"fk.engine_{name}")
            field = self._engine_fields[name]
            field.setAccessibleName(label)
            holder = QWidget()                                # hidden as a whole, so an unused field leaves no gap
            holder.setObjectName("Plain")
            column = QVBoxLayout(holder)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(3)
            caption = QLabel(label)
            caption.setObjectName("RowHint")
            column.addWidget(caption)
            column.addWidget(field)
            dl.addWidget(holder)
            self._engine_rows[name] = holder
        self._settings_cache: Dict[str, Dict[str, str]] = {k: dict(v) for k, v in settings.items()}
        self.test_btn = button(tr("set.engine_test"), self._test_engine)
        self.clear_key_btn = button(tr("st.remove_stored_key"), self._clear_key)
        btns = QHBoxLayout()
        for b in (self.test_btn, self.clear_key_btn):
            btns.addWidget(b)
        btns.addStretch()
        dl.addLayout(btns)
        self.test_result = QLabel("")
        self.test_result.setWordWrap(True)
        dl.addWidget(self.test_result)
        self.cost_label = QLabel("")
        self.cost_label.setWordWrap(True)
        dl.addWidget(self.cost_label)
        dl.addStretch()
        row.addWidget(detail, stretch=1)
        page = Page(tr("set.engines"), (Group("", (
            SettingRow("", panel, tr("st.drag_to_reorder_the"), below=True,
                       keywords=" ".join((tr("set.engines"), tr("set.engine_key"), *ENGINE_LABELS.values()))),)),))
        self._engine_loaded = ""
        self.engine_list.setCurrentRow(0)

        def reset() -> None:
            self.engine_list.clear()
            for item in sanitize_engine_list(None):
                self._add_engine(item)
            self.engine_list.setCurrentRow(0)
        self._reset_fns[3] = reset
        return page

    def _add_engine(self, item: dict) -> None:
        entry = QListWidgetItem(ENGINE_LABELS[item["id"]])
        entry.setData(Qt.UserRole, item["id"])
        entry.setFlags(entry.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
        entry.setCheckState(Qt.Checked if item["enabled"] else Qt.Unchecked)
        self.engine_list.addItem(entry)

    def _use_offline(self) -> None:
        """A model was downloaded: tick the engine, so that Save is the only step left."""
        for i in range(self.engine_list.count()):
            if self.engine_list.item(i).data(Qt.UserRole) == "offline":
                self.engine_list.item(i).setCheckState(Qt.Checked)
        if self._current_engine_id() == "offline":
            self.test_result.setText(tr("off.enabled"))

    def _current_engine_id(self) -> str:
        item = self.engine_list.currentItem()
        return item.data(Qt.UserRole) if item else ""

    def _store_engine_fields(self) -> None:
        """Remember what is typed for the engine shown so far (non-secret values only)."""
        eid = self._engine_loaded
        if not eid:
            return
        values = {"endpoint": self.f_endpoint.text(), "model": self.f_model.text(), "region": self.f_region.text(),
                  "email": self.f_email.text(), "max_tokens": self.f_max_tokens.text(),
                  "price_in": self.f_price_in.text(), "price_out": self.f_price_out.text(),
                  "protocol": self.f_protocol.currentData() if eid == "llm" else ""}
        self._settings_cache[eid] = {k: v.strip() for k, v in values.items() if v and v.strip()}

    def _show_engine(self) -> None:
        self._store_engine_fields()
        eid = self._current_engine_id()
        self._engine_loaded = eid
        if not eid:
            return
        self.engine_title.setText(ENGINE_LABELS[eid])
        s = self._settings_cache.get(eid, {})
        self.f_endpoint.setText(s.get("endpoint", ""))
        self.f_model.setText(s.get("model", ""))
        self.f_region.setText(s.get("region", ""))
        self.f_email.setText(s.get("email", ""))
        self.f_max_tokens.setText(s.get("max_tokens", ""))
        self.f_price_in.setText(s.get("price_in", ""))
        self.f_price_out.setText(s.get("price_out", ""))
        self.f_protocol.setCurrentIndex(max(self.f_protocol.findData(s.get("protocol", "anthropic")), 0))
        self.f_key.clear()
        self.f_key.setPlaceholderText(tr("fk.key_stored") if secrets.has_secret(eid) else tr("fk.key_missing"))
        visible = {"key": eid in KEYED_ENGINES,
                   "endpoint": eid in ("libretranslate", "azure", "llm"),
                   "model": eid == "llm", "protocol": eid == "llm", "region": eid == "azure",
                   "email": eid == "mymemory", "max_tokens": eid == "llm", "price_in": eid == "llm",
                   "price_out": eid == "llm"}
        for name, holder in self._engine_rows.items():
            holder.setVisible(visible[name])
        self.clear_key_btn.setVisible(eid in KEYED_ENGINES)
        self.offline_panel.setVisible(eid == "offline")
        self.test_result.setText("")
        engine = build_engine(eid, self._settings_cache)
        off = getattr(getattr(engine, "capabilities", None), "sends_text_off_device", True)
        warning = ""
        endpoint = getattr(engine, "endpoint", "") if engine else ""
        if endpoint and eid in ("libretranslate", "azure", "llm"):
            warning = endpoint_problem(endpoint, bool(getattr(engine, "allow_lan_http", False)))
        note = tr("eng.llm_local" if eid == "llm" and not off else f"eng.{eid}", host=host_of(endpoint) or tr("fk.engine_endpoint"))
        self.engine_privacy.setText(f"{tr('set.engine_off_device') if off else tr('set.engine_local')}. {note}"
                                    + (f"  \u26a0 {warning}" if warning else ""))
        self.cost_label.setVisible(eid == "llm")
        if eid == "llm":
            self._refresh_cost()

    def _refresh_cost(self) -> None:
        usage = self.config.get("llm_usage")
        try:
            p_in, p_out = float(self.f_price_in.text() or 0), float(self.f_price_out.text() or 0)
        except ValueError:
            p_in = p_out = 0.0
        cost = usage["tokens_in"] * p_in / 1e6 + usage["tokens_out"] * p_out / 1e6
        self.cost_label.setText(tr("set.cost", cost=f"{cost:.4f}") +
                                "  " + tr("fk.tokens", tokens_in=usage["tokens_in"], tokens_out=usage["tokens_out"]))

    def _key_edited(self, text: str) -> None:
        eid = self._current_engine_id()
        if eid:
            self._pending_keys[eid] = text.strip()

    def _clear_key(self) -> None:
        eid = self._current_engine_id()
        if eid:
            self._pending_keys[eid] = ""
            self.f_key.clear()
            self.f_key.setPlaceholderText(tr("st.will_be_removed_when"))

    def _test_engine(self) -> None:
        eid = self._current_engine_id()
        if not eid:
            return
        self._store_engine_fields()
        key = self._pending_keys.get(eid)
        if key:                                           # an engine reads its key from the vault; Cancel puts the old one back
            self._keys_before_test.setdefault(eid, secrets.get_secret(eid) or "")
            secrets.set_secret(eid, key)
        engine = build_engine(eid, self._settings_cache)
        if engine is None or not engine.is_configured():
            self.test_result.setText(tr("set.engine_fail", reason=tr("fk.not_configured")))
            return
        self.test_result.setText("\u2026")
        self.test_btn.setEnabled(False)
        QThreadPool.globalInstance().start(_TestJob(eid, engine, self._test_signals))

    def _on_test_done(self, eid: str, ok: bool, message: str) -> None:
        self.test_btn.setEnabled(True)
        if eid == self._current_engine_id():
            self.test_result.setText(tr("set.engine_ok", sample=message) if ok else tr("set.engine_fail", reason=message))

    # ----------------------------------------------------------------- Glossary
    def _page_glossary(self) -> QWidget:
        c = self.config
        self.sync_edit = QLineEdit(c.get("sync_folder"))
        self.sync_edit.setPlaceholderText(tr("st.off_choose_a_onedrive"))
        self.sync_edit.setAccessibleName(tr("set.sync_folder"))
        sync = QWidget()
        sync.setObjectName("Plain")
        row = QHBoxLayout(sync)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.sync_edit, stretch=1)
        row.addWidget(button(tr("st.browse"), self._browse_sync))
        self.backup_spin = Spin(0, 24 * 90, c.get("backup_interval_hours"), tr("set.effects_off"))
        self.backup_keep = Spin(1, 365, c.get("backup_keep"))
        self.examples_cb = Switch(c.get("keep_examples"))
        self.new_spin = Spin(0, 500, c.get("study_new_per_day"))
        self.rev_spin = Spin(0, 5000, c.get("study_reviews_per_day"))
        self.rules_edit = QPlainTextEdit()
        self.rules_edit.setPlaceholderText("acrobat.exe = academic\nwinword.exe = office")
        self.rules_edit.setPlainText("\n".join(f"{p} = {d}" for p, d in c.get("app_rules").items()))
        self.domains_edit = QPlainTextEdit()
        self.domains_edit.setPlaceholderText("medical = Medical, 12, 8     (name = Label, boost, penalty)")
        self.domains_edit.setPlainText("\n".join(
            f"{n} = {s['label']}, {s['boost']}, {s['penalty']}" for n, s in c.get("custom_domains").items()))
        for edit in (self.rules_edit, self.domains_edit):
            edit.setFixedHeight(80)
        page = Page(tr("set.glossary"), (
            Group(tr("fk.group_safety"), (
                SettingRow(tr("set.sync_folder"), sync, tr("fk.sync_hint"), below=True),
                SettingRow(tr("set.backup"), self.backup_spin),
                SettingRow(tr("st.backups_to_keep"), self.backup_keep),
                SettingRow(tr("set.open_backups"), button(tr("fk.open"), self.open_backups_requested.emit)))),
            Group(tr("fk.group_study"), (
                SettingRow(tr("set.keep_examples"), self.examples_cb, tr("fk.examples_hint")),
                SettingRow(tr("st.new_cards_per_day"), self.new_spin),
                SettingRow(tr("st.reviews_per_day"), self.rev_spin))),
            Group(tr("fk.group_domains"), (
                SettingRow(tr("set.app_rules"), self.rules_edit, tr("fk.app_rules_hint"), below=True),
                SettingRow(tr("set.custom_domains"), self.domains_edit, tr("fk.domains_hint"), below=True))),
        ))

        def reset() -> None:
            self.sync_edit.clear()
            self.backup_spin.setValue(24)
            self.backup_keep.setValue(14)
            self.examples_cb.setChecked(False)
            self.new_spin.setValue(20)
            self.rev_spin.setValue(200)
            self.rules_edit.clear()
            self.domains_edit.clear()
        self._reset_fns[4] = reset
        return page

    @staticmethod
    def parse_domains(text: str) -> Dict[str, dict]:
        out: Dict[str, dict] = {}
        for line in text.splitlines():
            if "=" not in line:
                continue
            name, rest = line.split("=", 1)
            parts = [p.strip() for p in rest.split(",")]
            spec: dict = {"label": parts[0] if parts and parts[0] else name.strip().title()}
            for key, i in (("boost", 1), ("penalty", 2)):
                if len(parts) > i and parts[i].isdigit():
                    spec[key] = int(parts[i])
            out[name.strip().lower()] = spec
        return out

    @staticmethod
    def parse_rules(text: str) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for line in text.splitlines():
            if "=" in line:
                proc, dom = line.split("=", 1)
                out[proc.strip()] = dom.strip().lower()
        return out

    # ------------------------------------------------------------------ Privacy
    def _page_privacy(self) -> QWidget:
        c = self.config
        self.history_cb = Switch(c.get("save_history"))
        self.snapshot_cb = Switch(c.get("keep_rescan_snapshot"))
        self.telemetry_cb = Switch(c.get("telemetry_enabled"))
        self.tm_combo = Combo([(value, tr(f"priv.tm_{value}")) for value in ("auto", "on", "off")], c.get("tm_persist"))
        self.corr_cb = Switch(c.get("corrections_suggest"))
        self.tm_stats_label = QLabel("")
        self.tm_stats_label.setObjectName("RowHint")

        def clear(request) -> None:
            request.emit()
            self.tm_stats_label.setText(tr("priv.cleared"))
        clear_row = QWidget()
        clear_row.setObjectName("Plain")
        row = QHBoxLayout(clear_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(button(tr("priv.clear_tm"), lambda: clear(self.clear_memory_requested)))
        row.addWidget(button(tr("priv.clear_corr"), lambda: clear(self.clear_corrections_requested)))
        row.addWidget(self.tm_stats_label, stretch=1)
        self.leaves_label = QLabel("")
        self.leaves_label.setWordWrap(True)
        self.leaves_label.setObjectName("RowHint")
        page = Page(tr("set.privacy"), (
            Group(tr("fk.group_leaves"), (SettingRow("", self.leaves_label, below=True, keywords=tr("fk.group_leaves")),)),
            Group(tr("fk.group_kept"), (
                SettingRow(tr("fk.history"), self.history_cb, tr("st.keep_a_local_history")),
                SettingRow(tr("fk.snapshot"), self.snapshot_cb, tr("st.the_captured_image_stays")),
                SettingRow(tr("fk.telemetry"), self.telemetry_cb, tr("st.counts_timings_and_feature")))),
            Group(tr("priv.tm"), (
                SettingRow(tr("priv.tm_persist"), self.tm_combo, tr("priv.tm_note")),
                SettingRow(tr("priv.corr_suggest"), self.corr_cb),
                SettingRow("", clear_row, below=True, keywords=tr("priv.clear_tm")))),
        ))
        self.engine_list.itemChanged.connect(lambda _i: self._refresh_leaves())
        self._refresh_leaves()

        def reset() -> None:
            self.history_cb.setChecked(True)
            self.snapshot_cb.setChecked(True)
            self.telemetry_cb.setChecked(False)
            self.tm_combo.setCurrentIndex(0)
            self.corr_cb.setChecked(True)
        self._reset_fns[6] = reset
        return page

    def _refresh_leaves(self) -> None:
        lines = []
        for i in range(self.engine_list.count()):
            item = self.engine_list.item(i)
            if item.checkState() != Qt.Checked:
                continue
            eid = item.data(Qt.UserRole)
            engine = build_engine(eid, self._settings_cache)
            off = getattr(getattr(engine, "capabilities", None), "sends_text_off_device", True)
            lines.append(f"\u2022 {ENGINE_LABELS[eid]}: " + (tr("set.engine_off_device") if off else tr("set.engine_local")))
        self.leaves_label.setText("\n".join((tr("fk.leaves_intro"), *(lines or [tr("fk.leaves_none")]), tr("fk.leaves_images"))))

    # ------------------------------------------------------------------ Context (v3.1)
    def _page_context(self) -> QWidget:
        self.context_page = ContextPage(self.config)
        self._reset_fns[5] = self.context_page.reset
        return self.context_page

    def set_memory_stats(self, lines: int, requests: int) -> None:
        """Local counter shown under the translation-memory setting (never sent anywhere)."""
        self.tm_stats_label.setText(tr("priv.tm_stats", lines=lines, requests=requests))

    # ----------------------------------------------------------------- Advanced
    def _page_advanced(self) -> QWidget:
        c = self.config
        self.autostart_cb = Switch(c.get("autostart"))
        self.update_cb = Switch(c.get("update_check"))
        self.tts_backend_combo = Combo([(value, tr(f"set.tts_{value}")) for value in ("auto", "winrt", "sapi5")], c.get("tts_backend"))
        self.tts_rate_combo = Combo()
        current = c.get("tts_rate")
        rates = [0.75, 0.9, 1.0, 1.15, 1.25]
        if not any(math.isclose(current, r) for r in rates):
            rates = sorted(rates + [current])            # keep a hand-edited value instead of replacing it
        for rate in rates:
            self.tts_rate_combo.addItem(f"{rate:g}x", rate)
        self.tts_rate_combo.setCurrentIndex(next(i for i, r in enumerate(rates) if math.isclose(current, r)))
        page = Page(tr("set.advanced"), (
            Group(tr("fk.group_app"), (
                SettingRow(tr("set.autostart"), self.autostart_cb),
                SettingRow(tr("fk.updates"), self.update_cb, tr("fk.updates_hint")),
                SettingRow(tr("fk.check_now"), button(tr("fk.check"), self.check_updates_requested.emit)))),
            Group(tr("set.tts_section"), (
                SettingRow(tr("set.tts_backend"), self.tts_backend_combo, tr("set.tts_backend_tip")),
                SettingRow(tr("set.tts_rate"), self.tts_rate_combo))),
            Group(tr("tray.help"), (
                SettingRow(tr("set.run_check"), button(tr("fk.run"), self.env_check_requested.emit), tr("fk.run_check_hint")),
                SettingRow(tr("set.diagnostics"), button(tr("popup.copy"), self.diagnostics_requested.emit), tr("fk.diagnostics_hint")),
                SettingRow(tr("set.rerun_wizard"), button(tr("fk.open"), self.rerun_wizard_requested.emit)))),
        ))

        def reset() -> None:
            self.autostart_cb.setChecked(False)
            self.update_cb.setChecked(False)
            self.tts_backend_combo.setCurrentIndex(self.tts_backend_combo.findData(self._default("tts_backend")))
            self.tts_rate_combo.setCurrentIndex(next(
                i for i in range(self.tts_rate_combo.count())
                if math.isclose(self.tts_rate_combo.itemData(i), self._default("tts_rate"))))
        self._reset_fns[7] = reset
        return page

    # ------------------------------------------------------------------ browsing
    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("fk.pick_tesseract"), "",
                                              "Tesseract (tesseract.exe tesseract);;* (*)")
        if path:
            self.tess_edit.setText(path)

    def _browse_sync(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("set.sync_folder"), self.sync_edit.text())
        if path:
            self.sync_edit.setText(path)

    def _refresh_status(self) -> None:
        found = find_tesseract(self.tess_edit.text().strip())
        self.tess_row.set_hint(tr("fk.tesseract_found", path=found) if found else tr("fk.tesseract_missing"))

    # -------------------------------------------------------------------- accept
    def accept(self) -> None:
        for key, edit in self.hotkey_edits.items():
            text = edit.combo()
            if not text:
                if key == "hotkey":
                    QMessageBox.warning(self, tr("st.invalid_hotkey"), tr("st.capture_empty"))
                    return
                continue
            if normalize_hotkey(text) is None:
                QMessageBox.warning(self, tr("st.invalid_hotkey"), tr("st.hotkey_format", label=hotkey_label(key)))
                return
        conflicts = [f"{hotkey_label(key)}: {note.text()}" for key, note in self.conflict_labels.items() if note.text()]
        if conflicts:
            QMessageBox.warning(self, tr("st.duplicate_hotkeys"), "\n".join(conflicts))
            return
        path = self.tess_edit.text().strip()
        if path and not os.path.isfile(path):
            QMessageBox.warning(self, tr("st.tess_missing"), tr("st.file_missing"))
            return
        if self.lang_boxes and not any(b.isChecked() for b in self.lang_boxes.values()):
            QMessageBox.warning(self, tr("st.ocr_languages"), tr("st.pick_pack"))
            return
        sync = self.sync_edit.text().strip()
        if sync and not os.path.isdir(sync):
            QMessageBox.warning(self, tr("set.sync_folder"), tr("st.folder_missing"))
            return
        domains_raw = self.parse_domains(self.domains_edit.toPlainText())
        domains = sanitize_custom_domains(domains_raw)
        if len(domains) != len(domains_raw):
            QMessageBox.warning(self, tr("set.custom_domains"),
                                tr("st.domains_rejected"))
            return
        rules_raw = self.parse_rules(self.rules_edit.toPlainText())
        if len(sanitize_app_rules(rules_raw, domains)) != len(rules_raw):
            QMessageBox.warning(self, tr("set.app_rules"), tr("st.rules_unknown"))
            return
        self._store_engine_fields()
        for eid, value in self._pending_keys.items():              # keys go to the Credential Manager only
            if eid in KEYED_ENGINES:
                secrets.set_secret(eid, value)
        super().accept()

    def take_over(self) -> None:
        """The welcome guide was run from here and has stored its answers: show them, or *Save* would write the old ones back."""
        self.theme_picker.select(self.config.get("theme"))
        self._apply_theme(self.config.get("theme"))
        self.hotkey_edits["hotkey"].set_combo(self.config.get("hotkey"))
        self.tess_edit.setText(self.config.get("tesseract_path"))
        self.telemetry_cb.setChecked(self.config.get("telemetry_enabled"))

    def reject(self) -> None:
        for eid, value in self._keys_before_test.items():          # "Test connection" had to store the typed key
            secrets.set_secret(eid, value)
        super().reject()

    def values(self) -> dict:
        self._store_engine_fields()
        checked = [l for l, b in self.lang_boxes.items() if b.isChecked()]
        engines = [{"id": self.engine_list.item(i).data(Qt.UserRole),
                    "enabled": self.engine_list.item(i).checkState() == Qt.Checked}
                   for i in range(self.engine_list.count())]
        domains = sanitize_custom_domains(self.parse_domains(self.domains_edit.toPlainText()))
        return {
            "theme": self.theme_picker.current(),
            "use_accent_colour": self.accent_cb.isChecked(),
            "effects": self.effects_combo.currentData(),
            "popup_opacity": self.opacity_slider.value(),
            "compact_mode": self.compact_cb.isChecked(),
            "hover_actions": self.hover_actions_cb.isChecked(),
            "unpinned_behavior": self.unpinned_combo.currentData(),
            "auto_hide_seconds": self.autohide_spin.value(),
            "ui_language": self.language_combo.currentData(),
            "hotkey": normalize_hotkey(self.hotkey_edits["hotkey"].combo()),
            "retranslate_hotkey": normalize_hotkey(self.hotkey_edits["retranslate_hotkey"].combo()) or "",
            "clipboard_hotkey": normalize_hotkey(self.hotkey_edits["clipboard_hotkey"].combo()) or "",
            "lens_hotkey": normalize_hotkey(self.hotkey_edits["lens_hotkey"].combo()) or "",
            "selection_hotkey": normalize_hotkey(self.hotkey_edits["selection_hotkey"].combo()) or "",
            "watch_hotkey": normalize_hotkey(self.hotkey_edits["watch_hotkey"].combo()) or "",
            "selection_uia_only": self.sel_uia_cb.isChecked(),
            "tm_persist": self.tm_combo.currentData(),
            "corrections_suggest": self.corr_cb.isChecked(),
            **self.context_page.values(),
            "hotkey_backend": self.backend_combo.currentData(),
            "hover_translate": self.hover_cb.isChecked(),
            "hover_modifier": self.hover_mod.currentData(),
            "watch_allow_keys": self.watch_keys_cb.isChecked(),
            "hover_allow_llm": self.hover_llm_cb.isChecked(),
            "hover_llm_per_minute": self.hover_llm_spin.value(),
            "tesseract_path": self.tess_edit.text().strip(),
            # empty list = "use every installed pack" (auto)
            "ocr_languages": [] if set(checked) == set(self.installed) else checked,
            "ocr_engine": self.engine_combo.currentData(),
            "auto_group_paragraphs": self.group_cb.isChecked(),
            "dark_mode_auto_invert": self.invert_cb.isChecked(),
            "ocr_keep_ready": self.ready_cb.isChecked(),
            "translation_engines": engines,
            "engine_settings": {k: v for k, v in self._settings_cache.items() if v},
            "sync_folder": self.sync_edit.text().strip(),
            "backup_interval_hours": self.backup_spin.value(),
            "backup_keep": self.backup_keep.value(),
            "keep_examples": self.examples_cb.isChecked(),
            "study_new_per_day": self.new_spin.value(),
            "study_reviews_per_day": self.rev_spin.value(),
            "app_rules": sanitize_app_rules(self.parse_rules(self.rules_edit.toPlainText()), domains),
            "custom_domains": domains,
            "save_history": self.history_cb.isChecked(),
            "keep_rescan_snapshot": self.snapshot_cb.isChecked(),
            "telemetry_enabled": self.telemetry_cb.isChecked(),
            "autostart": self.autostart_cb.isChecked(),
            "update_check": self.update_cb.isChecked(),
            "tts_backend": self.tts_backend_combo.currentData(),
            "tts_rate": self.tts_rate_combo.currentData(),
        }
