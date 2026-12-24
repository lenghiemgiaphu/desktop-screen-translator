"""One result in the popup (``ResultCard``) and the bar that offers to keep a correction (``CorrectionBar``).

The cards only show a result and emit signals; ``ui/overlay.py`` owns the results and does the work.
"""
from __future__ import annotations

from typing import Callable, List, Optional

from PyQt5.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from config import DEFAULT_THEME
from core.i18n import tr
from core.pronunciation import guess_tts_lang
from core.text_utils import reading_side
from core.translator import Source, TranslationResult
from ui.effects import alive
from ui.styles import badge_qss, card_qss, copied_qss, saved_qss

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
