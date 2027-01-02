"""Watch mode on an offscreen desktop: the real controller and card, with a drawn "screen" and invented windows."""
import zlib
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from PyQt5.QtCore import QRect, Qt

from core import watch as rules
from core.context_detector import AppContext
from core.i18n import tr
from tests.test_subtitles import film as film_frame
from ui import watch as ui_watch

PLAYER, VAULT, NOTES = AppContext("player.exe", "Film"), AppContext("vault.exe", "Vault", sensitive=True), AppContext("notes.exe", "Notes")
AREA = QRect(100, 100, 320, 48)


class Desk:
    """What the watch can see, and a record of what it did with it."""

    def __init__(self, services, config):
        self.inside, self.foreground = [PLAYER], PLAYER
        self.text, self.grabs, self.read, self.notes = "Hello there", 0, [], []
        self.jobs = None                                                 # a list = jobs wait in it instead of running at once
        self.on_grab = lambda: None
        services.ocr = SimpleNamespace(recognize=self.recognize)
        self.extras = SimpleNamespace(
            config=config, pool=SimpleNamespace(start=lambda job: job.run() if self.jobs is None else self.jobs.append(job)),
            ctl=SimpleNamespace(services=services, notify=self.notes.append),
            ocr_for=lambda _c: services.ocr, profile_for=lambda _c: self.profile)
        self.profile = {}

    def recognize(self, _image):
        self.read.append(self.text)
        if isinstance(self.text, Exception):
            raise self.text
        return SimpleNamespace(texts=[self.text] if self.text else [])

    def grab(self, _rect):
        self.grabs += 1
        self.on_grab()
        image = Image.new("RGB", (320, 48), "white")
        ImageDraw.Draw(image).rectangle((zlib.crc32(str(self.text).encode()) % 250, 8, 300, 40), fill="black")
        return image


@pytest.fixture
def desk(qtbot, services, config, monkeypatch):
    desk = Desk(services, config)
    monkeypatch.setattr("ui.snipper.capture_rect", desk.grab)
    monkeypatch.setattr("ui.snipper.qimage_to_pil", lambda image: image)
    monkeypatch.setattr(ui_watch.sys, "platform", "win32")
    monkeypatch.setattr(ui_watch.WatchController, "_windows", lambda _self: (desk.inside, desk.foreground))
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(ui_watch.time, "monotonic", lambda: clock.now)
    controller = ui_watch.WatchController(desk.extras)

    def tick(n=1):
        for _ in range(n):
            clock.now += rules.POLL_S
            controller._timer.stop()                                     # the test is the timer
            controller._tick()
    desk.tick, desk.controller, desk.clock = tick, controller, clock
    yield desk
    controller.stop()


def shown(desk):
    return desk.controller.card.text.text()


def test_text_is_translated_once_and_again_only_when_it_changes(desk, backend):
    assert desk.controller.start(AREA)
    desk.tick(20)
    assert shown(desk) == "VI:Hello there"
    assert (len(desk.read), len(backend.calls)) == (1, 1)
    desk.text = "Goodbye"
    desk.tick(20)
    assert shown(desk) == "VI:Goodbye"
    assert (len(desk.read), len(backend.calls)) == (2, 2)
    desk.text = ""
    desk.tick(3)
    assert shown(desk) == ""


def test_watched_text_is_not_written_to_the_history(desk, services):
    desk.controller.start(AREA)
    desk.tick(3)
    assert shown(desk)
    assert services.history.load() == []


@pytest.mark.parametrize("inside, foreground, message", [
    ([PLAYER], VAULT, "watch.paused_sensitive"), ([PLAYER, VAULT], PLAYER, "watch.paused_sensitive"),
    ([PLAYER, NOTES], PLAYER, "watch.paused_window"), ([NOTES], NOTES, "watch.paused_window"),
    ([PLAYER, AppContext()], PLAYER, "watch.paused_window")])
def test_nothing_is_grabbed_while_another_window_could_be_read(desk, inside, foreground, message):
    desk.controller.start(AREA)
    desk.tick(3)
    grabs = desk.grabs
    desk.inside, desk.foreground, desk.text = inside, foreground, "private"
    desk.tick(10)
    assert desk.grabs == grabs
    assert desk.controller.card.state.text() == tr(message)
    desk.inside, desk.foreground, desk.text = [PLAYER], PLAYER, "Back again"
    desk.tick(3)
    assert shown(desk) == "VI:Back again"
    assert "private" not in desk.read


def test_a_window_that_opens_during_the_grab_is_not_read(desk):
    desk.controller.start(AREA)
    desk.on_grab = lambda: setattr(desk, "inside", [VAULT])
    desk.tick()
    assert desk.grabs == 1 and desk.read == []


def test_a_sensitive_application_is_never_watched(desk):
    desk.inside, desk.foreground = [VAULT], VAULT
    desk.controller.start(AREA)
    desk.tick(5)
    assert desk.grabs == 0
    desk.inside, desk.foreground = [PLAYER], PLAYER                       # it was only in front: the application below is watched
    desk.tick()
    assert shown(desk) == "VI:Hello there"


def test_only_free_engines_are_asked_and_the_profile_narrows_them(desk, services, monkeypatch):
    asked = []

    def translate(lines, target, _context, engines=None):
        asked.append((target, engines))
        return [SimpleNamespace(ok=True, translated="x", source_text=line, error_message="") for line in lines]
    monkeypatch.setattr(services.translator, "translate_texts", translate)
    desk.controller.start(AREA)
    desk.tick()
    desk.profile = {"engines": ["offline", "deepl"], "target_lang": "Japanese"}
    desk.text = "Next"
    desk.tick(3)
    assert asked == [("Vietnamese", ("offline", "google", "mymemory", "libretranslate")), ("Japanese", ("offline",))]


def test_an_error_stays_visible_and_is_retried_later(desk):
    desk.text = RuntimeError("quotes the screen")
    desk.controller.start(AREA)
    desk.tick(4)
    assert len(desk.read) == 1
    assert desk.controller.card.state.text() == tr("watch.failed")
    desk.clock.now += rules.RETRY_S
    desk.text = "Fine now"
    desk.tick(4)
    assert shown(desk) == "VI:Fine now"
    assert desk.controller.card.state.text() == tr("watch.on")


def test_misreadings_of_a_moving_picture_cannot_flood_the_engine(desk, backend):
    desk.controller._cap = ui_watch.MinuteCap(2)
    desk.controller.start(AREA)
    for text in ("one", "two", "three", "four"):
        desk.text = text
        desk.tick(3)
    assert len(backend.calls) == 2
    assert desk.controller.card.state.text() == tr("watch.too_fast")


def test_an_answer_that_arrives_after_stop_or_restart_is_dropped(desk):
    desk.jobs = []
    desk.controller.start(AREA)
    desk.tick()
    late, desk.jobs = desk.jobs, None
    desk.controller.stop()
    late[0].run()
    assert desk.controller.card is None
    desk.text = "Second area"
    desk.controller.start(AREA)
    late[0].run()
    assert shown(desk) == ""
    desk.tick()
    assert shown(desk) == "VI:Second area"


def test_one_cycle_at_a_time(desk):
    desk.jobs = []
    desk.controller.start(AREA)
    desk.tick()
    assert len(desk.jobs) == 1 and not desk.controller._timer.isActive()     # no new grab until the answer is here
    desk.jobs[0].run()
    desk.jobs[1].run()
    assert desk.controller._timer.isActive()


def test_an_area_that_can_no_longer_be_grabbed_ends_the_watch(desk, monkeypatch):
    desk.controller.start(AREA)
    monkeypatch.setattr("ui.snipper.capture_rect", lambda _r: None)
    monkeypatch.setattr(ui_watch, "QGuiApplication", SimpleNamespace(screens=list))          # the monitor was unplugged
    desk.tick(ui_watch.MAX_GRAB_FAILURES)
    assert not desk.controller.active
    assert desk.notes == [tr("watch.lost")]


def test_the_whole_screen_cannot_be_watched(desk, qapp):
    assert not desk.controller.start(qapp.primaryScreen().geometry())
    assert desk.notes == [tr("watch.no_room")] and not desk.controller.active


def test_the_card_stays_beside_the_area_takes_no_focus_and_shows_plain_text(desk, qtbot):
    desk.text = "<b>long</b> words " * 60
    desk.controller.start(AREA)
    desk.tick()
    card = desk.controller.card
    assert not card.geometry().intersects(AREA)
    assert card.windowFlags() & Qt.WindowDoesNotAcceptFocus
    assert all(label.textFormat() == Qt.PlainText for label in card.text.labels) and "<b>" in shown(desk)
    qtbot.mouseClick(card.stop_btn, Qt.LeftButton)
    assert not desk.controller.active


def test_a_card_above_the_area_grows_upwards(qtbot):
    card = ui_watch.WatchCard("studio_dark")
    qtbot.addWidget(card)
    card.place("above", QRect(100, 0, 400, 500))
    for text in ("short", "a much longer text " * 12):
        card.set_text(text)
        assert card.geometry().bottom() == 499
    assert card.height() > 60


def test_two_translations_are_divided_and_the_lines_of_a_subtitle_are_not(qtbot):
    card = ui_watch.WatchCard("academic_light")
    qtbot.addWidget(card)
    card.place("below", QRect(0, 0, 260, 400))
    card.show()
    card.set_text("one\ntwo")
    one_line_each = card.height()
    lines = [w for w in card.text.children() if w.objectName() == "WatchLine"]
    assert [label.text() for label in card.text.labels] == ["one", "two"] and len(lines) == 1 and lines[0].isVisible()
    assert all(label.isVisible() for label in card.text.labels)
    card.set_text("one\ntwo words that need more than one line of this narrow card")
    assert card.height() > one_line_each
    card.film_btn.setChecked(True)
    card.set_text("first line\nsecond line")
    assert [label.text() for label in card.text.labels] == ["first line\nsecond line"] and card.text.text() == "first line\nsecond line"


def test_the_icons_of_the_card_explain_themselves_although_the_card_is_never_active(qtbot):
    card = ui_watch.WatchCard("academic_light")
    qtbot.addWidget(card)
    card.place("below", QRect(0, 0, 260, 400))                 # too narrow for words
    assert card.testAttribute(Qt.WA_AlwaysShowToolTips)
    assert all(not btn.text() and btn.toolTip() and btn.accessibleName() for btn in (card.film_btn, card.area_btn))


def test_long_text_gets_a_smaller_font_and_short_text_the_large_one_again(qtbot):
    card = ui_watch.WatchCard("academic_light")
    qtbot.addWidget(card)
    card.place("below", QRect(0, 0, 400, 150))
    sizes = []
    for text in ("short", "a much longer text " * 12, "short"):
        card.set_text(text)
        card.text.labels[0].ensurePolished()
        sizes.append(card.text.labels[0].font().pointSize())
        assert card.height() <= 150
    assert sizes[0] == sizes[2] == ui_watch.TEXT_SIZES_PT[0] > sizes[1]


def test_physical_point_scales_from_the_origin_of_the_screen():
    assert ui_watch.physical_point((300, 200), (0, 0), 1.5) == (450, 300)
    assert ui_watch.physical_point((-900, 100), (-1000, 0), 2.0) == (-800, 200)


def test_background_reading_does_not_change_the_ocr_engine_of_popups(config):
    from core.ocr.selector import AutoOcr
    from ui.app_extras import AppExtras
    shared = AutoOcr({}, "windows")
    config.update(app_profiles={"player.exe": {"ocr_engine": "tesseract"}})
    stub = SimpleNamespace(ctl=SimpleNamespace(services=SimpleNamespace(ocr=shared)), config=config, _valid_domains=lambda: set())
    stub.profile_for = lambda context: AppExtras.profile_for(stub, context)
    assert AppExtras.ocr_for(stub, PLAYER).mode == "tesseract"
    assert shared.mode == "windows"


def test_an_unexpected_error_does_not_end_the_watch_silently(desk, monkeypatch):
    desk.controller.start(AREA)
    works = desk.extras.ocr_for
    desk.extras.ocr_for = lambda _c: 1 / 0
    desk.tick()
    assert desk.controller.card.state.text() == tr("watch.failed")
    assert desk.controller._timer.isActive()
    desk.extras.ocr_for = works
    desk.text = "Works again"
    desk.tick(5)
    assert shown(desk) == "VI:Works again"


def test_a_screen_that_cannot_be_captured_for_a_moment_only_pauses(desk, monkeypatch):
    desk.controller.start(AREA)
    grab = desk.grab
    monkeypatch.setattr("ui.snipper.capture_rect", lambda _r: None)
    desk.tick(ui_watch.MAX_GRAB_FAILURES * 3)
    assert desk.controller.active and desk.controller.card.state.text() == tr("watch.paused_screen")
    monkeypatch.setattr("ui.snipper.capture_rect", grab)
    desk.tick(2)
    assert shown(desk) == "VI:Hello there" and desk.controller.card.state.text() == tr("watch.on")
    monkeypatch.setattr("ui.snipper.capture_rect", lambda _r: None)
    desk.tick(ui_watch.MAX_NO_SCREEN)
    assert not desk.controller.active and desk.notes == [tr("watch.lost")]


def test_a_new_target_language_translates_the_same_text_again(desk, config, services, monkeypatch):
    asked = []

    def translate(lines, target, _context, engines=None):
        asked.append(target)
        return [SimpleNamespace(ok=True, translated=target, source_text=line, error_message="") for line in lines]
    monkeypatch.setattr(services.translator, "translate_texts", translate)
    desk.controller.start(AREA)
    desk.tick(10)
    config.update(last_target_lang="Japanese")
    desk.tick(10)
    assert asked[1:] == ["Japanese"] and shown(desk) == "Japanese"


def test_the_corner_marks_are_outside_the_watched_area(desk):
    desk.controller.start(AREA)
    corners = desk.controller.corners
    region = corners.mask().translated(corners.geometry().topLeft())
    assert not region.intersects(AREA) and corners.geometry().contains(AREA)     # never in the picture that is read
    assert corners.windowFlags() & Qt.WindowTransparentForInput
    desk.controller.stop()
    assert desk.controller.corners is None


def test_change_area_asks_for_a_new_one_and_keeps_watching_until_then(desk, monkeypatch):
    desk.controller.start(AREA)
    asked = []
    monkeypatch.setattr(desk.controller.extras.ctl, "choose_area", asked.append, raising=False)
    desk.controller.card.area_btn.click()
    assert asked == [desk.controller] and desk.controller.active


def test_a_paused_watch_is_shown_in_words_and_colour_and_nothing_is_clipped(qtbot):
    for width in (260, 500):
        card = ui_watch.WatchCard("academic_light")
        qtbot.addWidget(card)
        card.place("below", QRect(0, 0, width, 300))
        card.set_text("Hello")
        card.set_state(tr("watch.paused_window"))
        assert card.dot.property("kind") == "waiting"
        card.show()
        qtbot.waitExposed(card)
        assert card.state.height() >= card.state.heightForWidth(card.state.width())
        assert card.grab().toImage().pixelColor(width // 2, 4).alpha() == 255        # round corners, but a solid inside


def test_the_window_that_fills_most_of_the_area_comes_first(qtbot, monkeypatch):
    points = iter([7] + [5] * 14)
    monkeypatch.setattr(ui_watch.context_detector, "get_window_at_point", lambda _x, _y: next(points))
    assert [w.process_name for w in ui_watch.windows_in(AREA, lambda hwnd: AppContext(f"app{hwnd}.exe"))] == ["app5.exe", "app7.exe"]


# ------------------------------------------------------------------------------------------------ film subtitles
@pytest.fixture
def film(desk, monkeypatch):
    """A film with outlined subtitles instead of the drawn blocks; text recognition knows what is on the screen."""
    monkeypatch.setattr("ui.snipper.capture_rect", lambda _rect: film_frame(int(desk.clock.now / rules.POLL_S), desk.text))
    return desk


def test_subtitles_are_translated_once_each_and_leave_with_a_delay(film, backend, config):
    film.controller.start(AREA)
    film.controller.card.film_btn.click()
    assert config.get("watch_subtitles") is True
    for text in ("Nobody has seen him", "We need more days"):
        film.text = text
        film.tick(8)
        assert shown(film) == "VI:" + text
    assert len(backend.calls) == 2 == len(film.read)
    film.text = ""
    film.tick(5)
    assert shown(film) == "VI:We need more days"
    film.tick(8)
    assert shown(film) == ""


def test_the_choice_of_subtitles_is_remembered_and_can_be_undone(film, config):
    config.update(watch_subtitles=True)
    film.controller.start(AREA)
    assert film.controller.card.film_btn.isChecked() and not isinstance(film.controller.session, rules.WatchSession)
    film.controller.card.film_btn.click()
    assert isinstance(film.controller.session, rules.WatchSession) and config.get("watch_subtitles") is False


def test_a_reading_that_started_before_the_switch_is_dropped(film):
    film.controller.start(AREA)
    film.jobs = []
    film.tick()
    late, film.jobs = film.jobs, None
    film.controller.card.film_btn.click()
    late[0].run()
    assert shown(film) == ""


def test_a_service_that_refuses_requests_is_left_alone(desk, services, monkeypatch):
    asked = []

    def translate(lines, _target, _context, engines=None):
        asked.append(lines)
        return [SimpleNamespace(ok=False, translated="", source_text=line, error_message="429", error_kind="rate_limit") for line in lines]
    monkeypatch.setattr(services.translator, "translate_texts", translate)
    desk.controller.start(AREA)
    for text in ("one", "two", "three"):
        desk.text = text
        desk.tick(3)
    assert asked == [["one"]]
    assert desk.controller.card.state.text() == tr("watch.limited")
    desk.clock.now += ui_watch.LIMITED_PAUSE_S
    desk.text = "four"
    desk.tick(3)
    assert asked == [["one"], ["four"]]


def test_engines_with_a_key_need_permission(desk, config):
    assert "google_cloud" not in desk.controller._translation_setup()[1]
    config.update(watch_allow_keys=True)
    assert desk.controller._translation_setup()[1] == ("offline", "google", "mymemory", "libretranslate", "deepl", "azure", "google_cloud", "llm")
