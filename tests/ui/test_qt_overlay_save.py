"""Result window: Save goes to glossary.json only, with clean text; badges name the store."""
import json
from unittest import mock

import pytest

pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtWidgets import QLabel  # noqa: E402

from core.glossary import Glossary  # noqa: E402
from ui.overlay import MultiLineOverlay, badge_kind_from_text  # noqa: E402


def _overlay(qtbot, services, texts):
    overlay = MultiLineOverlay(services, texts=texts)             # SyncPool: the job has finished already
    qtbot.addWidget(overlay)
    return overlay


def _cards(overlay):
    from ui.overlay import ResultCard
    return overlay.container.findChildren(ResultCard)


def _labels(widget):
    return [lbl.text() for lbl in widget.findChildren(QLabel)]


def test_badge_text_maps_back_to_the_local_style():
    assert badge_kind_from_text("Glossary \u2022 100%") == "local"
    assert badge_kind_from_text("Local DB \u2022 100%") == "local"
    assert badge_kind_from_text("Google") == "google"


def test_save_stores_clean_text_in_the_glossary_and_never_in_the_database(qtbot, services, database, glossary, backend):
    before = database.path.read_bytes()
    backend_text = lambda t, s, g: "Tải về\u2026 (Ctrl+D)"
    services.translator.backend = backend_text
    overlay = _overlay(qtbot, services, ["Download...  Ctrl+D"])
    (card,) = _cards(overlay)
    assert "Google" in _labels(card)
    card.save_btn.click()
    assert card.save_btn.accessibleName() == "Saved"
    stored = json.loads(glossary.path.read_text(encoding="utf-8"))
    entry = stored["GL_0001"]
    assert (entry["en"], entry["vi"], entry["src_lang"]) == ("Download", "Tải về", "en")
    assert database.path.read_bytes() == before
    assert not any("\u2026" in v or "Ctrl" in v for v in entry.values() if isinstance(v, str))


def test_second_save_of_the_same_thing_says_already_saved(qtbot, services, glossary):
    glossary.save_translation("hello world", "en", "vi", "VI:hello world")
    # the glossary now answers, so use a result object directly to press Save on a Google-style card
    from core.translator import Source, TranslationResult
    from ui.overlay import ResultCard
    overlay = _overlay(qtbot, services, [])
    result = TranslationResult("hello world", "VI:hello world", Source.GOOGLE)
    card = ResultCard.from_result(result, "", overlay.theme)
    qtbot.addWidget(card)
    card.save_requested.connect(lambda res: overlay.save_to_glossary(res, card))
    card.save_btn.click()
    assert card.save_btn.accessibleName() == "Already saved"
    assert len(glossary) == 1


def test_context_decides_the_entry(qtbot, services, glossary):
    from core.context_detector import AppContext
    from core.translator import Source, TranslationResult
    from ui.overlay import ResultCard
    overlay = _overlay(qtbot, services, [])
    for domain, text in (("ide", "Nhánh mã nguồn"), ("office", "Chi nhánh")):
        overlay.context = AppContext(process_name=f"{domain}.exe", domain=domain)
        card = ResultCard.from_result(TranslationResult("Branch", text, Source.GOOGLE), "", overlay.theme)
        qtbot.addWidget(card)
        card.save_requested.connect(lambda res, c=card: overlay.save_to_glossary(res, c))
        card.save_btn.click()
    assert len(glossary) == 2
    assert {e["context"] for _i, e in glossary.entries()} == {"ide", "office"}
    assert {e["app"] for _i, e in glossary.entries()} == {"ide.exe", "office.exe"}


def test_failed_save_is_reported_and_nothing_is_stored(qtbot, services, glossary):
    overlay = _overlay(qtbot, services, ["hello world"])
    (card,) = _cards(overlay)
    with mock.patch.object(Glossary, "save", side_effect=OSError("disk full")):
        card.save_btn.click()
    assert card.save_btn.accessibleName() == "Not saved"
    assert "disk full" in card.save_btn.toolTip()
    assert overlay.status_line.text() == "Not saved"               # said in words too: the button is only an icon
    assert len(glossary) == 0


def test_a_wrong_language_guess_is_stored_as_undetermined_not_dropped(qtbot, services, config, glossary):
    config.update(last_target_lang="English")
    overlay = _overlay(qtbot, services, ["hello world"])           # Latin text, target English, translation differs
    (card,) = _cards(overlay)
    card.save_btn.click()
    assert card.save_btn.accessibleName() == "Saved"
    assert glossary.get_entry("GL_0001")["src_lang"] == "und"


def test_identical_source_and_translation_is_not_saved(qtbot, services, config, glossary):
    services.translator.backend = lambda t, s, g: t                # the "translation" equals the source
    overlay = _overlay(qtbot, services, ["hello world"])
    (card,) = _cards(overlay)
    card.save_btn.click()
    assert card.save_btn.accessibleName() == "Not saved"
    assert len(glossary) == 0


def test_glossary_hit_shows_the_glossary_badge_and_database_hit_the_db_badge(qtbot, services, glossary):
    glossary.save_translation("Settings", "en", "vi", "Thiết lập của tôi")
    overlay = _overlay(qtbot, services, ["Settings", "Open"])
    texts = [t for card in _cards(overlay) for t in _labels(card)]
    assert "Glossary" in texts and "Local DB" in texts              # an exact match needs no number; the tooltip has it


def test_only_a_match_that_is_not_exact_shows_its_number():
    from ui.result_card import badge_caption
    assert badge_caption("Pack \u2022 100% \u2022 IDE") == "Pack"
    assert badge_caption("Pack \u2022 92% \u2022 IDE") == "Pack \u2022 92%"
    assert badge_caption("Google") == "Google"


def test_the_caption_stays_at_the_right_edge_however_long_the_row_is(qtbot):
    from PyQt5.QtCore import QPoint
    from PyQt5.QtWidgets import QLabel
    from ui.result_card import ResultCard
    edges = set()
    for source, shown in (("Merge", "G\u1ed9p"), ("Pull Request", "Y\u00eau c\u1ea7u h\u1ee3p nh\u1ea5t (pull request)"), ("a long original text " * 4, "x")):
        card = ResultCard(source, shown, badge_text="Pack \u2022 100%", badge_kind="local")
        qtbot.addWidget(card)
        card.resize(360, card.heightForWidth(360))
        card.show()
        tag = card.findChild(QLabel, "SourceTag")
        edges.add(tag.mapTo(card, QPoint(tag.width(), 0)).x())
    assert len(edges) == 1


def test_quick_note_and_tags_are_saved_from_the_card(qtbot, services, glossary):
    overlay = _overlay(qtbot, services, ["hello world"])
    (card,) = _cards(overlay)
    card.begin_note_edit()
    card.note_edit.setText("greeting")
    card.tags_edit.setText("ui, menu, ")
    card.note_edit.returnPressed.emit()
    assert card.note_box is None
    assert card.save_btn.accessibleName() == "Saved"
    entry = json.loads(glossary.path.read_text(encoding="utf-8"))["GL_0001"]
    assert (entry["note"], entry["tags"]) == ("greeting", ["ui", "menu"])

    card.begin_note_edit()                                  # again: the stored note is shown, tags are added
    assert card.note_edit.text() == "greeting"
    card.tags_edit.setText("new")
    card.note_save_btn.click()
    assert glossary.get_entry("GL_0001")["tags"] == ["ui", "menu", "new"]
    assert glossary.get_entry("GL_0001")["note"] == "greeting"


def test_escape_closes_the_note_editor_but_not_the_popup(qtbot, services, glossary):
    from PyQt5.QtCore import Qt
    overlay = _overlay(qtbot, services, ["hello world"])
    (card,) = _cards(overlay)
    overlay.show()
    card.begin_note_edit()
    qtbot.keyClick(card.tags_edit, Qt.Key_Escape)
    assert card.note_box is None
    assert overlay.isVisible()
    assert len(glossary) == 0
