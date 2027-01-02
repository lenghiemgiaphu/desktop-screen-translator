"""Study window: spaced-repetition review (SM-2), multiple-choice quiz and statistics. Keyboard-only usable.

Review: Space / Enter shows the answer, 1-4 grade it (Again / Hard / Good / Easy). Quiz: 1-4 choose an option,
Enter continues. Tabs: Ctrl+Tab. Esc closes (unless pinned). All scheduling logic lives in core/srs.py and
core/study.py; this module only draws and persists through ``Glossary.update_entry``.
"""
from __future__ import annotations

import inspect
import math
import random
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                             QTabWidget, QVBoxLayout, QWidget)

from core.glossary import Glossary
from core.i18n import tr
from core.languages import lang_codes
from core.srs import StudySession, build_queue, preview_intervals
from core.study import (MODE_LABELS, ReviewLog, StudyCard, cards_from_entries, compute_stats, face_for, make_quiz,
                        studied_today)
from ui.controls import icon_button
from ui.form_kit import Combo, domain_label, dress
from ui.icons import icon
from ui.pinnable import PinnableWindow
from ui.styles import palette
from ui.tts import apply_tts_settings

QUIZ_QUESTIONS = 10
SPEECH_RATES = (0.75, 0.9, 1.0, 1.15, 1.25)


def _accepts_rate(speak: Callable) -> bool:
    """True when ``speak`` takes a ``rate`` keyword (simple stand-ins only take ``(text, lang)``)."""
    try:
        params = inspect.signature(speak).parameters
    except (TypeError, ValueError):
        return False
    return "rate" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


class BarChart(QWidget):
    """Tiny bar chart painted from data (no chart library)."""

    def __init__(self, theme: str, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.values: List[int] = []
        self.labels: List[str] = []
        self.setMinimumHeight(90)
        self.setAccessibleName(tr("sw.chart"))

    def set_data(self, values: List[int], labels: List[str]) -> None:
        self.values, self.labels = list(values), list(labels)
        self.update()

    def paintEvent(self, event) -> None:
        pal = palette(self.theme)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.values)
        if not n:
            p.end()
            return
        top = max(self.values) or 1
        w, h = self.width(), self.height() - 16
        slot = w / n
        p.setPen(Qt.NoPen)
        for i, v in enumerate(self.values):
            bar_h = max(2.0, (h - 6) * v / top) if v else 2.0
            colour = QColor(pal.accent if v else pal.card_border)
            p.setBrush(colour)
            p.drawRoundedRect(QRectF(i * slot + slot * 0.18, h - bar_h, slot * 0.64, bar_h), 3, 3)
        p.setPen(QPen(QColor(pal.text_meta)))
        for i in (0, n // 2, n - 1):
            if i < len(self.labels):
                p.drawText(QRectF(i * slot - 10, h + 1, slot + 20, 14), Qt.AlignCenter, self.labels[i])
        p.end()


class StudyWindow(PinnableWindow, QWidget):
    def __init__(self, glossary: Glossary, config, speech=None, data_dir: Optional[Path] = None,
                 clock: Callable[[], date] = date.today, parent=None):
        super().__init__(parent)
        self.glossary, self.config, self.speech, self.clock = glossary, config, speech, clock
        self.theme = config.get("theme")
        self.log = ReviewLog((data_dir or Path(".")) / "study_log.json" if data_dir else None)
        self.session: Optional[StudySession] = None
        self.infos: Dict[str, Dict[str, str]] = {}
        self._revealed = False
        self._current: Optional[StudyCard] = None
        self._quiz: List = []
        self._quiz_index = 0
        self._quiz_score = 0
        self._answers_since_save = 0
        self.setObjectName("StudyWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle(f"{tr('study.title')} – Contextual UI Screen Translator")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinimizeButtonHint |
                            Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
        dress(self, self.theme)
        self.setMinimumSize(520, 440)
        self.resize(640, 520)
        self._build_ui()
        self.init_pinnable(config, "study_geometry", self.pin_btn, popup=False)
        self.start_session()

    def apply_theme(self, theme: str) -> None:
        self.theme = self.forecast.theme = self.daily.theme = theme
        dress(self, theme)
        self.pin_btn.setIcon(icon("pin", theme))

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.mode_combo = Combo()
        self.mode_combo.setAccessibleName(tr("study.mode"))
        for key in MODE_LABELS:
            self.mode_combo.addItem(tr(f"study.mode_{key}"), key)
        self.mode_combo.setMinimumWidth(190)
        self.mode_combo.setCurrentIndex(max(self.mode_combo.findData(self.config.get("study_mode")), 0))
        self.mode_combo.currentIndexChanged.connect(lambda _i: self._show_card())
        self.star_cb = QCheckBox(tr("mgr.starred"))
        self.star_cb.toggled.connect(lambda _c: self.start_session())
        self.pin_btn = icon_button("pin", self.theme, tr("pin.off"), "PinBtn", height=32)
        self.pin_btn.clicked.connect(lambda: self.set_pinned(not self.pinned))
        top.addWidget(self.mode_combo)
        top.addWidget(self.star_cb)
        top.addStretch()
        top.addWidget(self.pin_btn)
        root.addLayout(top)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_review(), tr("study.title"))
        self.tabs.addTab(self._build_quiz(), tr("study.quiz"))
        self.tabs.addTab(self._build_stats(), tr("study.stats"))
        self.tabs.currentChanged.connect(self._tab_changed)
        root.addWidget(self.tabs, stretch=1)

    def _build_review(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Plain")
        lay = QVBoxLayout(page)
        lay.setSpacing(10)
        self.counts = QLabel("")
        self.counts.setObjectName("Status")
        lay.addWidget(self.counts)
        self.card = QFrame()
        self.card.setObjectName("StudyCard")
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(24, 24, 24, 24)
        self.domain = QLabel("")                         # "Branch" has another meaning in another program
        self.domain.setObjectName("LangChip")
        cl.addWidget(self.domain, alignment=Qt.AlignHCenter)
        self.prompt = QLabel("")
        self.prompt.setObjectName("StudyPrompt")
        self.prompt.setAlignment(Qt.AlignCenter)
        self.prompt.setWordWrap(True)
        self.prompt.setAccessibleName(tr("sw.prompt"))
        self.answer = QLabel("")
        self.answer.setObjectName("StudyAnswer")
        self.answer.setAlignment(Qt.AlignCenter)
        self.answer.setWordWrap(True)
        self.hint = QLabel("")
        self.hint.setObjectName("StudyHint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        self.speak_btn = QPushButton(tr("study.speak"))
        self.speak_btn.setAutoDefault(False)
        self.speak_btn.clicked.connect(lambda: self._speak())
        self.rate_combo = Combo()
        self.rate_combo.setMaximumWidth(84)
        self.rate_combo.setAccessibleName(tr("study.rate"))
        self.rate_combo.setToolTip(tr("study.rate"))
        current = self.config.get("tts_rate")
        rates = list(SPEECH_RATES)
        if not any(math.isclose(current, r) for r in rates):
            rates = sorted(rates + [current])            # keep a hand-edited value instead of replacing it
        for rate in rates:
            self.rate_combo.addItem(f"{rate:g}x", rate)
        self.rate_combo.setCurrentIndex(next(i for i, r in enumerate(rates) if math.isclose(current, r)))
        self.rate_combo.currentIndexChanged.connect(
            lambda _i: self.config.update(tts_rate=self.rate_combo.currentData()))
        speak_row = QHBoxLayout()
        speak_row.addStretch()
        speak_row.addWidget(self.speak_btn)
        speak_row.addWidget(self.rate_combo)
        speak_row.addStretch()
        cl.addStretch()
        for w in (self.prompt, self.answer, self.hint):
            cl.addWidget(w)
        cl.addLayout(speak_row)
        cl.addStretch()
        lay.addWidget(self.card, stretch=1)
        self.empty = QLabel("")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        lay.addWidget(self.empty)
        row = QHBoxLayout()
        self.show_btn = QPushButton(f"{tr('study.show')}  (Space)")
        self.show_btn.setAutoDefault(False)
        self.show_btn.clicked.connect(lambda: self.reveal())
        row.addWidget(self.show_btn)
        self.grade_btns: Dict[str, QPushButton] = {}
        for grade, name in (("again", "GradeAgain"), ("hard", "GradeHard"), ("good", "GradeGood"), ("easy", "GradeEasy")):
            b = QPushButton("")
            b.setObjectName(name)
            b.setAutoDefault(False)
            b.setAccessibleName(tr(f"study.{grade}"))
            b.clicked.connect(lambda _c=False, g=grade: self.grade(g))
            self.grade_btns[grade] = b
            row.addWidget(b)
        lay.addLayout(row)
        self.pace = QLabel(tr("study.same_pace"))
        self.pace.setObjectName("Status")
        self.pace.setAlignment(Qt.AlignCenter)
        self.pace.setWordWrap(True)
        lay.addWidget(self.pace)
        return page

    def _build_quiz(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Plain")
        lay = QVBoxLayout(page)
        self.quiz_status = QLabel("")
        self.quiz_status.setObjectName("Status")
        lay.addWidget(self.quiz_status)
        self.quiz_prompt = QLabel("")
        self.quiz_prompt.setObjectName("StudyPrompt")
        self.quiz_prompt.setAlignment(Qt.AlignCenter)
        self.quiz_prompt.setWordWrap(True)
        lay.addWidget(self.quiz_prompt, stretch=1)
        self.quiz_btns: List[QPushButton] = []
        for i in range(4):
            b = QPushButton("")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, n=i: self.quiz_choose(n))
            self.quiz_btns.append(b)
            lay.addWidget(b)
        self.quiz_next = QPushButton(f"{tr('study.next')}  (Enter)")
        self.quiz_next.setAutoDefault(False)
        self.quiz_next.clicked.connect(lambda: self.quiz_advance())
        lay.addWidget(self.quiz_next)
        self.quiz_restart = QPushButton(tr("study.quiz"))
        self.quiz_restart.setAutoDefault(False)
        self.quiz_restart.clicked.connect(lambda: self.start_quiz())
        lay.addWidget(self.quiz_restart)
        return page

    def _build_stats(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Plain")
        lay = QVBoxLayout(page)
        self.stats_grid = QGridLayout()
        self.stat_labels: Dict[str, QLabel] = {}
        for i, key in enumerate(("cards", "due", "learned", "retention", "streak", "today")):
            name = QLabel("")
            value = QLabel("")
            value.setObjectName("StudyAnswer")
            self.stats_grid.addWidget(name, i // 3 * 2, i % 3)
            self.stats_grid.addWidget(value, i // 3 * 2 + 1, i % 3)
            self.stat_labels[key] = value
            self.stat_labels[key + "_name"] = name
        lay.addLayout(self.stats_grid)
        self.forecast_label = QLabel("")
        self.forecast = BarChart(self.theme)
        self.daily_label = QLabel("")
        self.daily = BarChart(self.theme)
        self.by_context = QLabel("")
        self.by_context.setWordWrap(True)
        for w in (self.forecast_label, self.forecast, self.daily_label, self.daily, self.by_context):
            lay.addWidget(w)
        lay.addStretch()
        return page

    # ------------------------------------------------------------------ data
    def _target(self) -> str:
        return lang_codes(self.config.get("last_target_lang"))["db"]

    def start_session(self) -> None:
        self.log.save() if self.session is not None else None
        entries = self.glossary.list_entries()
        cards, self.infos = cards_from_entries(entries, self._target())
        today = self.clock()
        reviews_done, new_done = studied_today(self.log.rows, today)
        queue = build_queue(cards, today,
                            new_limit=max(0, self.config.get("study_new_per_day") - new_done),
                            review_limit=max(0, self.config.get("study_reviews_per_day") - reviews_done),
                            rng=random.Random(), only_starred=self.star_cb.isChecked())
        self.session = StudySession(queue, clock=self.clock)
        self._show_card()

    def _show_card(self) -> None:
        self._revealed = False
        card = self.session.current() if self.session else None
        self._current = card
        total_due = sum(1 for c in (self.session._queue if self.session else []) if not c.state.is_new)
        total_new = (self.session.remaining if self.session else 0) - total_due
        self.counts.setText(f"{tr('study.due', n=total_due)}  ·  {tr('study.new', n=max(0, total_new))}")
        done = card is None
        self.card.setVisible(not done)
        self.empty.setVisible(done)
        self.show_btn.setVisible(not done)
        for b in (*self.grade_btns.values(), self.pace):
            b.setVisible(False)
        if done:
            self._show_finished()
            return
        info = self.infos[card.entry_id]
        mode = self.mode_combo.currentData()
        face = face_for(info, mode)
        self.domain.setText(domain_label(card.context) if card.context else "")
        self.domain.setVisible(bool(card.context))
        self.prompt.setText(face.prompt or tr("study.listen_prompt"))
        self.answer.setText("")
        self.hint.setText("")
        self._show_speech(bool(face.speak_text) or (self._can_speak() and face.prompt == info["term"]))
        if face.speak_text and mode == "listening":
            self._speak()

    def _can_speak(self) -> bool:
        return self.speech is not None and bool(getattr(self.speech, "available", True))

    def _show_speech(self, visible: bool) -> None:
        self.speak_btn.setVisible(visible)
        self.rate_combo.setVisible(visible)

    def _show_finished(self) -> None:
        s = self.session.summary if self.session else None
        if s and s.reviewed:
            self.empty.setText(f"{tr('study.done_title')}\n" + tr("study.summary", reviewed=s.reviewed,
                               accuracy=round(s.accuracy * 100), minutes=max(1, round(s.seconds / 60))))
        else:
            self.empty.setText(f"{tr('study.nothing')}\n{tr('study.nothing_hint')}")
        self.log.save()

    def reveal(self) -> None:
        if self._current is None or self._revealed:
            return
        self._revealed = True
        info = self.infos[self._current.entry_id]
        face = face_for(info, self.mode_combo.currentData())
        self.answer.setText(face.answer)
        self.hint.setText("\n".join(t for t in (face.hint, info["example"]) if t))
        self._show_speech(bool(face.speak_text) or self._can_speak())     # before this, the sound could give the answer away
        self.show_btn.setVisible(False)
        preview = preview_intervals(self._current.state, self.clock())
        self.pace.setVisible(preview["hard"] == preview["good"] == preview["easy"])
        for i, (grade, b) in enumerate(self.grade_btns.items(), 1):
            days = preview[grade]
            when = tr("study.in_session") if grade == "again" else tr("study.in_day") if days == 1 else tr("study.in_days", n=days)
            b.setText(f"{tr(f'study.{grade}')} ({i})\n{when}")
            b.setVisible(True)

    def grade(self, grade: str) -> None:
        if not self._revealed or self._current is None or self.session is None:
            return
        card = self._current
        was_new = card.state.is_new
        new_state = self.session.answer(grade)
        today = self.clock()
        try:
            self.glossary.update_entry(card.entry_id, **new_state.to_fields(today))
        except (OSError, ValueError) as exc:
            self.counts.setText(str(exc))
        self.log.add(today, card.entry_id, grade, card.context, new=was_new)
        self._answers_since_save += 1
        if self._answers_since_save >= 10:
            self.log.save()
            self._answers_since_save = 0
        self._show_card()

    def _speak(self) -> None:
        if self.speech is None or self._current is None:
            return
        face = face_for(self.infos[self._current.entry_id], self.mode_combo.currentData())
        text = face.speak_text or self.infos[self._current.entry_id]["term"]
        lang = face.speak_lang or self.infos[self._current.entry_id]["src"]
        apply_tts_settings(self.speech, self.config)
        if _accepts_rate(self.speech.speak):
            self.speech.speak(text, lang, rate=self.rate_combo.currentData())
        else:
            self.speech.speak(text, lang)

    # ------------------------------------------------------------------ quiz
    def start_quiz(self) -> None:
        self._quiz = make_quiz(self.glossary.list_entries(), self._target(), QUIZ_QUESTIONS, rng=random.Random())
        self._quiz_index = self._quiz_score = 0
        self._quiz_show()

    def _quiz_show(self) -> None:
        total = len(self._quiz)
        if not total:
            self.quiz_prompt.setText(f"{tr('study.nothing')}\n{tr('study.nothing_hint')}")
            for b in self.quiz_btns:
                b.setVisible(False)
            self.quiz_next.setVisible(False)
            self.quiz_status.setText("")
            return
        if self._quiz_index >= total:
            self.quiz_prompt.setText(tr("study.score", ok=self._quiz_score, total=total))
            for b in self.quiz_btns:
                b.setVisible(False)
            self.quiz_next.setVisible(False)
            self.quiz_status.setText("")
            return
        q = self._quiz[self._quiz_index]
        self.quiz_status.setText(f"{self._quiz_index + 1} / {total}")
        self.quiz_prompt.setText(q.prompt)
        self.quiz_next.setVisible(False)
        for i, b in enumerate(self.quiz_btns):
            b.setVisible(i < len(q.options))
            b.setEnabled(True)
            b.setText(f"{i + 1}.  {q.options[i]}" if i < len(q.options) else "")
            b.setProperty("result", "")
            b.setObjectName("")

    def quiz_choose(self, n: int) -> None:
        if not self._quiz or self._quiz_index >= len(self._quiz) or self.quiz_next.isVisible():
            return
        q = self._quiz[self._quiz_index]
        if n >= len(q.options):
            return
        if n == q.correct_index:
            self._quiz_score += 1
        for i, b in enumerate(self.quiz_btns[:len(q.options)]):
            b.setEnabled(False)
            if i == q.correct_index:
                b.setObjectName("GradeGood")
            elif i == n:
                b.setObjectName("GradeAgain")
            b.setStyleSheet(b.styleSheet())                       # re-polish with the new object name
        self.quiz_next.setVisible(True)

    def quiz_advance(self) -> None:
        if self.quiz_next.isVisible():
            self._quiz_index += 1
            self._quiz_show()

    # ------------------------------------------------------------------ stats
    def refresh_stats(self) -> None:
        stats = compute_stats(self.glossary.list_entries(), self.log.rows, self.clock(), self._target())
        names = {"cards": tr("mgr.entries", shown=stats.total_cards, total=stats.total_cards),
                 "due": tr("study.due", n=stats.due_today), "learned": tr("study.title"),
                 "retention": tr("study.retention"), "streak": tr("study.streak", n=stats.streak),
                 "today": tr("study.new", n=stats.new_cards)}
        values = {"cards": str(stats.total_cards), "due": str(stats.due_today), "learned": f"{stats.learned} / {stats.mature}",
                  "retention": "–" if stats.retention_30d is None else f"{round(stats.retention_30d * 100)}%",
                  "streak": str(stats.streak), "today": str(stats.studied_today)}
        for key in values:
            self.stat_labels[key].setText(values[key])
            self.stat_labels[key + "_name"].setText(names[key])
        self.forecast_label.setText(tr("study.due", n=sum(stats.forecast)) + " · 14 d")
        self.forecast.set_data(stats.forecast, [str(i) for i in range(14)])
        self.daily_label.setText(tr("study.stats"))
        self.daily.set_data([n for _d, n in stats.daily], [d[5:] for d, _n in stats.daily])
        self.by_context.setText("   ".join(f"{c}: {int(v['reviews'])} · {round(v['retention'] * 100)}%"
                                           for c, v in sorted(stats.by_context.items())))

    def _tab_changed(self, index: int) -> None:
        if index == 1 and not self._quiz:
            self.start_quiz()
        elif index == 2:
            self.refresh_stats()

    # ------------------------------------------------------------------ keys / lifecycle
    def keyPressEvent(self, event) -> None:
        key, tab = event.key(), self.tabs.currentIndex()
        if tab == 0:
            if key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and not self._revealed:
                self.reveal()
                return
            if self._revealed and Qt.Key_1 <= key <= Qt.Key_4:
                self.grade(("again", "hard", "good", "easy")[key - Qt.Key_1])
                return
        elif tab == 1:
            if Qt.Key_1 <= key <= Qt.Key_4:
                self.quiz_choose(key - Qt.Key_1)
                return
            if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                self.quiz_advance()
                return
        if key == Qt.Key_Escape and not self.pinned:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        try:
            self.log.save()
        except OSError:
            pass
        super().closeEvent(event)
