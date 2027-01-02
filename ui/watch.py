"""Watch mode on the desktop: grab the chosen area on a timer, ask :mod:`core.watch` what to do, show the translation next to it.

One cycle at a time: check the windows -> grab -> check again -> (OCR) -> (translate) -> next tick. The next tick is scheduled only when
the previous cycle is finished, so a slow OCR or network lowers the rate instead of filling a queue with old pictures.
All state lives on the GUI thread; the thread pool only gets an image or a list of lines.
Watched text is not written to the history. Film subtitles (a button on the card) are read by :mod:`core.subtitles` instead.
"""
from __future__ import annotations

import logging
import sys
import time
from collections import Counter
from typing import Callable, List, Optional, Sequence, Tuple, Union

from PyQt5.QtCore import QObject, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QGuiApplication, QPainter, QPen, QRegion
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core import context_detector, subtitles
from core import watch as rules
from core.context_detector import AppContext
from core.engines.base import ErrorKind
from core.hover import CHEAP_ENGINES, LLM_ENGINE, METERED_ENGINES, MinuteCap, restrict
from core.i18n import tr
from core.translator import BLOCKED_PROFILE
from ui import zorder
from ui.controls import RoundCard, icon_button
from ui.jobs import FuncJob, JobSignals
from ui.styles import components_qss, dialog_qss, palette

log = logging.getLogger(__name__)
START_DELAY_MS = 300            # let the selection overlay disappear from the screen first
TEXT_SIZES_PT = (14, 12, 10, 8)
SUBTITLE_SIZES_PT = (20, 17) + TEXT_SIZES_PT          # read from further away, while looking at the film
SUBTITLE_CLEAR_S = 1.5          # the translation stays this long after its subtitle has gone
LIMITED_PAUSE_S = 30.0          # a service that refuses requests is left alone this long
MAX_GRAB_FAILURES = 5            # grabs in a row while no screen shows the area: the monitor is gone
NO_SCREEN_POLL_S = 1.0          # the screen exists but cannot be captured: a permission prompt, a change of resolution
MAX_NO_SCREEN = 120
ERROR_POLL_S = 5.0
NARROW_CARD = 460               # below this width "Film subtitles" and "Change area" are icons only
CORNER_PX, CORNER_WIDTH, CORNER_GAP = 16, 3, 3


def _tuple(rect: QRect) -> rules.Rect:
    return rect.x(), rect.y(), rect.width(), rect.height()


def physical_point(point: Tuple[int, int], origin: Tuple[int, int], dpr: float) -> Tuple[int, int]:
    """Qt's logical screen coordinates -> physical pixels. Qt keeps the origin of every screen in physical pixels and
    scales only the distance from it."""
    return origin[0] + round((point[0] - origin[0]) * dpr), origin[1] + round((point[1] - origin[1]) * dpr)


def windows_in(area: QRect, detect: Callable[[int], AppContext]) -> List[AppContext]:
    """Contexts of the windows at the sample points of ``area`` (``AppContext()`` where no window could be identified), the window
    at most of the points first."""
    screen = QGuiApplication.screenAt(area.center()) or QGuiApplication.primaryScreen()
    origin, dpr = screen.geometry().topLeft(), screen.devicePixelRatio()
    handles = Counter(context_detector.get_window_at_point(*physical_point(p, (origin.x(), origin.y()), dpr))
                      for p in rules.sample_points(_tuple(area)))
    return [detect(h) if h else AppContext() for h, _points in handles.most_common()]


class WatchCorners(QWidget):
    """Four corner marks around the watched area. They are drawn outside it, and the window has no pixels anywhere else, so
    it is neither in the picture that is read nor under the points where :func:`windows_in` looks for other windows."""

    def __init__(self, theme: str, area: QRect):
        super().__init__()
        self._colour = QColor(palette(theme).teal)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                            | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        margin = CORNER_GAP + CORNER_WIDTH
        outer = area.adjusted(-margin, -margin, margin, margin)
        self.setGeometry(outer)
        inside = QRect(margin, margin, area.width(), area.height())
        self.setMask(QRegion(self.rect()).subtracted(QRegion(inside)))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setPen(QPen(self._colour, CORNER_WIDTH))
        half = CORNER_WIDTH // 2
        frame = self.rect().adjusted(half, half, -half, -half)
        arm = min(CORNER_PX, frame.width() // 2, frame.height() // 2)
        for corner, dx, dy in ((frame.topLeft(), 1, 1), (frame.topRight(), -1, 1), (frame.bottomLeft(), 1, -1), (frame.bottomRight(), -1, -1)):
            painter.drawLine(corner.x(), corner.y(), corner.x() + dx * arm, corner.y())
            painter.drawLine(corner.x(), corner.y(), corner.x(), corner.y() + dy * arm)
        painter.end()


class WatchLines(QWidget):
    """The translations on the card. A thin line between two of them shows where the next one starts when one wraps."""

    def __init__(self) -> None:
        super().__init__()
        self.labels: List[QLabel] = []
        self._text = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        self.setText("")

    def text(self) -> str:
        return self._text

    def setText(self, text: str, separate: bool = True) -> None:
        self._text, self.labels = text, []
        box = self.layout()
        while box.count():
            old = box.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        for i, part in enumerate(text.split("\n") if separate else [text]):
            if i:
                line = QFrame(self)
                line.setObjectName("WatchLine")
                line.setFixedHeight(1)
                box.addWidget(line)
            label = QLabel(self)
            label.setObjectName("WatchText")
            label.setTextFormat(Qt.PlainText)               # text from the screen must never be read as HTML
            label.setText(part)
            label.setWordWrap(True)
            box.addWidget(label)
            self.labels.append(label)
        for i in range(box.count()):
            box.itemAt(i).widget().show()                   # a layout ignores a new child of a visible widget until it is shown
        box.addStretch()


class WatchCard(RoundCard):
    """The translation next to the watched area. It never takes the keyboard focus away from the watched application."""

    stop_clicked = pyqtSignal()
    area_clicked = pyqtSignal()
    subtitles_toggled = pyqtSignal(bool)

    def __init__(self, theme: str, film: bool = False):
        super().__init__()
        self.setObjectName("WatchCard")
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(dialog_qss(theme) + components_qss(theme))
        self.setAccessibleName(tr("tray.watch"))
        self.dot = QLabel()
        self.dot.setObjectName("StateDot")
        self.dot.setFixedSize(8, 8)
        self.state = QLabel(tr("watch.on"))
        self.state.setObjectName("WatchState")
        self.state.setWordWrap(True)
        self.area_btn = icon_button("area", theme, tr("watch.change_area"), "CardBtn", tr("watch.change_area"), 26)
        self.area_btn.clicked.connect(lambda _checked=False: self.area_clicked.emit())
        self.stop_btn = icon_button("stop", theme, tr("watch.stop"), "CardBtn", tr("watch.stop"), 26)
        self.stop_btn.clicked.connect(lambda _checked=False: self.stop_clicked.emit())
        self.film_btn = icon_button("subtitles", theme, tr("watch.subtitles_tip"), "CardBtn", tr("watch.subtitles"), 26)
        self.film_btn.setCheckable(True)
        self.film_btn.setChecked(film)
        self.film_btn.toggled.connect(self._film_toggled)
        for btn in (self.film_btn, self.area_btn, self.stop_btn):
            btn.setFocusPolicy(Qt.NoFocus)
        self.text = WatchLines()
        self._foot = foot = QHBoxLayout()
        foot.setSpacing(6)
        foot.addWidget(self.dot)
        foot.addWidget(self.state, stretch=1)
        foot.addWidget(self.film_btn)
        foot.addWidget(self.area_btn)
        foot.addWidget(self.stop_btn)
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 10, 8, 7)
        box.setSpacing(6)
        box.addWidget(self.text, stretch=1)             # what the user came for is on top, the state is a footnote
        box.addLayout(foot)
        self._side, self._room = "below", QRect()

    def _film_toggled(self, on: bool) -> None:
        self._fit()
        self.subtitles_toggled.emit(on)

    def place(self, side: str, room: QRect) -> None:
        self._side, self._room = side, room
        narrow = room.width() < NARROW_CARD
        self.area_btn.setText("" if narrow else tr("watch.change_area"))
        self.film_btn.setText("" if narrow else tr("watch.subtitles"))
        self._fit()

    def set_state(self, text: str) -> None:
        if self.state.text() != text:
            self.state.setText(text)
            self.dot.setProperty("kind", "on" if text == tr("watch.on") else "waiting")
            self.dot.style().unpolish(self.dot)
            self.dot.style().polish(self.dot)
            self._fit()                                 # a longer message may need a second line

    def set_text(self, text: str) -> None:
        if self.text.text() != text:
            self.text.setText(text, separate=not self.film_btn.isChecked())      # the lines of a subtitle are one sentence
            self._fit()

    def _fit(self) -> None:
        """Largest font whose text fits the free room; the edge next to the watched area stays where it is."""
        room = self._room
        if room.isEmpty():
            return
        self.setFixedWidth(room.width())
        for widget in (*self.text.labels, self.state, self.film_btn, self.area_btn, self.stop_btn):
            widget.ensurePolished()                     # sizes before the first show() need the fonts of the style sheet
        for layout in (self.text.layout(), self._foot, self.layout()):
            layout.invalidate()                         # Qt does not do this for children that were never shown
        height = room.height()
        for size in SUBTITLE_SIZES_PT if self.film_btn.isChecked() else TEXT_SIZES_PT:
            self.text.setStyleSheet(f"font-size: {size}pt;")          # a style sheet overrides setFont()
            needed = self.layout().totalHeightForWidth(room.width())
            if needed <= room.height():
                height = needed
                break
        self.setFixedHeight(height)
        self.move(room.x(), room.bottom() + 1 - height if self._side == "above" else room.y())


class WatchController(QObject):
    """Owns the timer, the gates and the card of the one watched area."""

    def __init__(self, extras):
        super().__init__()
        self.extras = extras
        self.active = False
        self.card: Optional[WatchCard] = None
        self.corners: Optional[WatchCorners] = None
        self.area = QRect()
        self.session: Union[rules.WatchSession, subtitles.SubtitleSession] = rules.WatchSession()
        self._limited_until = 0.0                            # no request before: the service refused the last one
        self._limited_text = ""
        self._owner = ""                                     # process of the application being watched
        self._context = AppContext()
        self._run = 0                                        # answers of an earlier watch are recognised by their number
        self._failures = 0
        self._problem = ""                                   # last error; shown until a text was read and translated
        self._setup: Optional[tuple] = None                  # target language and engines of the last translation
        self._cap = MinuteCap(rules.MAX_TRANSLATIONS_PER_MIN)
        self._signals = JobSignals()
        self._signals.done.connect(self._job_done)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------------------------ start / stop
    def start(self, area: QRect) -> bool:
        self.stop()
        screen = QGuiApplication.screenAt(area.center()) or QGuiApplication.primaryScreen()
        place = rules.card_room(_tuple(area), _tuple(screen.availableGeometry()))
        if place is None:
            self.extras.ctl.notify(tr("watch.no_room"))
            return False
        self.area, self.session = QRect(area), self._new_session()
        self._owner, self._context, self._failures, self._problem = "", AppContext(), 0, ""
        self._setup = None
        theme = self.extras.config.get("theme")
        self.corners = WatchCorners(theme, self.area)
        self.corners.show()
        zorder.set_topmost(self.corners, True)
        zorder.exclude_from_capture(self.corners, True)      # outside this area, but perhaps inside the next capture or the guide's
        self.card = WatchCard(theme, bool(self.extras.config.get("watch_subtitles")))
        self.card.stop_clicked.connect(self.stop)
        self.card.area_clicked.connect(lambda: self.extras.ctl.choose_area(self))    # Esc there: this watch goes on
        self.card.subtitles_toggled.connect(self._switch_subtitles)
        self.card.place(place[0], QRect(*place[1]))
        self.card.show()
        zorder.set_topmost(self.card, True)
        zorder.exclude_from_capture(self.card, True)         # its shadow could reach into the area
        self.active = True
        self._timer.start(START_DELAY_MS)
        return True

    def _new_session(self) -> Union[rules.WatchSession, subtitles.SubtitleSession]:
        return subtitles.SubtitleSession() if self.extras.config.get("watch_subtitles") else rules.WatchSession()

    def _switch_subtitles(self, on: bool) -> None:
        """The button on the card. A picture that is being read for the other kind of text is dropped."""
        self.extras.config.update(watch_subtitles=on)
        if self.active:
            self._run += 1
            self.session, self._setup, self._problem = self._new_session(), None, ""
            self._next()

    def stop(self) -> None:
        self._run += 1
        self._timer.stop()
        self.active = False
        for window in (self.card, self.corners):
            if window is not None:
                window.hide()
                window.deleteLater()
        self.card = self.corners = None

    # ------------------------------------------------------------------------------------ what is on the screen
    def _windows(self) -> Tuple[List[AppContext], AppContext]:
        """Contexts of the windows at the sample points of the area, and of the foreground window."""
        return windows_in(self.area, self.extras.detect_context), self.extras.detect_context()

    def _status(self) -> str:
        """May the area be grabbed now? The first window found in it decides which application is watched."""
        if sys.platform != "win32":                          # windows cannot be identified there; the app has no context at all
            return rules.OK
        inside, foreground = self._windows()
        if not self._owner and len({c.process_name for c in inside}) == 1 and not any(c.sensitive for c in inside):
            self._owner = inside[0].process_name
        status = rules.may_grab(self._owner, [rules.SeenWindow(c.process_name, c.sensitive) for c in inside],
                                rules.SeenWindow(foreground.process_name, foreground.sensitive))
        if status == rules.OK:
            self._context = inside[0]
        return status

    # ------------------------------------------------------------------------------------ the cycle
    def _next(self, seconds: float = rules.POLL_S) -> None:
        if self.active:
            self._timer.start(int(seconds * 1000))

    def _paused(self, status: str) -> bool:
        if status == rules.OK:
            return False
        assert self.card is not None
        self.card.set_state(tr("watch.paused_sensitive") if status == rules.PAUSED_SENSITIVE else tr("watch.paused_window"))
        self._next()
        return True

    def _tick(self) -> None:
        self._guarded(self._cycle)

    def _guarded(self, step: Callable[[], None]) -> None:
        """The next tick is scheduled at the end of a cycle, so an unexpected error would stop the watch without a word."""
        try:
            step()
        except Exception as exc:  # noqa: BLE001
            log.warning("watch step failed: %s", type(exc).__name__)              # never the message: it may quote the screen
            if self.card is not None:
                self._problem = tr("watch.failed")
                self.card.set_state(self._problem)
            self._next(ERROR_POLL_S)

    def _cycle(self) -> None:
        from ui.snipper import capture_rect, qimage_to_pil
        if not self.active or self.card is None or self._paused(self._status()):
            return
        started = time.monotonic()
        grabbed = capture_rect(self.area)
        grab_s = time.monotonic() - started
        if self._paused(self._status()):                     # a window opened during the grab: the picture is thrown away
            return
        if grabbed is None:
            self._not_grabbed()
            return
        self._failures = 0
        self.card.set_state(self._problem or tr("watch.on"))
        self._follow_settings()
        image = qimage_to_pil(grabbed)
        if isinstance(self.session, subtitles.SubtitleSession):
            self._follow_film(self.session, image, grab_s)
            return
        if not self.session.should_read(rules.signature(image), time.monotonic()):
            self._next(rules.next_poll(grab_s))
            return
        ocr = self.extras.ocr_for(self._context)
        self._start(f"ocr:{self._run}", lambda: list(ocr.recognize(image).texts))

    def _follow_film(self, session: subtitles.SubtitleSession, image, grab_s: float) -> None:
        """Every grab of a film counts, and taking the letters out of it costs up to 30 ms: off the GUI thread, like the reading."""
        ocr, now = self.extras.ocr_for(self._context), time.monotonic()
        wait = rules.next_poll(grab_s)

        def work() -> Tuple[Optional[List[str]], float]:
            picture = session.feed(image, now)
            return (None if picture is None else subtitles.spoken(ocr.recognize(picture).texts)), wait
        self._start(f"film:{self._run}", work)

    def _film_seen(self, session: subtitles.SubtitleSession, texts: Optional[List[str]], wait: float) -> None:
        assert self.card is not None
        if texts is not None:
            self._text_read(texts)
            return
        if session.empty_since is not None and time.monotonic() - session.empty_since >= SUBTITLE_CLEAR_S:
            self.card.set_text("")
        self._next(wait)

    def _not_grabbed(self) -> None:
        self._failures += 1
        visible = any(s.geometry().intersects(self.area) for s in QGuiApplication.screens())
        if self._failures >= (MAX_NO_SCREEN if visible else MAX_GRAB_FAILURES):
            self.stop()
            self.extras.ctl.notify(tr("watch.lost"))
            return
        if visible and self.card is not None:
            self.card.set_state(tr("watch.paused_screen"))
        self._next(NO_SCREEN_POLL_S if visible else rules.POLL_S)

    def _translation_setup(self) -> Tuple[str, Tuple[str, ...], str]:
        """Target language, engines that may be asked, and which of them are switched on."""
        profile = self.extras.profile_for(self._context)
        own_key = METERED_ENGINES + (LLM_ENGINE,) if self.extras.config.get("watch_allow_keys") else ()
        engines = restrict(CHEAP_ENGINES + own_key, profile.get("engines"))    # paid engines run unattended only if the user said so
        return (profile.get("target_lang") or self.extras.config.get("last_target_lang"), engines,
                self.extras.ctl.services.translator.engine_fingerprint(engines))

    def _follow_settings(self) -> None:
        """The user chose another language or engine: translate again although the text on the screen is the same."""
        if self._setup is not None and self._setup != self._translation_setup():
            self.session, self._setup, self._problem, self._limited_until = self._new_session(), None, "", 0.0

    def _start(self, name: str, work) -> None:
        self.extras.pool.start(FuncJob(name, work, self._signals))

    def _job_done(self, name: str, result) -> None:
        self._guarded(lambda: self._answer(name, result))

    def _answer(self, name: str, result) -> None:
        step, run = name.split(":")
        if int(run) != self._run or self.card is None:
            return                                           # stopped, or another area was chosen meanwhile
        if isinstance(result, Exception):
            log.warning("watch %s failed: %s", step, type(result).__name__)       # never the message: it may quote the screen
            self._fail(tr("watch.failed"))
        elif step == "film":
            if isinstance(self.session, subtitles.SubtitleSession):
                self._film_seen(self.session, *result)
        elif step == "ocr":
            self._text_read(result)
        else:
            self._show(result)

    def _text_read(self, texts: Sequence[str]) -> None:
        verdict = self.session.text_read(texts)
        self._problem = ""
        if verdict == rules.NEW and time.monotonic() < self._limited_until:
            self._fail(self._limited_text)
            return
        if verdict == rules.NEW and not self._cap.try_acquire():
            self._fail(tr("watch.too_fast"))
            return
        if verdict == rules.NEW:
            self._translate([t for t in texts if t.strip()])
            return
        if verdict == rules.BLANK and self.card is not None and isinstance(self.session, rules.WatchSession):
            self.card.set_text("")
        self._next()

    def _translate(self, lines: List[str]) -> None:
        self._setup = self._translation_setup()
        target, engines, _enabled = self._setup
        translator, context = self.extras.ctl.services.translator, self._context
        self._start(f"translate:{self._run}", lambda: translator.translate_texts(lines, target, context, engines=engines))

    def _show(self, results) -> None:
        assert self.card is not None
        failed = [r for r in results if not r.ok and r.error_message]
        self.card.set_text("\n".join(r.translated if r.ok else r.source_text for r in results))
        if failed:
            limited_by_us = failed[0].error_kind == BLOCKED_PROFILE and not self.extras.profile_for(self._context).get("engines")
            if failed[0].error_kind == ErrorKind.RATE_LIMIT.value:
                self._limited_until, self._limited_text = time.monotonic() + LIMITED_PAUSE_S, tr("watch.limited")
            self._fail(tr("watch.no_engine") if limited_by_us else self._limited_text if self._limited_until > time.monotonic()
                       else failed[0].error_message)
        else:
            self._next()

    def _fail(self, message: str) -> None:
        assert self.card is not None
        self.session.failed(time.monotonic())
        self._problem = message
        self.card.set_state(message)
        self._next()
