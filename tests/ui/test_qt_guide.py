"""On-screen guide on an offscreen desktop: the real controller, frames and card, with an invented screen."""
from types import SimpleNamespace

import pytest
from PIL import Image
from PyQt5.QtCore import QRect, Qt

from core.context_detector import AppContext
from core.i18n import tr
from core.ocr_engine import OcrBlock, OcrLine, OcrResult, OcrWord
from ui import guide as ui_guide

AREA = QRect(100, 100, 400, 200)


@pytest.fixture
def desk(qtbot, services, config, monkeypatch):
    desk = SimpleNamespace(seen=["VI:Layer", "Other"], windows=[AppContext("paint.exe", "Paint")], grabs=0, jobs=None, chosen=[])

    def recognize(_image):
        lines = [OcrLine([OcrWord(text, 10, 40 * i, 60, 12, 95.0)]) for i, text in enumerate(desk.seen)]
        return OcrResult(blocks=[OcrBlock(line.text, [line], "item") for line in lines])

    def grab(_rect):
        desk.grabs += 1
        assert not desk.guide.card.isVisible() and not desk.guide.frames.isVisible()     # it must never read itself
        return Image.new("RGB", (400, 200), "white")
    ocr = desk.ocr = SimpleNamespace(recognize=recognize, lang="eng+vie")
    extras = SimpleNamespace(
        config=config, pool=SimpleNamespace(start=lambda job: job.run() if desk.jobs is None else desk.jobs.append(job)),
        ctl=SimpleNamespace(services=services, choose_area=desk.chosen.append, overlay=None), detect_context=lambda _h=0: desk.windows[0],
        ocr_for=lambda _c: ocr, profile_for=lambda _c: {})
    monkeypatch.setattr("ui.snipper.capture_rect", grab)
    monkeypatch.setattr("ui.snipper.qimage_to_pil", lambda image: image)
    monkeypatch.setattr(ui_guide, "windows_in", lambda _area, _detect: desk.windows)
    desk.guide = ui_guide.GuideController(extras)

    def look():
        desk.guide._timer.stop()                                          # the test is the timer
        desk.guide._grab()

    def begin(text):
        desk.guide.ask()
        desk.guide.dialog.text.setPlainText(text)
        desk.guide.dialog.submit()
        if desk.chosen:
            desk.chosen.pop().start(AREA)
    desk.look, desk.begin = look, begin
    yield desk
    desk.guide.stop()
    desk.guide._close_dialog()


def state(desk):
    return desk.guide.card.state.text()


def test_the_translated_control_is_framed(desk, backend):
    desk.begin("Click Layer")
    desk.look()
    assert state(desk) == tr("guide.found", seen="VI:Layer")
    assert desk.guide.frames.isVisible() and desk.guide.card.isVisible()
    box = desk.guide.frames.boxes[0]
    assert (box.x(), box.y()) == (110, 100)
    assert not desk.guide.card.geometry().intersects(box)
    assert [c[0] for c in backend.calls] == ["Layer"]                     # nothing read from the screen was sent


def test_missing_then_found_after_the_menu_was_opened(desk, qtbot):
    desk.begin("Click Merge")
    desk.look()
    assert "Merge" in state(desk) and not desk.guide.frames.isVisible()
    desk.seen = ["VI:Merge"]
    qtbot.mouseClick(desk.guide.card.again, Qt.LeftButton)
    desk.look()
    assert state(desk) == tr("guide.found", seen="VI:Merge")


def test_a_missing_language_pack_is_named(desk):
    desk.ocr.lang = "eng"
    desk.begin("Click Merge")
    desk.look()
    assert "vie" in state(desk).split("(")[-1]


def test_two_places_are_shown_as_a_question(desk):
    desk.seen = ["VI:Layer", "VI:Layer"]
    desk.begin("Click Layer")
    desk.look()
    assert len(desk.guide.frames.boxes) == 2
    assert state(desk).startswith("2 ")
    desk.guide.frames.grab()                                              # paints the numbers


def test_steps_and_an_old_answer(desk, qtbot):
    desk.jobs = []
    desk.begin("Click Layer\nWait until it is done.")
    desk.look()
    qtbot.mouseClick(desk.guide.card.next, Qt.LeftButton)
    desk.jobs.pop().run()                                                 # the answer for step 1 arrives during step 2
    assert state(desk) == tr("guide.no_label") and not desk.guide.frames.isVisible()
    assert not desk.guide.card.next.isEnabled() and not desk.guide.card.again.isEnabled()


def test_a_sensitive_window_is_not_read(desk, backend):
    desk.windows = [AppContext("paint.exe", "Paint"), AppContext("vault.exe", "Vault", sensitive=True)]
    desk.guide.extras.detect_context = lambda _h=0: desk.windows[1]
    desk.begin("Click Layer")
    desk.look()
    assert (state(desk), desk.grabs, backend.calls) == (tr("guide.sensitive"), 0, [])


def test_no_steps_no_area(desk):
    desk.begin("  ")
    assert desk.guide.dialog.problem.text() == tr("guide.no_steps")
    assert not desk.guide.active


def test_a_failure_is_reported_without_the_screen_text(desk, caplog):
    def broken(_image):
        raise RuntimeError("secret text")
    desk.ocr.recognize = broken
    desk.begin("Click Layer")
    desk.look()
    assert state(desk) == tr("guide.failed")
    assert "secret" not in caplog.text


@pytest.mark.parametrize("broken", ["detect_context", "windows", "ocr_for", "profile_for", "map_box_to_screen"])
def test_the_card_always_comes_back(desk, qtbot, monkeypatch, caplog, broken):
    """The card is hidden during a look and holds the only Stop button: an error anywhere must not leave the guide without it."""
    def fail(*_args):
        raise RuntimeError("secret text")
    with monkeypatch.context() as patch:
        if broken == "windows":
            patch.setattr(ui_guide, "windows_in", fail)
            patch.setattr(ui_guide.sys, "platform", "win32")
        elif broken == "map_box_to_screen":
            patch.setattr(ui_guide, "map_box_to_screen", fail)
        else:
            patch.setattr(desk.guide.extras, broken, fail)
            patch.setattr(ui_guide.sys, "platform", "linux")
        desk.begin("Click Layer")
        desk.look()
    assert desk.guide.card.isVisible() and state(desk) == tr("guide.failed")
    assert "secret" not in caplog.text
    qtbot.mouseClick(desk.guide.card.again, Qt.LeftButton)                # and the next look works
    desk.look()
    assert state(desk) == tr("guide.found", seen="VI:Layer")


def test_card_shows_progress_as_dots_and_only_words_for_a_long_tutorial(qtbot):
    card = ui_guide.GuideCard("studio_dark")
    qtbot.addWidget(card)
    card.set_step(1, 5)
    assert [dot.property("done") for dot in card._dots] == [True, True, False, False, False]
    card.set_step(0, 5)                                      # Back
    assert [dot.property("done") for dot in card._dots] == [True, False, False, False, False]
    assert "5" in card.count.text() and card.stop.accessibleName()
    long = ui_guide.GuideCard("studio_dark")
    qtbot.addWidget(long)
    long.set_step(3, 40)
    assert not long._dots and "40" in long.count.text()


def test_suggestions_are_off_until_ticked(desk, config):
    desk.seen = ["VI:Merge", "Other"]
    desk.begin("Click Merge visible")
    desk.look()
    assert not desk.guide.frames.isVisible()
    desk.guide.ask()
    assert not desk.guide.dialog.suggestions.isChecked()
    desk.guide.dialog.suggestions.setChecked(True)
    desk.guide.dialog.submit()
    desk.chosen.pop().start(AREA)
    desk.look()
    assert state(desk) == tr("guide.suggested", n=1, label="Merge visible / VI:Merge visible")
    assert (len(desk.guide.frames.boxes), desk.guide.frames.sure) == (1, False)
    desk.guide.frames.grab()                                              # paints the dashed frame with its number
    assert config.get("guide_suggestions") is True
    desk.seen = ["VI:Merge visible"]                                   # a certain answer stays a certain answer
    desk.guide.look(retry=True)
    desk.look()
    assert desk.guide.frames.sure and state(desk) == tr("guide.found", seen="VI:Merge visible")


def test_a_running_guide_keeps_its_steps_when_the_area_for_new_ones_is_cancelled(desk):
    desk.begin("Click Layer\nClick Other")
    desk.look()
    desk.guide.ask()                                                      # "Guide" in the capture bar, while a guide is running
    desk.guide.dialog.text.setPlainText("Click Merge")
    desk.guide.dialog.submit()
    controller = desk.chosen.pop()                                        # Esc: start() is not called
    desk.guide.go(1)
    assert desk.guide.card.text.text() == "Click Other"
    controller.start(AREA)
    assert [step.label for step in desk.guide.steps] == ["Merge"]


def test_engine_limits_hold_when_our_own_card_or_a_second_program_is_in_the_area(desk, backend, monkeypatch):
    """The first window found may be our own card, which has no profile: its missing limit must not replace the program's."""
    limits = {"paint.exe": {"engines": ["offline"]}, "notes.exe": {"engines": ["google", "offline"]}}
    desk.guide.extras.profile_for = lambda context: limits.get(context.process_name, {})
    monkeypatch.setattr(ui_guide.sys, "platform", "win32")
    paint, notes = AppContext("paint.exe", "Paint"), AppContext("notes.exe", "Notes")
    for desk.windows in ([AppContext(), paint], [notes, paint], [paint, notes]):
        desk.begin("Click Layer")
        desk.look()
        assert backend.calls == []
    desk.windows = [AppContext(), notes]
    desk.begin("Click Layer")
    desk.look()
    assert [call[0] for call in backend.calls] == ["Layer"]


def test_a_pinned_popup_is_left_out_of_the_picture(desk, monkeypatch):
    log = []
    popup = SimpleNamespace(isVisible=lambda: True)
    monkeypatch.setattr(ui_guide.zorder, "exclude_from_capture", lambda widget, on=True: log.append((widget is popup, on)) or True)
    desk.guide.extras.ctl.overlay = popup
    grab = ui_guide.GuideController._read_screen
    desk.begin("Click Layer")
    log.clear()
    grab(desk.guide)
    assert log[:2] == [(True, True), (True, False)]                       # left out, then visible to other captures again
    assert all(on for is_popup, on in log if not is_popup) and len(log) > 2        # the frames and the card stay left out
