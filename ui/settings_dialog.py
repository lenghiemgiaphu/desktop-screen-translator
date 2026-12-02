"""Settings dialog: appearance theme, hotkey, Tesseract path, OCR language packs, layout toggles."""
from __future__ import annotations

import os
from typing import Dict, List

from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from config import HOTKEY_KEYS, Config, find_tesseract, hotkey_conflicts, normalize_hotkey
from core.languages import PREFERRED_OCR_LANGS
from ui.styles import THEME_LABELS, dialog_qss


class SettingsDialog(QDialog):
    def __init__(self, config: Config, installed_langs: List[str], parent=None):
        super().__init__(parent)
        self.config = config
        self.installed = [l for l in PREFERRED_OCR_LANGS if l in installed_langs]
        self.setWindowTitle("Settings \u2013 Contextual UI Screen Translator")
        self.setStyleSheet(dialog_qss(config.get("theme")))
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        root.addWidget(self._section("Appearance"))
        self.theme_combo = QComboBox()
        for name, label in THEME_LABELS.items():
            self.theme_combo.addItem(label, name)
        self.theme_combo.setCurrentIndex(max(self.theme_combo.findData(config.get("theme")), 0))
        self.theme_combo.setToolTip("Applies to the translation overlay the next time it opens")
        self.theme_combo.currentIndexChanged.connect(
            lambda _i: self.setStyleSheet(dialog_qss(self.theme_combo.currentData())))   # live preview
        root.addWidget(self.theme_combo)

        root.addWidget(self._section("Popup window"))
        self.unpinned_combo = QComboBox()
        self.unpinned_combo.addItem("Move behind other windows when I click elsewhere (default)", "behind")
        self.unpinned_combo.addItem("Stay on top", "ontop")
        self.unpinned_combo.setCurrentIndex(max(self.unpinned_combo.findData(config.get("unpinned_behavior")), 0))
        self.unpinned_combo.setToolTip("What an UNPINNED popup does when another window gets the focus. "
                                       "A pinned popup always stays on top.")
        root.addWidget(self.unpinned_combo)

        root.addWidget(self._section("Hotkeys"))
        self.hotkey_edits: Dict[str, QLineEdit] = {}
        hotkey_grid = QGridLayout()
        for i, (key, label) in enumerate(HOTKEY_KEYS):
            hotkey_grid.addWidget(QLabel(label), i, 0)
            edit = QLineEdit(str(config.get(key) or ""))
            edit.setPlaceholderText("e.g. f8 or ctrl+shift+t (empty = disabled)")
            self.hotkey_edits[key] = edit
            hotkey_grid.addWidget(edit, i, 1)
        root.addLayout(hotkey_grid)

        root.addWidget(self._section("Tesseract OCR executable"))
        row = QHBoxLayout()
        self.tess_edit = QLineEdit(config.get("tesseract_path"))
        self.tess_edit.setPlaceholderText("Leave empty to auto-detect")
        browse = QPushButton("Browse\u2026")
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
        chosen = config.get("ocr_languages") or self.installed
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
            root.addWidget(QLabel("No supported packs found. Check the Tesseract path above."))

        root.addWidget(self._section("Recognition"))
        self.group_cb = QCheckBox("Merge wrapped lines into paragraphs before translating")
        self.group_cb.setChecked(config.get("auto_group_paragraphs"))
        self.invert_cb = QCheckBox("Automatically invert Dark Mode screenshots")
        self.invert_cb.setChecked(config.get("dark_mode_auto_invert"))
        root.addWidget(self.group_cb)
        root.addWidget(self.invert_cb)

        root.addWidget(self._section("Privacy"))
        self.history_cb = QCheckBox("Keep a local history of translations (history.json)")
        self.history_cb.setChecked(config.get("save_history"))
        self.history_cb.setToolTip("Stored only on this computer. Turn it off if you translate "
                                   "sensitive screens; use 'Clear All' in the history view to erase it.")
        root.addWidget(self.history_cb)
        self.snapshot_cb = QCheckBox("Keep the last capture in memory for Re-scan")
        self.snapshot_cb.setChecked(config.get("keep_rescan_snapshot"))
        self.snapshot_cb.setToolTip("The captured image stays in memory only (never written to disk) and is "
                                    "dropped when you exit. Turn it off to disable the snapshot fallback.")
        root.addWidget(self.snapshot_cb)
        self.telemetry_cb = QCheckBox("Share anonymous usage statistics (off by default)")
        self.telemetry_cb.setChecked(config.get("telemetry_enabled"))
        self.telemetry_cb.setToolTip(
            "Sends counts, timings and feature names (never text or screenshots) to the "
            "developer's Supabase project. Off unless you enable it here.")
        root.addWidget(self.telemetry_cb)
        privacy_note = QLabel("Statistics never contain text, screenshots or file names. Note: lines that "
                              "are not in your glossary are sent to Google Translate to be translated. "
                              "See docs/PRIVACY_AND_TELEMETRY.md.")
        privacy_note.setObjectName("Status")
        privacy_note.setWordWrap(True)
        root.addWidget(privacy_note)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Section")
        return label

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select tesseract executable", "",
                                              "Executable (tesseract.exe tesseract);;All files (*)")
        if path:
            self.tess_edit.setText(path)

    def _refresh_status(self) -> None:
        found = find_tesseract(self.tess_edit.text().strip())
        self.tess_status.setText(f"Detected: {found}" if found else "Tesseract was not found.")

    def accept(self) -> None:
        for key, label in HOTKEY_KEYS:
            text = self.hotkey_edits[key].text()
            if not text.strip():
                if key == "hotkey":
                    QMessageBox.warning(self, "Invalid hotkey", "The capture hotkey must not be empty.")
                    return
                continue          # the other two are optional (empty = disabled)
            if normalize_hotkey(text) is None:
                QMessageBox.warning(self, "Invalid hotkey",
                                    f"{label}: use letters, digits and '+', e.g. f8 or ctrl+shift+t.")
                return
        conflicts = hotkey_conflicts(**{key: self.hotkey_edits[key].text() for key, _ in HOTKEY_KEYS})
        if conflicts:
            QMessageBox.warning(self, "Duplicate hotkeys", "\n".join(conflicts))
            return
        path = self.tess_edit.text().strip()
        if path and not os.path.isfile(path):
            QMessageBox.warning(self, "Tesseract not found", "That file does not exist.")
            return
        if self.lang_boxes and not any(b.isChecked() for b in self.lang_boxes.values()):
            QMessageBox.warning(self, "OCR languages", "Select at least one language pack.")
            return
        super().accept()

    def values(self) -> dict:
        checked = [l for l, b in self.lang_boxes.items() if b.isChecked()]
        return {
            "theme": self.theme_combo.currentData(),
            "hotkey": normalize_hotkey(self.hotkey_edits["hotkey"].text()),
            "retranslate_hotkey": normalize_hotkey(self.hotkey_edits["retranslate_hotkey"].text()) or "",
            "clipboard_hotkey": normalize_hotkey(self.hotkey_edits["clipboard_hotkey"].text()) or "",
            "tesseract_path": self.tess_edit.text().strip(),
            # empty list = "use every installed pack" (auto)
            "ocr_languages": [] if set(checked) == set(self.installed) else checked,
            "auto_group_paragraphs": self.group_cb.isChecked(),
            "dark_mode_auto_invert": self.invert_cb.isChecked(),
            "save_history": self.history_cb.isChecked(),
            "keep_rescan_snapshot": self.snapshot_cb.isChecked(),
            "unpinned_behavior": self.unpinned_combo.currentData(),
            "telemetry_enabled": self.telemetry_cb.isChecked(),
        }
