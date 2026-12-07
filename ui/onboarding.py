"""First-run guide: 4 short steps (OCR engine, language + look, hotkey, privacy). Re-runnable from Settings."""
from __future__ import annotations

from typing import List, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                             QVBoxLayout, QWidget)

from config import hotkey_conflicts
from core.i18n import tr
from core.languages import LANG_MAP
from ui.illustrations import Illustration
from ui.key_capture import KeyCapture
from ui.styles import THEME_LABELS, all_qss


class OnboardingWizard(QDialog):
    def __init__(self, config, tesseract_path: Optional[str], tesseract_version: str, installed_langs: List[str],
                 parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle(f"{tr('wiz.title')} – Contextual UI Screen Translator")
        self.setStyleSheet(all_qss(config.get("theme")))
        self.setMinimumSize(520, 420)
        root = QVBoxLayout(self)
        self.step_label = QLabel("")
        self.step_label.setObjectName("Section")
        root.addWidget(self.step_label)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, stretch=1)
        self.titles = [tr("wiz.step1"), tr("wiz.step2"), tr("wiz.step3"), tr("wiz.step4")]

        # 1 - OCR engine
        page = QWidget()
        lay = QVBoxLayout(page)
        art = Illustration("empty" if not tesseract_path else "glossary", config.get("theme"))
        lay.addWidget(art, alignment=Qt.AlignCenter)
        status = QLabel(tr("wiz.tess_ok", version=tesseract_version or "?") if tesseract_path else tr("wiz.tess_missing"))
        status.setWordWrap(True)
        status.setObjectName("Status" if tesseract_path else "ConflictText")
        lay.addWidget(status)
        lay.addWidget(QLabel(tr("wiz.langs", langs=", ".join(installed_langs) or "-")))
        lay.addStretch()
        self.stack.addWidget(page)

        # 2 - target language + theme
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(QLabel(tr("wiz.target")))
        self.target_combo = QComboBox()
        for name in LANG_MAP:
            self.target_combo.addItem(name, name)
        self.target_combo.setCurrentIndex(max(self.target_combo.findData(config.get("last_target_lang")), 0))
        lay.addWidget(self.target_combo)
        lay.addWidget(QLabel(tr("set.theme")))
        self.theme_combo = QComboBox()
        for name, label in THEME_LABELS.items():
            self.theme_combo.addItem(label, name)
        self.theme_combo.setCurrentIndex(max(self.theme_combo.findData(config.get("theme")), 0))
        self.theme_combo.currentIndexChanged.connect(lambda _i: self.setStyleSheet(all_qss(self.theme_combo.currentData())))
        lay.addWidget(self.theme_combo)
        lay.addStretch()
        self.stack.addWidget(page)

        # 3 - hotkey
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(QLabel(tr("wiz.hotkey_hint")))
        self.hotkey = KeyCapture(config.get("hotkey"))
        self.hotkey.combo_changed.connect(lambda _c: self._check_conflict())
        lay.addWidget(self.hotkey)
        self.conflict = QLabel("")
        self.conflict.setObjectName("ConflictText")
        lay.addWidget(self.conflict)
        lay.addStretch()
        self.stack.addWidget(page)

        # 4 - privacy
        page = QWidget()
        lay = QVBoxLayout(page)
        self.telemetry = QCheckBox(tr("wiz.privacy_telemetry"))
        self.telemetry.setChecked(False)                          # opt-in: never pre-ticked
        lay.addWidget(self.telemetry)
        note = QLabel(tr("wiz.privacy_engines"))
        note.setWordWrap(True)
        note.setObjectName("Status")
        lay.addWidget(note)
        lay.addStretch()
        self.stack.addWidget(page)

        nav = QHBoxLayout()
        self.back_btn = QPushButton(tr("wiz.back"))
        self.next_btn = QPushButton(tr("wiz.next"))
        for b in (self.back_btn, self.next_btn):
            b.setAutoDefault(False)
        self.back_btn.clicked.connect(lambda: self._go(-1))
        self.next_btn.clicked.connect(lambda: self._go(1))
        nav.addStretch()
        nav.addWidget(self.back_btn)
        nav.addWidget(self.next_btn)
        root.addLayout(nav)
        self._show_step(0)

    def _check_conflict(self) -> None:
        others = {k: self.config.get(k) for k in ("retranslate_hotkey", "clipboard_hotkey", "lens_hotkey")}
        problems = hotkey_conflicts(hotkey=self.hotkey.combo(), **others)
        self.conflict.setText(tr("set.conflict", other=problems[0]) if problems else "")
        self.hotkey.set_conflict(self.conflict.text())

    def _show_step(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.step_label.setText(f"{index + 1} / {self.stack.count()}  ·  {self.titles[index]}")
        self.back_btn.setEnabled(index > 0)
        self.next_btn.setText(tr("wiz.finish") if index == self.stack.count() - 1 else tr("wiz.next"))

    def _go(self, delta: int) -> None:
        i = self.stack.currentIndex() + delta
        if i >= self.stack.count():
            if self.hotkey.combo():
                self.accept()
            return
        self._show_step(max(0, i))

    def values(self) -> dict:
        out = {"last_target_lang": self.target_combo.currentData(), "theme": self.theme_combo.currentData(),
               "telemetry_enabled": self.telemetry.isChecked(), "onboarding_done": True}
        if self.hotkey.combo():
            out["hotkey"] = self.hotkey.combo()
        return out
