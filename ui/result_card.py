"""One result row in the popup (``ResultCard``) and the bar that offers to keep a correction (``CorrectionBar``).

The cards only show a result and emit signals; ``ui/overlay.py`` owns the results and does the work.
"""
from __future__ import annotations

from typing import Callable, List, Optional

from PyQt5.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFont, QFontMetrics
from PyQt5.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from config import DEFAULT_THEME
from core.i18n import tr
from core.pronunciation import guess_tts_lang
from core.text_utils import reading_side
from core.translator import Source, TranslationResult
from ui.controls import ICON_SIZE, icon_button
from ui.effects import alive
from ui.icons import blank_icon, tinted
from ui.styles import FONT_UI, TYPE_PT, card_qss, copied_qss, palette, saved_qss

BADGE_KIND = {Source.GLOSSARY: "local", Source.GOOGLE: "google", Source.CACHE: "cache", Source.ERROR: "error"}
# A row is one line of text beside its buttons. A wider translation gets the full width and the buttons move down beside the
# original text; a wider original gets the full width too and they move below it. They stay at the right edge in every row.
BESIDE_BUTTONS_PX = 200
BUTTON_HEIGHT = 26
# First words of ``TranslationResult.badge``. The badge itself stays English because it is stored in the history and in exports.
BADGE_WORDS = (("Glossary", "badge.glossary"), ("Pack", "badge.pack"), ("Local DB", "badge.database"),
               ("Memory", "badge.memory"), ("Edited", "badge.edited"), ("Cached", "badge.cached"))


def badge_kind_from_text(text: str) -> str:
    """Map a stored badge string (history) back to a style."""
    for prefix, kind in (("Local", "local"), ("Glossary", "local"), ("Pack", "local"), ("Google", "google"),
                         ("Cached", "cache"), ("Memory", "cache"), ("Edited", "cache"), ("Offline", "error")):
        if text.startswith(prefix):
            return kind
    return "history"


def badge_caption(text: str) -> str:
    """The badge as shown in a row: where the answer comes from, and how well it matched when the match is not exact."""
    parts = text.split(" \u2022 ")[:2]                                   # the third part (the domain) is in the tooltip
    short = " \u2022 ".join(parts[:1] if parts[1:] == ["100%"] else parts)
    for prefix, key in BADGE_WORDS:
        if short.startswith(prefix):
            return tr(key) + short[len(prefix):]
    return short


class ResultCard(QWidget):
    """One translated line: the translation on top, the original under it, and at the right the buttons of the row
    with a quiet caption that says where the answer comes from. All colours come from the active theme.

    Only the active row shows its buttons (``set_active``). The others keep the space, so nothing moves under the
    mouse, and their buttons stay reachable with Tab: keyboard focus makes a row active too.
    """
    activated = pyqtSignal(object)           # (card): the mouse or the keyboard focus entered this row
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
        self.active = True
        self.more_btn: Optional[QPushButton] = None
        self.raw_text = raw_text
        self.translated_text = translated_text
        self.result = result
        self.theme = theme
        self.tts_enabled = tts_enabled              # False when no speech engine is available
        self.tts_target_lang = tts_target_lang      # voice language of the translation (e.g. "zh-CN")
        self.btn_speak_trans: Optional[QPushButton] = None
        self._blank_icon = blank_icon()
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
        layout.setContentsMargins(11, 7, 8, 7)
        layout.setSpacing(4)

        side = reading_side(raw_text, translated_text, pinyin)
        if compact:
            layout.setContentsMargins(10, 5, 8, 5)
            self._build_compact(layout, raw_text, translated_text, error_text, can_save)
            if saved:
                self.mark_saved()
        else:
            self._build_row(layout, translated_text, error_text, pinyin, side == "source",
                            " \u2022 ".join(t for t in (meta_tag, context_text) if t), badge_text, badge_kind, can_save, can_retry)
            if saved:
                self.mark_saved()
        if result is not None and result.source is Source.GLOSSARY and getattr(self, "trans_label", None) is not None:
            self.trans_label.setProperty("hit", True)           # a stored term; the caption of the row says which kind
            self.trans_label.setToolTip(tr("ov.card_tip", badge=result.badge,
                                                  context=result.entry_context or tr("gl.global").lower()))
        for btn in self.findChildren(QPushButton):
            btn.installEventFilter(self)                        # keyboard focus reveals the buttons too
        if hover_actions:
            self.set_active(False)

    # ------------------------------------------------------------ compact / selection / actions
    def _build_compact(self, layout: QVBoxLayout, raw_text: str, translated_text: str, error_text: str,
                       can_save: bool) -> None:
        """One line: ``source -> translation`` with Save and Copy at the right."""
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
        row.addWidget(self.raw_label, stretch=2)
        row.addWidget(arrow)
        row.addWidget(self.trans_label, stretch=3)
        if can_save:
            row.addWidget(self._make_save_button())
        row.addWidget(self._make_copy_button(translated_text, error_text, with_text=False))
        layout.addLayout(row)

    def _build_more_menu(self) -> QPushButton:
        btn = icon_button("more", self.theme, tr("popup.more"), "RowBtn", height=BUTTON_HEIGHT)
        menu = QMenu(btn)
        menu.addAction(tr("popup.copy_source"), lambda: QApplication.clipboard().setText(self.raw_text))
        menu.addAction(tr("popup.copy_both"),
                       lambda: QApplication.clipboard().setText(f"{self.raw_text}\t{self.translated_text}"))
        if self.tts_enabled and self.raw_text.strip():
            menu.addAction(tr("card.speak_source"),
                           lambda: self.speak_requested.emit(self.raw_text, guess_tts_lang(self.raw_text), "source"))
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
        undo.setProperty("always", True)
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

    def set_active(self, active: bool) -> None:
        """Show (or blank) the buttons of this row and give it the look of a card."""
        self.active = bool(active)
        self.setProperty("active", self.active)
        self.style().unpolish(self)
        self.style().polish(self)
        self._set_actions_idle(not self.active)

    def _set_actions_idle(self, idle: bool) -> None:
        for btn in self.findChildren(QPushButton):
            if btn.property("always"):                          # Retry, Undo and a finished Save are information too
                continue
            btn.setProperty("idle", bool(idle))
            # A blank button must not react to a tap: the first touch only makes the row active.
            btn.setAttribute(Qt.WA_TransparentForMouseEvents, bool(idle))
            shown = btn.property("shownIcon")
            if idle and shown is None:
                btn.setProperty("shownIcon", btn.icon())
                btn.setIcon(self._blank_icon)                   # same size, so the row does not move
            elif not idle and shown is not None:
                btn.setIcon(shown)
                btn.setProperty("shownIcon", None)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _activate(self) -> None:
        if not self.active:
            self.set_active(True)
        self.activated.emit(self)

    def enterEvent(self, event) -> None:
        self._activate()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.hover_actions and not any(b.hasFocus() for b in self.findChildren(QPushButton)):
            self.set_active(False)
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
        if event.type() == QEvent.FocusIn:
            self._activate()
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------ row
    def _build_row(self, layout: QVBoxLayout, translated_text: str, error_text: str, pinyin: str, pinyin_is_source: bool,
                   details: str, badge_text: str, badge_kind: str, can_save: bool, can_retry: bool) -> None:
        if error_text:
            self.trans_label = self._text_label("ErrorText", "\u26a0 " + error_text)
            self.trans_label.setToolTip(error_text)
            pinyin = pinyin if pinyin_is_source else ""
        else:
            self.trans_label = self._text_label("TransText", translated_text)
        self.raw_label = self._text_label("SourceText", self.raw_text)
        upper, column = QVBoxLayout(), QVBoxLayout()
        for part in (upper, column):
            part.setSpacing(1)
        upper.addWidget(self.trans_label)
        if pinyin and not pinyin_is_source:
            upper.addWidget(self._pinyin(pinyin))
        column.addWidget(self.raw_label)
        if pinyin and pinyin_is_source:
            column.addWidget(self._pinyin(pinyin))
        if details:
            meta = self._text_label("MetaTag", details)
            meta.setTextInteractionFlags(Qt.NoTextInteraction)
            column.addWidget(meta)

        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        if can_retry:
            self.retry_btn = icon_button("rescan", self.theme, tr("ov.translate_the_lines_that"), "SaveBtn",
                                         tr("popup.retry"), BUTTON_HEIGHT)
            self.retry_btn.setProperty("always", True)
            self.retry_btn.clicked.connect(lambda: self.retry_requested.emit())
            buttons.addWidget(self.retry_btn)
        elif translated_text:
            if self.tts_enabled:
                self.btn_speak_trans = icon_button("speaker", self.theme, tr("card.speak_translation"), "RowBtn",
                                                   height=BUTTON_HEIGHT)
                self.btn_speak_trans.clicked.connect(
                    lambda: self.speak_requested.emit(translated_text, self.tts_target_lang, "target"))
                buttons.addWidget(self.btn_speak_trans)
            if can_save:
                buttons.addWidget(self._make_save_button())
            if self.result is not None and self.result.ok:
                self.more_btn = self._build_more_menu()
                buttons.addWidget(self.more_btn)
            buttons.addSpacing(4)
            buttons.addWidget(self._make_copy_button(translated_text, error_text))

        caption = QLabel(badge_caption(badge_text) if not can_retry else "")
        caption.setObjectName("SourceTag")
        caption.setProperty("kind", badge_kind)
        caption.setToolTip(badge_text)
        caption.setVisible(bool(caption.text()))
        side = QVBoxLayout()
        side.setSpacing(1)
        side.addLayout(buttons)
        side.addWidget(caption, alignment=Qt.AlignRight)
        row = QHBoxLayout()
        row.setSpacing(8)
        if self._is_wide(self.raw_text, 9):
            layout.addLayout(upper)
            layout.addLayout(column)
            row.addStretch()
        elif self._is_wide(error_text or translated_text, TYPE_PT["translation"], QFont.DemiBold):
            layout.addLayout(upper)
            column.addStretch()                            # the original stays under its translation, not level with the buttons
            row.addLayout(column, stretch=1)
        else:
            upper.addLayout(column)
            row.addLayout(upper, stretch=1)
        row.addLayout(side)
        row.setAlignment(side, Qt.AlignTop)                 # not a stretch: the card would take the free height of the window
        layout.addLayout(row)

    @staticmethod
    def _is_wide(text: str, points: float, weight: int = QFont.Normal) -> bool:
        font = QFont(FONT_UI[-1])
        font.setPointSizeF(points)
        font.setWeight(weight)
        return QFontMetrics(font).horizontalAdvance(text) > BESIDE_BUTTONS_PX

    # -------------------------------------------------------------- widgets
    def _pinyin(self, pinyin: str) -> QLabel:
        self.pinyin_label = self._text_label("PinyinText", pinyin)
        return self.pinyin_label

    def _text_label(self, object_name: str, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    @classmethod
    def from_result(cls, result: TranslationResult, context_label: str = "",
                    theme: str = DEFAULT_THEME, tts_enabled: bool = False,
                    tts_target_lang: str = "en", saved: bool = False, compact: bool = False,
                    hover_actions: bool = False) -> "ResultCard":
        failed = result.source is Source.ERROR
        return cls(result.source_text, result.translated, pinyin=result.pinyin, badge_text=result.badge,
                   badge_kind=BADGE_KIND.get(result.source, "history"),
                   context_text="",                           # one line for all rows: the footer of the popup names it
                   error_text=((result.error_message if result.error_kind else result.error) or "error") if failed else "",
                   result=result, can_save=result.ok, saved=saved, can_retry=failed, theme=theme,
                   tts_enabled=tts_enabled, tts_target_lang=tts_target_lang, compact=compact,
                   hover_actions=hover_actions)

    def _make_copy_button(self, text: str, error_text: str, with_text: bool = True) -> QPushButton:
        btn = icon_button("copy", self.theme, tr("card.copy_translation"), "CopyTransBtn",
                          tr("popup.copy") if with_text else "", BUTTON_HEIGHT)
        btn.setIcon(tinted("copy", palette(self.theme).copy_trans_text, ICON_SIZE))
        btn.setEnabled(bool(text) and not error_text)
        btn.clicked.connect(lambda: self._copy(text, btn))
        self.btn_copy_trans = btn
        return btn

    def _copy(self, text: str, btn: QPushButton) -> None:
        QApplication.clipboard().setText(text)
        btn.setIcon(tinted("check", palette(self.theme).badges["local"][1], ICON_SIZE))
        btn.setStyleSheet(copied_qss(self.theme))

        def restore() -> None:
            if alive(btn):
                shown = tinted("copy", palette(self.theme).copy_trans_text, ICON_SIZE)
                if btn.property("idle"):                        # the mouse has moved on to another row
                    btn.setProperty("shownIcon", shown)
                    btn.setIcon(self._blank_icon)
                else:
                    btn.setIcon(shown)
                btn.setStyleSheet("")
        QTimer.singleShot(1000, restore)

    def _make_save_button(self) -> QPushButton:
        self.save_btn = icon_button("save", self.theme, tr("ov.save_this_translation_to"), "RowBtn", height=BUTTON_HEIGHT)
        self.save_btn.setAccessibleName(tr("popup.save"))
        self.save_btn.clicked.connect(lambda: self.save_requested.emit(self.result))
        return self.save_btn

    def mark_saved(self, already: bool = False) -> None:
        """A green check that stays visible on every row; the words are the tooltip and the accessible name."""
        if self.save_btn:
            words = tr("popup.already_saved") if already else tr("card.saved")
            self.save_btn.setAccessibleName(words)
            self.save_btn.setToolTip(words)
            self.save_btn.setProperty("always", True)
            self.save_btn.setProperty("idle", False)
            self.save_btn.setAttribute(Qt.WA_TransparentForMouseEvents, False)
            self.save_btn.setProperty("shownIcon", None)
            self.save_btn.setIcon(tinted("check", palette(self.theme).badges["local"][1], ICON_SIZE))
            self.save_btn.setStyleSheet(saved_qss(self.theme) + "padding: 0;")
            self.save_btn.setEnabled(False)

    def mark_save_failed(self, reason: str) -> None:
        if self.save_btn:
            self.save_btn.setAccessibleName(tr("ov.not_saved"))
            self.save_btn.setToolTip(reason)
            self.save_btn.setIcon(tinted("alert", palette(self.theme).text_warn, ICON_SIZE))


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
