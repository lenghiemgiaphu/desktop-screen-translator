"""study/session_window.py: one whole session through the real buttons, offscreen, with an invented person."""
import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "study"))

import session as ss  # noqa: E402
import session_window as sw  # noqa: E402

SETTINGS = {"participants": 4, "schedule_seed": 1, "closing_date": "2000-02-01", "app_version": "0.0", "ethics": "none needed",
            "program_versions": {}, "answer_key_checked": True, "deviations": []}


class FakeTranslator:
    command = ["fake"]

    def __init__(self):
        self.on, self.forgotten = False, 0

    def start(self):
        self.on = True

    def stop(self):
        self.on = False
        return True

    def forget(self):
        self.forgotten += 1


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    study = ss.Study(tmp_path, SETTINGS, "synthetic", today=lambda: dt.date(2000, 1, 1))
    clock = {"now": 0.0}
    w = sw.SessionWindow(study, FakeTranslator(), clock=lambda: clock["now"])
    qtbot.addWidget(w)
    w.fake_clock, w.warnings = clock, []
    monkeypatch.setattr(w, "warn", w.warnings.append)
    monkeypatch.setattr(w, "confirm", lambda question: True)
    return w


def fill_start(w, mode="typed"):
    for check in w.checks:
        check.setChecked(True)
    w.group.setText("g01")
    w.usual.setText("dictionary")
    for box, value in ((w.age, "18-29"), (w.use, "daily"), (w.mode, mode)):
        box.setCurrentIndex(box.findData(value))
    w.start_button.click()


def run_countdown(w):
    w.start_button.click()
    assert w.session.current["state"] == "waiting"                     # the time does not run yet
    for _ in range(sw.COUNTDOWN_S):
        w.count()
    assert w.session.current["state"] == "running" and not w.countdown.isActive()


def do_card(w, seconds=12.0, answer="mot dong"):
    run_countdown(w)
    w.answer.setPlainText(answer)
    w.fake_clock["now"] += seconds
    w.done_button.click()
    w.known.button(0).setChecked(True)
    w.next_button.click()


def test_a_whole_session(window):
    fill_start(window)
    assert window.translator.on                                        # for the demonstration
    window.show_next()
    for _ in range(12):
        assert window.translator.on == (window.session.current["condition"] == "tool")
        do_card(window)
    for group in window.sus:
        group.button(4).setChecked(True)
    session = window.session
    window.next_button.click()
    window.next_button.click()
    assert session.record["status"] == "finished"
    assert [c["time_s"] for c in session.record["cards"]] == [12.0] * 12
    assert session.record["sus"] == [4] * 10
    assert window.session is None and not window.translator.on and window.translator.forgotten == 2
    assert window.study.next_id() == "p02" and window.warnings == []


def test_start_needs_every_condition(window):
    window.start_button.click()
    assert window.session is None and window.warnings


def test_questions_cannot_be_skipped(window):
    fill_start(window)
    window.show_next()
    run_countdown(window)
    window.done_button.click()
    window.next_button.click()                                         # "known before" is still open
    assert len(window.warnings) == 1 and window.session.current["state"] == "stopped"
    window.show_sus()
    window.next_button.click()
    assert len(window.warnings) == 2 and window.session.record["sus"] is None


def test_paper_answers_are_copied_after_the_time_has_stopped(window):
    fill_start(window, mode="paper")
    window.show_next()
    run_countdown(window)
    window.fake_clock["now"] += 500
    window.stop_card()                                                 # what the timer calls at 180 seconds
    window.paper.setText("tu giay")
    window.known.button(1).setChecked(True)
    window.next_button.click()
    card = window.session.record["cards"][0]
    assert (card["answer"], card["time_s"], card["timed_out"], card["known_before"]) == ("tu giay", 180.0, True, 1)


def test_the_countdown_can_be_cancelled(window):
    fill_start(window)
    window.show_next()
    window.start_button.click()
    window.cancel_countdown()
    assert not window.countdown.isActive() and window.session.current["state"] == "waiting"


def test_an_open_session_is_continued(window, qtbot):
    fill_start(window)
    window.show_next()
    do_card(window)
    again = sw.SessionWindow(window.study, FakeTranslator())
    qtbot.addWidget(again)
    assert again.session.current["order"] == 2
    again.session = None                                               # so that closing does not ask


def test_withdrawing_deletes_the_file(window):
    fill_start(window)
    path = window.session.path
    window.show_end()
    window.withdraw()
    assert not path.exists() and window.study.left_out()["withdrew"] == 1


def test_the_translator_gets_an_empty_profile_and_is_closed(tmp_path, qtbot):
    code = "import os, sys, time; open(os.path.join(os.environ['CUT_DATA_DIR'], 'seen'), 'w').close(); time.sleep(0.5)"
    app = sw.Translator([sys.executable, "-c", code], tmp_path / "profile")
    app.start()
    assert app.running()
    assert app.stop(wait_s=20)
    assert (tmp_path / "profile" / "seen").exists() and (tmp_path / "profile" / "config.json").exists()
    app.forget()
    assert not (tmp_path / "profile").exists()


def test_the_profile_uses_real_settings_and_there_are_ten_statements():
    import config
    clean = config.sanitize(dict(sw.PROFILE))
    assert {k: clean[k] for k in sw.PROFILE if k != "translation_engines"} == {k: v for k, v in sw.PROFILE.items() if k != "translation_engines"}
    assert [e["id"] for e in clean["translation_engines"] if e["enabled"]] == ["google", "mymemory"]
    assert clean["last_target_lang"] == "Vietnamese"
    assert len(sw.sus_statements()) == 10
