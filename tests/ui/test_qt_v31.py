"""v3.1 offscreen tests: card corrections, OCR fixes, sensitive apps, placement near the cursor, Lens pairing,
Settings > Context, domain packs window, delayed animations on deleted widgets."""
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtCore import QPoint, QRect  # noqa: E402
from PyQt5.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox  # noqa: E402

from core import packs as pk  # noqa: E402
from core.context_detector import AppContext  # noqa: E402
from core.corrections import Corrections  # noqa: E402
from core.engines.base import Capabilities, TranslationEngine  # noqa: E402
from core.engines.chain import EngineChain  # noqa: E402
from core.tm import TranslationMemory  # noqa: E402
from core.translator import Source  # noqa: E402
from ui.overlay import MultiLineOverlay  # noqa: E402


def make(qtbot, services, **kw):
    overlay = MultiLineOverlay(services, **kw)
    qtbot.addWidget(overlay)
    return overlay


@pytest.fixture
def corrections(services, tmp_path):
    services.corrections = Corrections(tmp_path / "corrections.json")
    services.translator.tm = TranslationMemory(None)
    return services.corrections


def card_of(overlay, index=0):
    return overlay._cards()[index]


# ------------------------------------------------------------------------------------ corrections
def test_edit_translation_updates_the_card_the_memory_and_the_counter(qtbot, services, corrections):
    overlay = make(qtbot, services, texts=["hello world"])
    card = card_of(overlay)
    overlay._apply_translation_fix(card, "xin chào thế giới")
    assert overlay.results[0].translated == "xin chào thế giới"
    assert overlay.results[0].badge == "Edited"
    assert services.translator.tm.lookup("hello world", "vi", "general").text == "xin chào thế giới"
    assert overlay.correction_bar.isVisibleTo(overlay) and len(overlay.correction_bar._buttons) == 1
    assert corrections.pending("hello world", "general", "vi") == ("xin chào thế giới", 1)


def test_same_correction_twice_shows_the_suggestion_and_save_writes_the_glossary(qtbot, services, corrections, glossary):
    """"Settings" is answered by the bundled Database each time (it wins over the memory), so the user has to make
    the same correction on two different scans - exactly the case the suggestion is for."""
    first = make(qtbot, services, texts=["Settings"])
    first._apply_translation_fix(card_of(first), "Thiết lập")
    assert len(first.correction_bar._buttons) == 1                           # first time: only "Always use this"
    second = make(qtbot, services, texts=["Settings"])
    assert second.results[0].translated == "Cài đặt"
    second._apply_translation_fix(card_of(second), "Thiết lập")
    assert len(second.correction_bar._buttons) == 3                          # Save / Not now / Never for this term
    second.correction_bar._buttons[0].click()
    assert len(glossary) == 1 and glossary.get_entry("GL_0001")["vi"] == "Thiết lập"


def test_different_corrections_never_trigger_the_suggestion(qtbot, services, corrections):
    for fix in ("Thiết lập", "Tùy chọn", "Cấu hình"):
        overlay = make(qtbot, services, texts=["Settings"])
        overlay._apply_translation_fix(card_of(overlay), fix)
        assert len(overlay.correction_bar._buttons) == 1


def test_never_for_this_term(qtbot, services, corrections):
    for _ in range(2):
        overlay = make(qtbot, services, texts=["Settings"])
        overlay._apply_translation_fix(card_of(overlay), "Thiết lập")
    overlay.correction_bar._buttons[2].click()
    assert corrections.is_never("Settings", "general", "vi")


def test_inline_editor_enter_accepts_and_esc_cancels(qtbot, services, corrections):
    overlay = make(qtbot, services, texts=["hello world"])
    card = card_of(overlay)
    seen = []
    card.begin_edit("abc", seen.append)
    editor = card.findChild(QLineEdit, "InlineEdit")
    editor.setText("new text")
    editor.returnPressed.emit()
    assert seen == ["new text"]
    card2 = card_of(overlay)
    card2.begin_edit("abc", seen.append)
    qtbot.keyClick(card2.findChild(QLineEdit, "InlineEdit"), 0x01000000)   # Qt.Key_Escape
    assert seen == ["new text"]


def test_edit_recognised_text_remembers_the_fix_and_retranslates_one_line(qtbot, services, corrections, backend):
    overlay = make(qtbot, services, texts=["Sav e", "hello world"])
    overlay._apply_source_fix(card_of(overlay, 0), "Save")
    assert corrections.list_ocr_fixes() == [("Sav e", "Save")]
    assert [r.source_text for r in overlay.results] == ["Save", "hello world"]
    assert overlay.results[0].translated.startswith("VI:Save") or overlay.results[0].source is Source.GLOSSARY


def test_ocr_fix_is_applied_to_the_next_scan_with_a_marker(qtbot, services, corrections):
    corrections.record_ocr_fix("Sav e", "Save")
    overlay = make(qtbot, services, texts=["hello world"])
    overlay.on_ocr_done(overlay.job_id, SimpleNamespace(texts=["Sav e", "other"], blocks=[]))
    assert overlay.texts == ["Save", "other"] and overlay._autocorrected == {"Save": "Sav e"}


# ---------------------------------------------------------------------------------------- sensitive
def test_sensitive_context_writes_no_history_and_shows_the_shield(qtbot, services):
    services.config.update(save_history=True)
    ctx = AppContext("1password.exe", "x", "general", "1Password", sensitive=True)
    overlay = make(qtbot, services, texts=["hello world"], context=ctx)
    assert services.history.load() == []
    assert "sensitive" in overlay.ctx_pill.text().lower()
    normal = make(qtbot, services, texts=["hello world"])
    assert len(services.history.load()) == 1 and "sensitive" not in normal.ctx_pill.text().lower()


# ------------------------------------------------------------------------------------ placement/lens
def test_popup_opens_next_to_the_cursor_and_stays_on_screen(qtbot, services):
    screen = QApplication.primaryScreen().availableGeometry()
    overlay = make(qtbot, services, texts=["hello world"], anchor=QPoint(screen.right() - 3, screen.bottom() - 3))
    g = overlay.geometry()
    assert screen.left() <= g.left() and g.right() <= screen.right() + 1
    assert screen.top() <= g.top() and g.bottom() <= screen.bottom() + 1


def test_history_marks_selected_text_popups(qtbot, services):
    services.config.update(save_history=True)
    make(qtbot, services, texts=["hello world"], origin="selection")
    assert "selection" in services.history.load()[0]["context"]


def test_lens_payload_pairs_results_with_blocks_after_empty_results_are_dropped(qtbot, services):
    # The Lens needs the screen rectangle of the capture: a popup built without one (clipboard / history) has no
    # payload by design (see test_lens_payload_is_none_without_a_capture_rect). The first version of this test
    # forgot the rectangle and could only ever see None.
    overlay = make(qtbot, services, texts=["hello world"], rect=QRect(0, 0, 200, 100))
    blocks = [SimpleNamespace(text="a", bbox=(0, 0, 10, 10)), SimpleNamespace(text="b", bbox=(0, 20, 10, 30)),
              SimpleNamespace(text="c", bbox=(0, 40, 10, 50))]
    overlay.snapshot_image = object()
    overlay.last_ocr = SimpleNamespace(blocks=blocks, texts=["a", "b", "c"])
    overlay._ocr_line_texts = ["a", "b", "c"]
    results = overlay.results
    from core.translator import TranslationResult
    mid_empty = [TranslationResult("a", "A", Source.GOOGLE), TranslationResult("", "", Source.EMPTY),
                 TranslationResult("c", "C", Source.GOOGLE)]
    overlay.loading = True
    overlay.job_id = 5
    overlay._job_domain = overlay.effective_context().domain
    overlay.on_finished(5, mid_empty)
    snapshot, pairs = overlay.lens_payload()
    assert [t for _bbox, t in pairs] == ["A", "C"]
    assert [b for b, _t in pairs] == [(0, 0, 10, 10), (0, 40, 10, 50)]
    assert results is not overlay.results


def test_lens_payload_is_none_without_a_capture_rect(qtbot, services):
    overlay = make(qtbot, services, texts=["hello world"])                  # clipboard-like session: rect is None
    overlay.last_ocr = SimpleNamespace(blocks=[SimpleNamespace(text="a", bbox=(0, 0, 10, 10))], texts=["a"])
    assert overlay.capture_rect is None
    assert overlay.lens_payload() is None


def test_the_lens_covers_the_old_text_and_close_lines_keep_theirs(qtbot):
    from PIL import Image
    from PyQt5.QtGui import QColor
    from ui.lens import LensOverlay
    lens = LensOverlay()
    qtbot.addWidget(lens)
    # Two lines whose painted areas overlap: the background of the second must not wipe the letters of the first.
    boxes = [((10, 10, 100, 12), "gggggg"), ((10, 24, 100, 12), "x")]
    page = Image.new("RGB", (200, 60), "white")
    lens.show_items(boxes, page, QRect(0, 0, 200, 60))

    def shot():
        return lens.grab().toImage().scaled(200, 60)
    both = shot()
    for x, y in ((8, 8), (111, 8), (8, 37), (111, 37)):              # 2 px outside the OCR boxes
        assert both.pixelColor(x, y) == QColor("white")
    lens.items = lens.items[:1]
    alone = shot()
    rows = range(8, 24)
    assert [both.pixel(x, y) for y in rows for x in range(8, 112)] == [alone.pixel(x, y) for y in rows for x in range(8, 112)]


# ---------------------------------------------------------------------------------------- settings
def test_context_page_round_trip_and_test_box(qtbot, config):
    from ui.context_settings import ContextPage
    config.update(web_rules=[{"kind": "host", "pattern": "example.org", "domain": "academic", "label": "Ex"}],
                  app_profiles={"acrobat.exe": {"target_lang": "Vietnamese", "domain": "academic", "compact": True}})
    page = ContextPage(config)
    qtbot.addWidget(page)
    values = page.values()
    assert values["web_rules"] == [{"kind": "host", "pattern": "example.org", "domain": "academic", "label": "Ex"}]
    assert values["app_profiles"]["acrobat.exe"]["domain"] == "academic"
    page.test_edit.setText("example.org")
    assert "Academic" in page.test_result.text() or "academic" in page.test_result.text().lower()
    page.test_edit.setText("arXiv:2401.01234")
    assert "arXiv" in page.test_result.text() or "academic" in page.test_result.text().lower()
    page.rules.setRowCount(0)
    # "regex-like" is not a kind: the combo box fell back to "host", and a host rule is reduced to a hostname,
    # which empties "(a+)+" so the row was (correctly) dropped. The intent - a regex-looking *title* pattern is stored
    # as plain text and never compiled - is tested with a real kind.
    page._add_rule_row({"kind": "title_contains", "pattern": "(a+)+", "domain": "ide"})
    assert page.values()["web_rules"][0] == {"kind": "title_contains", "pattern": "(a+)+", "domain": "ide"}
    page.rules.setRowCount(0)
    page._add_rule_row({"kind": "host", "pattern": "(a+)+", "domain": "ide"})
    assert page.values()["web_rules"] == []                                # not a hostname: dropped, never compiled


def test_sensitive_lists_are_editable(qtbot, config):
    from ui.context_settings import ContextPage
    page = ContextPage(config)
    qtbot.addWidget(page)
    page.procs_edit.setPlainText("MyVault.exe\n")
    assert page.values()["sensitive_processes"] == ["myvault.exe"]


# ------------------------------------------------------------------------------------------- packs
def test_packs_dialog_imports_enables_and_removes(qtbot, config, glossary, tmp_path, monkeypatch):
    from ui.packs_dialog import PacksDialog
    manifest = pk.Manifest(id="demo", name="Demo", domain="ide", source_lang="en", target_langs=["vi"], license="MIT")
    raw = pk.build_pack(manifest, {"P_1": {"en": "Commit", "vi": "Ghi nhận"}})
    file = tmp_path / "demo.cutpack.json"
    file.write_bytes(raw)
    dialog = PacksDialog(pk.PackStore(tmp_path / "packs"), config, glossary)
    qtbot.addWidget(dialog)
    changed = []
    dialog.changed.connect(lambda: changed.append(1))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(file), "")))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    dialog.import_pack()
    assert config.get("pack_order") == ["demo"] and dialog.list.count() == 1 and changed
    assert (tmp_path / "packs" / "demo.cutpack.json").exists()
    dialog.list.setCurrentRow(0)
    dialog.remove_pack()
    assert config.get("pack_order") == [] and dialog.list.count() == 0


def test_packs_dialog_refuses_a_tampered_pack(qtbot, config, glossary, tmp_path, monkeypatch):
    from ui.packs_dialog import PacksDialog
    manifest = pk.Manifest(id="demo", name="Demo", domain="ide", license="MIT")
    raw = pk.build_pack(manifest, {"P_1": {"en": "Commit", "vi": "Ghi nhận"}}).replace("Ghi nhận".encode(), "Xóa".encode())
    file = tmp_path / "bad.cutpack.json"
    file.write_bytes(raw)
    dialog = PacksDialog(pk.PackStore(tmp_path / "packs"), config, glossary)
    qtbot.addWidget(dialog)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(file), "")))
    dialog.import_pack()
    assert dialog.list.count() == 0 and "checksum" in dialog.status.text().lower()


# ---------------------------------------------------------------------------------- delayed effects
def test_delayed_animations_never_touch_a_deleted_widget(qtbot, services):
    """Regression: cards replaced within the stagger delay raised 'wrapped C/C++ object ... has been deleted'."""
    overlay = make(qtbot, services, texts=["one", "two", "three"])
    overlay.show()
    overlay.render_results()
    overlay.render_results()                                    # the first cards are deleted before their timers fire
    qtbot.wait(400)


# --------------------------------------------------------------------------- profile of a reused popup, dead switches
class RecordingEngine(TranslationEngine):
    def __init__(self, engine_id, log):
        self.id, self.label, self.log = engine_id, engine_id, log
        self.capabilities = Capabilities(offline=engine_id == "offline")

    def translate_batch(self, texts, source, target, context=None):
        self.log.append((self.id, list(texts)))
        return [f"{self.id}:{t}" for t in texts]


def test_a_reused_popup_translates_with_the_engines_of_the_new_application(qtbot, services):
    log = []
    services.translator.chain = EngineChain([RecordingEngine(i, log) for i in ("google", "offline")], use_timeout_thread=False)
    services.ocr = SimpleNamespace(recognize=lambda _image: SimpleNamespace(texts=["first unseen line"], mean_conf=95.0))
    overlay = make(qtbot, services, image=object(), rect=QRect(0, 0, 50, 50))
    services.ocr = SimpleNamespace(recognize=lambda _image: SimpleNamespace(texts=["second unseen line"], mean_conf=95.0))
    language = overlay.target_lang
    # the shared filter is deliberately left alone: the job itself must carry the restriction
    overlay.update_capture(object(), AppContext("b.exe", "B"), QRect(0, 0, 50, 50),
                           profile={"engines": ["offline"], "target_lang": "Japanese"})
    assert log == [("google", ["first unseen line"]), ("offline", ["second unseen line"])]
    assert overlay.target_lang == language                          # documented: the open window keeps its language
    overlay.update_capture(object(), AppContext("c.exe", "C"), QRect(0, 0, 50, 50), profile={}, target_lang="Japanese")
    assert "engines" not in overlay.profile                         # the restriction does not stick to the next application
    assert overlay.target_lang == "Japanese" and overlay.lang_combo.currentText() == "Japanese"      # chosen in the capture bar


def test_whats_new_shows_the_notes_of_the_running_version(qtbot, monkeypatch):
    import config as cfg
    from ui.app_extras import AppExtras
    shown = []
    monkeypatch.setattr(QMessageBox, "exec_", lambda box: shown.append(box.detailedText()))
    AppExtras.whats_new(None)
    assert shown and shown[0].startswith(f"## [{cfg.APP_VERSION}]")


def hover_once(monkeypatch, config, hwnd, contexts):
    """Run the real ``_hover_tick`` over a fake desktop; returns the ``engines`` arguments of the translator."""
    from core import context_detector
    from ui import app_extras, lens, snipper
    asked, asked_hwnd = [], []

    def translate_texts(lines, target, ctx, engines=None):
        asked.append((ctx.process_name, engines))
        return [SimpleNamespace(ok=False)]
    ex = app_extras.AppExtras.__new__(app_extras.AppExtras)
    app_extras.QObject.__init__(ex)
    ex.config, ex.hover_card = config, None
    ex.throttle = SimpleNamespace(moved=lambda _p: None, ready=lambda: True, consumed=lambda: None)
    ex.hover_budget = SimpleNamespace(engines=lambda: ("offline", "google"))
    ex.signals, ex.pool = app_extras._Signals(), SimpleNamespace(start=lambda job: job.run())
    ex.ctl = SimpleNamespace(services=SimpleNamespace(
        ocr=SimpleNamespace(recognize=lambda _i: SimpleNamespace(texts=["one line"])),
        translator=SimpleNamespace(translate_texts=translate_texts)))
    monkeypatch.setattr(lens, "modifier_down", lambda _n: True)
    monkeypatch.setattr(lens, "hover_capture_rect", lambda _p: QRect(0, 0, 10, 10))
    monkeypatch.setattr(snipper, "capture_rect", lambda _r: "grab")
    monkeypatch.setattr(snipper, "qimage_to_pil", lambda _q: SimpleNamespace(width=10))
    monkeypatch.setattr(context_detector, "get_window_at_cursor", lambda: hwnd)
    monkeypatch.setattr(context_detector, "get_foreground_context", lambda: contexts[0])
    monkeypatch.setattr(context_detector, "get_window_context", lambda h: asked_hwnd.append(h) or contexts[h])
    ex._hover_tick()
    return asked


def test_hover_obeys_the_profile_of_the_window_under_the_cursor(qtbot, config, monkeypatch):
    config.update(app_profiles={"private.exe": {"engines": ["offline"]}})
    contexts = {0: AppContext("front.exe", "Front"), 7: AppContext("private.exe", "Private"), 8: AppContext("", "ours")}
    assert hover_once(monkeypatch, config, 7, contexts) == [("private.exe", ("offline",))]
    assert hover_once(monkeypatch, config, 0, contexts) == [("front.exe", ("offline", "google"))]   # unknown: foreground
    assert hover_once(monkeypatch, config, 8, contexts) == []                                       # own / unreadable window


def test_hover_treats_a_sensitive_background_window_as_sensitive(qtbot, config, monkeypatch):
    from ui.app_extras import AppExtras
    from core import context_detector
    monkeypatch.setattr(context_detector, "get_window_context", lambda _h: AppContext("keepassxc.exe", "Vault"))
    stub = SimpleNamespace(config=config, _valid_domains=lambda: set())
    assert "keepassxc.exe" in config.get("sensitive_processes")
    assert AppExtras.detect_context(stub, 7).sensitive


def background(config, glossary=None):
    """``AppExtras`` without its start-up, for the jobs that run in the background."""
    from core import sync
    from ui import app_extras
    ex = app_extras.AppExtras.__new__(app_extras.AppExtras)
    app_extras.QObject.__init__(ex)
    ex.config, ex.hover_card, ex.notes, ex.jobs = config, None, [], []
    ex.sync_watcher, ex._sync_busy, ex._sync_problem = sync.SyncWatcher(), False, ""
    ex.signals, ex.pool = app_extras._Signals(), SimpleNamespace(start=ex.jobs.append)
    ex.signals.done.connect(ex._job_done)
    ex.ctl = SimpleNamespace(notify=ex.notes.append, glossary=glossary)
    return ex


def test_a_failed_hover_job_is_not_an_uncaught_error_and_the_next_one_may_start(qtbot, config, caplog):
    ex = background(config)
    for result in (RuntimeError("secret text"), None):
        ex._hover_busy = True
        ex._job_done("hover", result)
        assert ex._hover_busy is False and ex.hover_card is None
    assert "secret" not in caplog.text


def test_hover_waits_for_the_job_that_is_still_running(qtbot, config, monkeypatch):
    from ui import lens
    ex = background(config)
    ex._hover_busy = True
    monkeypatch.setattr(lens, "modifier_down", lambda _n: pytest.fail("a second job must not be prepared"))
    ex._hover_tick()


def test_an_update_check_without_a_network_is_not_todays_check(qtbot, config):
    from core.i18n import tr
    from core.updates import UpdateCheckError
    ex = background(config)
    before = config.get("last_update_check")
    ex._job_done("update", UpdateCheckError("URLError"))
    assert config.get("last_update_check") == before and ex.notes == []
    ex._job_done("update_force", UpdateCheckError("URLError"))
    ex._job_done("update_force", None)
    assert ex.notes == [tr("update.failed"), tr("update.latest")]
    ex._job_done("update", None)
    assert config.get("last_update_check") != before


def test_an_unavailable_sync_folder_is_reported_once_and_tried_until_it_is_back(qtbot, config, tmp_path, monkeypatch):
    import config as cfg
    from core.glossary import Glossary
    monkeypatch.setattr(cfg, "data_dir", lambda: tmp_path)
    folder = tmp_path / "cloud"
    folder.mkdir()
    glossary = Glossary(tmp_path / "glossary.json")
    glossary.save_translation("Open", "en", "vi", "x")
    config.update(sync_folder=str(folder))
    ex = background(config, glossary)

    def tick():
        ex._maybe_sync()
        ex.jobs.pop().run()
    tick()
    folder.rename(tmp_path / "away")
    for _ in range(3):
        tick()
    assert len(ex.notes) == 1 and len(glossary) == 1
    (tmp_path / "away").rename(folder)
    tick()
    assert len(ex.notes) == 1 and ex._sync_problem == ""


def test_a_replaced_popup_is_freed_once_its_job_is_done(qtbot, qapp, services, monkeypatch):
    from PyQt5 import sip

    from ui import overlay as ov
    monkeypatch.setattr(ov, "RETIRE_POLL_MS", 5)
    before = len(QApplication.allWidgets())
    for number in range(5):
        popup = MultiLineOverlay(services, texts=[f"Line {number}", "Settings"], context=AppContext())
        popup.show()
        popup.close()
        popup.loading = True                       # its translation is still on the way
        popup.retire()
        qtbot.wait(30)
        assert not sip.isdeleted(popup)
        popup.loading = False
        qtbot.waitUntil(lambda p=popup: sip.isdeleted(p), timeout=2000)
    assert len(QApplication.allWidgets()) <= before + 5


def test_the_hotkey_prepares_ocr_and_engine_off_the_gui_thread_and_sends_nothing(services, backend):
    from types import SimpleNamespace
    from unittest import mock

    from core.ocr.selector import AutoOcr
    from ui.app_extras import AppExtras
    tesseract = mock.Mock()
    ocr = AutoOcr({"tesseract": tesseract})
    started = []
    stub = SimpleNamespace(ocr_for=lambda _context: ocr, ctl=SimpleNamespace(services=services),
                           pool=SimpleNamespace(start=started.append), signals=mock.Mock())
    AppExtras.prepare_capture(stub, None)
    tesseract.warm_up.assert_not_called()                    # only queued: the region selector must open at once
    started[0].run()
    tesseract.warm_up.assert_called_once_with()
    assert backend.calls == []
    assert not isinstance(stub.signals.done.emit.call_args.args[1], Exception)


def test_keep_ready_setting_reaches_the_ocr_engine(config):
    from types import SimpleNamespace
    from unittest import mock

    from core.ocr.selector import AutoOcr
    from core.ocr.tesseract import TesseractBackend
    from core.ocr_engine import OcrEngine
    from ui.app_extras import AppExtras
    ocr = AutoOcr({"tesseract": TesseractBackend(OcrEngine())}, "tesseract")
    started = []
    stub = SimpleNamespace(ctl=SimpleNamespace(ocr=ocr), config=config, pool=SimpleNamespace(start=started.append), signals=mock.Mock())
    AppExtras.keep_ocr_ready(stub)
    assert ocr.keep_ready and len(started) == 1
    config.update(ocr_keep_ready=False)
    AppExtras.keep_ocr_ready(stub)
    assert not ocr.keep_ready and len(started) == 1
