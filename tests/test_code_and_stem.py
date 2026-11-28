"""Monospace code blocks (indentation, fixed pitch, short code tokens) and STEM symbol preservation.

All fixtures are synthetic bounding boxes, so these tests need neither Tesseract nor Pillow.
"""
import unittest

from core import ocr_engine as oe
from core.ocr_engine import (OcrLine, OcrWord, estimate_fixed_pitch, glue_fixed_pitch_tokens, is_short_code_token,
                             layout_blocks, looks_like_code, merge_lines_into_blocks, should_merge,
                             words_from_tesseract_data, words_to_text)
from core.text_utils import (GREEK_MATH_SYMBOLS, MATH_OPERATOR_SYMBOLS, STEM_GLUE_GAP_RATIO, clean_cjk_spaces,
                             collapse_ws, decompose_ui_text, has_math_symbols, is_math_symbol, join_text,
                             normalize_for_match, pinyin_side, stem_spacing)


def W(text, left, top, width=None, height=14, conf=90.0):
    return OcrWord(text, left, top, width if width is not None else 8 * len(text), height, conf)


def line_of(text, left, top, width=None, height=14):
    return OcrLine([W(text, left, top, width, height)])


def data(*rows):
    """Tesseract ``image_to_data`` dict from ``(text, conf, left, top, width, height)`` rows."""
    keys = ("text", "conf", "left", "top", "width", "height")
    return {k: [r[i] for r in rows] for i, k in enumerate(keys)}


# One monospace "screen": every glyph advances 8 px. A real space is one full cell (+ bearings ~ 9 px), whereas the
# narrow "." / "(" glyphs leave only ~4 px next to the following token (the measured failure of Tesseract).
def mono_page():
    return [
        W("import", 10, 10, 48), W("numpy", 67, 10, 40),
        W("def", 10, 38, 24),
        W("return", 10, 66, 48), W("glossary.", 67, 66, 67), W("lookup(text)", 138, 66, 96),
        W("EXPLORER", 10, 94, 64),
    ]


class CodeDetectionTests(unittest.TestCase):
    def test_new_code_starts_and_operators(self):
        for line in ("self.cache = {}", "const x = 5", "let total = 0;", "async def run():", "await fetch(url)",
                     "function load() {", "lambda x: x + 1", "public static void main", "npm install numpy",
                     "Node* next = node->next", "std::vector<int> v", "if a == b", "x != y", "a => a + 1",
                     "while i <= n", "ok && ready", "a || b"):
            self.assertTrue(looks_like_code(line), line)

    def test_file_names_and_dotted_identifiers_are_code(self):
        for line in ("main.py", "ocr_engine.py", "package.json", "Dockerfile.dev.yml", "glossary.lookup",
                     "np.array", "self.backend(text)", "os.path.join(a, b)"):
            self.assertTrue(looks_like_code(line), line)

    def test_ordinary_prose_and_ui_labels_are_not_code(self):
        for line in ("Debug Console", "Source Control", "Spaces: 4".replace(":", ""), "Settings",
                     "let the river carry us toward the sea", "with the sun setting behind the hills",
                     "try again later", "using your keyboard shortcuts", "type a message and press enter",
                     "Chapter 3. And so it begins", "Dr. Smith arrived"):
            self.assertFalse(looks_like_code(line), line)

    def test_english_words_need_a_code_symbol_to_count_as_code(self):
        self.assertFalse(looks_like_code("let it be"))
        self.assertTrue(looks_like_code("let it = be"))
        self.assertFalse(looks_like_code("with great power"))
        self.assertTrue(looks_like_code("with open(path) as f"))

    def test_existing_rules_still_hold(self):
        for line in ("def translate(text, lang):", "import numpy as np", "return glossary.lookup(text)",
                     "git checkout -b feature", "#include <stdio.h>", "x = {}", "if ready:", "print(x);"):
            self.assertTrue(looks_like_code(line), line)
        self.assertFalse(looks_like_code(""))

    def test_a_lowercase_file_name_is_no_longer_merged_into_the_label_above_it(self):
        lines = [line_of("Debug Console", 10, 10, 104), line_of("main.py", 10, 38, 56)]
        self.assertEqual([b.text for b in merge_lines_into_blocks(lines)], ["Debug Console", "main.py"])


class IndentationTests(unittest.TestCase):
    PREV = line_of("The quick brown fox jumps over the lazy dog while the", 10, 10, 330)

    def test_flush_continuation_still_merges(self):
        nxt = line_of("sun sets slowly behind the distant hills", 10, 30, 250)
        self.assertTrue(should_merge(self.PREV, nxt, 14, 330))

    def test_indentation_jump_is_nesting_not_wrapping(self):
        nxt = line_of("sun sets slowly behind the distant hills", 34, 30, 250)       # +24 px > 0.8 * 14
        self.assertFalse(should_merge(self.PREV, nxt, 14, 330))

    def test_dedent_is_a_jump_too(self):
        prev = line_of("The quick brown fox jumps over the lazy dog while the", 34, 10, 306)
        nxt = line_of("sun sets slowly behind the distant hills", 10, 30, 250)
        self.assertFalse(should_merge(prev, nxt, 14, 330))

    def test_threshold_is_point_eight_line_heights(self):
        just_below = line_of("sun sets slowly behind the distant hills", 10 + 11, 30, 250)   # 11 <= 11.2
        just_above = line_of("sun sets slowly behind the distant hills", 10 + 12, 30, 250)   # 12 > 11.2
        self.assertTrue(should_merge(self.PREV, just_below, 14, 330))
        self.assertFalse(should_merge(self.PREV, just_above, 14, 330))

    def test_centred_text_is_not_mistaken_for_nesting(self):
        prev = line_of("A centred heading line of text", 40, 10, 300)
        nxt = line_of("and its shorter second line", 80, 30, 220)                       # centres coincide
        self.assertTrue(should_merge(prev, nxt, 14, 300))

    def test_nested_tree_items_stay_separate(self):
        lines = [line_of("tests folder", 10, 10, 96), line_of("helper modules", 34, 38, 112),
                 line_of("fixtures data", 58, 66, 104)]
        self.assertEqual(len(merge_lines_into_blocks(lines)), 3)

    def test_nested_code_is_split_one_statement_per_block(self):
        lines = [line_of("def lookup(self, text):", 10, 10, 184), line_of("if text in self.cache:", 42, 38, 176),
                 line_of("return self.cache[text]", 74, 66, 184), line_of("return None", 42, 94, 88)]
        self.assertEqual([b.text for b in merge_lines_into_blocks(lines)],
                         ["def lookup(self, text):", "if text in self.cache:", "return self.cache[text]",
                          "return None"])


class ShortCodeTokenTests(unittest.TestCase):
    def test_valid_short_tokens(self):
        for token in ("->", "::", "==", "!=", "=>", "<=", ">=", "&&", "||", "++", "+=", "()", "[]", "{}",
                      "i++", "x=1", "n+=2", "a[i]", "f()", "if", "fn", "def", "self", "None", "True",
                      "main.py", "os.path", "\u2264", "x\u22645", "\u03b1+\u03b2", "\u221e"):
            self.assertTrue(is_short_code_token(token), token)

    def test_noise_is_not_a_code_token(self):
        for noise in ("", "   ", "oO", "ee", "II", "|", "_", "\u00a9", "..", "ab", "xy", "a very long ordinary sentence"):
            self.assertFalse(is_short_code_token(noise), repr(noise))

    def test_weak_valid_tokens_survive_line_gating(self):
        for token in ("->", "i++", "x=1", "\u2264", "f()"):
            blocks = layout_blocks([W(token, 10, 10, 8 * len(token), conf=20.0)])
            self.assertEqual([b.text for b in blocks], [token], token)

    def test_weak_noise_is_still_dropped_by_gating(self):
        for noise in ("oO", "ee", "|", "\u00a9", "..", "II"):
            self.assertEqual(layout_blocks([W(noise, 10, 10, 8 * len(noise), conf=12.0)]), [], noise)

    def test_a_weak_file_name_keeps_surviving_through_the_alnum_rule(self):
        blocks = layout_blocks([W("main.py", 10, 10, 56, conf=0.0)])
        self.assertEqual([b.text for b in blocks], ["main.py"])

    def test_a_confident_word_still_rescues_weak_neighbours(self):
        words = [W("Delete", 10, 10, 48), W("Ctri+J", 70, 10, 48, conf=10.0)]
        self.assertEqual(len(layout_blocks(words)), 1)


class StrayFilterTests(unittest.TestCase):
    """``words_from_tesseract_data`` drops weak 1-2 char symbols, except valid operators / STEM symbols."""

    def texts(self, *rows):
        return [w.text for w in words_from_tesseract_data(data(*rows), 0.0)]

    def test_weak_code_operator_survives(self):
        self.assertEqual(self.texts(("->", 50, 10, 10, 16, 12)), ["->"])
        self.assertEqual(self.texts(("::", 40, 10, 10, 12, 12)), ["::"])

    def test_every_listed_stem_symbol_survives_a_moderate_confidence(self):
        for symbol in GREEK_MATH_SYMBOLS + MATH_OPERATOR_SYMBOLS:
            self.assertEqual(self.texts((symbol, 40, 10, 10, 8, 12)), [symbol], symbol)

    def test_very_weak_symbols_are_still_noise(self):
        self.assertEqual(self.texts(("->", 30, 10, 10, 16, 12)), [])
        self.assertEqual(self.texts(("\u2264", 30, 10, 10, 8, 12)), [])

    def test_border_noise_is_still_dropped(self):
        self.assertEqual(self.texts(("|", 40, 5, 10, 4, 12), ("Hello", 90, 10, 10, 40, 12)), ["Hello"])

    def test_equals_between_two_operands_is_restored(self):
        rows = [("lim", 89, 10, 10, 24, 14), ("=", 33, 40, 14, 12, 6), ("1", 33, 56, 10, 8, 14)]
        self.assertEqual(self.texts(*rows), ["lim", "=", "1"])

    def test_original_order_is_kept(self):
        rows = [("x", 90, 10, 10, 8, 14), ("<=", 25, 24, 14, 16, 6), ("10", 90, 46, 10, 16, 14)]
        self.assertEqual(self.texts(*rows), ["x", "<=", "10"])

    def test_the_operator_must_have_neighbours_on_both_sides(self):
        self.assertEqual(self.texts(("=", 33, 10, 14, 12, 6), ("1", 90, 28, 10, 8, 14)), ["1"])     # row start
        self.assertEqual(self.texts(("1", 90, 10, 10, 8, 14), ("=", 33, 24, 14, 12, 6)), ["1"])     # row end

    def test_one_neighbour_must_be_confident(self):
        rows = [("a", 30, 10, 10, 8, 14), ("=", 33, 24, 14, 12, 6), ("b", 30, 42, 10, 8, 14)]
        self.assertEqual(self.texts(*rows), ["a", "b"])

    def test_neighbours_must_share_the_row(self):
        rows = [("a", 90, 10, 10, 8, 14), ("=", 33, 24, 60, 12, 6), ("b", 90, 42, 10, 8, 14)]
        self.assertEqual(self.texts(*rows), ["a", "b"])

    def test_hopelessly_weak_operator_is_dropped_even_between_words(self):
        rows = [("a", 90, 10, 10, 8, 14), ("=", 10, 24, 14, 12, 6), ("b", 90, 42, 10, 8, 14)]
        self.assertEqual(self.texts(*rows), ["a", "b"])

    def test_only_arithmetic_operators_qualify_not_borders(self):
        for border in ("|", "_", "-" * 0 + "\u2014", "."):
            rows = [("a", 90, 10, 10, 8, 14), (border, 33, 24, 14, 12, 6), ("b", 90, 42, 10, 8, 14)]
            self.assertEqual(self.texts(*rows), ["a", "b"], border)

    def test_two_char_relations_and_math_symbols_between_operands(self):
        for op in (">=", "!=", "\u2248", "\u2260"):
            rows = [("a", 90, 10, 10, 8, 14), (op, 25, 24, 14, 14, 8), ("b", 90, 44, 10, 8, 14)]
            self.assertEqual(self.texts(*rows), ["a", op, "b"], op)


class FixedPitchTests(unittest.TestCase):
    def test_monospace_page_is_detected(self):
        self.assertAlmostEqual(estimate_fixed_pitch(mono_page()), 8.0, places=2)

    def test_proportional_text_is_not(self):
        words = [W("Delete", 10, 10, 40), W("browsing", 62, 10, 64), W("data", 138, 10, 24),
                 W("history", 10, 38, 49), W("Settings", 72, 38, 58), W("Extensions", 142, 38, 70)]
        self.assertIsNone(estimate_fixed_pitch(words))

    def test_equal_widths_but_prose_gaps_are_not_monospace(self):
        words = [W("alpha", 10, 10, 40), W("bravo", 54, 10, 40), W("delta", 98, 10, 40), W("gamma", 142, 10, 40),
                 W("omega", 186, 10, 40)]                                       # gap 4 px = half a cell
        self.assertIsNone(estimate_fixed_pitch(words))

    def test_too_few_words_is_no_evidence(self):
        self.assertIsNone(estimate_fixed_pitch(mono_page()[:3]))
        self.assertIsNone(estimate_fixed_pitch([]))

    def test_weak_words_do_not_vote(self):
        weak = [W(w.text, w.left, w.top, w.width, conf=10.0) for w in mono_page()]
        self.assertIsNone(estimate_fixed_pitch(weak))

    def test_pixel_rounding_noise_is_tolerated(self):
        words = [W("import", 10, 10, 47), W("numpy", 67, 10, 41), W("def", 10, 38, 23), W("return", 10, 66, 49),
                 W("EXPLORER", 10, 94, 66)]
        self.assertIsNotNone(estimate_fixed_pitch(words))

    def test_dot_split_identifiers_are_glued(self):
        glued = glue_fixed_pitch_tokens([W("glossary.", 67, 66, 67), W("lookup(text)", 138, 66, 96)], 8.0)
        self.assertEqual([w.text for w in glued], ["glossary.lookup(text)"])
        self.assertEqual((glued[0].left, glued[0].width), (67, 167))

    def test_file_name_split_at_the_dot(self):
        glued = glue_fixed_pitch_tokens([W("main.", 10, 10, 35), W("py", 49, 10, 16, conf=70.0)], 8.0)
        self.assertEqual([w.text for w in glued], ["main.py"])

    def test_dot_as_its_own_token(self):
        glued = glue_fixed_pitch_tokens([W("glossary", 10, 10, 64), W(".", 78, 10, 3), W("lookup", 85, 10, 48)], 8.0)
        self.assertEqual([w.text for w in glued], ["glossary.lookup"])

    def test_bracket_hugging_a_name_is_glued(self):
        glued = glue_fixed_pitch_tokens([W("backend", 10, 10, 56), W("(text)", 70, 10, 48)], 8.0)
        self.assertEqual([w.text for w in glued], ["backend(text)"])

    def test_a_real_space_is_a_whole_cell_and_is_kept(self):
        glued = glue_fixed_pitch_tokens([W("return", 10, 10, 48), W("glossary", 67, 10, 64)], 8.0)
        self.assertEqual([w.text for w in glued], ["return", "glossary"])
        sentence = glue_fixed_pitch_tokens([W("Done.", 10, 10, 35), W("Next", 54, 10, 32)], 8.0)   # gap 9 px
        self.assertEqual([w.text for w in sentence], ["Done.", "Next"])

    def test_non_identifier_boundaries_are_left_alone(self):
        words = [W("x", 10, 10, 8), W("=", 15, 10, 8), W("5", 20, 10, 8)]
        self.assertEqual(len(glue_fixed_pitch_tokens(words, 8.0)), 3)

    def test_confidence_of_a_merged_token_is_length_weighted(self):
        glued = glue_fixed_pitch_tokens([W("main.", 10, 10, 35, conf=0.0), W("py", 49, 10, 16, conf=100.0)], 8.0)
        self.assertAlmostEqual(glued[0].conf, 100.0 * 2 / 7, places=3)

    def test_degenerate_input(self):
        self.assertEqual(glue_fixed_pitch_tokens([], 8.0), [])
        self.assertEqual(len(glue_fixed_pitch_tokens([W("a.", 10, 10, 10), W("b", 14, 10, 8)], 0.0)), 2)

    def test_layout_rebuilds_the_identifier_on_a_monospace_page(self):
        texts = [b.text for b in layout_blocks(mono_page())]
        self.assertIn("return glossary.lookup(text)", texts)

    def test_layout_never_glues_a_sentence_boundary_on_a_proportional_page(self):
        words = [W("Delete", 10, 10, 40), W("browsing", 62, 10, 64), W("data", 138, 10, 24),
                 W("Finished.", 10, 38, 66), W("Next", 80, 38, 28), W("history", 10, 66, 49),
                 W("Settings", 72, 66, 58)]
        self.assertIn("Finished. Next", [b.text for b in layout_blocks(words)])


class StemSpacingTests(unittest.TestCase):
    def test_function_application_closes_the_gap(self):
        self.assertEqual(words_to_text([W("f", 10, 10, 6), W("(x)", 19, 10, 24)]), "f(x)")
        self.assertEqual(words_to_text([W("log", 10, 10, 24), W("(n)", 37, 10, 24)]), "log(n)")
        self.assertEqual(words_to_text([W("\u03c3", 10, 10, 6), W("(x)", 19, 10, 24)]), "\u03c3(x)")

    def test_subscripts_and_superscripts_stay_attached(self):
        self.assertEqual(words_to_text([W("x", 10, 10, 7), W("_1", 20, 10, 16)]), "x_1")
        self.assertEqual(words_to_text([W("x", 10, 10, 7), W("^2", 20, 10, 16)]), "x^2")
        self.assertEqual(words_to_text([W("x_", 10, 10, 14), W("1", 27, 10, 8)]), "x_1")

    def test_big_o_notation_keeps_its_internal_spaces(self):
        words = [W("O(n", 10, 10, 24), W("log", 38, 10, 24), W("n)", 66, 10, 16)]
        self.assertEqual(words_to_text(words), "O(n log n)")

    def test_brackets_hug_their_content_when_they_touch(self):
        self.assertEqual(words_to_text([W("(", 10, 10, 4), W("x", 16, 10, 7)]), "(x")
        self.assertEqual(words_to_text([W("n", 10, 10, 7), W(")", 19, 10, 4)]), "n)")

    def test_greek_symbols_and_relations_keep_clean_spacing(self):
        self.assertEqual(words_to_text([W("\u03b1", 10, 10, 8), W("+", 26, 10, 8), W("\u03b2", 42, 10, 8)]), "\u03b1 + \u03b2")
        self.assertEqual(words_to_text([W("x", 10, 10, 8), W("\u2264", 26, 10, 8), W("y", 42, 10, 8)]), "x \u2264 y")
        self.assertEqual(words_to_text([W("\u0394", 10, 10, 9), W("x", 26, 10, 8), W("\u2248", 42, 10, 8), W("0", 58, 10, 8)]),
                         "\u0394 x \u2248 0")

    def test_real_spaces_are_never_removed(self):
        self.assertEqual(words_to_text([W("f", 10, 10, 6), W("(x)", 24, 10, 24)]), "f (x)")          # gap 8: a real space
        self.assertEqual(words_to_text([W("for", 10, 10, 24), W("_", 42, 10, 8), W("in", 58, 10, 16)]), "for _ in")
        self.assertEqual(words_to_text([W("a", 10, 10, 8), W("^", 26, 10, 8), W("b", 42, 10, 8)]), "a ^ b")

    def test_prose_is_not_mistaken_for_a_function_call(self):
        for article in ("a", "A", "I"):
            self.assertEqual(join_text(article, "(very", tight=True), f"{article} (very")
        self.assertEqual(join_text("word", "(note)", tight=True), "word (note)")

    def test_join_text_default_behaviour_is_unchanged(self):
        self.assertEqual(join_text("f", "(x)"), "f (x)")
        self.assertEqual(join_text("x", "_1"), "x _1")
        self.assertEqual(join_text("hello", "world"), "hello world")
        self.assertEqual(join_text("", "a"), "a")
        self.assertEqual(join_text("a", ""), "a")
        self.assertEqual(join_text("\u8bbe", "\u7f6e"), "\u8bbe\u7f6e")

    def test_stem_spacing_opinions(self):
        self.assertIs(stem_spacing("f", "(x)"), False)
        self.assertIs(stem_spacing("max", "(a, b)"), False)
        self.assertIs(stem_spacing("sum", "_i"), False)
        self.assertIs(stem_spacing("x^", "2"), False)
        self.assertIs(stem_spacing("(", "x"), False)
        self.assertIs(stem_spacing("x", ")"), False)
        self.assertIsNone(stem_spacing("hello", "world"))
        self.assertIsNone(stem_spacing("word", "(note)"))
        self.assertIsNone(stem_spacing("", "x"))
        self.assertIsNone(stem_spacing("x", ""))

    def test_the_glue_threshold_sits_between_a_kerning_gap_and_a_word_space(self):
        self.assertGreater(STEM_GLUE_GAP_RATIO, oe.SPACE_GAP_RATIO)
        self.assertLess(STEM_GLUE_GAP_RATIO, 0.5)


class StemSymbolTests(unittest.TestCase):
    def test_every_requested_symbol_is_recognised(self):
        for symbol in "\u03b1\u03b2\u03b3\u0394\u03a3\u03b8\u03bb\u03c0\u03a9\u00b5\u221e\u2264\u2265\u2260\u2248":
            self.assertTrue(is_math_symbol(symbol), symbol)
            self.assertTrue(has_math_symbols(f"x {symbol} y"), symbol)
        self.assertEqual(len(GREEK_MATH_SYMBOLS + MATH_OPERATOR_SYMBOLS), 15)

    def test_common_variants_are_recognised_too(self):
        for symbol in ("\u03bc", "\u2126", "\u2206", "\u00b1", "\u00d7", "\u00f7", "\u221a", "\u2208", "\u2211", "\u2192"):
            self.assertTrue(is_math_symbol(symbol), symbol)

    def test_ordinary_characters_are_not_symbols(self):
        for ch in ("a", "Z", "5", "+", "=", "(", "_", " ", "", "\u4e2d", "ab", "\u03b1\u03b2"):
            self.assertFalse(is_math_symbol(ch), repr(ch))
        self.assertFalse(has_math_symbols("plain ascii (x_1) = 5"))

    def test_symbols_and_compact_expressions_survive_text_normalisation_unchanged(self):
        for text in ("f(x)", "x_1", "O(n log n)", "f(x) = \u03b1 + \u03b2 \u2264 \u03a3", "\u0394x \u2248 0, \u221e \u2260 \u03c0",
                     "\u03b8 = 2\u03c0/\u03bb", "\u00b5 = 5 \u03a9", "a_i != b_j", "T(n) = 2T(n/2) + n"):
            self.assertEqual(collapse_ws(clean_cjk_spaces(text)), text)           # what the translator sends / shows

    def test_matching_form_folds_compatibility_variants_on_purpose(self):
        # The glossary key is NFKC + casefold: the micro sign (U+00B5) and Greek mu (U+03BC) must find each other.
        self.assertEqual(normalize_for_match("\u00b5"), normalize_for_match("\u03bc"))
        self.assertEqual(decompose_ui_text("\u00b5").core, "\u03bc")
        for text in ("f(x) = \u03b1 + \u03b2 \u2264 \u03a3", "\u0394x \u2248 0, \u221e \u2260 \u03c0", "O(n log n)", "x_1"):
            self.assertEqual(decompose_ui_text(text).core, text)

    def test_math_next_to_chinese_keeps_its_spaces(self):
        self.assertEqual(clean_cjk_spaces("\u8bbe f(x) \u4e3a\u51fd\u6570"), "\u8bbe f(x) \u4e3a\u51fd\u6570")

    def test_pinyin_side(self):
        self.assertEqual(pinyin_side("\u8bbe\u7f6e", "Settings", "sh\u00e8 zh\u00ec"), "source")
        self.assertEqual(pinyin_side("Settings", "\u8bbe\u7f6e", "sh\u00e8 zh\u00ec"), "translation")
        self.assertEqual(pinyin_side("\u8bbe\u7f6e", "\u8a2d\u5b9a", "sh\u00e8 zh\u00ec"), "source")
        self.assertIsNone(pinyin_side("Settings", "C\u00e0i \u0111\u1eb7t", "sh\u00e8 zh\u00ec"))
        self.assertIsNone(pinyin_side("\u8bbe\u7f6e", "Settings", ""))


if __name__ == "__main__":
    unittest.main()
