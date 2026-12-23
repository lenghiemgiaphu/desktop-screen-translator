"""Floating, non-blocking result window with source badges and a one-click "+ Save"."""
from __future__ import annotations

import logging
import time
import dataclasses
from typing import Callable, Dict, List, Optional

from PyQt5.QtCore import QPoint, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QGuiApplication, QKeySequence
from PyQt5.QtWidgets import (QApplication, QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QProgressBar, QPushButton, QScrollArea, QShortcut, QVBoxLayout, QWidget)

from config import DEFAULT_THEME
from core.command_palette import Command
from core.context_detector import AppContext, all_domain_choices, normalize_domain_override, resolve_context
from core.i18n import tr
from core.languages import LANG_MAP, find_language, lang_codes
from core.pronunciation import guess_tts_lang, pinyin_for_pair
from core import exporter
from core.rescan import CHANGED_HINT, MODE_LIVE, MODE_NEW_AREA, MODE_SMART, MODE_SNAPSHOT, plan_smart
from core.save_service import SaveReport, is_saved, pending_count, save_results, saved_note
from core.selection import place_near_cursor
from core.text_utils import reading_side
from core.translator import USER_ENGINE, ErrorKind, Source, TranslationResult
from ui import zorder
from ui.effects import alive, stagger_in
from ui.pinnable import EdgeGrips, PinnableWindow
from ui.services import AppServices
from ui.tts import apply_tts_settings
from ui.palette_dialog import CommandPalette
from ui.styles import badge_qss, card_qss, components_qss, copied_qss, menu_label, overlay_qss, saved_qss
from ui.workers import PipelineJob, WorkerSignals

log = logging.getLogger(__name__)

POPUP_WIDTH = 445
MIN_POPUP_SIZE = (360, 140)
SAVE_FEEDBACK_MS = 1600
STATUS_MS = 2500
AUTO_RETRY_MAX_PER_SCAN = 1
BADGE_KIND = {Source.GLOSSARY: "local", Source.GOOGLE: "google", Source.CACHE: "cache", Source.ERROR: "error"}


def badge_kind_from_text(text: str) -> str:
    """Map a stored badge string (history) back to a style."""
    for prefix, kind in (("Local", "local"), ("Glossary", "local"), ("Pack", "local"), ("Google", "google"),
                         ("Cached", "cache"), ("Memory", "cache"), ("Edited", "cache"), ("Offline", "error")):
        if text.startswith(prefix):
            return kind
    return "history"


class ResultCard(QWidget):
    """One translated line, laid out in three bands (all colours come from the active theme):

    1. metadata pill bar - source badge, context badge, ``+ Save``
    2. source text row   - original text (+ Pinyin when the source is Chinese) and ``Copy``
    3. divider, then the translation (+ Pinyin when the translation is Chinese) and ``Copy``
    """
    save_requested = pyqtSignal(object)      # emits the TranslationResult to store
    save_with_meta_requested = pyqtSignal(object, str, list)   # (result, note, tags) from the inline editor
    speak_requested = pyqtSignal(str, str, str)   # text, voice language, "source" | "target"
    retry_requested = pyqtSignal()                # an error card asks to re-translate the failed lines
    clicked = pyqtSignal(object, object)          # (card, keyboard modifiers): multi-select of cards
    edit_translation_requested = pyqtSignal(object)   # (card): "Edit translation" in the more menu
    edit_source_requested = pyqtSignal(object)        # (card): "Edit recognised text" in the more menu
    undo_ocr_requested = pyqtSignal(object)           # (card): undo an automatic OCR correction

    def __init__(self, raw_text: str, translated_text: str, pinyin: str = "", badge_text: str = "",
                 badge_kind: str = "history", context_text: str = "", error_text: str = "",
                 meta_tag: str = "", result: Optional[TranslationResult] = None, can_save: bool = False,
                 theme: str = DEFAULT_THEME, tts_enabled: bool = False, tts_target_lang: str = "en",
                 saved: bool = False, can_retry: bool = False, compact: bool = False, hover_actions: bool = False):
        super().__init__()
        self.compact = compact
        self.hover_actions = hover_actions
        self.selected = False
        self.more_btn: Optional[QPushButton] = None
        self.raw_text = raw_text
        self.translated_text = translated_text
        self.result = result
        self.theme = theme
        self.tts_enabled = tts_enabled              # False when no speech engine is available
        self.tts_target_lang = tts_target_lang      # voice language of the translation (e.g. "zh-CN")
        self.btn_speak_raw: Optional[QPushButton] = None
        self.btn_speak_trans: Optional[QPushButton] = None
        self.save_btn: Optional[QPushButton] = None
        self.retry_btn: Optional[QPushButton] = None
        self.pinyin_label: Optional[QLabel] = None
        self.note_box: Optional[QWidget] = None          # inline note / tags editor (begin_note_edit)
        self.note_edit: Optional[QLineEdit] = None
        self.tags_edit: Optional[QLineEdit] = None
        self.note_save_btn: Optional[QPushButton] = None
        self.note_lookup: Optional[Callable[[], str]] = None   # the note already stored for this card
        self._note_shown = ""
        self.setObjectName("ResultCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(card_qss(theme))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 8, 10, 9)
        layout.setSpacing(6)

        side = reading_side(raw_text, translated_text, pinyin)
        if compact:
            layout.setContentsMargins(10, 5, 8, 5)
            self._build_compact(layout, raw_text, translated_text, error_text, can_save)
            if saved:
                self.mark_saved()
        else:
            self._build_meta_band(layout, meta_tag, badge_text, badge_kind, context_text, can_save, can_retry)
            if saved:
                self.mark_saved()
            self._build_source_band(layout, raw_text, pinyin if side == "source" else "")
            layout.addWidget(self._divider())
            self._build_translation_band(layout, translated_text, error_text, pinyin if side == "translation" else "")
        if result is not None and result.source is Source.GLOSSARY and getattr(self, "trans_label", None) is not None:
            self.trans_label.setProperty("hit", True)           # the matched stored term gets a subtle highlight
            self.trans_label.setToolTip(tr("ov.card_tip", badge=result.badge,
                                                  context=result.entry_context or tr("gl.global").lower()))
        if hover_actions:
            self._set_actions_idle(True)
            for btn in self.findChildren(QPushButton):
                btn.installEventFilter(self)                    # keyboard focus reveals the actions too

    # ------------------------------------------------------------ compact / selection / actions
    def _build_compact(self, layout: QVBoxLayout, raw_text: str, translated_text: str, error_text: str,
                       can_save: bool) -> None:
        """One line: ``source -> translation`` with Copy (and + Save) at the right."""
        row = QHBoxLayout()
        row.setSpacing(8)
        self.raw_label = self._text_label("SourceText", raw_text)
        self.raw_label.setTextInteractionFlags(Qt.NoTextInteraction)
        arrow = QLabel("\u2192")
        arrow.setObjectName("MetaTag")
        if error_text:
            self.trans_label = self._text_label("ErrorText", "\u26a0 " + error_text)
        else:
            self.trans_label = self._text_label("TransText", translated_text)
        self.trans_label.setTextInteractionFlags(Qt.NoTextInteraction)
        self.btn_copy_trans = self._copy_button("CopyTransBtn", 23, "Copy translation", translated_text)
        self.btn_copy_trans.setEnabled(bool(translated_text) and not error_text)
        row.addWidget(self.raw_label, stretch=2)
        row.addWidget(arrow)
        row.addWidget(self.trans_label, stretch=3)
        if can_save:
            self.save_btn = QPushButton("+")
            self.save_btn.setObjectName("SaveBtn")
            self.save_btn.setFixedSize(24, 23)
            self.save_btn.setToolTip(tr("ov.save_this_translation_to"))
            self.save_btn.clicked.connect(lambda: self.save_requested.emit(self.result))
            row.addWidget(self.save_btn)
        row.addWidget(self.btn_copy_trans)
        layout.addLayout(row)

    def _build_more_menu(self) -> QPushButton:
        btn = QPushButton("\u22ef")
        btn.setObjectName("MoreBtn")
        btn.setFixedHeight(20)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tr("popup.more"))
        btn.setAccessibleName(tr("popup.more"))
        menu = QMenu(btn)
        menu.addAction(tr("popup.copy_source"), lambda: QApplication.clipboard().setText(self.raw_text))
        menu.addAction(tr("popup.copy_both"),
                       lambda: QApplication.clipboard().setText(f"{self.raw_text}\t{self.translated_text}"))
        menu.addAction(tr("popup.search_web"), lambda: QDesktopServices.openUrl(
            QUrl("https://www.google.com/search?q=" + QUrl.toPercentEncoding(self.raw_text).data().decode("ascii"))))
        if self.result is not None and self.result.ok:
            menu.addSeparator()
            menu.addAction(tr("card.edit_translation"), lambda: self.edit_translation_requested.emit(self))
            menu.addAction(tr("card.edit_source"), lambda: self.edit_source_requested.emit(self))
            menu.addAction(tr("popup.add_note"), self.begin_note_edit)
        btn.clicked.connect(lambda: menu.exec_(btn.mapToGlobal(btn.rect().bottomLeft())))
        return btn

    # ------------------------------------------------------------ inline editing / OCR-fix marker
    def begin_edit(self, initial: str, accept: Callable[[str], None]) -> None:
        """A one-line editor at the bottom of the card: Enter accepts, Esc (or clicking away) cancels."""
        self.end_edit()
        self.end_note_edit()
        edit = QLineEdit(initial, self)
        edit.setObjectName("InlineEdit")
        edit.setAccessibleName(tr("card.edit_translation"))
        edit.returnPressed.connect(lambda: self._finish_edit(accept))
        edit.installEventFilter(self)
        self._editor = edit
        self.layout().addWidget(edit)
        edit.setFocus()
        edit.selectAll()

    def _finish_edit(self, accept: Callable[[str], None]) -> None:
        edit = getattr(self, "_editor", None)
        text = edit.text().strip() if edit is not None else ""
        self.end_edit()
        if text:
            accept(text)

    def end_edit(self) -> None:
        edit = getattr(self, "_editor", None)
        self._editor = None
        if edit is not None:
            edit.removeEventFilter(self)
            edit.hide()
            edit.deleteLater()

    # ------------------------------------------------------------ quick note and tags
    def begin_note_edit(self) -> None:
        """Note + tags row at the bottom of the card: Enter or Save stores, Esc cancels."""
        self.end_edit()
        self.end_note_edit()
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.note_edit, self.tags_edit = QLineEdit(box), QLineEdit(box)
        for edit, placeholder, name in ((self.note_edit, "ov.note_placeholder", "gl.note"),
                                        (self.tags_edit, "ov.tags_placeholder", "td.add_tags")):
            edit.setObjectName("InlineEdit")
            edit.setPlaceholderText(tr(placeholder))
            edit.setAccessibleName(tr(name))
            edit.returnPressed.connect(self._submit_note)
        self.note_edit.setText(self.note_lookup() if self.note_lookup else "")
        self._note_shown = self.note_edit.text()
        self.note_save_btn = QPushButton(tr("popup.save"), box)
        self.note_save_btn.setObjectName("SaveBtn")
        self.note_save_btn.setCursor(Qt.PointingHandCursor)
        self.note_save_btn.clicked.connect(lambda _checked=False: self._submit_note())
        row.addWidget(self.note_edit, stretch=3)
        row.addWidget(self.tags_edit, stretch=2)
        row.addWidget(self.note_save_btn)
        for widget in (self.note_edit, self.tags_edit, self.note_save_btn):
            widget.installEventFilter(self)
        self.note_box = box
        self.layout().addWidget(box)
        self.note_edit.setFocus()
        QTimer.singleShot(0, self._reveal_note_editor)

    def _reveal_note_editor(self) -> None:
        """Scroll the result list so a short popup does not hide the new editor."""
        if self.note_box is None:
            return
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            parent.ensureWidgetVisible(self.note_box)

    def _submit_note(self) -> None:
        if self.note_box is None:
            return
        shown = self.note_edit.text()
        note = "" if shown == self._note_shown else shown.strip()     # an untouched note is not rewritten
        tags = [t.strip() for t in self.tags_edit.text().split(",") if t.strip()]
        self.end_note_edit()
        self.save_with_meta_requested.emit(self.result, note, tags)

    def end_note_edit(self) -> None:
        box = self.note_box
        if box is None:
            return
        for widget in (self.note_edit, self.tags_edit, self.note_save_btn):
            widget.removeEventFilter(self)
        self.note_box = self.note_edit = self.tags_edit = self.note_save_btn = None
        box.hide()
        box.deleteLater()

    def mark_autocorrected(self, original: str) -> None:
        """Small marker under the card: "auto-corrected" + Undo (the stored OCR fix is removed)."""
        row = QWidget(self)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        label = QLabel(tr("card.autocorrected"))
        label.setObjectName("AutoCorrected")
        label.setToolTip(original)
        undo = QPushButton(tr("card.undo"))
        undo.setObjectName("SaveBtn")
        undo.setFixedHeight(20)
        undo.setCursor(Qt.PointingHandCursor)
        undo.clicked.connect(lambda: self.undo_ocr_requested.emit(self))
        lay.addWidget(label)
        lay.addWidget(undo)
        lay.addStretch()
        self.layout().addWidget(row)
        self.autocorrected_from = original

    def set_selected(self, selected: bool) -> None:
        self.selected = bool(selected)
        self.setProperty("selected", self.selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self, event.modifiers())
        super().mousePressEvent(event)

    def _set_actions_idle(self, idle: bool) -> None:
        for btn in self.findChildren(QPushButton):
            btn.setProperty("idle", bool(idle))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def enterEvent(self, event) -> None:
        if self.hover_actions:
            self._set_actions_idle(False)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.hover_actions and not any(b.hasFocus() for b in self.findChildren(QPushButton)):
            self._set_actions_idle(True)
        super().leaveEvent(event)

    def eventFilter(self, obj, event) -> bool:
        from PyQt5.QtCore import QEvent
        if obj is getattr(self, "_editor", None) and event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.end_edit()                 # Esc cancels the edit and must not close the popup
            return True
        if self.note_box is not None and obj in (self.note_edit, self.tags_edit, self.note_save_btn) \
                and event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.end_note_edit()
            return True
        if self.hover_actions and event.type() == QEvent.FocusIn:
            self._set_actions_idle(False)
        return super().eventFilter(obj, event)

    # ---------------------------------------------------------------- bands
    def _build_meta_band(self, layout: QVBoxLayout, meta_tag: str, badge_text: str, badge_kind: str,
                         context_text: str, can_save: bool, can_retry: bool = False) -> None:
        if meta_tag:
            meta = QLabel(meta_tag)
            meta.setObjectName("MetaTag")
            layout.addWidget(meta)
        if not (badge_text or context_text or can_save or can_retry):
            return
        pills = QHBoxLayout()
        pills.setSpacing(6)
        if badge_text:
            badge = QLabel(badge_text)
            badge.setWordWrap(True)
            badge.setStyleSheet(badge_qss(badge_kind, self.theme))
            pills.addWidget(badge)
        if context_text:
            ctx = QLabel(context_text)
            ctx.setWordWrap(True)
            ctx.setStyleSheet(badge_qss("context", self.theme))
            pills.addWidget(ctx)
        pills.addStretch()
        if can_save:
            self.save_btn = QPushButton(tr("ov.save"))
            self.save_btn.setObjectName("SaveBtn")
            self.save_btn.setFixedHeight(20)
            self.save_btn.setCursor(Qt.PointingHandCursor)
            self.save_btn.setToolTip(tr("ov.save_this_translation_to"))
            self.save_btn.clicked.connect(lambda: self.save_requested.emit(self.result))
            pills.addWidget(self.save_btn)
        if can_retry:
            self.retry_btn = QPushButton(tr("popup.retry"))
            self.retry_btn.setObjectName("SaveBtn")
            self.retry_btn.setFixedHeight(20)
            self.retry_btn.setCursor(Qt.PointingHandCursor)
            self.retry_btn.setToolTip(tr("ov.translate_the_lines_that"))
            self.retry_btn.clicked.connect(lambda: self.retry_requested.emit())
            pills.addWidget(self.retry_btn)
        if self.result is not None and self.result.ok:
            self.more_btn = self._build_more_menu()
            pills.addWidget(self.more_btn)
        layout.addLayout(pills)

    def _build_source_band(self, layout: QVBoxLayout, raw_text: str, pinyin: str) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.raw_label = self._text_label("SourceText", raw_text)
        self.btn_copy_raw = self._copy_button("CopyRawBtn", 22, "Copy original text", raw_text)
        row.addLayout(self._text_column(self.raw_label, pinyin), stretch=1)
        if self.tts_enabled:
            self.btn_speak_raw = self._speak_button("SpeakRawBtn", 22, "Read the original text aloud",
                                                    raw_text, guess_tts_lang(raw_text), "source")
            self.btn_speak_raw.setEnabled(bool(raw_text.strip()))
            row.addWidget(self.btn_speak_raw, alignment=Qt.AlignTop)
        row.addWidget(self.btn_copy_raw, alignment=Qt.AlignTop)
        layout.addLayout(row)

    def _build_translation_band(self, layout: QVBoxLayout, translated_text: str, error_text: str,
                                pinyin: str) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        if error_text:
            self.trans_label = self._text_label("ErrorText", "\u26a0 " + error_text)
            self.trans_label.setToolTip(error_text)
            pinyin = ""
        else:
            self.trans_label = self._text_label("TransText", translated_text)
        self.btn_copy_trans = self._copy_button("CopyTransBtn", 23, "Copy translation", translated_text)
        self.btn_copy_trans.setEnabled(bool(translated_text) and not error_text)
        row.addLayout(self._text_column(self.trans_label, pinyin), stretch=1)
        if self.tts_enabled:
            self.btn_speak_trans = self._speak_button("SpeakTransBtn", 23, "Read the translation aloud",
                                                      translated_text, self.tts_target_lang, "target")
            self.btn_speak_trans.setEnabled(bool(translated_text) and not error_text)
            row.addWidget(self.btn_speak_trans, alignment=Qt.AlignTop)
        row.addWidget(self.btn_copy_trans, alignment=Qt.AlignTop)
        layout.addLayout(row)

    # -------------------------------------------------------------- widgets
    def _divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("CardDivider")
        line.setFrameShape(QFrame.NoFrame)
        line.setFixedHeight(1)
        return line

    def _text_label(self, object_name: str, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    def _text_column(self, label: QLabel, pinyin: str) -> QVBoxLayout:
        """The text with its dedicated Pinyin sub-line underneath (when there is one)."""
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(1)
        column.addWidget(label)
        if pinyin:
            self.pinyin_label = self._text_label("PinyinText", pinyin)
            column.addWidget(self.pinyin_label)
        return column

    @classmethod
    def from_result(cls, result: TranslationResult, context_label: str = "",
                    theme: str = DEFAULT_THEME, tts_enabled: bool = False,
                    tts_target_lang: str = "en", saved: bool = False, compact: bool = False,
                    hover_actions: bool = False) -> "ResultCard":
        failed = result.source is Source.ERROR
        return cls(result.source_text, result.translated, pinyin=result.pinyin, badge_text=result.badge,
                   badge_kind=BADGE_KIND.get(result.source, "history"),
                   context_text=f"Context: {context_label}" if context_label else "",
                   error_text=((result.error_message if result.error_kind else result.error) or "error") if failed else "",
                   result=result, can_save=result.ok, saved=saved, can_retry=failed, theme=theme,
                   tts_enabled=tts_enabled, tts_target_lang=tts_target_lang, compact=compact,
                   hover_actions=hover_actions)

    def _speak_button(self, name: str, height: int, tip: str, text: str, lang: str, kind: str) -> QPushButton:
        """A compact speaker button; it only emits a signal, the overlay owns the speech engine."""
        btn = QPushButton("\U0001F50A")
        btn.setObjectName(name)
        btn.setFixedSize(max(46, btn.fontMetrics().horizontalAdvance(btn.text()) + 14), height)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tip)
        btn.clicked.connect(lambda: self.speak_requested.emit(text, lang, kind))
        return btn

    def _copy_button(self, name: str, height: int, tip: str, text: str) -> QPushButton:
        btn = QPushButton(tr("popup.copy"))
        btn.setObjectName(name)
        btn.setFixedSize(46, height)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tip)
        btn.clicked.connect(lambda: self._copy(text, btn))
        return btn

    def _copy(self, text: str, btn: QPushButton) -> None:
        QApplication.clipboard().setText(text)
        btn.setText("\u2713")
        btn.setStyleSheet(copied_qss(self.theme))
        QTimer.singleShot(1000, lambda: (btn.setText(tr("popup.copy")), btn.setStyleSheet("")) if alive(btn) else None)

    def mark_saved(self, label: str = "\u2713 Saved") -> None:
        if self.save_btn:
            self.save_btn.setText(label)
            self.save_btn.setStyleSheet(saved_qss(self.theme))
            self.save_btn.setEnabled(False)

    def mark_save_failed(self, reason: str) -> None:
        if self.save_btn:
            self.save_btn.setText(tr("ov.not_saved"))
            self.save_btn.setToolTip(reason)


class CorrectionBar(QWidget):
    """Small non-modal bar under the toolbar: confirms an edit ("Always use this") or suggests saving a correction
    that was made twice ("Save" / "Not now" / "Never for this term"). Hides itself after a while."""
    HIDE_MS = 9000

    def __init__(self, theme: str = DEFAULT_THEME, parent=None):
        super().__init__(parent)
        self.setObjectName("CorrectionBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.label = QLabel("")
        self.label.setObjectName("StatusLine")
        self.label.setProperty("kind", "info")
        self.label.setWordWrap(True)
        lay.addWidget(self.label, stretch=1)
        self._buttons: List[QPushButton] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide_bar)
        self.hide()

    def _show(self, text: str, actions) -> None:
        for btn in self._buttons:
            self.layout().removeWidget(btn)
            btn.deleteLater()
        self._buttons = []
        self.label.setText(text)
        for caption, callback in actions:
            btn = QPushButton(caption)
            btn.setObjectName("SaveBtn")
            btn.setFixedHeight(20)
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, cb=callback: (self.hide_bar(), cb()))
            self.layout().addWidget(btn)
            self._buttons.append(btn)
        self.show()
        self._timer.start(self.HIDE_MS)

    def show_confirm(self, on_always: Callable[[], None]) -> None:
        self._show(tr("corr.applied"), [(tr("corr.always"), on_always)])

    def show_suggest(self, domain_label: str, on_save: Callable[[], None], on_not_now: Callable[[], None],
                     on_never: Callable[[], None]) -> None:
        self._show(tr("corr.suggest", domain=domain_label),
                   [(tr("corr.save"), on_save), (tr("corr.not_now"), on_not_now), (tr("corr.never"), on_never)])

    def hide_bar(self) -> None:
        self._timer.stop()
        self.hide()


class MultiLineOverlay(PinnableWindow, QWidget):
    """Floating, frameless result window.

    Unpinned it goes behind the window you click (see ``ui.pinnable``); pinned it stays on top.
    Both can be moved and resized from every edge.
    """

    close_requested = pyqtSignal()
    pin_toggled = pyqtSignal(bool)
    domain_changed = pyqtSignal(str)
    history_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    save_requested = pyqtSignal(str, str, str)
    copy_requested = pyqtSignal(str)
    rescan_requested = pyqtSignal(str)          # a re-scan mode (core.rescan.MODE_*): main grabs the screen
    export_requested = pyqtSignal(object)       # dict(kind, rows, records, file_name): main writes the file
    glossary_requested = pyqtSignal()
    command_requested = pyqtSignal(str)         # a command-palette entry the application handles (settings, study ...)
    lens_requested = pyqtSignal()

    def __init__(self, services: AppServices, rect=None, image=None,
                 context: Optional[AppContext] = None, start_in_history: bool = False,
                 texts: Optional[List[str]] = None, anchor: Optional[QPoint] = None,
                 profile: Optional[dict] = None, origin: str = ""):
        super().__init__()
        self.services = services
        self._anchor = anchor                   # screen point (cursor) the popup opens next to when there is no capture rect
        self.context = context                  # what was detected when the capture was taken
        self.theme = services.config.get("theme")
        self.pinned = False                     # pinned: stays on top and is updated in place by new captures
        self.domain_override: Optional[str] = None   # None = "Auto" (follow the detected application)
        self._job_domain: Optional[str] = None  # domain the running job was started with
        self.has_capture = image is not None or bool(texts)
        self.capture_rect = rect                # screen rectangle of the capture (None: clipboard / history)
        self.snapshot_image = None              # the last capture, IN MEMORY ONLY, for Re-scan
        self.excluded_from_capture = False      # True once WDA_EXCLUDEFROMCAPTURE is active for this window
        self.target_lang = services.config.get("last_target_lang")
        self.profile = dict(profile or {})              # per-application profile (target language, compact ...)
        self.origin = origin                            # "selection" for selected-text popups (history marker)
        if self.profile.get("target_lang") in LANG_MAP:
            self.target_lang = self.profile["target_lang"]
        self.texts: List[str] = []
        self._autocorrected: Dict[str, str] = {}            # corrected line -> original OCR text (auto-corrected markers)
        self._ocr_line_texts: List[str] = []                # the lines OCR produced after the OCR-fix memory ran
        self._block_slots: Optional[List[int]] = None       # OCR block index of every kept result (Lens pairing)
        self._slots_total = -1
        self.results: List[TranslationResult] = []
        self.job_id = 0
        self.loading = False
        self.loading_label: Optional[QLabel] = None
        self.history_mode = start_in_history
        self.old_pos: Optional[QPoint] = None
        self._sized_to_content = False
        self._retry_indexes: Optional[List[int]] = None
        self._auto_retries = 0
        self._rescanning = False
        self._rescan_fallback = None            # snapshot to try when a live re-scan finds no text
        self._rescan_hint = ""

        self._pending_event: Optional[dict] = None   # numbers-only telemetry row for the current job
        self.signals = WorkerSignals()               # no Qt parent: outlives the overlay safely (see WorkerSignals)
        self.signals.stage.connect(self.on_stage)
        self.signals.ocr_done.connect(self.on_ocr_done)
        self.signals.metrics.connect(self.on_metrics)
        self.signals.finished.connect(self.on_finished)
        self.signals.failed.connect(self.on_failed)

        # No Qt.WindowStaysOnTopHint: z-order is managed with SetWindowPos (ui.zorder), because
        # flipping that flag at runtime recreates the native window.
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumSize(*MIN_POPUP_SIZE)
        self._place(rect, rows=4 if start_in_history else 2)

        self.container = QWidget(self)
        self.container.setObjectName("MainContainer")
        self.container.setAttribute(Qt.WA_StyledBackground, True)
        self.compact = bool(self.profile["compact"]) if "compact" in self.profile else bool(services.config.get("compact_mode"))
        self.last_ocr = None                    # the OCR result of the current scan (boxes for the Lens)
        self._selection_anchor: Optional[int] = None
        self.setStyleSheet(overlay_qss(self.theme) + components_qss(self.theme))
        self._build_ui()

        window_layout = QVBoxLayout(self)
        window_layout.setContentsMargins(0, 0, 0, 0)
        window_layout.addWidget(self.container)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.update_save_state)
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._auto_retry)
        self.grip_glyph = QLabel("\u25e2", self)             # visible hint in the bottom-right corner
        self.grip_glyph.setObjectName("GripGlyph")
        self.grip_glyph.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.grips = EdgeGrips(self)                          # 6 px resize zones on every edge and corner
        self.init_pinnable(services.config, "overlay_geometry", self.pin_btn, popup=True)
        if self.restore_geometry(size_only=True):
            self._sized_to_content = True                     # the user's size wins over auto-fit
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_all)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=lambda: self.request_rescan(MODE_SMART))
        QShortcut(QKeySequence("Ctrl+E"), self, activated=lambda: self.export_menu.exec_(
            self.export_btn.mapToGlobal(self.export_btn.rect().bottomLeft())) if self.export_btn.isEnabled() else None)
        QShortcut(QKeySequence("Ctrl+M"), self, activated=lambda: self.set_compact(not self.compact))
        QShortcut(QKeySequence("Ctrl+A"), self, activated=self.select_all_cards)
        self._autohide = QTimer(self)
        self._autohide.setSingleShot(True)
        self._autohide.timeout.connect(self._autohide_fire)
        self._apply_opacity()

        self.update_view_state(initial=True)
        if image is not None:
            self.start_job(image=image)
        elif texts:
            self.start_job(texts=list(texts))

    # ------------------------------------------------------------------ layout
    def effective_context(self) -> AppContext:
        """The detected context with the manual domain lock (if any) applied."""
        return resolve_context(self.context, self.domain_override)

    def _emit_feature(self, feature: str, **extra) -> None:
        """Fire-and-forget ``feature_events`` row (no-op when telemetry is off)."""
        telemetry = self.services.telemetry
        if telemetry is None:
            return
        telemetry.emit("feature_events", {"feature": feature, **extra})

    def _context_label(self) -> str:
        return self.effective_context().label if (self.context or self.domain_override) else ""

    def _place(self, rect, rows: int) -> None:
        probe = rect.center() if rect is not None else self._anchor
        screen = QGuiApplication.screenAt(probe) if probe is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        height = min(max(rows * 82 + 72, 160), 520)
        if rect is not None:
            x = rect.right() + 12
            if x + POPUP_WIDTH > avail.right():
                x = max(avail.left() + 12, rect.left() - POPUP_WIDTH - 12)
            y = min(rect.top(), avail.bottom() - height - 20)
            y = max(avail.top() + 12, y)
        elif self._anchor is not None:                       # selected-text / clipboard popup: next to the cursor
            screens = [(g.x(), g.y(), g.width(), g.height()) for g in
                       (s.availableGeometry() for s in QGuiApplication.screens())]
            x, y = place_near_cursor((self._anchor.x(), self._anchor.y()), (POPUP_WIDTH, height), screens)
        else:
            x = avail.left() + (avail.width() - POPUP_WIDTH) // 2
            y = avail.top() + (avail.height() - height) // 2
        self.setGeometry(x, y, POPUP_WIDTH, height)

    def _build_ui(self) -> None:
        main = QVBoxLayout(self.container)
        main.setContentsMargins(12, 10, 12, 12)
        main.setSpacing(9)

        header = QHBoxLayout()
        header.setSpacing(7)
        self.title_lbl = QLabel(tr("ov.translate_to"))
        self.title_lbl.setObjectName("HeaderTitle")

        names = list(LANG_MAP.keys())
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(names)
        self.lang_combo.setEditable(True)
        self.lang_combo.setInsertPolicy(QComboBox.NoInsert)
        self.lang_combo.lineEdit().setPlaceholderText(tr("ov.search_language"))
        self.lang_combo.setCurrentText(self.target_lang)
        completer = QCompleter(names, self)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        self.lang_combo.setCompleter(completer)
        # NOTE: deliberately NOT connected to currentTextChanged. That signal fires on every
        # keystroke while filtering, which triggered translations (and history writes) for
        # half-typed text. Only a *confirmed* choice reaches _commit_language.
        self.lang_combo.activated[int].connect(lambda i: self._commit_language(self.lang_combo.itemText(i)))
        completer.activated[str].connect(self._commit_language)
        self.lang_combo.lineEdit().editingFinished.connect(
            lambda: self._commit_language(self.lang_combo.currentText()))

        self.history_btn = QPushButton(tr("popup.history"))
        self.history_btn.setObjectName("HeaderBtn")
        self.history_btn.setCursor(Qt.PointingHandCursor)
        self.history_btn.setToolTip(tr("ov.view_last_100_translations"))
        self.history_btn.clicked.connect(self.toggle_history_mode)

        self.pin_btn = QPushButton("\U0001F4CC")
        self.pin_btn.setObjectName("PinBtn")
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.clicked.connect(lambda: self.set_pinned(not self.pinned))

        self.close_btn = QPushButton("\u00d7")
        self.close_btn.setObjectName("CloseBtn")
        self.close_btn.setFixedSize(26, 26)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        self.close_btn.setToolTip(tr("ov.close_esc"))

        header.addWidget(self.title_lbl)
        header.addWidget(self.lang_combo)
        header.addStretch()
        header.addWidget(self.pin_btn)
        header.addWidget(self.history_btn)
        header.addWidget(self.close_btn)
        main.addLayout(header)

        # Context bar: the active context pill + a compact domain override next to it.
        self.context_bar = QWidget()
        ctx_row = QHBoxLayout(self.context_bar)
        ctx_row.setContentsMargins(0, 0, 0, 0)
        ctx_row.setSpacing(6)
        self.ctx_pill = QLabel()
        self.domain_combo = QComboBox()
        self.domain_combo.setObjectName("DomainCombo")
        for domain, label in all_domain_choices():
            self.domain_combo.addItem(label, domain)
        self.domain_combo.setToolTip(tr("ov.domain_tip"))
        self.domain_combo.activated[int].connect(
            lambda i: self.set_domain_override(self.domain_combo.itemData(i)))
        ctx_row.addWidget(self.ctx_pill)
        ctx_row.addWidget(self.domain_combo)
        ctx_row.addStretch()
        main.addWidget(self.context_bar)
        self._refresh_context_bar()

        # Action toolbar (ONE row):  [Re-scan v] [Export v] [Glossary] ......... [Save]
        self.action_toolbar = QWidget()
        act_row = QHBoxLayout(self.action_toolbar)
        act_row.setContentsMargins(0, 0, 0, 0)
        act_row.setSpacing(4)                         # 4 gaps: keeps the row inside 360 px with long Save labels

        split = QHBoxLayout()
        split.setSpacing(0)
        self.rescan_btn = QPushButton(tr("popup.rescan"))
        self.rescan_btn.setObjectName("HeaderBtn")
        self.rescan_btn.setCursor(Qt.PointingHandCursor)
        self.rescan_btn.clicked.connect(lambda: self.request_rescan(MODE_SMART))
        self.rescan_arrow = QPushButton("\u25be")
        self.rescan_arrow.setObjectName("SplitArrow")
        self.rescan_arrow.setCursor(Qt.PointingHandCursor)
        self.rescan_arrow.setToolTip(tr("ov.more_re_scan_options"))
        self.rescan_menu = QMenu(self)
        for label, mode in (("Re-scan same snapshot (re-run OCR)", MODE_SNAPSHOT),
                            ("Re-scan live screen", MODE_LIVE),
                            ("Select a new area...", MODE_NEW_AREA)):
            self.rescan_menu.addAction(label, lambda m=mode: self.request_rescan(m))
        self.rescan_arrow.clicked.connect(
            lambda: self.rescan_menu.exec_(self.rescan_arrow.mapToGlobal(self.rescan_arrow.rect().bottomLeft())))
        split.addWidget(self.rescan_btn)
        split.addWidget(self.rescan_arrow)

        self.export_btn = QPushButton(menu_label(tr("popup.export")))         # arrow inside the label (see ui/styles.py)
        self.export_btn.setAccessibleName(tr("popup.export"))
        self.export_btn.setObjectName("HeaderBtn")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setToolTip(tr("ov.export_what_was_scanned"))
        self.export_menu = QMenu(self)
        for label, kind in (("Anki / Quizlet CSV", "csv"), ("Markdown vocabulary sheet", "md"),
                            ("JSON (full fields)", "json"), ("Copy all as table (tab-separated)", "clipboard")):
            self.export_menu.addAction(label, lambda k=kind: self.export_results(k))
        self.export_btn.setMenu(self.export_menu)

        self.glossary_btn = QPushButton(tr("popup.glossary"))
        self.glossary_btn.setObjectName("HeaderBtn")
        self.glossary_btn.setCursor(Qt.PointingHandCursor)
        self.glossary_btn.setToolTip(tr("ov.open_the_glossary_manager"))
        self.glossary_btn.clicked.connect(lambda: self.glossary_requested.emit())

        self.save_all_btn = QPushButton(tr("popup.save"))
        self.save_all_btn.setObjectName("SaveAllBtn")
        self.save_all_btn.setCursor(Qt.PointingHandCursor)
        self.save_all_btn.clicked.connect(lambda: self.save_all())

        act_row.addLayout(split)
        act_row.addWidget(self.export_btn)
        act_row.addWidget(self.glossary_btn)
        act_row.addStretch()
        act_row.addWidget(self.save_all_btn)          # last widget after the stretch: right edge
        main.addWidget(self.action_toolbar)

        self.status_line = QLabel("")
        self.status_line.setObjectName("StatusLine")
        self.status_line.setFixedHeight(14)
        self.status_line.setProperty("kind", "info")
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(lambda: self.show_status(""))
        main.addWidget(self.status_line)
        self.correction_bar = CorrectionBar(self.theme)
        main.addWidget(self.correction_bar)

        self.history_toolbar = QWidget()
        bar = QHBoxLayout(self.history_toolbar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        self.history_search = QLineEdit()
        self.history_search.setObjectName("HistorySearch")
        self.history_search.setPlaceholderText(tr("ov.search_translation_history"))
        self.history_search.textChanged.connect(self.render_history)
        self.clear_hist_btn = QPushButton(tr("ov.clear_all"))
        self.clear_hist_btn.setObjectName("DangerBtn")
        self.clear_hist_btn.setCursor(Qt.PointingHandCursor)
        self.clear_hist_btn.clicked.connect(self.handle_clear_history)
        bar.addWidget(self.history_search, stretch=1)
        bar.addWidget(self.clear_hist_btn)
        main.addWidget(self.history_toolbar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("ScrollContent")
        self.scroll_content.setStyleSheet("QWidget#ScrollContent { background: transparent; }")
        self.lines_layout = QVBoxLayout(self.scroll_content)
        self.lines_layout.setContentsMargins(0, 0, 2, 0)
        self.lines_layout.setSpacing(7)
        self.scroll.setWidget(self.scroll_content)
        main.addWidget(self.scroll)

    # ------------------------------------------------------------ window events
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "grips"):
            self.grips.layout()
            self.grip_glyph.move(self.width() - 16, self.height() - 18)
            self.grip_glyph.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            handle = self.windowHandle()
            # native move: Aero Snap works. Fallback (other platforms / tests): manual drag.
            if zorder.IS_WINDOWS and handle is not None and hasattr(handle, "startSystemMove") \
                    and handle.startSystemMove():
                return
            self.old_pos = event.globalPos()

    def mouseMoveEvent(self, event):
        if self.old_pos is not None:
            delta = QPoint(event.globalPos() - self.old_pos)
            self.move(self.x() + delta.x(), self.y() + delta.y())
            self.old_pos = event.globalPos()

    def mouseReleaseEvent(self, event):
        self.old_pos = None

    def closeEvent(self, event) -> None:
        self.save_geometry()
        speech = getattr(self.services, "speech", None)
        if speech is not None:
            speech.stop()                       # closing the window silences it
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.selected_cards():
            self.clear_selection()                              # Esc first clears a selection
        elif event.key() == Qt.Key_Escape and not self.pinned:  # a pinned window only closes via the x button
            self.close()

    # ------------------------------------------------------ pin / z-order
    def set_pinned(self, pinned: bool) -> None:
        """Pinned: stays on top whatever is clicked. Unpinned: goes behind the window you click.
        Either way the window can be moved and resized; no window flag changes (no flicker)."""
        was = self.pinned
        super().set_pinned(pinned)
        if hasattr(self, "_autohide"):
            self._apply_opacity()
            self._arm_autohide()
        self.close_btn.setToolTip("Close" if self.pinned else "Close (Esc)")
        if was != self.pinned:
            self._emit_feature("pin_toggle", detail="on" if self.pinned else "off")
            self.pin_toggled.emit(self.pinned)

    # ------------------------------------------------------------ status line
    def show_status(self, text: str, error: bool = False, ms: int = STATUS_MS) -> None:
        """One line of feedback under the toolbar; clears itself. (Tray balloons are hidden by
        Focus Assist, so they are never the primary feedback.)"""
        self.status_line.setText(text)
        self.status_line.setToolTip(text)
        self.status_line.setProperty("kind", "error" if error else "info")
        self.status_line.style().unpolish(self.status_line)
        self.status_line.style().polish(self.status_line)
        self._status_timer.stop()
        if text:
            self._status_timer.start(ms)

    # ------------------------------------------------- corrections (edit translation / recognised text)
    def _result_index(self, card) -> int:
        for i, result in enumerate(self.results):
            if result is card.result:
                return i
        return -1

    def on_edit_translation(self, card) -> None:
        if card.result is not None:
            card.begin_edit(card.translated_text, lambda text, c=card: self._apply_translation_fix(c, text))

    def _apply_translation_fix(self, card, text: str) -> None:
        index = self._result_index(card)
        if index < 0 or text == card.translated_text:
            return
        old = self.results[index]
        domain = self.effective_context().domain
        fixed = dataclasses.replace(old, translated=text, clean_translated=text, source=Source.CACHE,
                                    engine=USER_ENGINE, engine_label="Edited", pinyin=pinyin_for_pair(old.source_text, text),
                                    clean_source=old.clean_source or old.source_text)
        tm = getattr(self.services.translator, "tm", None)
        if tm is not None:                                  # a correction enters the memory as a "user" row at once
            try:
                tm.learn(old.source_text, text, lang_codes(self.target_lang)["gt"], domain, USER_ENGINE, status="user")
            except Exception:  # noqa: BLE001 - never break the popup
                log.debug("could not store the correction in the translation memory", exc_info=True)
        corrections = getattr(self.services, "corrections", None)
        action = "counted"
        if corrections is not None:
            action = corrections.record_translation_fix(old.source_text, text, domain, self._target_code()).action
        self.results[index] = fixed
        self.render_results()
        if action == "never":
            return
        if action == "suggest" and self.services.config.get("corrections_suggest"):
            label = self.effective_context().domain_label
            self.correction_bar.show_suggest(
                label, lambda: self._always_use(fixed, domain),
                lambda: None, lambda: corrections.never_suggest(old.source_text, domain, self._target_code()))
        else:
            self.correction_bar.show_confirm(lambda: self._always_use(fixed, domain))

    def _always_use(self, result: TranslationResult, domain: str) -> None:
        """"Always use this": store the corrected pair in the Glossary (the normal Save path)."""
        report = self._save_results([result])
        corrections = getattr(self.services, "corrections", None)
        if corrections is not None:
            corrections.accepted(result.source_text, domain, self._target_code())
        self.show_status(report.label)

    def on_edit_source(self, card) -> None:
        if card.result is not None:
            card.begin_edit(card.raw_text, lambda text, c=card: self._apply_source_fix(c, text))

    def _apply_source_fix(self, card, text: str) -> None:
        """Fix a misread OCR line: remember the fix (exact strings only) and re-translate just that line."""
        index = self._result_index(card)
        if index < 0 or text == card.raw_text:
            return
        old = card.raw_text
        corrections = getattr(self.services, "corrections", None)
        remembered = corrections.record_ocr_fix(old, text) if corrections is not None else False
        for k, line in enumerate(self.texts):
            if line == old:
                self.texts[k] = text
                break
        self._retry_indexes = [index]
        self.start_job(texts=[text], use_failure_cache=False, retry=True)
        if remembered:
            self.show_status(tr("corr.ocr_remembered"))

    def on_undo_ocr_fix(self, card) -> None:
        corrections = getattr(self.services, "corrections", None)
        original = getattr(card, "autocorrected_from", "")
        if corrections is None or not original:
            return
        corrections.undo_ocr_fix(original)
        index = self._result_index(card)
        for k, line in enumerate(self.texts):
            if line == card.raw_text:
                self.texts[k] = original
                break
        self._autocorrected.pop(card.raw_text, None)
        if index >= 0:
            self._retry_indexes = [index]
            self.start_job(texts=[original], use_failure_cache=False, retry=True)

    # ----------------------------------------------------------------- Save
    def _target_code(self) -> str:
        return lang_codes(self.target_lang)["db"]

    def _save_results(self, results: List[TranslationResult], *, note: str = "",
                      tags: Optional[List[str]] = None) -> SaveReport:
        """The ONE save path (toolbar Save and per-card + Save). One telemetry event per call."""
        context = self.effective_context()
        report = save_results(self.services.glossary, results, self._target_code(), context.domain,
                              app=getattr(context, "process_name", "") or "", note=note, tags=tags)
        if report.saved:
            self._emit_feature("save_to_glossary", detail=context.domain)
        return report

    def update_save_state(self) -> None:
        """Label / enabled state of Save and Export (idle state; also the end of the 'done' flash)."""
        ok = [r for r in self._scope_results() if r.ok]
        usable = bool(ok) and not self.loading and not self.history_mode
        pending = pending_count(self.services.glossary, ok, self._target_code(),
                                self.effective_context().domain) if usable else 0
        selecting = bool(self.selected_cards())
        self.save_all_btn.setStyleSheet("")                  # back to the window stylesheet
        if selecting:
            label = tr("popup.save_selected")
            text = f"{label} ({pending})" if pending else label
        else:
            text = tr("popup.save_n", n=pending) if pending else tr("popup.save")
        self.save_all_btn.setText(text)
        self.save_all_btn.setEnabled(usable)
        self.save_all_btn.setToolTip("Save everything shown here to your Glossary (Ctrl+S). Saving twice "
                                     "does not create duplicates." if usable else
                                     "Nothing to save yet: no successful translation is shown")
        self.export_btn.setEnabled(usable)

    def save_all(self) -> Optional[SaveReport]:
        """Save every successful result shown. Idempotent: again -> 'Already saved'."""
        if not self.save_all_btn.isEnabled():
            return None
        report = self._save_results(self._scope_results())
        self.save_all_btn.setText(report.label)
        self.save_all_btn.setToolTip(report.tooltip)
        if report.failed == 0:
            self.save_all_btn.setStyleSheet(saved_qss(self.theme))       # green "done" state
        self.show_status(report.label, error=bool(report.failed))
        self._sync_card_states()
        self._save_timer.start(SAVE_FEEDBACK_MS)
        return report

    def _cards(self) -> List["ResultCard"]:
        return [self.lines_layout.itemAt(i).widget() for i in range(self.lines_layout.count())
                if isinstance(self.lines_layout.itemAt(i).widget(), ResultCard)]

    def _sync_card_states(self) -> None:
        for card in self._cards():
            if card.result is not None and card.result.ok and card.save_btn and card.save_btn.isEnabled() \
                    and is_saved(self.services.glossary, card.result, self._target_code(),
                                 self.effective_context().domain):
                card.mark_saved()

    def save_to_glossary(self, result: TranslationResult, card: "ResultCard") -> None:
        """Per-card ``+ Save``: same function as the toolbar button, with one result."""
        report = self._save_results([result])
        if report.saved:
            card.mark_saved()
        elif report.skipped:
            card.mark_saved("\u2713 Already saved")
        else:
            card.mark_save_failed(report.tooltip or report.label)
        self.update_save_state()

    def save_to_glossary_with_meta(self, result: TranslationResult, note: str, tags: List[str],
                                   card: "ResultCard") -> None:
        """Save from the card's note / tags editor (also annotates an entry that is already saved)."""
        report = self._save_results([result], note=note, tags=tags)
        if report.saved:
            card.mark_saved()
        elif report.skipped:
            card.mark_saved("\u2713 Already saved")
        else:
            card.mark_save_failed(report.tooltip or report.label)
        self.update_save_state()
        self.show_status(report.label, error=bool(report.failed))

    def _saved_note(self, result: TranslationResult) -> str:
        return saved_note(self.services.glossary, result, self._target_code(), self.effective_context().domain)

    # ------------------------------------------------------- selection of cards
    def selected_cards(self) -> List["ResultCard"]:
        return [c for c in self._cards() if c.selected]

    def _scope_results(self) -> List[TranslationResult]:
        """The selected cards' results; with no selection, everything shown (the historical behaviour)."""
        chosen = [c.result for c in self.selected_cards() if c.result is not None]
        return chosen or self.results

    def on_card_clicked(self, card: "ResultCard", modifiers) -> None:
        cards = self._cards()
        if card not in cards:
            return
        index = cards.index(card)
        if modifiers & Qt.ShiftModifier and self._selection_anchor is not None:
            lo, hi = sorted((self._selection_anchor, index))
            for i, c in enumerate(cards):
                c.set_selected(lo <= i <= hi)
        elif modifiers & Qt.ControlModifier:
            card.set_selected(not card.selected)
            self._selection_anchor = index
        else:
            only_this = card.selected and len(self.selected_cards()) == 1
            for c in cards:
                c.set_selected(False)
            card.set_selected(not only_this)
            self._selection_anchor = index
        self._after_selection_change()

    def select_all_cards(self) -> None:
        for c in self._cards():
            c.set_selected(True)
        self._after_selection_change()

    def clear_selection(self) -> None:
        for c in self._cards():
            c.set_selected(False)
        self._after_selection_change()

    def _after_selection_change(self) -> None:
        n = len(self.selected_cards())
        self.update_save_state()
        if n:
            self.show_status(tr("popup.n_selected", n=n))

    def copy_selected(self) -> None:
        results = [r for r in self._scope_results() if r.ok]
        if results:
            QApplication.clipboard().setText("\n".join(f"{r.source_text}\t{r.translated}" for r in results))
            self.show_status(tr("copied"))

    # ------------------------------------------------- compact / opacity / auto-hide
    def _effects_level(self) -> str:
        from core.winsys import animations_enabled, effective_effects
        return effective_effects(self.services.config.get("effects"), animations_enabled())

    def set_compact(self, compact: bool) -> None:
        self.compact = bool(compact)
        self.services.config.update(compact_mode=self.compact)
        if not self.loading and not self.history_mode:
            self.render_results()

    def _apply_opacity(self) -> None:
        pct = self.services.config.get("popup_opacity")
        self.setWindowOpacity(1.0 if self.pinned or self._effects_level() == "off" else max(0.85, pct / 100.0))

    def _arm_autohide(self) -> None:
        seconds = self.services.config.get("auto_hide_seconds")
        if seconds > 0 and not self.pinned and not self.loading:
            self._autohide.start(seconds * 1000)
        else:
            self._autohide.stop()

    def _autohide_fire(self) -> None:
        typing = any(card.note_box is not None for card in self._cards())   # never discard a half-typed note
        if not typing and not self.pinned and not self.underMouse() and not self.isActiveWindow():
            self.close()
        else:
            self._arm_autohide()

    def enterEvent(self, event) -> None:
        self._autohide.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._arm_autohide()
        super().leaveEvent(event)

    # ---------------------------------------------------------- command palette
    def palette_commands(self) -> List[Command]:
        ok = any(r.ok for r in self.results) and not self.loading and not self.history_mode
        return [
            Command("rescan", tr("palette.rescan"), "scan again refresh", "Ctrl+R", enabled=self.has_capture),
            Command("save", tr("palette.save"), "store glossary", "Ctrl+S", enabled=ok),
            Command("export_csv", tr("palette.export_csv"), "anki quizlet download", enabled=ok),
            Command("export_md", tr("palette.export_md"), "markdown download", enabled=ok),
            Command("export_json", tr("palette.export_json"), "download", enabled=ok),
            Command("pin", tr("palette.pin"), "keep on top", ""),
            Command("compact", tr("palette.compact"), "dense rows single line", "Ctrl+M"),
            Command("lens", tr("palette.lens"), "overlay in place", enabled=bool(self.results)),
            Command("theme", tr("palette.theme"), "dark light colours appearance"),
            Command("settings", tr("palette.settings"), "preferences options"),
            Command("glossary", tr("palette.glossary"), "saved entries"),
            Command("database", tr("palette.database"), "bundled entries"),
            Command("study", tr("palette.study"), "review flashcards quiz"),
            Command("clear_history", tr("palette.clear_history"), "delete"),
            Command("target", tr("palette.target"), "language translate to"),
        ]

    def open_palette(self) -> None:
        dialog = CommandPalette(self.palette_commands, self.theme, self._effects_level(), self)
        dialog.open_centered(self)
        dialog.finished.connect(lambda _r, d=dialog: self.run_command(d.chosen.id) if d.chosen else None)
        self._palette = dialog                               # keep a reference while it is open

    def run_command(self, command_id: str) -> None:
        local = {
            "rescan": lambda: self.request_rescan(MODE_SMART), "save": self.save_all,
            "export_csv": lambda: self.export_results("csv"), "export_md": lambda: self.export_results("md"),
            "export_json": lambda: self.export_results("json"),
            "pin": lambda: self.set_pinned(not self.pinned),
            "compact": lambda: self.set_compact(not self.compact),
            "lens": lambda: self.lens_requested.emit(),
            "glossary": lambda: self.glossary_requested.emit(),
            "settings": lambda: self.settings_requested.emit(),
            "target": lambda: self.lang_combo.lineEdit().setFocus() if self.lang_combo.lineEdit() else None,
        }
        if command_id in local:
            local[command_id]()
        else:
            self.command_requested.emit(command_id)           # theme / study / database / clear_history: main handles

    # ------------------------------------------------------------------- Lens
    def lens_payload(self):
        """``(image or None, [(box in image pixels, translated text)])`` for the Lens overlay, or ``None``."""
        ocr = self.last_ocr
        ocr_blocks = getattr(ocr, "blocks", None)
        if not ocr_blocks or self.capture_rect is None:
            return None
        slots = getattr(self, "_block_slots", None)
        if slots is None or getattr(self, "_slots_total", -1) != len(ocr_blocks) or len(slots) != len(self.results):
            return None                      # these results do not come from this OCR run (clipboard / history)
        blocks = [(tuple(ocr_blocks[slot].bbox), r.translated)
                  for slot, r in zip(slots, self.results) if r.ok and r.translated]
        return (self.snapshot_image, blocks) if blocks else None

    # --------------------------------------------------------------- Export
    def export_results(self, kind: str) -> None:
        """Export exactly the successful results shown here (never a database)."""
        label = self.effective_context().label
        scope = self._scope_results()
        rows = exporter.scan_rows(scope, self.target_lang, label)
        if not rows:
            self.show_status("Nothing to export", error=True)
            return
        if kind == "clipboard":
            QApplication.clipboard().setText(exporter.rows_to_tsv(rows))
            self.show_status(f"Copied {len(rows)} rows as a table")
            return
        self.export_requested.emit({
            "kind": kind, "rows": rows, "file_name": exporter.scan_file_name(kind),
            "records": exporter.scan_records(scope, self.target_lang, label)})

    # --------------------------------------------------------------- Re-scan
    def update_rescan_state(self) -> None:
        usable = self.has_capture and not self.loading and not self.history_mode and (
            self.capture_rect is not None or self.snapshot_image is not None or bool(self.texts))
        self.rescan_btn.setEnabled(usable)
        self.rescan_arrow.setEnabled(usable)
        self.rescan_btn.setText("Scanning\u2026" if self.loading and self._rescanning else tr("popup.rescan"))
        if not self.has_capture or (self.capture_rect is None and self.snapshot_image is None and not self.texts):
            tip = "Nothing to re-scan: this window has no capture"
        elif self.capture_rect is None and self.snapshot_image is None:
            tip = "Translate the stored text again (this session has no screen area to re-scan)"
        else:
            tip = ("Smart re-scan: grab the area again; if it changed (a menu closed) the original snapshot "
                   "is used. Use the arrow for other modes.")
        self.rescan_btn.setToolTip(tip)

    def request_rescan(self, mode: str = MODE_SMART) -> None:
        if self.loading or not self.has_capture:
            return
        if mode == MODE_SNAPSHOT:
            self.rescan_snapshot()
        elif self.capture_rect is None:                      # clipboard session: translate the texts again
            if self.texts:
                self._rescanning = True
                self.start_job(texts=list(self.texts))
        else:
            self.rescan_requested.emit(mode)                 # main grabs the screen, then calls rescan_live()

    def rescan_snapshot(self) -> None:
        if self.snapshot_image is None:
            self.show_status("No snapshot kept - re-scanning the live screen", error=True)
            self.rescan_requested.emit(MODE_LIVE)
            return
        self._rescanning = True
        self._rescan_fallback = None
        self.start_job(image=self.snapshot_image, remember=False)

    def rescan_live(self, image, mode: str = MODE_SMART) -> None:
        """Called by main with a fresh grab of the capture rectangle."""
        use, self._rescan_hint = image, ""
        if mode == MODE_SMART:
            source, reason = plan_smart(self.snapshot_image, image, previous_had_text=bool(self.texts))
            log.debug("smart re-scan: %s (%s)", source, reason)
            if source == MODE_SNAPSHOT and self.snapshot_image is not None:
                use, self._rescan_hint = self.snapshot_image, CHANGED_HINT
        self._rescanning = True
        live = use is image
        self._rescan_fallback = self.snapshot_image if live and self.snapshot_image is not None else None
        self.start_job(image=use, remember=live)

    # ------------------------------------------------------------------ Retry
    def retry_failed(self) -> None:
        """Re-translate only the lines that failed (bypassing the short failure cache)."""
        if self.loading or self.history_mode:
            return
        failed = [i for i, r in enumerate(self.results) if r.source is Source.ERROR]
        if not failed:
            return
        self._retry_indexes = failed
        self.start_job(texts=[self.results[i].source_text for i in failed], use_failure_cache=False, retry=True)

    def _schedule_auto_retry(self) -> None:
        limited = [r for r in self.results if r.source is Source.ERROR and r.error_kind == ErrorKind.RATE_LIMIT.value]
        if not limited or self._auto_retries >= AUTO_RETRY_MAX_PER_SCAN:
            return
        self._auto_retries += 1
        self._retry_job = self.job_id
        self._retry_timer.start(int(max(r.retry_after for r in limited) * 1000) + 300)

    def _auto_retry(self) -> None:
        if getattr(self, "_retry_job", -1) == self.job_id and not self.loading:
            self.retry_failed()

    def set_domain_override(self, domain: Optional[str]) -> None:
        """Lock (or release, with ``None``) the context domain and translate again with it."""
        domain = normalize_domain_override(domain)
        if domain == self.domain_override:
            return
        self.domain_override = domain
        self._refresh_context_bar()
        self._emit_feature("domain_lock", detail=domain or "auto")
        if not self.history_mode and self.texts:
            self.start_job(texts=self.texts)            # immediate re-translation with the new domain

    def _refresh_context_bar(self) -> None:
        ctx = self.effective_context()
        self.ctx_pill.setText(f"Context: {ctx.label}" + (f"  \u2022  {tr('ctx.shield')}" if ctx.sensitive else ""))
        self.ctx_pill.setStyleSheet(badge_qss("context", self.theme))
        index = self.domain_combo.findData(self.domain_override)
        blocked = self.domain_combo.blockSignals(True)
        self.domain_combo.setCurrentIndex(max(index, 0))
        self.domain_combo.blockSignals(blocked)

    def update_capture(self, image, context: Optional[AppContext], rect=None, profile: Optional[dict] = None) -> None:
        """Show a new capture inside this window instead of closing and recreating it (pinned
        windows for new captures; every window for Re-scan / "Select a new area").

        ``profile`` is the captured application's profile. Its engines apply to the new job; the language and the
        compact mode of the open window are kept, like its position and size."""
        self.context = context
        self.profile = dict(profile or {})
        if rect is not None:
            self.capture_rect = rect
        self.has_capture = True
        self.texts, self.results = [], []
        self.history_mode = False
        self._refresh_context_bar()
        self.update_view_state(initial=True)
        self.start_job(image=image)
        self.bring_to_front()

    def show_history(self) -> None:
        """Switch this window to the history view (used when a pinned window is reused)."""
        if not self.history_mode:
            self.toggle_history_mode()
        self.bring_to_front()

    # ------------------------------------------------------------- card helpers
    def clear_cards(self) -> None:
        self.loading_label = None
        while self.lines_layout.count():
            item = self.lines_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _hint(self, text: str, error: bool = False) -> QLabel:
        label = QLabel(text)
        label.setObjectName("ErrorHint" if error else "Hint")
        label.setWordWrap(True)
        return label

    # ------------------------------------------------------------ language box
    def _set_combo_text(self, name: str) -> None:
        blocked = self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentText(name)
        self.lang_combo.blockSignals(blocked)

    def _commit_language(self, text: str) -> None:
        """Called only for a confirmed choice (pick, Enter or focus-out), never per keystroke."""
        name = find_language(text)
        self._set_combo_text(name or self.target_lang)      # invalid text reverts silently
        if name is None or name == self.target_lang:
            return
        self.target_lang = name
        self.services.config.update(last_target_lang=name)
        if not self.history_mode and (self.texts or self.results):
            self.start_job(texts=self.texts)

    # ----------------------------------------------------------------- jobs
    def start_job(self, image=None, texts: Optional[List[str]] = None, remember: bool = True,
                  use_failure_cache: bool = True, retry: bool = False) -> None:
        self.job_id += 1
        self._pending_event = None
        self._retry_timer.stop()
        if not retry:
            self._retry_indexes = None
            self._auto_retries = 0
        if image is not None and remember:
            # in memory only, never written to disk; dropped when the setting is off
            self.snapshot_image = image if self.services.config.get("keep_rescan_snapshot") else None
        if texts is not None and image is None and not retry:
            # A text job (clipboard / domain-lock / language change): remember the lines, otherwise
            # Re-scan, the domain lock and the language box have nothing to re-translate. (An image
            # job gets its lines from OCR in on_ocr_done; a Retry job only carries the failed subset.)
            self.texts = list(texts)
            if self.last_ocr is not None and list(self._ocr_line_texts) != self.texts:
                self.last_ocr = None                  # these lines do not come from the last OCR run: no Lens boxes
        self.loading = True
        context = self.effective_context()
        self._job_domain = context.domain
        self.show_loading("Recognizing text\u2026" if image is not None else "Translating\u2026")
        job = PipelineJob(self.job_id, self.services, self.signals, self.target_lang, context,
                          image=image, texts=texts, use_failure_cache=use_failure_cache,
                          engines=self.profile.get("engines"))
        self.update_save_state()
        self.update_rescan_state()
        self.services.pool.start(job)

    def show_loading(self, message: str) -> None:
        if self.history_mode:
            return
        self.clear_cards()
        self.loading_label = self._hint(message)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        self.lines_layout.addWidget(self.loading_label)
        self.lines_layout.addWidget(bar)
        self.lines_layout.addStretch()

    def on_stage(self, job_id: int, message: str) -> None:
        if job_id == self.job_id and self.loading_label is not None:
            self.loading_label.setText(message)

    def on_ocr_done(self, job_id: int, ocr) -> None:
        if job_id == self.job_id:
            lines = list(ocr.texts)
            self._autocorrected = {}
            corrections = getattr(self.services, "corrections", None)
            if corrections is not None:                      # the same exact fixes the worker applies before translating
                fixed = corrections.apply_ocr_fixes(lines)
                self._autocorrected = {new: old for new, old in fixed if old is not None}
                lines = [new for new, _old in fixed]
            self.texts = lines
            self._ocr_line_texts = list(lines)
            self.last_ocr = ocr

    def on_metrics(self, job_id: int, event) -> None:
        if job_id == self.job_id and isinstance(event, dict):
            self._pending_event = event

    def _flush_event(self, render_ms: Optional[int]) -> None:
        """Send the pending ``translation_events`` row, now that ``render_ms`` is known."""
        event, self._pending_event = self._pending_event, None
        telemetry = self.services.telemetry
        if event is None or telemetry is None:
            return
        if render_ms is not None:
            event = {**event, "render_ms": render_ms}
        telemetry.emit("translation_events", event)

    def on_finished(self, job_id: int, results) -> None:
        if job_id != self.job_id:
            return                                  # a newer job superseded this one
        if self.texts and self._job_domain != self.effective_context().domain:
            self.start_job(texts=self.texts)        # the domain lock changed while this job was running
            return
        self.loading = False
        if self._retry_indexes is not None:              # Retry: put the new answers back in place
            indexes, self._retry_indexes = self._retry_indexes, None
            merged = list(self.results)
            for index, result in zip(indexes, results):
                if index < len(merged):
                    merged[index] = result
            results = merged
        # Remember which OCR block every kept result belongs to: EMPTY results are dropped from the list, so the
        # i-th result is NOT the i-th block any more (the Lens must pair them by block index, not by position).
        self._block_slots = [i for i, r in enumerate(results) if r.source is not Source.EMPTY]
        self._slots_total = len(results)
        self.results = [r for r in results if r.source is not Source.EMPTY]
        if self._rescan_fallback is not None and not any(r.ok for r in self.results):
            fallback, self._rescan_fallback = self._rescan_fallback, None    # live grab had no text
            self._rescan_hint = CHANGED_HINT
            self.start_job(image=fallback, remember=False)
            return
        self._rescan_fallback = None
        stored = [r.to_history_item() for r in self.results if r.ok]
        if stored and self.services.config.get("save_history") and not self.effective_context().sensitive:
            tag = self._context_label()
            if self.origin:
                tag = f"{tag} \u2022 {self.origin}" if tag else self.origin
            self.services.history.add(self.target_lang, stored, tag)
        render_ms = None
        if not self.history_mode:
            t0 = time.monotonic()
            self.render_results()
            render_ms = int((time.monotonic() - t0) * 1000)
        self._flush_event(render_ms)
        self._after_rescan()
        self.update_rescan_state()

    def _after_rescan(self) -> None:
        if not self._rescanning:
            return
        self._rescanning = False
        lines = len(self.results)
        hint, self._rescan_hint = self._rescan_hint, ""
        if lines and not hint:
            self.show_status(f"Re-scanned - {lines} line{'s' if lines != 1 else ''}")
        elif lines:
            self.show_status(hint, ms=STATUS_MS * 2)
        else:
            self.show_status("Nothing found", error=True)

    def on_failed(self, job_id: int, kind: str, message: str) -> None:
        if job_id != self.job_id:
            return
        self.loading = False
        self._pending_event = None
        self._rescanning, self._rescan_fallback = False, None
        self.update_rescan_state()
        self.update_save_state()
        self.show_status(f"Failed: {message[:80]}", error=True)
        if self.history_mode:
            return
        self.clear_cards()
        if kind == "tesseract":
            text = ("Tesseract OCR was not found. Install it, then set its path under "
                    "Settings in the tray menu.")
        else:
            text = f"Something went wrong: {message[:160]}"
        self.lines_layout.addWidget(self._hint(text, error=True))
        self.lines_layout.addStretch()

    # --------------------------------------------------------------- rendering
    def render_results(self) -> None:
        self.clear_cards()
        if not self.results:
            msg = ("No text detected in the captured area. Press the hotkey and try a slightly wider selection."
                   if self.has_capture else "No recent capture. Press the hotkey to select a screen area.")
            self.lines_layout.addWidget(self._hint(msg))
        else:
            for result in self.results:
                card = ResultCard.from_result(
                    result, self._context_label(), self.theme, tts_enabled=self._tts_enabled(),
                    tts_target_lang=lang_codes(self.target_lang)["gt"],
                    saved=result.ok and is_saved(self.services.glossary, result, self._target_code(),
                                                 self.effective_context().domain),
                    compact=self.compact, hover_actions=bool(self.services.config.get("hover_actions")))
                card.save_requested.connect(lambda res, c=card: self.save_to_glossary(res, c))
                card.save_with_meta_requested.connect(
                    lambda res, note, tags, c=card: self.save_to_glossary_with_meta(res, note, tags, c))
                card.note_lookup = lambda res=result: self._saved_note(res)
                card.clicked.connect(self.on_card_clicked)
                card.retry_requested.connect(self.retry_failed)
                card.speak_requested.connect(self.on_speak)
                card.edit_translation_requested.connect(self.on_edit_translation)
                card.edit_source_requested.connect(self.on_edit_source)
                card.undo_ocr_requested.connect(self.on_undo_ocr_fix)
                if result.source_text in self._autocorrected:
                    card.mark_autocorrected(self._autocorrected[result.source_text])
                self.lines_layout.addWidget(card)
            self._fit_height(len(self.results))
        self.lines_layout.addStretch()
        self._selection_anchor = None
        self.update_save_state()
        self._schedule_auto_retry()
        self._arm_autohide()
        if self.results:
            stagger_in(self._cards(), self._effects_level())

    def _fit_height(self, rows: int) -> None:
        if self._sized_to_content:
            return
        self._sized_to_content = True
        target = min(max(rows * 96 + 72, 160), 520)
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        bottom = screen.availableGeometry().bottom()
        y = min(self.y(), bottom - target - 12)
        self.setGeometry(self.x(), max(screen.availableGeometry().top() + 8, y), self.width(), target)

    def _tts_enabled(self) -> bool:
        speech = getattr(self.services, "speech", None)
        return bool(speech is not None and speech.available)

    def on_speak(self, text: str, lang: str, kind: str) -> None:
        """Read ``text`` aloud. Only ``kind`` ("source" | "target") is ever sent to telemetry."""
        speech = getattr(self.services, "speech", None)
        if speech is None:
            return
        apply_tts_settings(speech, self.services.config)
        if speech.speak(text, lang):
            self._emit_feature("tts_play", detail=kind)

    def render_history(self) -> None:
        self.clear_cards()
        keyword = self.history_search.text().strip().lower()
        shown = 0
        for entry in self.services.history.load():
            time_str = entry.get("time", "")
            lang_str = entry.get("target_lang", "")
            ctx = entry.get("context", "")
            for item in entry.get("items", []):
                raw, trans = item.get("raw", ""), item.get("translated", "")
                if keyword and keyword not in raw.lower() and keyword not in trans.lower():
                    continue
                meta = f"{time_str}  \u2022  \u2192 {lang_str}"
                badge = item.get("source", "")
                card = ResultCard(raw, trans, pinyin=item.get("pinyin") or pinyin_for_pair(raw, trans),
                                  meta_tag=meta, badge_text=badge, badge_kind=badge_kind_from_text(badge),
                                  context_text=f"Context: {ctx}" if ctx else "", theme=self.theme,
                                  tts_enabled=self._tts_enabled(),
                                  tts_target_lang=lang_codes(lang_str)["gt"])
                card.speak_requested.connect(self.on_speak)
                self.lines_layout.addWidget(card)
                shown += 1
        if shown == 0:
            msg = "No matching results found." if keyword else \
                "History is empty (stores up to the 100 most recent translations)."
            self.lines_layout.addWidget(self._hint(msg))
        self.lines_layout.addStretch()

    def handle_clear_history(self) -> None:
        self.services.history.clear()
        self.render_history()

    # ------------------------------------------------------------- view state
    def toggle_history_mode(self) -> None:
        self.history_mode = not self.history_mode
        if self.history_mode:
            self._emit_feature("history_open")
        self.update_view_state()

    def update_view_state(self, initial: bool = False) -> None:
        self.history_btn.setProperty("active", "true" if self.history_mode else "false")
        self.history_btn.style().unpolish(self.history_btn)
        self.history_btn.style().polish(self.history_btn)
        self.context_bar.setVisible(self.has_capture and not self.history_mode)
        self.action_toolbar.setVisible(not self.history_mode)
        self.status_line.setVisible(not self.history_mode)
        self.update_save_state()
        self.update_rescan_state()
        if self.history_mode:
            self.title_lbl.hide()
            self.lang_combo.hide()
            self.history_toolbar.show()
            self.history_btn.setText(tr("wiz.back"))
            self.render_history()
        else:
            self.title_lbl.show()
            self.lang_combo.show()
            self.history_toolbar.hide()
            self.history_btn.setText(tr("popup.history"))
            if initial:
                return                                # the first job paints its own loading state
            # Returning from history must neither re-translate nor write history again.
            if self.loading:
                self.show_loading("Translating\u2026")
            else:
                self.render_results()
