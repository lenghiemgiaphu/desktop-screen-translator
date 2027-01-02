"""First-run guide: 4 short steps (language + look, capture key, Tesseract, privacy). Re-runnable from Settings.

The order follows what the user can answer: first what they came for, then the one key to remember, and only then the
program that may be missing. A step that cannot work (no key, or a key that is already taken) says why and blocks Next.
"""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QColor, QDesktopServices, QPainter
from PyQt5.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget)

from config import HOTKEY_KEYS, normalize_hotkey
from core.i18n import tr
from core.languages import LANG_MAP, display_name
from ui.capture_bar import AREA, MODES, CaptureBar
from ui.form_kit import Combo, Group, SettingRow, Switch, ThemePicker, button, dress, theme_of
from ui.icons import icon
from ui.key_capture import KeyCapture, hotkey_label
from ui.styles import palette

MARGIN = 28
TESSERACT_PAGE = "https://github.com/UB-Mannheim/tesseract/wiki"
Probe = Callable[[str], Tuple[Optional[str], str, List[str]]]


class StepDots(QWidget):
    """Where the reader is: one dot per step, the current one is longer (shape, not only colour)."""

    def __init__(self, total: int):
        super().__init__()
        self.total, self.index = total, 0
        self.setFixedSize(16 * total + 14, 12)

    def go(self, index: int) -> None:
        self.index = index
        self.setAccessibleName(tr("wz.step", n=index + 1, total=self.total))
        self.update()

    def paintEvent(self, _event) -> None:
        pal = palette(theme_of(self))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        x = 0
        for i in range(self.total):
            width = 20 if i == self.index else 7
            painter.setBrush(QColor(pal.accent if i == self.index else pal.text_meta))
            painter.drawRoundedRect(x, 2, width, 7, 3.5, 3.5)
            x += width + 8
        painter.end()


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class OnboardingWizard(QDialog):
    def __init__(self, config, tesseract_path: Optional[str], tesseract_version: str, installed_langs: List[str],
                 parent=None, probe: Optional[Probe] = None):
        super().__init__(parent)
        self.config = config
        self._probe = probe
        self._chosen_path = ""                                    # a Tesseract that the user picked here and that works
        self._pictures: List[Tuple[QLabel, str]] = []             # icons to redraw when the theme changes
        self.setWindowTitle(f"{tr('wiz.title')} – Contextual UI Screen Translator")
        self.setMinimumSize(680, 470)
        root = QVBoxLayout(self)
        root.setContentsMargins(MARGIN, 24, MARGIN, 18)
        root.setSpacing(16)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, stretch=1)
        for page in (self._look_page(), self._key_page(), self._ocr_page(), self._privacy_page()):
            self.stack.addWidget(page)

        self.dots = StepDots(self.stack.count())
        self.skip_btn = button(tr("wz.skip"), self.reject, "Flat")
        self.skip_btn.setProperty("quiet", True)
        self.back_btn = button(tr("wiz.back"), lambda: self._go(-1))
        self.next_btn = button(tr("wiz.next"), lambda: self._go(1), "Primary")
        self.next_btn.setDefault(True)
        nav = QHBoxLayout()
        nav.addWidget(self.dots)
        nav.addSpacing(12)
        nav.addWidget(self.skip_btn)                              # far from Back and Next: it ends the guide
        nav.addStretch()
        for btn in (self.back_btn, self.next_btn):
            nav.addWidget(btn)
        root.addLayout(nav)

        self._show_tesseract(tesseract_path, tesseract_version, installed_langs)
        self._apply_theme(self.theme_picker.current())
        self.theme_picker.changed.connect(self._apply_theme)
        self.target_combo.currentIndexChanged.connect(lambda _i: self._show_bar(self.theme_picker.current()))
        self._show_step(0)

    # ------------------------------------------------------------------- pages
    def _page(self, title: str, text: str) -> Tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("Plain")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        head = QVBoxLayout()
        head.setSpacing(4)
        head.addWidget(_label(title, "PageTitle"))
        if text:
            head.addWidget(_label(text, "RowHint"))
        lay.addLayout(head)
        return page, lay

    def _look_page(self) -> QWidget:
        page, lay = self._page(tr("wz.look_title"), tr("wz.look_text"))
        self.target_combo = Combo([(name, display_name(name)) for name in LANG_MAP], self.config.get("last_target_lang"))
        self.theme_picker = ThemePicker(self.config.get("theme"))
        lay.addWidget(Group("", [SettingRow(tr("wiz.target"), self.target_combo),
                                 SettingRow(tr("set.theme"), self.theme_picker, below=True)]))
        lay.addStretch()
        return page

    def _key_page(self) -> QWidget:
        page, lay = self._page(tr("wz.key_title"), tr("wz.key_text"))
        self.hotkey = KeyCapture(self.config.get("hotkey"))
        self.hotkey.combo_changed.connect(lambda _c: self._check_key())
        self.key_row = SettingRow(tr("wz.key_change"), self.hotkey, tr("wiz.hotkey_hint"))
        lay.addWidget(Group("", [self.key_row]))
        self.conflict = _label("", "ConflictText")
        lay.addWidget(self.conflict)
        lay.addWidget(_label(tr("wz.modes"), "GroupTitle"))
        self.bar: Optional[CaptureBar] = None                     # the real bar, only to look at; _apply_theme() makes it
        self._bar_place = QHBoxLayout()
        lay.addLayout(self._bar_place)
        for mode, picture in MODES:
            if mode != AREA:
                lay.addLayout(self._line(picture, f"<b>{tr(f'bar.{mode}')}</b>: {tr(f'wz.mode_{mode}')}"))
        lay.addStretch()
        return page

    def _ocr_page(self) -> QWidget:
        page, lay = self._page(tr("wz.ocr_title"), "")
        self.tess_status = _label("", "RowTitle")
        self.tess_detail = _label("", "RowHint")
        card = QFrame()
        card.setObjectName("Group")
        inside = QVBoxLayout(card)
        inside.setContentsMargins(14, 12, 14, 12)
        inside.setSpacing(6)
        inside.addWidget(self.tess_status)
        inside.addWidget(self.tess_detail)
        lay.addWidget(card)
        self.page_btn = button(tr("wz.ocr_page"), lambda: QDesktopServices.openUrl(QUrl(TESSERACT_PAGE)), tip=TESSERACT_PAGE)
        self.again_btn = button(tr("wz.ocr_again"), self.look_again)
        self.pick_btn = button(tr("wz.ocr_pick"), self.pick_tesseract)
        row = QHBoxLayout()
        for btn in (self.page_btn, self.again_btn, self.pick_btn):
            row.addWidget(btn)
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch()
        return page

    def _privacy_page(self) -> QWidget:
        page, lay = self._page(tr("wz.privacy_title"), "")
        for picture, key in (("shield", "wz.privacy_images"), ("text", "wz.privacy_text"), ("history", "wz.privacy_history")):
            lay.addLayout(self._line(picture, tr(key)))
        self.telemetry = Switch(False)                            # opt-in: never pre-ticked
        lay.addWidget(Group("", [SettingRow(tr("wiz.privacy_telemetry"), self.telemetry)]))
        lay.addStretch()
        return page

    def _line(self, picture: str, text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        image = QLabel()
        image.setFixedSize(20, 20)
        self._pictures.append((image, picture))
        row.addWidget(image, alignment=Qt.AlignTop)
        row.addWidget(_label(text, "RowTitle"), stretch=1)
        return row

    def _show_bar(self, theme: str) -> None:
        if self.bar is not None:
            self._bar_place.removeWidget(self.bar)
            self.bar.hide()
            self.bar.deleteLater()
        self.bar = CaptureBar(theme, self.target_combo.currentData())
        self.bar.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if self.bar.sizeHint().width() > self.minimumWidth() - 2 * MARGIN:
            self.bar.drop_labels()                                # a long language name
        self._bar_place.addWidget(self.bar, alignment=Qt.AlignLeft)

    def _apply_theme(self, theme: str) -> None:
        dress(self, theme)
        self._show_bar(theme)
        for image, name in self._pictures:
            image.setPixmap(icon(name, theme, 18).pixmap(18, 18))

    # --------------------------------------------------------------- Tesseract
    def _show_tesseract(self, path: Optional[str], version: str, langs: List[str]) -> None:
        if path:
            self.tess_status.setText(tr("wz.ocr_ok"))
            detail = [tr("wiz.tess_ok", version=version or "?"), tr("wiz.langs", langs=", ".join(langs) or "-")]
            if not [code for code in langs if code not in ("eng", "osd")]:
                detail.append(tr("wz.ocr_missing_pack"))
        else:
            self.tess_status.setText(tr("wz.ocr_missing"))
            detail = [tr("wz.ocr_steps"), tr("wz.ocr_missing_pack")]
        self.tess_detail.setText("\n".join(detail))
        for btn in (self.page_btn, self.pick_btn):
            btn.setVisible(not path)
        self.again_btn.setVisible(self._probe is not None)

    def look_again(self) -> None:
        if self._probe is not None:
            self._show_tesseract(*self._probe(self._chosen_path or self.config.get("tesseract_path")))

    def pick_tesseract(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(self, tr("wz.ocr_pick"), "", "Tesseract (tesseract*)")
        if path and self._probe is not None:
            found = self._probe(path)
            if found[0] == path:
                self._chosen_path = path
            self._show_tesseract(*found)

    # -------------------------------------------------------------------- steps
    def _key_problem(self) -> str:
        combo = normalize_hotkey(self.hotkey.combo())
        if not combo:
            return tr("wz.key_empty")
        for key, _label_en in HOTKEY_KEYS:
            if key != "hotkey" and normalize_hotkey(self.config.get(key) or "") == combo:
                return tr("set.conflict", other=hotkey_label(key))
        return ""

    def _check_key(self) -> None:
        problem = self._key_problem()
        self.conflict.setText(problem)
        self.hotkey.set_conflict(problem)
        self._update_next()

    def _update_next(self) -> None:
        self.next_btn.setEnabled(self.stack.currentIndex() != 1 or not self._key_problem())

    def _show_step(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.dots.go(index)
        self.back_btn.setVisible(index > 0)
        last = index == self.stack.count() - 1
        self.skip_btn.setVisible(not last)
        self.next_btn.setText(tr("wz.start") if last else tr("wiz.next"))
        self._check_key()
        self.next_btn.setFocus()

    def _go(self, delta: int) -> None:
        index = self.stack.currentIndex() + delta
        if index >= self.stack.count():
            self.accept()
        else:
            self._show_step(max(0, index))

    def values(self) -> dict:
        out = {"last_target_lang": self.target_combo.currentData(), "theme": self.theme_picker.current(),
               "telemetry_enabled": self.telemetry.isChecked(), "onboarding_done": True}
        if not self._key_problem():
            out["hotkey"] = self.hotkey.combo()
        if self._chosen_path:
            out["tesseract_path"] = self._chosen_path
        return out
