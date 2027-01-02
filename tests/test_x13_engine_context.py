"""X13 (RQ11): cases, requests and verdicts, on invented labels and with a stub instead of the language model."""
import functools
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.engines.base import EngineContext, EngineError, ErrorKind
from experiments import stats
from experiments import x13_engine_context as x13

DOMAIN = {"paint": "design", "draw": "design", "coder": "ide", "player": "media"}
NAMES = {name: name.title() for name in DOMAIN}


def po(*pairs):
    return "\n\n".join(f'msgid "{source}"\nmsgstr "{target}"' for source, target in pairs)


def invented(n=40):
    """Every term has one meaning in design programs and another elsewhere; each program also has a longer label with the term."""
    shown = {}
    for program, domain in DOMAIN.items():
        pairs = []
        for i in range(n):
            term = f"word{chr(97 + i // 26)}{chr(97 + i % 26)}"
            meaning = f"{'hình' if domain == 'design' else 'mã'} {term[4:]}"
            pairs += [(f"_{term.title()}", meaning), (f"New {term.title()}...", f"{meaning} mới")]
        shown[program] = x13.read_program(po(*pairs), "vi")
    terms = sorted({label.term for label in shown["paint"] if " " not in label.term})
    return shown, terms


def items():
    shown, terms = invented()
    return [i for lang in x13.LANGS for i in x13.make_items(shown, terms, DOMAIN, lang, 1)]


class CaseTests(unittest.TestCase):
    def test_labels_are_read_as_a_user_sees_them(self):
        shown = x13.read_program(po(("_New Layer...", "Lớp _mới…"), ("OK", "OK"), ("%d files", "%d tệp"), ("a b c d e f", "x")), "vi")
        self.assertEqual(shown, [x13.Shown("new layer", "New Layer", "Lớp mới")])

    def test_a_term_is_found_as_a_whole_word_only(self):
        self.assertTrue(x13.contains("merge cell range", "cell"))
        self.assertFalse(x13.contains("cancelled cells", "cell"))

    def test_terms_explained_by_the_prompt_are_left_out(self):
        self.assertEqual(x13.EXPLAINED, {"branch"})
        answers = {t: {"a": frozenset("x"), "b": frozenset("y")} for t in ("branch", "cell")}
        answers["same"] = {"a": frozenset("x"), "b": frozenset("x")}
        self.assertEqual(x13.contested(answers, frozenset(("branch", "cell", "same", "absent"))), ["cell"])

    def test_the_test_label_is_never_the_saved_term(self):
        found = items()
        self.assertEqual({i.part for i in found}, {"label", "saved"})
        for item in found:
            if item.part == "saved":
                self.assertNotEqual(item.text.casefold(), item.term)
                self.assertNotIn(x13.pilot.normalise_answer(item.entry[1], item.lang), item.gold)
                self.assertNotEqual(item.entry[1], item.other[1])
            else:
                self.assertNotEqual(DOMAIN[item.wrong], DOMAIN[item.program])

    def test_draws_do_not_depend_on_the_other_terms(self):
        shown, terms = invented()
        alone = x13.make_items(shown, terms[3:4], DOMAIN, "vi", 1)
        self.assertEqual(alone, [i for i in x13.make_items(shown, terms, DOMAIN, "vi", 1) if i.term == terms[3]])
        self.assertLessEqual(len({i.program for i in alone if i.part == "label"}), x13.PROGRAMS_PER_TERM["label"])


class RequestTests(unittest.TestCase):
    def test_arms_differ_only_in_what_they_should(self):
        label = x13.Item("label", "vi", "player", "track", "Track", frozenset(("x",)), wrong="coder")
        arms = x13.contexts(label, DOMAIN, NAMES)
        self.assertEqual((arms["plain"].app_label, arms["plain"].domain), ("", ""))
        self.assertEqual((arms["app"].app_label, arms["app"].domain), ("Player", ""))          # "media" is no domain of the application
        self.assertEqual((arms["wrong"].app_label, arms["wrong"].domain), ("Coder", "ide"))
        saved = label._replace(part="saved", entry=("Track", "a"), other=("Track", "b"))
        arms = x13.contexts(saved, DOMAIN, NAMES)
        self.assertEqual([arms[a].glossary_terms for a in ("app", "saved", "other")], [(), (("Track", "a"),), (("Track", "b"),)])
        self.assertEqual(len({(c.app_label, c.domain) for c in arms.values()}), 1)

    def test_an_outage_is_not_a_wrong_answer(self):
        with tempfile.TemporaryDirectory() as folder:
            path, engine = Path(folder) / "answers.jsonl", mock.Mock(model="m")
            ask = x13.Cached(engine, path)
            engine.translate_batch.side_effect = EngineError("down", ErrorKind.NETWORK)
            with self.assertRaises(EngineError):
                ask("Cell", "vi", EngineContext())
            engine.translate_batch.side_effect = EngineError("no list", ErrorKind.BAD_RESPONSE)
            self.assertIsNone(ask("Cell", "vi", EngineContext()))
            engine.translate_batch.side_effect = [["Ô"]]
            self.assertEqual(ask("Cell", "vi", EngineContext(app_label="Calc")), "Ô")
            again = x13.Cached(mock.Mock(model="m"), path)
            self.assertEqual(again("Cell", "vi", EngineContext(app_label="Calc")), "Ô")
            self.assertIsNone(again("Cell", "vi", EngineContext()))
            again.engine.translate_batch.assert_not_called()


class VerdictTests(unittest.TestCase):
    def test_score(self):
        self.assertEqual(x13.score(None, frozenset(("ô",)), "vi"), (0, 0))
        self.assertEqual(x13.score("Ô.", frozenset(("ô", "tế bào")), "vi"), (.5, 1))

    def test_rule(self):
        good = {"n_terms": 30, "permutation_p_holm": .01, "ci95_lo": .02, "gain": .06, "program_ci95_lo": .01}
        langs = [{"gain": .1}, {"gain": .02}]
        self.assertEqual(x13.verdict(good, good, langs), "supported")
        self.assertEqual(x13.verdict({**good, "program_ci95_lo": 0}, good, langs), "supported for these programs only")
        self.assertEqual(x13.verdict({**good, "n_terms": 29}, good, langs), "too few terms")
        for change in ({"permutation_p_holm": .05}, {"ci95_lo": 0}, {"gain": .049}):
            self.assertTrue(x13.verdict({**good, **change}, good, langs).startswith("refuted"), change)
        self.assertEqual(x13.verdict(good, {"ci95_lo": 0}, langs), "refuted: not better than the control")
        for other in ([{"gain": .1}], [{"gain": .1}, {"gain": 0}]):
            self.assertEqual(x13.verdict(good, good, other), "refuted: not in both languages")

    def run_with(self, ask):
        found = items()
        with mock.patch.object(stats, "sign_flip_permutation_test", functools.partial(stats.sign_flip_permutation_test, reps=200)):
            return x13.evaluate(found, x13.answer_all(found, ask, DOMAIN, NAMES, {}), 1, 100)

    def test_a_model_that_uses_context_and_entries_is_supported(self):
        def ask(text, lang, context):
            design = context.app_label in ("Paint", "Draw")
            short = text.casefold().replace("new ", "")
            word = dict((s.casefold(), t) for s, t in context.glossary_terms).get(short, f"{'hình' if design else 'mã'} {short[4:]}")
            # without an entry the longer labels are translated with another word
            return word if " " not in text else f"{word} mới" if context.glossary_terms else "khác"
        found = self.run_with(ask)
        self.assertTrue(all(v.startswith("supported") for v in found["verdicts"].values()), found["verdicts"])
        self.assertEqual(found["unusable_answers"], {})

    def test_a_model_that_ignores_both_is_refuted(self):
        found = self.run_with(lambda text, lang, context: None if "New" in text else f"hình {text.casefold()[4:]}")
        self.assertEqual(set(found["verdicts"].values()), {"refuted: no gain shown"})
        self.assertEqual(set(found["unusable_answers"]), {"saved/app", "saved/other", "saved/saved"})


class ResultTests(unittest.TestCase):
    def test_typed_numbers_match_the_result_file(self):
        found = json.loads((x13.x1.ROOT / "results" / "x13_engine_context.json").read_text(encoding="utf-8"))
        self.assertEqual(found["verdicts"], {"H11a": "refuted: no gain shown", "H11b": "refuted: no gain shown"})
        text = (x13.x1.ROOT / "docs" / "research" / "QUESTIONS.md").read_text(encoding="utf-8").split("### Result of RQ11")[1].split("\n## ")[0]
        for row in found["comparisons"]:
            if row["measure"] == "exact" and row["group"] not in x13.LANGS and (row["a"], row["b"]) not in (("mt", "saved"), ("plain", "domain"), ("plain", "wrong")):
                gain, low, high = (f"{100 * row[k]:.1f}" for k in ("gain", "ci95_lo", "ci95_hi"))
                self.assertRegex(text, rf"{gain}(\*\*)? \[{low}, {high}\]")


class ConfigTests(unittest.TestCase):
    def test_every_program_has_a_name(self):
        names = json.loads(x13.CONFIG.read_text(encoding="utf-8"))["programs"]
        for path in (x13.pilot.SOURCES, x13.soft.HELDOUT):
            self.assertLessEqual({p["name"] for p in json.loads(path.read_text(encoding="utf-8"))["programs"]}, set(names))


if __name__ == "__main__":
    unittest.main()
