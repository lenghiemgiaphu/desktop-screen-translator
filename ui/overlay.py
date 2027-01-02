"""Floating, non-blocking result window: one header line, the translated rows, one footer line.

Everything that is not needed for every capture (export, history, domain, other ways to re-scan) is in the menu of the
header and in the command palette (Ctrl+K), so the first translation starts near the top of the window.
"""
from __future__ import annotations

import logging
import time
import dataclasses
from typing import Dict, List, Optional

from PyQt5.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QGuiApplication, QKeySequence
from PyQt5.QtWidgets import (QActionGroup, QApplication, QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QProgressBar, QPushButton, QScrollArea, QShortcut, QVBoxLayout, QWidget)

from core.command_palette import Command
from core.context_detector import AppContext, all_domain_choices, normalize_domain_override, resolve_context
from core.i18n import tr
from core.languages import LANG_MAP, display_name, find_language, lang_codes
from core.pronunciation import pinyin_for_pair
from core import exporter
from core.rescan import MODE_LIVE, MODE_NEW_AREA, MODE_SMART, MODE_SNAPSHOT, plan_smart
from core.save_service import SaveReport, is_saved, pending_count, save_results, saved_note
from core.selection import place_near_cursor
from core.translator import USER_ENGINE, ErrorKind, Source, TranslationResult
from ui import zorder
from ui.controls import ElidedButton, icon_button
from ui.effects import stagger_in
from ui.icons import icon, tinted
from ui.pinnable import EdgeGrips, PinnableWindow
from ui.result_card import CorrectionBar, ResultCard, badge_kind_from_text
from ui.services import AppServices
from ui.tts import apply_tts_settings
from ui.palette_dialog import CommandPalette
from ui.styles import components_qss, overlay_qss, palette, saved_qss
from ui.workers import PipelineJob, WorkerSignals

log = logging.getLogger(__name__)

POPUP_WIDTH = 380
RETIRE_POLL_MS = 1000
MIN_POPUP_SIZE = (360, 140)
SAVE_FEEDBACK_MS = 1600
STATUS_MS = 2500
MAX_FIT_HEIGHT = 520
AUTO_RETRY_MAX_PER_SCAN = 1


def domain_text(domain: Optional[str], label: str) -> str:
    """The name of a built-in domain in the UI language; the user's own domains keep the label the user gave them."""
    key = f"dom.{domain or 'auto'}"
    text = tr(key)
    return label if text == key else text


def save_report_text(report: SaveReport) -> str:
    """``SaveReport.label`` in the UI language (core keeps the English wording for logs and tests)."""
    if report.saved and report.failed:
        return tr("popup.partly_saved", ok=report.saved, failed=report.failed)
    if report.saved:
        return tr("popup.saved_n", n=report.saved)
    if report.failed:
        return tr("ov.not_saved") if report.failed == 1 else tr("ov.not_saved_n", n=report.failed)
    return tr("popup.already_saved") if report.skipped else tr("ov.save_none")


class LanguageBox(QComboBox):
    """The language box in the header. It is as wide as the chosen name, so the arrow stands next to it, and shows the name
    from its first letter. Its lists are wide enough for every name.

    Qt does not count the arrow, which is an action inside the line edit. So "Chinese (Simplified)" lost its first letters."""

    ARROW_AND_MARGINS = 44         # arrow with its gap, text margins of the line edit, padding and border of the box

    def __init__(self) -> None:
        super().__init__()
        self._name = ""

    def show_name(self, name: str) -> None:
        self._name = name
        self.setCurrentText(name)
        self.lineEdit().setCursorPosition(0)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        text = self.lineEdit().fontMetrics().horizontalAdvance(self._name) if self.lineEdit() else 0
        return QSize(text + self.ARROW_AND_MARGINS, super().sizeHint().height())

    minimumSizeHint = sizeHint

    def widen_lists(self) -> None:
        """Qt makes both lists as wide as the box, which is now too narrow for a longer name."""
        width = self.view().sizeHintForColumn(0) + 30                # room for a scroll bar
        for view in (self.view(), self.completer().popup()):
            view.setMinimumWidth(width)


class MultiLineOverlay(PinnableWindow, QWidget):
    """Floating, frameless result window.

    Unpinned it goes behind the window you click (see ``ui.pinnable``); pinned it stays on top.
    Both can be moved and resized from every edge.
    """

    closed = pyqtSignal()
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
    results_ready = pyqtSignal()                # a job is done and its results are shown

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
        self._place(rect, POPUP_WIDTH, 304 if start_in_history else 200)      # until the rows are known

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
        self.grips = EdgeGrips(self)                          # 6 px resize zones on every edge and corner; the cursor shows them
        self.init_pinnable(services.config, "popup_geometry", self.pin_btn, popup=True)
        if self.restore_geometry(size_only=True):
            self._sized_to_content = True                     # the user's size wins over auto-fit
            self._place(rect, self.width(), self.height())
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_all)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=lambda: self.request_rescan(MODE_SMART))
        QShortcut(QKeySequence("Ctrl+E"), self, activated=lambda: self._popup_menu(self.export_menu, self.menu_btn)
                  if self.export_menu.isEnabled() else None)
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

    def _place(self, rect, width: int, height: int) -> None:
        """Beside the capture (or the cursor), completely on that screen."""
        probe = rect.center() if rect is not None else self._anchor
        screen = QGuiApplication.screenAt(probe) if probe is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        if rect is not None:
            x = rect.right() + 12
            if x + width > avail.right():
                x = max(avail.left() + 12, rect.left() - width - 12)
            y = min(rect.top(), avail.bottom() - height - 20)
            y = max(avail.top() + 12, y)
        elif self._anchor is not None:                       # selected-text / clipboard popup: next to the cursor
            screens = [(g.x(), g.y(), g.width(), g.height()) for g in
                       (s.availableGeometry() for s in QGuiApplication.screens())]
            x, y = place_near_cursor((self._anchor.x(), self._anchor.y()), (width, height), screens)
        else:
            x = avail.left() + (avail.width() - width) // 2
            y = avail.top() + (avail.height() - height) // 2
        self.setGeometry(x, y, width, height)

    def _build_ui(self) -> None:
        main = QVBoxLayout(self.container)
        main.setContentsMargins(1, 1, 1, 1)            # the border of the window; the dividers touch it
        main.setSpacing(0)
        main.addLayout(self._build_header())
        main.addWidget(self._divider())

        self.history_toolbar = QWidget()
        bar = QHBoxLayout(self.history_toolbar)
        bar.setContentsMargins(12, 8, 12, 2)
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
        self.lines_layout.setContentsMargins(6, 6, 6, 6)
        self.lines_layout.setSpacing(2)
        self.scroll.setWidget(self.scroll_content)
        main.addWidget(self.scroll, stretch=1)

        self.correction_bar = CorrectionBar(self.theme)
        self.correction_bar.layout().setContentsMargins(12, 2, 12, 4)
        main.addWidget(self.correction_bar)
        self.status_line = QLabel("")                  # takes room only while it says something
        self.status_line.setObjectName("StatusLine")
        self.status_line.setProperty("kind", "info")
        self.status_line.setWordWrap(True)
        self.status_line.setContentsMargins(12, 2, 12, 4)
        self.status_line.hide()
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(lambda: self.show_status(""))
        main.addWidget(self.status_line)
        main.addWidget(self._build_footer())
        self._refresh_context_bar()

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        return line

    def _build_header(self) -> QHBoxLayout:
        """[globe] [language v] ........ [pin] [menu] [close]   (history view: [back] History ...)"""
        header = QHBoxLayout()
        header.setContentsMargins(12, 6, 6, 5)
        header.setSpacing(2)
        self.lang_icon = QLabel()
        self.lang_icon.setPixmap(icon("globe", self.theme).pixmap(16, 16))
        self.lang_icon.setToolTip(tr("ov.translate_to"))

        self._lang_names = {display_name(name): name for name in LANG_MAP}
        shown = list(self._lang_names)
        self.lang_combo = LanguageBox()
        self.lang_combo.setObjectName("LangCombo")
        self.lang_combo.setAccessibleName(tr("ov.translate_to"))
        self.lang_combo.addItems(shown)
        self.lang_combo.setEditable(True)
        self.lang_combo.setInsertPolicy(QComboBox.NoInsert)
        self.lang_combo.lineEdit().setPlaceholderText(tr("ov.search_language"))
        self.lang_combo.show_name(display_name(self.target_lang))
        arrow = self.lang_combo.lineEdit().addAction(icon("chevron_down", self.theme), QLineEdit.TrailingPosition)
        arrow.triggered.connect(self.lang_combo.showPopup)      # the flat combo box draws no arrow of its own
        completer = QCompleter(shown, self)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        self.lang_combo.setCompleter(completer)
        self.lang_combo.widen_lists()
        # NOTE: deliberately NOT connected to currentTextChanged. That signal fires on every
        # keystroke while filtering, which triggered translations (and history writes) for
        # half-typed text. Only a *confirmed* choice reaches _commit_language.
        self.lang_combo.activated[int].connect(lambda i: self._commit_language(self.lang_combo.itemText(i)))
        completer.activated[str].connect(self._commit_language)
        self.lang_combo.lineEdit().editingFinished.connect(
            lambda: self._commit_language(self.lang_combo.currentText()))

        self.history_btn = icon_button("back", self.theme, tr("wiz.back"), "FooterBtn", tr("wiz.back"))
        self.history_btn.clicked.connect(self.toggle_history_mode)
        self.history_title = QLabel(tr("popup.history"))
        self.history_title.setObjectName("HeaderTitle")

        self.pin_btn = icon_button("pin", self.theme, tr("popup.pin"), "PinBtn")
        self.pin_btn.setAccessibleName(tr("popup.pin"))
        self.pin_btn.clicked.connect(lambda: self.set_pinned(not self.pinned))
        self.menu_btn = icon_button("more", self.theme, tr("popup.more"))
        self._build_menu()
        self.menu_btn.clicked.connect(lambda: self._popup_menu(self.menu, self.menu_btn))
        self.close_btn = icon_button("close", self.theme, tr("ov.close_esc"))
        self.close_btn.clicked.connect(self.close)

        header.addWidget(self.lang_icon)
        header.addWidget(self.lang_combo)
        header.addWidget(self.history_btn)
        header.addWidget(self.history_title)
        header.addStretch()
        for btn in (self.pin_btn, self.menu_btn, self.close_btn):
            header.addWidget(btn)
        return header

    def _build_menu(self) -> None:
        """The header menu: everything the window can do that is not needed for every capture."""
        self.menu = QMenu(self)
        self.rescan_menu = self.menu.addMenu(icon("rescan", self.theme), tr("popup.rescan"))
        for label, mode in ((tr("ov.rescan_snapshot"), MODE_SNAPSHOT), (tr("ov.rescan_live"), MODE_LIVE),
                            (tr("ov.rescan_area"), MODE_NEW_AREA)):
            self.rescan_menu.addAction(label, lambda m=mode: self.request_rescan(m))
        self.export_menu = self.menu.addMenu(icon("export", self.theme), tr("popup.export"))
        self.export_menu.setToolTip(tr("ov.export_what_was_scanned"))
        for label, kind in ((tr("ov.export_csv"), "csv"), (tr("ov.export_md"), "md"), (tr("ov.export_json"), "json"),
                            (tr("ov.export_table"), "clipboard")):
            self.export_menu.addAction(label, lambda k=kind: self.export_results(k))
        self.domain_menu = self.menu.addMenu(icon("book", self.theme), tr("ov.domain"))
        self.domain_menu.setToolTip(tr("ov.domain_tip"))
        group = QActionGroup(self.domain_menu)
        for domain, label in all_domain_choices():
            action = self.domain_menu.addAction(domain_text(domain, label), lambda d=domain: self.set_domain_override(d))
            action.setCheckable(True)
            action.setData(domain)
            group.addAction(action)
        self.menu.addSeparator()
        self.act_history = self.menu.addAction(icon("history", self.theme), tr("popup.history"), self.toggle_history_mode)
        self.act_glossary = self.menu.addAction(icon("book", self.theme), tr("popup.glossary"),
                                                lambda: self.glossary_requested.emit())
        self.act_compact = self.menu.addAction(icon("compact", self.theme), tr("popup.compact"),
                                               lambda: self.set_compact(not self.compact))
        self.act_compact.setCheckable(True)
        self.menu.addSeparator()
        self.menu.addAction(icon("settings", self.theme), tr("palette.settings"), lambda: self.settings_requested.emit())
        self.menu.addAction(icon("command", self.theme), tr("ov.all_commands") + "\tCtrl+K", self.open_palette)
        self.menu.aboutToShow.connect(lambda: self.act_compact.setChecked(self.compact))

    @staticmethod
    def _popup_menu(menu: QMenu, button: QPushButton) -> None:
        menu.exec_(button.mapToGlobal(button.rect().bottomLeft()))

    def _build_footer(self) -> QWidget:
        """[where the text comes from] ........ [Re-scan] [Save (n)]"""
        self.action_toolbar = QWidget()
        column = QVBoxLayout(self.action_toolbar)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._divider())
        row = QHBoxLayout()
        row.setContentsMargins(10, 7, 14, 8)           # 14: the resize corner stays free
        row.setSpacing(4)
        self.ctx_pill = ElidedButton()
        self.ctx_pill.setObjectName("ContextBtn")
        self.ctx_pill.setCursor(Qt.PointingHandCursor)
        self.ctx_pill.setFixedHeight(28)
        self.ctx_pill.clicked.connect(lambda: self._popup_menu(self.domain_menu, self.ctx_pill))
        self.rescan_btn = icon_button("rescan", self.theme, "", "FooterBtn", tr("popup.rescan"))
        self.rescan_btn.clicked.connect(lambda: self.request_rescan(MODE_SMART))
        self.save_all_btn = icon_button("save", self.theme, "", "SaveAllBtn", tr("popup.save"))
        self.save_all_btn.clicked.connect(lambda: self.save_all())
        row.addWidget(self.ctx_pill)
        row.addStretch()
        row.addWidget(self.rescan_btn)
        row.addWidget(self.save_all_btn)
        column.addLayout(row)
        return self.action_toolbar

    # ------------------------------------------------------------ window events
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "grips"):
            self.grips.layout()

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
        self.closed.emit()

    def retire(self) -> None:
        """A newer popup took over: free this one. A closed window stays in memory (about 4 MB each) until it is deleted."""
        self._retire_timer = QTimer(self)
        self._retire_timer.timeout.connect(self._delete_when_idle)
        self._retire_timer.start(RETIRE_POLL_MS)

    def _delete_when_idle(self) -> None:
        # A running job still writes its result to the history; an open file dialog or menu may belong to this window.
        if self.loading or self.isVisible() or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            return
        self._retire_timer.stop()
        self.deleteLater()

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
        self.pin_btn.setIcon(tinted("pin_filled", palette(self.theme).accent_text) if self.pinned else icon("pin", self.theme))
        self.close_btn.setToolTip(tr("popup.close") if self.pinned else tr("ov.close_esc"))
        if was != self.pinned:
            self._emit_feature("pin_toggle", detail="on" if self.pinned else "off")
            self.pin_toggled.emit(self.pinned)

    # ------------------------------------------------------------ status line
    def show_status(self, text: str, error: bool = False, ms: int = STATUS_MS) -> None:
        """One line of feedback above the footer; clears itself. (Tray balloons are hidden by
        Focus Assist, so they are never the primary feedback.)"""
        self.status_line.setText(text)
        self.status_line.setVisible(bool(text) and not self.history_mode)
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
        self.show_status(save_report_text(report))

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
            text = tr("popup.save_n", n=pending) if pending > 1 else tr("popup.save")       # "all" of one line is that line
        self.save_all_btn.setText(text)
        self.save_all_btn.setEnabled(usable)
        self.save_all_btn.setToolTip(tr("ov.save_all_tip") if usable else tr("ov.nothing_to_save"))
        self.export_menu.setEnabled(usable)

    def save_all(self) -> Optional[SaveReport]:
        """Save every successful result shown. Idempotent: again -> 'Already saved'."""
        if not self.save_all_btn.isEnabled():
            return None
        report = self._save_results(self._scope_results())
        self.save_all_btn.setText(save_report_text(report))
        self.save_all_btn.setToolTip(report.tooltip)
        if report.failed == 0:
            self.save_all_btn.setStyleSheet(saved_qss(self.theme))       # green "done" state
        self.show_status(save_report_text(report), error=bool(report.failed))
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
        """Save button of a row: same function as the toolbar button, with one result."""
        report = self._save_results([result])
        if report.saved:
            card.mark_saved()
        elif report.skipped:
            card.mark_saved(already=True)
        else:
            card.mark_save_failed(report.tooltip or report.label)
            self.show_status(save_report_text(report), error=True)
        self.update_save_state()

    def save_to_glossary_with_meta(self, result: TranslationResult, note: str, tags: List[str],
                                   card: "ResultCard") -> None:
        """Save from the card's note / tags editor (also annotates an entry that is already saved)."""
        report = self._save_results([result], note=note, tags=tags)
        if report.saved:
            card.mark_saved()
        elif report.skipped:
            card.mark_saved(already=True)
        else:
            card.mark_save_failed(report.tooltip or report.label)
        self.update_save_state()
        self.show_status(save_report_text(report), error=bool(report.failed))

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
            Command("watch", tr("tray.watch"), "watch follow subtitles game chat live"),
            Command("guide", tr("tray.guide"), "guide tutorial steps instructions find button"),
            Command("history", tr("palette.history"), "past translations"),
            Command("packs", tr("tray.packs"), "domain vocabulary install"),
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
            "history": self.show_history,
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
            self.show_status(tr("ov.nothing_to_export"), error=True)
            return
        if kind == "clipboard":
            QApplication.clipboard().setText(exporter.rows_to_tsv(rows))
            self.show_status(tr("ov.copied_rows", n=len(rows)))
            return
        self.export_requested.emit({
            "kind": kind, "rows": rows, "file_name": exporter.scan_file_name(kind),
            "records": exporter.scan_records(scope, self.target_lang, label)})

    # --------------------------------------------------------------- Re-scan
    def update_rescan_state(self) -> None:
        usable = self.has_capture and not self.loading and not self.history_mode and (
            self.capture_rect is not None or self.snapshot_image is not None or bool(self.texts))
        self.rescan_btn.setEnabled(usable)
        self.rescan_menu.setEnabled(usable)
        self.rescan_btn.setText(tr("ov.scanning") if self.loading and self._rescanning else tr("popup.rescan"))
        if not self.has_capture or (self.capture_rect is None and self.snapshot_image is None and not self.texts):
            tip = tr("ov.rescan_none")
        elif self.capture_rect is None and self.snapshot_image is None:
            tip = tr("ov.rescan_text")
        else:
            tip = tr("ov.rescan_smart")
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
            self.show_status(tr("ov.no_snapshot"), error=True)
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
                use, self._rescan_hint = self.snapshot_image, tr("popup.hint_changed")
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
        label = tr("dom.general") if ctx.label == "General" else ctx.label
        self.ctx_pill.setText(label + (f"  \u2022  {tr('ctx.shield')}" if ctx.sensitive else ""))
        self.ctx_pill.setToolTip(f"{self.ctx_pill.text()}\n{tr('ov.domain_tip')}")
        self.ctx_pill.setAccessibleName(f"{tr('ov.domain')}: {self.ctx_pill.text()}")
        for action in self.domain_menu.actions():
            action.setChecked(action.data() == self.domain_override)

    def update_capture(self, image, context: Optional[AppContext], rect=None, profile: Optional[dict] = None,
                       target_lang: Optional[str] = None) -> None:
        """Show a new capture inside this window instead of closing and recreating it (pinned
        windows for new captures; every window for Re-scan / "Select a new area").

        ``profile`` is the captured application's profile. Its engines apply to the new job; the language and the
        compact mode of the open window are kept, like its position and size. ``target_lang``: the user chose another
        language for this capture."""
        if target_lang in LANG_MAP:
            self.target_lang = target_lang
            self._set_combo_text(target_lang)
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
                item.widget().hide()                 # it is deleted later; it must not shine through until then
                item.widget().deleteLater()

    def _hint(self, text: str, error: bool = False) -> QLabel:
        label = QLabel(text)
        label.setObjectName("ErrorHint" if error else "Hint")
        label.setWordWrap(True)
        return label

    # ------------------------------------------------------------ language box
    def _set_combo_text(self, name: str) -> None:
        blocked = self.lang_combo.blockSignals(True)
        self.lang_combo.show_name(display_name(name))
        self.lang_combo.blockSignals(blocked)

    def _commit_language(self, text: str) -> None:
        """Called only for a confirmed choice (pick, Enter or focus-out), never per keystroke."""
        name = self._lang_names.get(text) or find_language(text)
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
        if image is not None:
            self.services.translator.forget_network_failures()       # the user asks again: the network may be back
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
        self.show_loading(tr("popup.recognizing") if image is not None else tr("popup.translating"))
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
            self._rescan_hint = tr("popup.hint_changed")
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
        self.results_ready.emit()

    def _after_rescan(self) -> None:
        if not self._rescanning:
            return
        self._rescanning = False
        lines = len(self.results)
        hint, self._rescan_hint = self._rescan_hint, ""
        if lines and not hint:
            self.show_status(tr("popup.rescanned", n=lines) if lines != 1 else tr("popup.rescanned_one"))
        elif lines:
            self.show_status(hint, ms=STATUS_MS * 2)
        else:
            self.show_status(tr("popup.nothing_found"), error=True)

    def on_failed(self, job_id: int, kind: str, message: str) -> None:
        if job_id != self.job_id:
            return
        self.loading = False
        self._pending_event = None
        self._rescanning, self._rescan_fallback = False, None
        self.update_rescan_state()
        self.update_save_state()
        self.show_status(tr("ov.failed", reason=message[:80]), error=True)
        if self.history_mode:
            return
        self.clear_cards()
        if kind == "tesseract":
            text = tr("ov.no_tesseract")
        else:
            text = tr("ov.went_wrong", reason=message[:160])
        self.lines_layout.addWidget(self._hint(text, error=True))
        self.lines_layout.addStretch()

    # --------------------------------------------------------------- rendering
    def render_results(self) -> None:
        self.clear_cards()
        if not self.results:
            msg = tr("ov.no_text") if self.has_capture else tr("ov.no_capture")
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
                card.activated.connect(self._on_card_activated)
                card.retry_requested.connect(self.retry_failed)
                card.speak_requested.connect(self.on_speak)
                card.edit_translation_requested.connect(self.on_edit_translation)
                card.edit_source_requested.connect(self.on_edit_source)
                card.undo_ocr_requested.connect(self.on_undo_ocr_fix)
                if result.source_text in self._autocorrected:
                    card.mark_autocorrected(self._autocorrected[result.source_text])
                self.lines_layout.addWidget(card)
            self._on_card_activated(None if self.services.config.get("hover_actions") else self._cards()[0])
            self._fit_height()
        self.lines_layout.addStretch()
        self._selection_anchor = None
        self.update_save_state()
        self._schedule_auto_retry()
        self._arm_autohide()
        if self.results:
            stagger_in(self._cards(), self._effects_level())

    def _on_card_activated(self, active: Optional[ResultCard]) -> None:
        """At most one row shows its buttons: the one the mouse or the keyboard focus reached last."""
        for card in self._cards():
            if card.active != (card is active):
                card.set_active(card is active)

    def _fit_height(self) -> None:
        """Make a new window as tall as its rows need (once: later sizes are the user's)."""
        if self._sized_to_content:
            return
        self._sized_to_content = True
        margins = self.lines_layout.contentsMargins()
        width = self.width() - 2 - margins.left() - margins.right()
        cards = self._cards()
        rows = sum(card.heightForWidth(width) for card in cards) + self.lines_layout.spacing() * (len(cards) - 1)
        self.ensurePolished()
        chrome = self.container.layout().minimumSize().height() - self.scroll.minimumSizeHint().height()
        target = min(max(rows + margins.top() + margins.bottom() + chrome, 160), MAX_FIT_HEIGHT)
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
                meta = f"{time_str} \u2022 \u2192 {display_name(lang_str)}"
                badge = item.get("source", "")
                card = ResultCard(raw, trans, pinyin=item.get("pinyin") or pinyin_for_pair(raw, trans),
                                  meta_tag=meta, badge_text=badge, badge_kind=badge_kind_from_text(badge),
                                  context_text=ctx, theme=self.theme,
                                  tts_enabled=self._tts_enabled(),
                                  tts_target_lang=lang_codes(lang_str)["gt"])
                card.speak_requested.connect(self.on_speak)
                card.activated.connect(self._on_card_activated)
                card.set_active(False)
                self.lines_layout.addWidget(card)
                shown += 1
        if shown == 0:
            msg = tr("ov.history_no_match") if keyword else tr("ov.history_empty")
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
        for widget in (self.lang_icon, self.lang_combo, self.action_toolbar):
            widget.setVisible(not self.history_mode)
        for widget in (self.history_btn, self.history_title, self.history_toolbar):
            widget.setVisible(self.history_mode)
        self.act_history.setEnabled(not self.history_mode)
        self.ctx_pill.setVisible(self.has_capture)
        self.status_line.setVisible(bool(self.status_line.text()) and not self.history_mode)
        self.update_save_state()
        self.update_rescan_state()
        if self.history_mode:
            self.render_history()
        else:
            if initial:
                return                                # the first job paints its own loading state
            # Returning from history must neither re-translate nor write history again.
            if self.loading:
                self.show_loading(tr("popup.translating"))
            else:
                self.render_results()
