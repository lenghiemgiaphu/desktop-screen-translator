"""Settings: a left navigation (Appearance, Hotkeys, OCR, Translation engines, Glossary, Privacy, Advanced),
live theme preview, per-section reset, key capture fields with instant conflicts, engine list with drag-to-reorder,
Test connection (off the GUI thread) and API keys kept in the Windows Credential Manager (never in config.json).

Contract kept from earlier versions: ``SettingsDialog(config, installed_langs)`` and ``values() -> dict``.
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Optional

from PyQt5.QtCore import QObject, QRunnable, Qt, QThreadPool, pyqtSignal
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                             QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout,
                             QWidget)

import config as cfg_mod
from config import HOTKEY_KEYS, Config, find_tesseract, hotkey_conflicts, normalize_hotkey
from core import secrets
from core.context_detector import sanitize_app_rules, sanitize_custom_domains
from core.netpolicy import endpoint_problem
from core.engines.base import EngineError
from core.engines.registry import ENGINE_IDS, ENGINE_LABELS, build_engine, sanitize_engine_list
from core.i18n import LANGUAGES, tr
from core.languages import PREFERRED_OCR_LANGS
from ui.context_settings import ContextPage
from ui.key_capture import KeyCapture
from ui.styles import THEME_LABELS, all_qss

NAV = ("set.appearance", "set.hotkeys", "set.ocr", "set.engines", "set.glossary", "set.privacy", "set.advanced",
       "set.context")
KEYED_ENGINES = ("deepl", "azure", "llm", "libretranslate")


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
    manage_packs_requested = pyqtSignal()
    clear_memory_requested = pyqtSignal()
    clear_corrections_requested = pyqtSignal()
    domain_packs_requested = pyqtSignal()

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
        self.setWindowTitle(f"{tr('set.title')} \u2013 Contextual UI Screen Translator")
        self.setStyleSheet(all_qss(config.get("theme")))
        self.setMinimumSize(760, 520)

        outer = QVBoxLayout(self)
        body = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        self.nav.setFixedWidth(170)
        self.nav.setAccessibleName(tr("st.settings_sections"))
        for key in NAV:
            self.nav.addItem(tr(key))
        self.pages = QStackedWidget()
        for builder in (self._page_appearance, self._page_hotkeys, self._page_ocr, self._page_engines,
                        self._page_glossary, self._page_privacy, self._page_advanced, self._page_context):
            self.pages.addWidget(builder())
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda _i: self._update_reset_button())
        body.addWidget(self.nav)
        body.addWidget(self.pages, stretch=1)
        outer.addLayout(body, stretch=1)

        foot = QHBoxLayout()
        self.reset_btn = QPushButton(tr("set.reset_section"))
        self.reset_btn.setAutoDefault(False)
        self.reset_btn.clicked.connect(lambda: self._reset_fns.get(self.pages.currentIndex(), lambda: None)())
        foot.addWidget(self.reset_btn)
        foot.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        foot.addWidget(buttons)
        outer.addLayout(foot)
        self.nav.setCurrentRow(0)

    # ------------------------------------------------------------------ helpers
    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Section")
        return label

    def _page(self) -> tuple:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(8)
        return page, lay

    def _update_reset_button(self) -> None:
        self.reset_btn.setEnabled(self.pages.currentIndex() in self._reset_fns)

    @staticmethod
    def _default(key: str):
        return cfg_mod.DEFAULTS[key]

    # --------------------------------------------------------------- Appearance
    def _page_appearance(self) -> QWidget:
        page, root = self._page()
        c = self.config
        root.addWidget(self._section(tr("set.appearance")))
        self.theme_combo = QComboBox()
        for name, label in THEME_LABELS.items():
            self.theme_combo.addItem(label, name)
        self.theme_combo.setCurrentIndex(max(self.theme_combo.findData(c.get("theme")), 0))
        self.theme_combo.setAccessibleName(tr("set.theme"))
        self.theme_combo.currentIndexChanged.connect(
            lambda _i: self.setStyleSheet(all_qss(self.theme_combo.currentData())))       # live preview
        self.accent_cb = QCheckBox(tr("set.accent"))
        self.accent_cb.setChecked(c.get("use_accent_colour"))
        self.effects_combo = QComboBox()
        for value, key in (("full", "set.effects_full"), ("reduced", "set.effects_reduced"), ("off", "set.effects_off")):
            self.effects_combo.addItem(tr(key), value)
        self.effects_combo.setCurrentIndex(max(self.effects_combo.findData(c.get("effects")), 0))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(85, 100)
        self.opacity_slider.setValue(c.get("popup_opacity"))
        self.opacity_label = QLabel(f"{self.opacity_slider.value()} %")
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_label.setText(f"{v} %"))
        self.compact_cb = QCheckBox(tr("popup.compact"))
        self.compact_cb.setChecked(c.get("compact_mode"))
        self.hover_actions_cb = QCheckBox(tr("st.show_card_buttons_only"))
        self.hover_actions_cb.setChecked(c.get("hover_actions"))
        self.unpinned_combo = QComboBox()
        self.unpinned_combo.addItem(tr("st.move_behind_other_windows"), "behind")
        self.unpinned_combo.addItem(tr("st.stay_on_top"), "ontop")
        self.unpinned_combo.setCurrentIndex(max(self.unpinned_combo.findData(c.get("unpinned_behavior")), 0))
        self.autohide_spin = QSpinBox()
        self.autohide_spin.setRange(0, 600)
        self.autohide_spin.setSpecialValueText("Never")
        self.autohide_spin.setValue(c.get("auto_hide_seconds"))
        self.language_combo = QComboBox()
        self.language_combo.addItem(tr("set.language_auto"), "auto")
        for code, name in LANGUAGES.items():
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(max(self.language_combo.findData(c.get("ui_language")), 0))
        form = QFormLayout()
        form.addRow(tr("set.theme"), self.theme_combo)
        form.addRow("", self.accent_cb)
        form.addRow(tr("set.effects"), self.effects_combo)
        row = QHBoxLayout()
        row.addWidget(self.opacity_slider)
        row.addWidget(self.opacity_label)
        form.addRow(tr("set.opacity"), row)
        form.addRow("", self.compact_cb)
        form.addRow("", self.hover_actions_cb)
        form.addRow(tr("st.unpinned_popup"), self.unpinned_combo)
        form.addRow(tr("set.auto_hide"), self.autohide_spin)
        form.addRow(tr("set.language"), self.language_combo)
        root.addLayout(form)
        root.addStretch()

        def reset() -> None:
            self.theme_combo.setCurrentIndex(self.theme_combo.findData(self._default("theme")))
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
        page, root = self._page()
        root.addWidget(self._section(tr("set.hotkeys")))
        self.hotkey_edits: Dict[str, KeyCapture] = {}
        self.conflict_labels: Dict[str, QLabel] = {}
        grid = QGridLayout()
        for i, (key, label) in enumerate(HOTKEY_KEYS):
            grid.addWidget(QLabel(label), i * 2, 0)
            edit = KeyCapture(str(self.config.get(key) or ""))
            edit.combo_changed.connect(lambda _c: self._check_hotkey_conflicts())
            self.hotkey_edits[key] = edit
            grid.addWidget(edit, i * 2, 1)
            note = QLabel("")
            note.setObjectName("ConflictText")
            self.conflict_labels[key] = note
            grid.addWidget(note, i * 2 + 1, 1)
        root.addLayout(grid)
        self.backend_combo = QComboBox()
        for value, label in (("auto", "Automatic (RegisterHotKey, falls back to the keyboard hook)"),
                             ("native", "RegisterHotKey only"), ("keyboard", "Keyboard hook (legacy)")):
            self.backend_combo.addItem(label, value)
        self.backend_combo.setCurrentIndex(max(self.backend_combo.findData(self.config.get("hotkey_backend")), 0))
        form = QFormLayout()
        form.addRow(tr("set.hotkey_backend"), self.backend_combo)
        self.hover_cb = QCheckBox(tr("set.hover"))
        self.hover_cb.setChecked(self.config.get("hover_translate"))
        self.hover_mod = QComboBox()
        for m in ("alt", "ctrl", "shift"):
            self.hover_mod.addItem(m.upper(), m)
        self.hover_mod.setCurrentIndex(max(self.hover_mod.findData(self.config.get("hover_modifier")), 0))
        form.addRow("", self.hover_cb)
        form.addRow(tr("st.hover_key"), self.hover_mod)
        self.hover_llm_cb = QCheckBox(tr("set.hover_llm"))
        self.hover_llm_cb.setChecked(bool(self.config.get("hover_allow_llm")))
        self.hover_llm_spin = QSpinBox()
        self.hover_llm_spin.setRange(1, 60)
        self.hover_llm_spin.setAccessibleName(tr("set.hover_llm_cap"))
        self.hover_llm_spin.setValue(int(self.config.get("hover_llm_per_minute")))
        self.hover_llm_spin.setEnabled(self.hover_llm_cb.isChecked())
        self.hover_llm_cb.toggled.connect(self.hover_llm_spin.setEnabled)
        form.addRow("", self.hover_llm_cb)
        form.addRow(tr("set.hover_llm_cap"), self.hover_llm_spin)
        self.sel_uia_cb = QCheckBox(tr("sel.uia_only"))
        self.sel_uia_cb.setChecked(bool(self.config.get("selection_uia_only")))
        form.addRow("", self.sel_uia_cb)
        root.addLayout(form)
        sel_note = QLabel(tr("sel.note"))
        sel_note.setWordWrap(True)
        sel_note.setObjectName("Status")
        root.addWidget(sel_note)
        root.addStretch()
        self._check_hotkey_conflicts()

        def reset() -> None:
            for key, _label in HOTKEY_KEYS:
                self.hotkey_edits[key].set_combo(self._default(key))
            self.backend_combo.setCurrentIndex(0)
            self.hover_cb.setChecked(False)
            self.hover_mod.setCurrentIndex(0)
            self.hover_llm_cb.setChecked(False)
            self.hover_llm_spin.setValue(6)
            self.sel_uia_cb.setChecked(False)
        self._reset_fns[1] = reset
        return page

    def _check_hotkey_conflicts(self) -> None:
        combos = {k: e.combo() for k, e in self.hotkey_edits.items()}
        seen: Dict[str, str] = {}
        labels = dict(HOTKEY_KEYS)
        for key, combo in combos.items():
            note = ""
            if combo and combo in seen:
                note = tr("set.conflict", other=labels[seen[combo]])
            elif combo:
                seen[combo] = key
            self.conflict_labels[key].setText(note)
            self.hotkey_edits[key].set_conflict(note)

    # ---------------------------------------------------------------------- OCR
    def _page_ocr(self) -> QWidget:
        page, root = self._page()
        c = self.config
        root.addWidget(self._section("Tesseract OCR executable"))
        row = QHBoxLayout()
        self.tess_edit = QLineEdit(c.get("tesseract_path"))
        self.tess_edit.setPlaceholderText(tr("st.leave_empty_to_auto"))
        browse = QPushButton(tr("st.browse"))
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        row.addWidget(self.tess_edit, stretch=1)
        row.addWidget(browse)
        root.addLayout(row)
        self.tess_status = QLabel()
        self.tess_status.setObjectName("Status")
        root.addWidget(self.tess_status)
        self.tess_edit.textChanged.connect(self._refresh_status)
        self._refresh_status()

        root.addWidget(self._section("OCR language packs (installed)"))
        chosen = c.get("ocr_languages") or self.installed
        self.lang_boxes: Dict[str, QCheckBox] = {}
        grid = QGridLayout()
        for i, lang in enumerate(self.installed):
            box = QCheckBox(lang)
            box.setChecked(lang in chosen)
            self.lang_boxes[lang] = box
            grid.addWidget(box, i // 4, i % 4)
        if self.installed:
            root.addLayout(grid)
        else:
            root.addWidget(QLabel(tr("st.no_supported_packs_found")))

        root.addWidget(self._section("Recognition"))
        self.engine_combo = QComboBox()
        for value, label in (("auto", tr("set.ocr_auto")), ("tesseract", "Tesseract"), ("windows", "Windows OCR"),
                             ("onnx", "RapidOCR (ONNX)")):
            ok = self.ocr_availability.get(value, True) if value != "auto" else True
            self.engine_combo.addItem(label + ("" if ok else "  (not installed)"), value)
        self.engine_combo.setCurrentIndex(max(self.engine_combo.findData(c.get("ocr_engine")), 0))
        form = QFormLayout()
        form.addRow(tr("set.ocr_engine"), self.engine_combo)
        root.addLayout(form)
        self.group_cb = QCheckBox(tr("st.merge_wrapped_lines_into"))
        self.group_cb.setChecked(c.get("auto_group_paragraphs"))
        self.invert_cb = QCheckBox(tr("st.automatically_invert_dark_mode"))
        self.invert_cb.setChecked(c.get("dark_mode_auto_invert"))
        self.uia_cb = QCheckBox(tr("st.experimental_read_native_controls"))
        self.uia_cb.setChecked(c.get("ocr_ui_automation"))
        for w in (self.group_cb, self.invert_cb, self.uia_cb):
            root.addWidget(w)
        root.addStretch()

        def reset() -> None:
            self.engine_combo.setCurrentIndex(0)
            self.group_cb.setChecked(True)
            self.invert_cb.setChecked(True)
            self.uia_cb.setChecked(False)
            for b in self.lang_boxes.values():
                b.setChecked(True)
        self._reset_fns[2] = reset
        return page

    # ------------------------------------------------------- Translation engines
    def _page_engines(self) -> QWidget:
        page, root = self._page()
        c = self.config
        root.addWidget(self._section(tr("set.engines")))
        hint = QLabel(tr("st.drag_to_reorder_the"))
        hint.setObjectName("Status")
        hint.setWordWrap(True)
        root.addWidget(hint)
        row = QHBoxLayout()
        self.engine_list = QListWidget()
        self.engine_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.engine_list.setDefaultDropAction(Qt.MoveAction)
        self.engine_list.setAccessibleName(tr("set.engines"))
        for item in sanitize_engine_list(c.get("translation_engines")):
            li = QListWidgetItem(ENGINE_LABELS[item["id"]])
            li.setData(Qt.UserRole, item["id"])
            li.setFlags(li.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            li.setCheckState(Qt.Checked if item["enabled"] else Qt.Unchecked)
            self.engine_list.addItem(li)
        self.engine_list.setFixedWidth(210)
        self.engine_list.currentRowChanged.connect(lambda _r: self._show_engine())
        row.addWidget(self.engine_list)

        detail = QWidget()
        dl = QVBoxLayout(detail)
        self.engine_privacy = QLabel("")
        self.engine_privacy.setWordWrap(True)
        self.engine_privacy.setObjectName("Status")
        dl.addWidget(self.engine_privacy)
        form = QFormLayout()
        settings = c.get("engine_settings")
        self.f_key = QLineEdit()
        self.f_key.setEchoMode(QLineEdit.Password)
        self.f_key.setAccessibleName(tr("set.engine_key"))
        self.f_key.textEdited.connect(self._key_edited)
        self.f_endpoint, self.f_model, self.f_region, self.f_email = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.f_protocol = QComboBox()
        self.f_protocol.addItem("Anthropic", "anthropic")
        self.f_protocol.addItem("OpenAI-compatible", "openai")
        self.f_max_tokens, self.f_price_in, self.f_price_out = QLineEdit(), QLineEdit(), QLineEdit()
        self._engine_fields = {"key": self.f_key, "endpoint": self.f_endpoint, "model": self.f_model,
                               "region": self.f_region, "email": self.f_email, "protocol": self.f_protocol,
                               "max_tokens": self.f_max_tokens, "price_in": self.f_price_in,
                               "price_out": self.f_price_out}
        self._engine_rows = {}
        for name, label in (("key", tr("set.engine_key")), ("endpoint", "Endpoint URL"), ("model", "Model"),
                            ("protocol", "Protocol"), ("region", "Region"), ("email", "E-mail (optional)"),
                            ("max_tokens", "Max output tokens"), ("price_in", "Price per 1M input tokens ($)"),
                            ("price_out", "Price per 1M output tokens ($)")):
            lab = QLabel(label)
            form.addRow(lab, self._engine_fields[name])
            self._engine_rows[name] = (lab, self._engine_fields[name])
        dl.addLayout(form)
        self._settings_cache: Dict[str, Dict[str, str]] = {k: dict(v) for k, v in settings.items()}
        self.test_btn = QPushButton(tr("set.engine_test"))
        self.test_btn.setAutoDefault(False)
        self.test_btn.clicked.connect(lambda: self._test_engine())
        self.clear_key_btn = QPushButton(tr("st.remove_stored_key"))
        self.clear_key_btn.setAutoDefault(False)
        self.clear_key_btn.clicked.connect(lambda: self._clear_key())
        self.packs_btn = QPushButton(tr("st.manage_language_packs"))
        self.packs_btn.setAutoDefault(False)
        self.packs_btn.clicked.connect(lambda: self.manage_packs_requested.emit())
        btns = QHBoxLayout()
        for b in (self.test_btn, self.clear_key_btn, self.packs_btn):
            btns.addWidget(b)
        dl.addLayout(btns)
        self.test_result = QLabel("")
        self.test_result.setWordWrap(True)
        dl.addWidget(self.test_result)
        self.cost_label = QLabel("")
        dl.addWidget(self.cost_label)
        dl.addStretch()
        row.addWidget(detail, stretch=1)
        root.addLayout(row, stretch=1)
        self._engine_loaded = ""
        self.engine_list.setCurrentRow(0)

        def reset() -> None:
            self.engine_list.clear()
            for item in sanitize_engine_list(None):
                li = QListWidgetItem(ENGINE_LABELS[item["id"]])
                li.setData(Qt.UserRole, item["id"])
                li.setFlags(li.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                li.setCheckState(Qt.Checked if item["enabled"] else Qt.Unchecked)
                self.engine_list.addItem(li)
            self.engine_list.setCurrentRow(0)
        self._reset_fns[3] = reset
        return page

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
        self.f_key.setPlaceholderText("\u2022\u2022\u2022\u2022 stored in Credential Manager" if secrets.has_secret(eid)
                                      else "not set")
        visible = {"key": eid in KEYED_ENGINES,
                   "endpoint": eid in ("libretranslate", "azure", "llm"),
                   "model": eid == "llm", "protocol": eid == "llm", "region": eid == "azure",
                   "email": eid == "mymemory", "max_tokens": eid == "llm", "price_in": eid == "llm",
                   "price_out": eid == "llm"}
        for name, (lab, widget) in self._engine_rows.items():
            lab.setVisible(visible[name])
            widget.setVisible(visible[name])
        self.clear_key_btn.setVisible(eid in KEYED_ENGINES)
        self.packs_btn.setVisible(eid == "offline")
        self.test_result.setText("")
        engine = build_engine(eid, self._settings_cache)
        note = getattr(engine, "privacy_note", "") if engine else ""
        off = getattr(getattr(engine, "capabilities", None), "sends_text_off_device", True)
        warning = ""
        endpoint = getattr(engine, "endpoint", "") if engine else ""
        if endpoint and eid in ("libretranslate", "azure", "llm"):
            warning = endpoint_problem(endpoint, bool(getattr(engine, "allow_lan_http", False)))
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
                                f"  ({usage['tokens_in']} in / {usage['tokens_out']} out tokens)")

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
        if key:                                           # test with what is typed, without storing it yet
            secrets.set_secret(eid, key)
        engine = build_engine(eid, self._settings_cache)
        if engine is None or not engine.is_configured():
            self.test_result.setText(tr("set.engine_fail", reason="not configured"))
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
        page, root = self._page()
        c = self.config
        root.addWidget(self._section(tr("set.glossary")))
        form = QFormLayout()
        self.sync_edit = QLineEdit(c.get("sync_folder"))
        self.sync_edit.setPlaceholderText(tr("st.off_choose_a_onedrive"))
        pick = QPushButton(tr("st.browse"))
        pick.setAutoDefault(False)
        pick.clicked.connect(self._browse_sync)
        srow = QHBoxLayout()
        srow.addWidget(self.sync_edit, stretch=1)
        srow.addWidget(pick)
        form.addRow(tr("set.sync_folder"), srow)
        self.backup_spin = QSpinBox()
        self.backup_spin.setRange(0, 24 * 90)
        self.backup_spin.setSpecialValueText("Off")
        self.backup_spin.setValue(c.get("backup_interval_hours"))
        self.backup_keep = QSpinBox()
        self.backup_keep.setRange(1, 365)
        self.backup_keep.setValue(c.get("backup_keep"))
        open_b = QPushButton(tr("set.open_backups"))
        open_b.setAutoDefault(False)
        open_b.clicked.connect(lambda: self.open_backups_requested.emit())
        form.addRow(tr("set.backup"), self.backup_spin)
        form.addRow(tr("st.backups_to_keep"), self.backup_keep)
        form.addRow("", open_b)
        self.examples_cb = QCheckBox(tr("set.keep_examples"))
        self.examples_cb.setChecked(c.get("keep_examples"))
        form.addRow("", self.examples_cb)
        self.new_spin, self.rev_spin = QSpinBox(), QSpinBox()
        self.new_spin.setRange(0, 500)
        self.new_spin.setValue(c.get("study_new_per_day"))
        self.rev_spin.setRange(0, 5000)
        self.rev_spin.setValue(c.get("study_reviews_per_day"))
        form.addRow(tr("st.new_cards_per_day"), self.new_spin)
        form.addRow(tr("st.reviews_per_day"), self.rev_spin)
        root.addLayout(form)
        root.addWidget(self._section(tr("set.app_rules")))
        self.rules_edit = QPlainTextEdit()
        self.rules_edit.setPlaceholderText("acrobat.exe = academic\nwinword.exe = office")
        self.rules_edit.setPlainText("\n".join(f"{p} = {d}" for p, d in c.get("app_rules").items()))
        self.rules_edit.setFixedHeight(80)
        root.addWidget(self.rules_edit)
        root.addWidget(self._section(tr("set.custom_domains")))
        self.domains_edit = QPlainTextEdit()
        self.domains_edit.setPlaceholderText("medical = Medical, 12, 8     (name = Label, boost, penalty)")
        self.domains_edit.setPlainText("\n".join(
            f"{n} = {s['label']}, {s['boost']}, {s['penalty']}" for n, s in c.get("custom_domains").items()))
        self.domains_edit.setFixedHeight(80)
        root.addWidget(self.domains_edit)
        root.addStretch()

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
        page, root = self._page()
        c = self.config
        root.addWidget(self._section(tr("set.privacy")))
        self.history_cb = QCheckBox(tr("st.keep_a_local_history"))
        self.history_cb.setChecked(c.get("save_history"))
        self.snapshot_cb = QCheckBox(tr("st.keep_the_last_capture"))
        self.snapshot_cb.setChecked(c.get("keep_rescan_snapshot"))
        self.snapshot_cb.setToolTip(tr("st.the_captured_image_stays"))
        self.telemetry_cb = QCheckBox(tr("st.share_anonymous_usage_statistics"))
        self.telemetry_cb.setChecked(c.get("telemetry_enabled"))
        self.telemetry_cb.setToolTip(tr("st.counts_timings_and_feature"))
        for w in (self.history_cb, self.snapshot_cb, self.telemetry_cb):
            root.addWidget(w)
        root.addWidget(self._section(tr("priv.tm")))
        self.tm_combo = QComboBox()
        for value, key in (("auto", "priv.tm_auto"), ("on", "priv.tm_on"), ("off", "priv.tm_off")):
            self.tm_combo.addItem(tr(key), value)
        self.tm_combo.setCurrentIndex(max(self.tm_combo.findData(c.get("tm_persist")), 0))
        tm_row = QHBoxLayout()
        tm_row.addWidget(QLabel(tr("priv.tm_persist")))
        tm_row.addWidget(self.tm_combo, stretch=1)
        root.addLayout(tm_row)
        tm_note = QLabel(tr("priv.tm_note"))
        tm_note.setWordWrap(True)
        tm_note.setObjectName("Status")
        root.addWidget(tm_note)
        self.tm_stats_label = QLabel("")
        self.tm_stats_label.setObjectName("Status")
        root.addWidget(self.tm_stats_label)
        self.corr_cb = QCheckBox(tr("priv.corr_suggest"))
        self.corr_cb.setChecked(bool(c.get("corrections_suggest")))
        root.addWidget(self.corr_cb)
        clear_row = QHBoxLayout()
        for text, signal in ((tr("priv.clear_tm"), self.clear_memory_requested),
                             (tr("priv.clear_corr"), self.clear_corrections_requested)):
            btn = QPushButton(text)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _c=False, sig=signal: (sig.emit(), self.tm_stats_label.setText(tr("priv.cleared"))))
            clear_row.addWidget(btn)
        clear_row.addStretch()
        root.addLayout(clear_row)
        self.leaves_label = QLabel("")
        self.leaves_label.setWordWrap(True)
        self.leaves_label.setObjectName("Status")
        root.addWidget(self.leaves_label)
        root.addStretch()
        self.engine_list.itemChanged.connect(lambda _i: self._refresh_leaves())
        self._refresh_leaves()

        def reset() -> None:
            self.history_cb.setChecked(True)
            self.snapshot_cb.setChecked(True)
            self.telemetry_cb.setChecked(False)
            self.tm_combo.setCurrentIndex(0)
            self.corr_cb.setChecked(True)
        self._reset_fns[5] = reset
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
        self.leaves_label.setText("Lines not found in your glossary are translated by the enabled engines, in order:\n" +
                                  ("\n".join(lines) or "(none)") +
                                  "\nScreenshots never leave this computer. See docs/PRIVACY_AND_TELEMETRY.md.")

    # ------------------------------------------------------------------ Context (v3.1)
    def _page_context(self) -> QWidget:
        self.context_page = ContextPage(self.config)
        self._reset_fns[7] = self.context_page.reset
        return self.context_page

    def set_memory_stats(self, lines: int, requests: int) -> None:
        """Local counter shown under the translation-memory setting (never sent anywhere)."""
        self.tm_stats_label.setText(tr("priv.tm_stats", lines=lines, requests=requests))

    # ----------------------------------------------------------------- Advanced
    def _page_advanced(self) -> QWidget:
        page, root = self._page()
        c = self.config
        root.addWidget(self._section(tr("set.advanced")))
        self.autostart_cb = QCheckBox(tr("set.autostart"))
        self.autostart_cb.setChecked(c.get("autostart"))
        self.update_cb = QCheckBox(tr("set.updates"))
        self.update_cb.setChecked(c.get("update_check"))
        root.addWidget(self.autostart_cb)
        root.addWidget(self.update_cb)
        for text, sig in (("Check for updates now", self.check_updates_requested),
                          (tr("set.diagnostics"), self.diagnostics_requested),
                          (tr("set.run_check"), self.env_check_requested),
                          (tr("set.rerun_wizard"), self.rerun_wizard_requested)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, s=sig: s.emit())
            root.addWidget(b, alignment=Qt.AlignLeft)
        root.addWidget(self._section(tr("set.tts_section")))
        self.tts_backend_combo = QComboBox()
        for value, key in (("auto", "set.tts_auto"), ("winrt", "set.tts_winrt"), ("sapi5", "set.tts_sapi5")):
            self.tts_backend_combo.addItem(tr(key), value)
        self.tts_backend_combo.setCurrentIndex(max(self.tts_backend_combo.findData(c.get("tts_backend")), 0))
        self.tts_backend_combo.setToolTip(tr("set.tts_backend_tip"))
        self.tts_rate_combo = QComboBox()
        current = c.get("tts_rate")
        rates = [0.75, 0.9, 1.0, 1.15, 1.25]
        if not any(math.isclose(current, r) for r in rates):
            rates = sorted(rates + [current])            # keep a hand-edited value instead of replacing it
        for rate in rates:
            self.tts_rate_combo.addItem(f"{rate:g}x", rate)
        self.tts_rate_combo.setCurrentIndex(next(i for i, r in enumerate(rates) if math.isclose(current, r)))
        form = QFormLayout()
        form.addRow(tr("set.tts_backend"), self.tts_backend_combo)
        form.addRow(tr("set.tts_rate"), self.tts_rate_combo)
        root.addLayout(form)
        root.addStretch()

        def reset() -> None:
            self.autostart_cb.setChecked(False)
            self.update_cb.setChecked(False)
            self.tts_backend_combo.setCurrentIndex(self.tts_backend_combo.findData(self._default("tts_backend")))
            self.tts_rate_combo.setCurrentIndex(next(
                i for i in range(self.tts_rate_combo.count())
                if math.isclose(self.tts_rate_combo.itemData(i), self._default("tts_rate"))))
        self._reset_fns[6] = reset
        return page

    # ------------------------------------------------------------------ browsing
    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select tesseract executable", "",
                                              "Executable (tesseract.exe tesseract);;All files (*)")
        if path:
            self.tess_edit.setText(path)

    def _browse_sync(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("set.sync_folder"), self.sync_edit.text())
        if path:
            self.sync_edit.setText(path)

    def _refresh_status(self) -> None:
        found = find_tesseract(self.tess_edit.text().strip())
        self.tess_status.setText(f"Detected: {found}" if found else "Tesseract was not found.")

    # -------------------------------------------------------------------- accept
    def accept(self) -> None:
        labels = dict(HOTKEY_KEYS)
        for key, edit in self.hotkey_edits.items():
            text = edit.combo()
            if not text:
                if key == "hotkey":
                    QMessageBox.warning(self, tr("st.invalid_hotkey"), tr("st.capture_empty"))
                    return
                continue
            if normalize_hotkey(text) is None:
                QMessageBox.warning(self, tr("st.invalid_hotkey"), tr("st.hotkey_format", label=labels[key]))
                return
        conflicts = hotkey_conflicts(**{key: e.combo() for key, e in self.hotkey_edits.items()})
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

    def values(self) -> dict:
        self._store_engine_fields()
        checked = [l for l, b in self.lang_boxes.items() if b.isChecked()]
        engines = [{"id": self.engine_list.item(i).data(Qt.UserRole),
                    "enabled": self.engine_list.item(i).checkState() == Qt.Checked}
                   for i in range(self.engine_list.count())]
        domains = sanitize_custom_domains(self.parse_domains(self.domains_edit.toPlainText()))
        return {
            "theme": self.theme_combo.currentData(),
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
            "selection_uia_only": self.sel_uia_cb.isChecked(),
            "tm_persist": self.tm_combo.currentData(),
            "corrections_suggest": self.corr_cb.isChecked(),
            **self.context_page.values(),
            "hotkey_backend": self.backend_combo.currentData(),
            "hover_translate": self.hover_cb.isChecked(),
            "hover_modifier": self.hover_mod.currentData(),
            "hover_allow_llm": self.hover_llm_cb.isChecked(),
            "hover_llm_per_minute": self.hover_llm_spin.value(),
            "tesseract_path": self.tess_edit.text().strip(),
            # empty list = "use every installed pack" (auto)
            "ocr_languages": [] if set(checked) == set(self.installed) else checked,
            "ocr_engine": self.engine_combo.currentData(),
            "ocr_ui_automation": self.uia_cb.isChecked(),
            "auto_group_paragraphs": self.group_cb.isChecked(),
            "dark_mode_auto_invert": self.invert_cb.isChecked(),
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
