"""On-screen guide, Qt-free part: reading instructions, choosing a place on the screen, refusing."""
import unittest

from core import guide
from core.languages import LANG_MAP, OCR_PACKS, PREFERRED_OCR_LANGS
from core.ocr_engine import OcrBlock, OcrLine, OcrResult, OcrWord


def labels(text):
    return [s.label for s in guide.parse_steps(text)]


def screen(*rows):
    """OCR result from rows of ``(x, text)``; the words of one text are 4 px apart, the line height is 12 px."""
    lines = []
    for y, row in enumerate(rows):
        words = []
        for x, text in row:
            for word in text.split():
                words.append(OcrWord(word, x, 40 * y, 7 * len(word), 12, 95.0))
                x += 7 * len(word) + 4
        lines.append(OcrLine(words))
    return guide.candidates(OcrResult(blocks=[OcrBlock(line.text, [line], "item") for line in lines]))


class ParseTests(unittest.TestCase):
    def test_menu_paths_and_several_verbs_become_single_steps(self):
        self.assertEqual(labels("1. Click File > Export As.\n2) In the Layer menu, choose Merge Down, then click OK."),
                         ["File", "Export As", "Merge Down", "OK"])
        self.assertEqual(labels("Go to Edit \u2192 Preferences and select the Display tab"), ["Edit", "Preferences", "Display"])

    def test_quotes_win_and_work_in_any_language(self):
        self.assertEqual(labels('Click the "Save to Disk" button'), ["Save to Disk"])
        self.assertEqual(labels("**Layer** > **New Layer**"), ["Layer", "New Layer"])
        self.assertEqual(labels("Bấm nút \u201cLưu\u201d ở góc trên"), ["Lưu"])
        self.assertEqual(labels("Don't close it, it's busy."), [""])

    def test_a_bare_label_and_words_that_belong_to_labels(self):
        self.assertEqual(labels("Merge Down"), ["Merge Down"])
        self.assertEqual(labels("Then click Zoom In."), ["Zoom In"])
        self.assertEqual(labels("click save"), ["save"])

    def test_a_label_may_begin_with_a_verb(self):
        for text, expected in (("Click Edit > Select All", ["Edit", "Select All"]), ("Edit > Select All", ["Edit", "Select All"]),
                               ("Click Open Recent", ["Open Recent"]), ("Click Open File > Save As", ["Open File", "Save As"]),
                               ("Go to Help > Check for Updates", ["Help", "Check for Updates"]),
                               ("Select Go to Line from the menu", ["Go to Line"]), ("Press Open and click Save", ["Open", "Save"]),
                               ("click Select All then click Copy", ["Select All", "Copy"]), ("Open Settings", ["Settings"])):
            with self.subTest(text):
                self.assertEqual(labels(text), expected)

    def test_steps_without_a_control_are_kept(self):
        steps = guide.parse_steps("Wait until the export finishes.\n\nPress Ctrl+S to save\nOpen the file you want")
        self.assertEqual([s.label for s in steps], ["", "", ""])
        self.assertEqual(steps[0].text, "Wait until the export finishes.")

    def test_size_is_limited(self):
        self.assertEqual(len(guide.parse_steps("Click A\n" * 5000)), guide.MAX_STEPS)
        self.assertEqual(guide.parse_steps("  \n \n"), [])


class FindTests(unittest.TestCase):
    menu = screen([(0, "Tệp"), (60, "Chỉnh sửa"), (160, "Lớp")], [(0, "Gộp xuống dưới"), (200, "Ctrl+E")], [(0, "Lưu thành…")])

    def test_the_translation_is_found_inside_a_menu_bar(self):
        answer = guide.find(["Edit", "Chỉnh sửa"], self.menu)
        self.assertEqual(answer.status, guide.FOUND)
        self.assertEqual((answer.hits[0].candidate.text, answer.hits[0].candidate.box[0]), ("Chỉnh sửa", 60))

    def test_an_untranslated_label_a_small_misreading_and_case(self):
        self.assertEqual(guide.find(["Merge Down", "Gộp xuống"], screen([(0, "merge down")])).status, guide.FOUND)
        self.assertEqual(guide.find(["Gộp xuống dưới"], screen([(0, "Gộp xuông dưới")])).status, guide.FOUND)

    def test_part_of_a_longer_label_is_another_control(self):
        self.assertEqual(guide.find(["Save"], screen([(0, "Save As")])).status, guide.MISSING)
        self.assertEqual(guide.find(["Lưu"], self.menu).status, guide.MISSING)
        both = guide.find(["Save"], screen([(0, "Save As")], [(0, "Save")]))
        self.assertEqual((both.status, both.hits[0].candidate.box[1]), (guide.FOUND, 40))

    def test_an_icon_read_as_a_symbol_does_not_hide_the_label(self):
        self.assertEqual(guide.find(["Save"], screen([(0, "© Save")])).status, guide.FOUND)

    def test_missing_similar_and_numbered_controls_are_refused(self):
        self.assertEqual(guide.find(["Print", "In"], self.menu).status, guide.MISSING)
        self.assertEqual(guide.find(["Import"], screen([(0, "Export")])).status, guide.MISSING)
        self.assertEqual(guide.find(["Background layer 1"], screen([(0, "Background layer 2")])).status, guide.MISSING)
        for nothing in ([], ["", " "]):
            self.assertEqual(guide.find(nothing, self.menu).status, guide.MISSING)
        self.assertEqual(guide.find(["Save"], []).status, guide.MISSING)

    def test_suggestions_are_whole_similar_texts(self):
        seen = screen([(0, "Export audio")], [(0, "Import audio")], [(0, "Export audio as")], [(0, "Export audios")], [(0, "Print")])
        texts = [h.candidate.text for h in guide.suggest(["Export radio"], seen)]
        self.assertEqual((len(texts), texts[0]), (guide.MAX_SHOWN, "Export audio"))
        self.assertNotIn("Print", texts)
        self.assertEqual(guide.suggest(["Layer 1"], screen([(0, "Layer 2")])), ())           # another number is another thing
        self.assertEqual(guide.suggest([""], seen), ())

    def test_the_same_label_twice_is_ambiguous(self):
        answer = guide.find(["OK"], screen(*[[(0, "OK")]] * 5))
        self.assertEqual((answer.status, len(answer.hits)), (guide.AMBIGUOUS, guide.MAX_SHOWN))


class PackTests(unittest.TestCase):
    def test_every_language_has_a_pack(self):
        self.assertEqual(set(OCR_PACKS), set(LANG_MAP))
        self.assertEqual(set(OCR_PACKS.values()), set(PREFERRED_OCR_LANGS))


class CardTests(unittest.TestCase):
    def test_the_card_avoids_the_framed_place(self):
        area = (0, 0, 1000, 800)
        self.assertEqual(guide.card_corner((300, 100), area, []), (684, 684))
        self.assertEqual(guide.card_corner((300, 100), area, [(900, 700, 50, 20)]), (16, 684))
        self.assertEqual(guide.card_corner((300, 100), area, [area]), (684, 684))


if __name__ == "__main__":
    unittest.main()
