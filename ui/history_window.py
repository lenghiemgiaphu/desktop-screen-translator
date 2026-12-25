"""Translation History: captures by day at the left, the lines of the chosen capture at the right.

What is shown is decided in ``core/history_view.py``. The list paints its rows itself (100 captures would be 100 small
layouts), and only the chosen capture gets real widgets, the same rows as in the result window.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import List, Optional, Tuple

from PyQt5.QtCore import QRect, QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QKeySequence, QPainter, QPen
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QScrollArea,
                             QShortcut, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from core.exporter import VocabRow, rows_to_tsv
from core.history_view import HistoryEntry, HistoryLine, build_entries, group_by_day, target_languages
from core.i18n import tr
from core.languages import display_name, lang_codes
from core.pronunciation import pinyin_for_pair
from core.save_service import is_saved, save_results
from core.translator import Source, TranslationResult
from ui.controls import icon_button
from ui.form_kit import Combo, SearchBox, button, dress, theme_of
from ui.icons import icon
from ui.illustrations import Illustration
from ui.pinnable import PinnableWindow
from ui.result_card import ResultCard, badge_kind_from_text
from ui.styles import TYPE_PT, palette
from ui.toast import Toast

SEARCH_DEBOUNCE_MS = 150
REFRESH_POLL_MS = 1000
LIST_WIDTH = 280
DAY_HEIGHT, ENTRY_HEIGHT = 30, 54


def day_label(day: Optional[date], today: date) -> str:
    if day is None:
        return tr("hw.unknown_day")
    if day == today:
        return tr("hw.today")
    if day == today - timedelta(days=1):
        return tr("hw.yesterday")
    return day.strftime("%d/%m/%Y")


def line_count(n: int) -> str:
    return tr("hw.one_line") if n == 1 else tr("hw.lines", n=n)


def details(entry: HistoryEntry) -> str:
    parts = [entry.when.strftime("%H:%M") if entry.when else "", tr("dom.general") if entry.app == "General" else entry.app]
    return " \u2022 ".join(p for p in parts if p)


class _RowPainter(QStyledItemDelegate):
    """A day heading, or a capture: its first translation, then time, application and number of lines."""

    def sizeHint(self, _option, index) -> QSize:
        return QSize(LIST_WIDTH - 20, ENTRY_HEIGHT if index.data(Qt.UserRole) else DAY_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:
        pal = palette(theme_of(self.parent()))
        entry: Optional[HistoryEntry] = index.data(Qt.UserRole)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        strong, small = QFont(option.font), QFont(option.font)
        strong.setPointSizeF(TYPE_PT["body"])
        strong.setWeight(QFont.DemiBold)
        small.setPointSizeF(TYPE_PT["caption"])
        area = option.rect.adjusted(2, 1, -4, -1)
        if entry is None:
            small.setWeight(QFont.DemiBold)
            painter.setFont(small)
            painter.setPen(QColor(pal.text_header))
            painter.drawText(area.adjusted(8, 0, 0, -3), Qt.AlignLeft | Qt.AlignBottom, index.data(Qt.DisplayRole))
            painter.restore()
            return
        selected, hovered = bool(option.state & QStyle.State_Selected), bool(option.state & QStyle.State_MouseOver)
        if selected or hovered:
            painter.setPen(QPen(QColor(pal.focus_ring), 1) if selected else Qt.NoPen)
            painter.setBrush(QColor(pal.popup_select_bg if selected else pal.btn_hover_bg))
            painter.drawRoundedRect(area, 6, 6)
        text = area.adjusted(10, 7, -10, -7)
        first = entry.lines[0]
        for font, colour, top, words in ((strong, pal.text_translation, 0, first.translation or first.source),
                                         (small, pal.popup_text if selected else pal.text_meta, 21, f"{details(entry)} \u2022 {line_count(len(entry.lines))}")):
            painter.setFont(font)
            painter.setPen(QColor(colour))
            line = QRect(text.left(), text.top() + top, text.width(), 20)
            shown = painter.fontMetrics().elidedText(words.replace("\n", " "), Qt.ElideRight, line.width())
            painter.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, shown)
        painter.restore()


class HistoryWindow(PinnableWindow, QWidget):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.config = services.config
        self.theme = self.config.get("theme")
        self._undo: List[Tuple[int, dict]] = []                # deleted captures of this window, newest last; memory only
        self._stamp: object = None
        self._shown: Optional[HistoryEntry] = None
        self.setObjectName("ManagerWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle(f"{tr('hw.title')} \u2013 Contextual UI Screen Translator")
        self.setMinimumSize(660, 420)
        self.resize(860, 580)
        self._build()
        self.init_pinnable(self.config, "history_geometry", self.pin_btn, popup=False)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self.refresh)
        self._poll = QTimer(self)
        self._poll.setInterval(REFRESH_POLL_MS)
        self._poll.timeout.connect(self._refresh_if_changed)
        QShortcut(QKeySequence.Find, self, activated=self.search.edit.setFocus)
        QShortcut(QKeySequence.Undo, self, activated=self.undo)
        QShortcut(QKeySequence(Qt.Key_Delete), self.list, activated=self.delete_current).setContext(Qt.WidgetShortcut)
        self.apply_theme(self.theme)

    # ----------------------------------------------------------------- layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 8)
        root.setSpacing(10)
        top = QHBoxLayout()
        self.search = SearchBox(tr("hw.search"))
        self.search.edit.textChanged.connect(lambda _t: self._search_timer.start())
        self.language = Combo([("", tr("hw.all_languages"))])
        self.language.setMinimumWidth(170)
        self.language.setAccessibleName(tr("gl.translation_language"))
        self.language.currentIndexChanged.connect(lambda _i: self.refresh())
        self.pin_btn = icon_button("pin", self.theme, tr("pin.off"), "PinBtn", height=32)
        self.pin_btn.clicked.connect(lambda: self.set_pinned(not self.pinned))
        top.addWidget(self.search, stretch=1)
        top.addWidget(self.language)
        top.addWidget(self.pin_btn)
        root.addLayout(top)
        self.off_notice = QLabel(tr("hw.off"))
        self.off_notice.setObjectName("Notice")
        self.off_notice.setWordWrap(True)
        root.addWidget(self.off_notice)

        self.body = QWidget()
        self.body.setObjectName("Plain")
        across = QHBoxLayout(self.body)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(12)
        self.list = QListWidget()
        self.list.setObjectName("HistoryList")
        self.list.setFixedWidth(LIST_WIDTH)
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setItemDelegate(_RowPainter(self.list))
        self.list.setAccessibleName(tr("hw.title"))
        self.list.currentItemChanged.connect(lambda _new, _old: self._show_current())
        across.addWidget(self.list)
        self.card = QFrame()
        self.card.setObjectName("Group")
        side = QVBoxLayout(self.card)
        side.setContentsMargins(10, 10, 6, 6)
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 4, 0)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.title, self.subtitle = QLabel(""), QLabel("")
        self.title.setObjectName("DetailTitle")
        self.subtitle.setObjectName("DetailMeta")
        words.addWidget(self.title)
        words.addWidget(self.subtitle)
        head.addLayout(words, stretch=1)
        self.copy_btn = button(tr("hw.copy_all"), self.copy_all, "Flat")
        self.delete_btn = icon_button("trash", self.theme, tr("hw.delete"), "Flat", height=30)
        self.delete_btn.clicked.connect(lambda: self.delete_current())
        head.addWidget(self.copy_btn)
        head.addWidget(self.delete_btn)
        side.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("Page")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        side.addWidget(self.scroll, stretch=1)
        across.addWidget(self.card, stretch=1)
        root.addWidget(self.body, stretch=1)

        self.empty = QWidget()
        self.empty.setObjectName("Plain")
        middle = QVBoxLayout(self.empty)
        middle.setAlignment(Qt.AlignCenter)
        self.empty_art = Illustration("empty", self.theme)
        self.empty_title, self.empty_hint = QLabel(""), QLabel("")
        self.empty_title.setObjectName("DetailTitle")
        self.empty_hint.setObjectName("Empty")
        for widget in (self.empty_art, self.empty_title, self.empty_hint):
            middle.addWidget(widget, alignment=Qt.AlignCenter)
        root.addWidget(self.empty, stretch=1)

        foot = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("Status")
        self.undo_btn = button(tr("hw.undo"), self.undo, "Flat", "Ctrl+Z")
        self.clear_btn = button(tr("hw.clear"), self.clear_all, "Flat")
        self.clear_btn.setProperty("danger", True)
        foot.addWidget(self.status)
        foot.addWidget(self.undo_btn)
        foot.addStretch()
        foot.addWidget(self.clear_btn)
        root.addLayout(foot)
        self.toast = Toast(self, self.config.get("effects"))

    def apply_theme(self, theme: str) -> None:
        self.theme = theme
        dress(self, theme)
        self.search.refresh_icon()
        self.pin_btn.setIcon(icon("pin", theme))
        self.delete_btn.setIcon(icon("trash", theme))
        self.empty_art.set_theme(theme)
        self._shown = None                                     # the cards take their colours when they are built
        self.refresh()

    # ----------------------------------------------------------- window events
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()
        self._poll.start()

    def hideEvent(self, event) -> None:
        self._poll.stop()
        if not event.spontaneous():                            # closed, not minimised: what was deleted is gone for good
            self._undo.clear()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self.save_geometry()
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self.search.edit.text():
            self.search.edit.clear()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------- data
    def _file_stamp(self) -> object:
        try:
            stat = self.services.history.path.stat()
            return stat.st_mtime_ns, stat.st_size
        except OSError:
            return None

    def _refresh_if_changed(self) -> None:
        self.off_notice.setVisible(not self.config.get("save_history"))
        if self._file_stamp() != self._stamp:
            self.refresh()

    def refresh(self) -> None:
        self._stamp = self._file_stamp()
        records = self.services.history.load()
        self._fill_languages(records)
        entries = build_entries(records, self.search.edit.text(), self.language.currentData() or "")
        chosen = self.current_entry()
        keep = chosen.record if chosen else None
        row_before = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        today = date.today()
        for day, group in group_by_day(entries):
            heading = QListWidgetItem(day_label(day, today))
            heading.setFlags(Qt.NoItemFlags)
            self.list.addItem(heading)
            for entry in group:
                first = entry.lines[0]
                item = QListWidgetItem(f"{first.translation or first.source}, {details(entry)}, {line_count(len(entry.lines))}")
                item.setData(Qt.UserRole, entry)
                self.list.addItem(item)
                if keep is not None and entry.record == keep:
                    self.list.setCurrentItem(item)
        if self.list.currentItem() is None and entries:
            # After a deletion the next capture takes the place of the deleted one; otherwise the newest is shown.
            rows = [r for r in range(self.list.count()) if self.list.item(r).data(Qt.UserRole)]
            self.list.setCurrentRow(min(rows, key=lambda r: (abs(r - row_before), -r)) if row_before > 0 else rows[0])
        self.list.blockSignals(False)
        total = sum(1 for r in records if isinstance(r, dict))
        self.body.setVisible(bool(entries))
        self.empty.setVisible(not entries)
        self.empty_title.setText(tr("hw.no_match") if total else tr("hw.empty_title"))
        self.empty_hint.setText("" if total else tr("hw.empty_hint", key=str(self.config.get("hotkey")).upper()))
        self.status.setText(tr("hw.count", shown=len(entries), total=total))
        self.undo_btn.setVisible(bool(self._undo))
        self.clear_btn.setEnabled(total > 0)
        self.off_notice.setVisible(not self.config.get("save_history"))
        self._show_current()

    def _fill_languages(self, records) -> None:
        names = target_languages(records)
        if names == [self.language.itemData(i) for i in range(1, self.language.count())]:
            return
        keep = self.language.currentData()
        self.language.blockSignals(True)
        while self.language.count() > 1:
            self.language.removeItem(1)
        for name in names:
            self.language.addItem(display_name(name), name)
        self.language.select(keep)
        self.language.blockSignals(False)

    # ---------------------------------------------------------------- details
    def current_entry(self) -> Optional[HistoryEntry]:
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item is not None else None

    def cards(self) -> List[ResultCard]:
        holder = self.scroll.widget()
        return holder.findChildren(ResultCard) if holder is not None else []

    def _show_current(self) -> None:
        entry = self.current_entry()
        if entry is not None and entry == self._shown:
            return                                             # a new capture was added: do not disturb what is being read
        self._shown = entry
        holder = QWidget()
        holder.setObjectName("PageBody")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(2)
        if entry is not None:
            self.title.setText(details(entry))
            self.subtitle.setText(f"{day_label(entry.day, date.today())} \u2022 {tr('hw.to', language=display_name(entry.target_lang))}"
                                  f" \u2022 {line_count(len(entry.lines))}")
            for line in entry.lines:
                column.addWidget(self._card(entry, line))
        column.addStretch(1)                                   # 1: the free room goes here, not into the rows
        self.scroll.setWidget(holder)                          # Qt deletes the previous one

    def _card(self, entry: HistoryEntry, line: HistoryLine) -> ResultCard:
        result = self._as_result(line)
        codes = lang_codes(entry.target_lang)
        speech = self.services.speech
        card = ResultCard(line.source, line.translation, pinyin=line.pinyin or pinyin_for_pair(line.source, line.translation),
                          badge_text=line.badge, badge_kind=badge_kind_from_text(line.badge), theme=self.theme, can_save=result.ok,
                          tts_enabled=bool(speech is not None and getattr(speech, "available", False)), tts_target_lang=codes["gt"],
                          saved=result.ok and is_saved(self.services.glossary, result, codes["db"], None))
        card.set_active(False)
        card.activated.connect(self._only_active)
        card.save_requested.connect(lambda _none, c=card: self._save(c, result, codes["db"]))
        card.speak_requested.connect(lambda text, lang, _side: speech.speak(text, lang))
        return card

    def _only_active(self, active: ResultCard) -> None:
        for card in self.cards():
            if card is not active and card.active:
                card.set_active(False)

    @staticmethod
    def _as_result(line: HistoryLine) -> TranslationResult:
        """The history keeps texts only. The source is ``CACHE`` because the answer was found earlier, whoever gave it."""
        ok = bool(line.source and line.translation)
        return TranslationResult(line.source, line.translation, Source.CACHE if ok else Source.EMPTY, pinyin=line.pinyin)

    def _save(self, card: ResultCard, result: TranslationResult, target_code: str) -> None:
        """Stored for every context: the history knows the name of the application, not the domain that was used."""
        report = save_results(self.services.glossary, [result], target_code, None)
        if report.saved:
            card.mark_saved()
        elif report.skipped:
            card.mark_saved(already=True)
        else:
            card.mark_save_failed(report.tooltip or report.label)
            self.toast.show_message(tr("ov.not_saved"), "error")

    # ---------------------------------------------------------------- actions
    def copy_all(self) -> None:
        entry = self.current_entry()
        if entry is not None:
            QApplication.clipboard().setText(rows_to_tsv([VocabRow(front=line.source, back=line.translation, pinyin=line.pinyin,
                                                                   context_tag="") for line in entry.lines]))
            self.toast.show_message(tr("copied"))

    def delete_current(self) -> None:
        """Deletes the whole capture, also the lines that a search hides. No question is asked, because Undo brings it back."""
        entry = self.current_entry()
        if entry is None:
            return
        place = self.services.history.remove(entry.record)
        if place is None:
            self.toast.show_message(tr("hw.write_failed"), "error")
        else:
            self._undo.append((place, entry.record))
            self.toast.show_message(tr("hw.deleted"))
        self.refresh()

    def undo(self) -> None:
        if not self._undo:
            return
        place, record = self._undo[-1]
        if self.services.history.put_back(place, record):
            self._undo.pop()
        else:
            self.toast.show_message(tr("hw.write_failed"), "error")
        self.refresh()

    def clear_all(self) -> None:
        total = len(self.services.history.load())
        if QMessageBox.question(self, tr("hw.title"), tr("hw.clear_question", n=total), QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        if self.services.history.clear():
            self._undo.clear()
        else:
            self.toast.show_message(tr("hw.write_failed"), "error")
        self.refresh()
