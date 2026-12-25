"""On-screen guide: paste the steps of a tutorial, and the control that each step names is framed on the screen.

One look: hide our own windows -> check the windows in the area -> grab -> (OCR + translate the label) -> frame the answer.
A look starts only when the user asks for it (a new step or *Look again*). The recognised screen text stays on this computer;
only the label from the pasted instructions is translated. Matching and its limits live in :mod:`core.guide`.
"""
from __future__ import annotations

import contextlib
import logging
import sys
from typing import List, Optional, Tuple

from PyQt5.QtCore import QObject, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                             QVBoxLayout, QWidget)

from core import guide as rules
from core.context_detector import AppContext
from core.i18n import tr
from core.languages import LANG_MAP, OCR_PACKS
from core.lens_layout import map_box_to_screen
from ui import zorder
from ui.controls import RoundCard, icon_button
from ui.jobs import FuncJob, JobSignals
from ui.styles import all_qss, components_qss, dialog_qss, palette
from ui.watch import windows_in

log = logging.getLogger(__name__)
HIDE_DELAY_MS = 150             # let our own windows disappear from the screen before it is grabbed
CARD_WIDTH = 340
FRAME_MARGIN = 5
MAX_DOTS = 12                   # one dot per step; for a longer tutorial the words "Step 3 of 20" are enough
OVERLAY_FLAGS = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus


class GuideDialog(QDialog):
    """Asks for the instructions and the language of the program. The text is kept in memory only."""

    accepted_steps = pyqtSignal(list, str)          # steps, language name

    def __init__(self, theme: str, language: str, suggestions: bool = False):
        super().__init__()
        self.setWindowTitle(tr("guide.title"))
        self.setStyleSheet(all_qss(theme))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(480)
        intro = QLabel(tr("guide.intro"))
        intro.setWordWrap(True)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName(tr("guide.title"))
        self.text.setPlaceholderText(tr("guide.example"))
        self.language = QComboBox()
        self.language.addItems(list(LANG_MAP))
        self.language.setCurrentText(language)
        self.language.setAccessibleName(tr("guide.language"))
        self.suggestions = QCheckBox(tr("guide.suggest"))
        self.suggestions.setChecked(suggestions)
        self.problem = QLabel("")
        self.problem.setObjectName("Status")
        choose = QPushButton(tr("guide.choose"))
        choose.clicked.connect(lambda _checked=False: self.submit())
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("guide.language")))
        row.addWidget(self.language, stretch=1)
        box = QVBoxLayout(self)
        box.addWidget(intro)
        box.addWidget(self.text, stretch=1)
        box.addWidget(self.problem)
        box.addLayout(row)
        box.addWidget(self.suggestions)
        box.addWidget(choose, alignment=Qt.AlignRight)

    def submit(self) -> None:
        steps = rules.parse_steps(self.text.toPlainText())
        self.problem.setText("" if steps else tr("guide.no_steps"))
        if steps:
            self.hide()
            self.accepted_steps.emit(steps, self.language.currentText())


class GuideFrames(QWidget):
    """Frames around the places found. Mouse clicks go through it to the program."""

    def __init__(self, theme: str):
        super().__init__()
        self.boxes: List[QRect] = []
        self.sure = True
        self._colour = QColor(palette(theme).accent)
        self.setWindowFlags(OVERLAY_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAccessibleName(tr("guide.title"))

    def show_boxes(self, boxes: List[QRect], area: QRect, sure: bool = True) -> None:
        self.boxes, self.sure = boxes, sure
        self.setGeometry(area.adjusted(-FRAME_MARGIN * 2, -FRAME_MARGIN * 2, FRAME_MARGIN * 2, FRAME_MARGIN * 2))
        self.show()
        zorder.set_topmost(self, True)
        zorder.exclude_from_capture(self, True)              # its numbers must not be read by watch mode or by the next capture
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont(QApplication.font())
        font.setBold(True)
        painter.setFont(font)
        for number, box in enumerate(self.boxes, start=1):
            frame = box.translated(-self.geometry().topLeft()).adjusted(-FRAME_MARGIN, -FRAME_MARGIN, FRAME_MARGIN, FRAME_MARGIN)
            for colour, width in ((QColor("white"), 6), (self._colour, 3)):          # the white rim keeps it visible on any colour
                painter.setPen(QPen(colour, width, Qt.SolidLine if self.sure else Qt.DashLine))      # dashed: a suggestion only
                painter.drawRoundedRect(frame, 6, 6)
            if len(self.boxes) > 1 or not self.sure:                          # several places fit: numbers instead of a claim
                badge = QRect(max(0, frame.left() - 20), frame.top(), 18, 18)   # beside the label, not on it
                painter.fillRect(badge, QColor("white"))
                painter.setPen(QColor("black"))
                painter.drawText(badge, Qt.AlignCenter, str(number))
        painter.end()


class GuideCard(RoundCard):
    """The current step and the buttons. It never takes the keyboard focus away from the program."""

    def __init__(self, theme: str):
        super().__init__()
        self.setObjectName("GuideCard")
        self.setWindowFlags(OVERLAY_FLAGS)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(dialog_qss(theme) + components_qss(theme))
        self.setAccessibleName(tr("guide.title"))
        self.count, self.text, self.state = QLabel(""), QLabel(""), QLabel("")
        for label, name in ((self.count, "GuideState"), (self.text, "GuideText"), (self.state, "GuideState")):
            label.setObjectName(name)
            label.setTextFormat(Qt.PlainText)                # pasted text and screen text must never be read as HTML
            label.setWordWrap(True)
        self.back, self.again, self.next = (QPushButton(tr(f"guide.{k}")) for k in ("back", "again", "next"))
        self.stop = icon_button("close", theme, tr("guide.stop"), "CardBtn", height=24)
        self._dots: List[QLabel] = []
        self._dot_row = QHBoxLayout()
        self._dot_row.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addLayout(self._dot_row)
        head.addWidget(self.count, stretch=1)
        head.addWidget(self.stop)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        for button, name in ((self.back, "CardBtn"), (self.again, "CardBtn"), (self.next, "GuideNext")):
            button.setObjectName(name)
            button.setFixedHeight(28)
            button.setCursor(Qt.PointingHandCursor)
        for button in (self.back, self.again, self.next, self.stop):
            button.setFocusPolicy(Qt.NoFocus)
        buttons.addWidget(self.back)
        buttons.addWidget(self.again)
        buttons.addStretch(1)
        buttons.addWidget(self.next)                         # the usual next move stays at the same place in every step
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 8, 10, 10)
        box.setSpacing(6)
        box.addLayout(head)
        box.addWidget(self.text)
        box.addWidget(self.state)
        box.addLayout(buttons)

    def set_step(self, index: int, total: int) -> None:
        """Step ``index`` (from 0) of ``total``: the words, and a row of dots filled up to this step."""
        self.count.setText(tr("guide.step", n=index + 1, total=total))
        while len(self._dots) < total <= MAX_DOTS:
            dot = QLabel()
            dot.setObjectName("StepDot")
            dot.setFixedSize(7, 7)
            self._dots.append(dot)
            self._dot_row.addWidget(dot)
        for number, dot in enumerate(self._dots):
            dot.setProperty("done", number <= index)
            dot.style().unpolish(dot)
            dot.style().polish(dot)

    def place(self, screen: QRect, boxes: List[QRect]) -> None:
        """Fit the height to the text and move to a corner where the card hides none of the ``boxes``."""
        self.setFixedWidth(max(CARD_WIDTH, self.layout().minimumSize().width()))
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))
        self.move(*rules.card_corner((self.width(), self.height()), screen.getRect(), [b.getRect() for b in boxes]))


class GuideController(QObject):
    """Owns the steps, the frames and the card of the one running guide."""

    def __init__(self, extras):
        super().__init__()
        self.extras = extras
        self.active = False
        self.dialog: Optional[GuideDialog] = None
        self.card: Optional[GuideCard] = None
        self.frames: Optional[GuideFrames] = None
        self.area, self._screen, self._dpr = QRect(), QRect(), 1.0
        self.steps: List[rules.Step] = []
        self.index = 0
        self._language = ""
        self._chosen: Tuple[List[rules.Step], str] = ([], "")   # steps and language that still wait for their area
        self._run = 0                                        # answers for an earlier step or guide are recognised by their number
        self._retry = False
        self._signals = JobSignals()
        self._signals.done.connect(self._job_done)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._grab)

    # ------------------------------------------------------------------------------------ start / stop
    def ask(self) -> None:
        text = self.dialog.text.toPlainText() if self.dialog is not None else ""
        self._close_dialog()
        self.dialog = GuideDialog(self.extras.config.get("theme"), self.extras.config.get("last_target_lang"), self.extras.config.get("guide_suggestions"))
        self.dialog.text.setPlainText(text)                  # the steps of the last guide, until the app closes
        self.dialog.accepted_steps.connect(self._steps_given)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _close_dialog(self) -> None:
        if self.dialog is not None:
            self.dialog.hide()
            self.dialog.deleteLater()
            self.dialog = None

    def _steps_given(self, steps: List[rules.Step], language: str) -> None:
        self._chosen = steps, language                       # a running guide goes on with its own steps if the user presses Esc now
        if self.dialog is not None and self.dialog.suggestions.isChecked() != self.extras.config.get("guide_suggestions"):
            self.extras.config.update(guide_suggestions=self.dialog.suggestions.isChecked())
        self.extras.ctl.choose_area(self)

    def start(self, area: QRect) -> None:
        """Called with the area that the user chose for the program."""
        self.stop()
        self.steps, self._language = self._chosen
        screen = QGuiApplication.screenAt(area.center()) or QGuiApplication.primaryScreen()
        self.area = area.intersected(screen.geometry())      # the same part that capture_rect() returns
        self._screen, self._dpr = screen.availableGeometry(), float(screen.devicePixelRatio())
        theme = self.extras.config.get("theme")
        self.card, self.frames = GuideCard(theme), GuideFrames(theme)
        self.card.back.clicked.connect(lambda _checked=False: self.go(self.index - 1))
        self.card.next.clicked.connect(lambda _checked=False: self.go(self.index + 1))
        self.card.again.clicked.connect(lambda _checked=False: self.look(retry=True))
        self.card.stop.clicked.connect(lambda _checked=False: self.stop())
        self.active = True
        self.go(0)

    def stop(self) -> None:
        self._run += 1
        self._timer.stop()
        self.active = False
        for window in (self.card, self.frames):
            if window is not None:
                window.hide()
                window.deleteLater()
        self.card = self.frames = None

    # ------------------------------------------------------------------------------------ one step
    def go(self, index: int) -> None:
        if self.card is None or not 0 <= index < len(self.steps):
            return
        self.index = index
        step = self.steps[index]
        self.card.set_step(index, len(self.steps))
        self.card.text.setText(step.text)
        self.card.back.setEnabled(index > 0)
        self.card.next.setEnabled(index + 1 < len(self.steps))
        self.card.again.setEnabled(bool(step.label))
        if step.label:
            self.look()
        else:
            self._run += 1                                   # an answer for the step before must not appear here
            self._timer.stop()
            self._show(tr("guide.no_label"))

    def look(self, retry: bool = False) -> None:
        if self.card is None or self.frames is None:
            return
        self._run += 1
        self._retry = retry
        self.card.hide()                                     # the card quotes the label: it must not find itself
        self.frames.hide()
        self._timer.start(HIDE_DELAY_MS)

    def _show(self, state: str, boxes: Tuple[QRect, ...] = (), sure: bool = True) -> None:
        assert self.card is not None and self.frames is not None
        if boxes:
            self.frames.show_boxes(list(boxes), self.area, sure)
        else:
            self.frames.hide()
        self.card.state.setText(state)
        self.card.place(self._screen, list(boxes))
        self.card.show()
        zorder.set_topmost(self.card, True)
        zorder.exclude_from_capture(self.card, True)

    def _failed(self, error: Exception) -> None:
        log.warning("guide failed: %s", type(error).__name__)                      # never the message: it may quote the screen
        self._run += 1                                       # an answer that is still on its way must not replace the notice
        self._show(tr("guide.failed"))

    def _grab(self) -> None:
        """The card is hidden now, so whatever goes wrong it must come back: it holds the only *Stop* button on the screen."""
        try:
            self._read_screen()
        except Exception as error:
            self._failed(error)

    def _read_screen(self) -> None:
        from ui.snipper import capture_rect, qimage_to_pil
        windows = windows_in(self.area, self.extras.detect_context) if sys.platform == "win32" else [self.extras.detect_context()]
        if any(w.sensitive for w in windows):
            self._show(tr("guide.sensitive"))
            return
        popup = self.extras.ctl.overlay                      # a pinned popup shows labels and translations: never point at it
        with zorder.left_out_of_capture(popup) if popup is not None and popup.isVisible() else contextlib.nullcontext():
            grabbed = capture_rect(self.area)
        if grabbed is None:
            self._show(tr("guide.failed"))
            return
        known = [w for w in windows if w.process_name]       # the others are our own cards, or cannot be identified
        image, context = qimage_to_pil(grabbed), (known or windows)[0]
        label, language, retry = self.steps[self.index].label, self._language, self._retry
        ocr, translator = self.extras.ocr_for(context), self.extras.ctl.services.translator
        engines, suggestions = self._allowed_engines(known), self.extras.config.get("guide_suggestions")

        def work():
            translation = translator.translate_texts([label], language, context, use_failure_cache=not retry, engines=engines)[0]
            forms = [label] + ([translation.translated] if translation.ok else [])
            seen = rules.candidates(ocr.recognize(image))
            answer = rules.find(forms, seen)
            return answer, rules.suggest(forms, seen) if suggestions and answer.status == rules.MISSING else (), translation, ocr
        self._show(tr("guide.looking", label=label))
        self.extras.pool.start(FuncJob(f"guide:{self._run}", work, self._signals))

    def _allowed_engines(self, windows: List[AppContext]) -> Optional[Tuple[str, ...]]:
        """The engines that the profiles of all ``windows`` allow; ``None`` = no profile sets a limit."""
        limits = [limit for limit in (self.extras.profile_for(w).get("engines") for w in windows) if limit]
        return tuple(e for e in limits[0] if all(e in limit for limit in limits)) if limits else None

    def _job_done(self, name: str, result) -> None:
        if name != f"guide:{self._run}" or self.card is None:
            return                                           # stopped, or another step was chosen meanwhile
        try:
            if isinstance(result, Exception):
                raise result
            self._show_answer(result)
        except Exception as error:
            self._failed(error)

    def _show_answer(self, result) -> None:
        answer, similar, translation, ocr = result
        label = self.steps[self.index].label
        shown = f"{label} / {translation.translated}" if translation.ok and translation.translated != label else label
        origin = self.area.x(), self.area.y()
        boxes = tuple(QRect(*map_box_to_screen(hit.candidate.box, origin, self._dpr)) for hit in answer.hits or similar)
        if answer.status == rules.FOUND:
            self._show(tr("guide.found", seen=answer.hits[0].candidate.text), boxes)
        elif answer.status == rules.AMBIGUOUS:
            self._show(tr("guide.ambiguous", n=len(boxes), label=shown), boxes)
        elif not translation.ok and translation.error_message:                    # not found, perhaps only for want of a translation
            self._show(translation.error_message)
        elif not self._can_read(ocr):
            self._show(tr("guide.no_pack", label=shown, language=self._language, pack=OCR_PACKS[self._language]))
        elif similar:
            self._show(tr("guide.suggested", n=len(boxes), label=shown), boxes, sure=False)
        else:
            self._show(tr("guide.missing", label=shown))

    def _can_read(self, ocr) -> bool:
        """Without the pack of the program's language Tesseract drops its accents or letters, and hardly any label is found."""
        return getattr(ocr, "last_backend", "tesseract") != "tesseract" or OCR_PACKS[self._language] in getattr(ocr, "lang", "").split("+")
