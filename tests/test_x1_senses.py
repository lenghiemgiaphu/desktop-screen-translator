"""X1 v4 (terms with several meanings): the choice of the terms, the score and the verdict, on invented data."""
import random
import unittest

from experiments import x1_senses as senses

F = frozenset
DOMAIN = {"a1": "design", "a2": "design", "a3": "design", "b1": "ide", "b2": "ide", "b3": "ide", "c1": "office", "c2": "office"}


class TermSetTests(unittest.TestCase):
    def test_marked_needs_three_languages_and_half_of_them_without_the_target(self):
        def differs(flags):
            contexts = {lang: {"open": {"a1": {"": "x", "adj": "y" if d else "x"}}} for lang, d in flags.items()}
            return senses.context_differences(contexts)
        self.assertEqual(senses.marked_terms(differs({"vi": True, "ja": True, "fr": True, "de": False}), "ko"), {"open"})
        self.assertEqual(senses.marked_terms(differs({"vi": True, "ja": True, "fr": True}), "fr"), set())          # the target does not count
        flags = {"vi": True, "ja": True, "fr": True, "de": False, "es": False, "ru": False, "ko": False}
        self.assertEqual(senses.marked_terms(differs(flags), "zh_CN"), set())                                      # fewer than half

    def test_divergent_needs_every_other_language(self):
        def answers(flags):
            return senses.program_differences({lang: {"branch": {"a1": F("x"), "b1": F("y" if d else "xy")}} for lang, d in flags.items()})
        flags = {"vi": True, "ja": True, "fr": True, "de": True}
        self.assertEqual(senses.divergent_terms(answers(flags), "ko"), {"branch"})
        self.assertEqual(senses.divergent_terms(answers({**flags, "ko": False}), "ko"), {"branch"})
        self.assertEqual(senses.divergent_terms(answers({**flags, "ko": False}), "ru"), set())
        self.assertEqual(senses.divergent_terms(answers(flags), "vi"), set())                                      # only three languages left


class ScoreTests(unittest.TestCase):
    def test_a_guess_earns_one_of_the_meanings_of_the_program(self):
        given = {"a1": F({"open!", "opened"}), "a2": F({"open!"}), "b1": F({"opened"}), "b2": F({"opened"}), "c1": F({"other"})}
        case = next(c for c in senses.make_sense_cases({"open": given}, DOMAIN, "xx", 0) if c.program == "a1")
        self.assertEqual((case.context, case.frequent, case.ceiling, case.wrong), (0.5, 0.5, 0.5, 0.25))
        for c in senses.make_sense_cases({"open": given}, DOMAIN, "xx", 1):
            self.assertLessEqual(max(c.frequent, c.context, c.wrong, c.soft), c.ceiling)

    def test_programs_of_one_team_do_not_predict_each_other(self):
        given = {"a1": F({"x"}), "a2": F({"x"}), "a3": F({"y"}), "b1": F({"y"})}
        cases = senses.make_sense_cases({"t": given}, DOMAIN, "xx", 0, same_team=F({"a1", "a2"}))
        self.assertEqual(next(c for c in cases if c.program == "a1").context, 0)


class VerdictTests(unittest.TestCase):
    GOOD = {"n_terms": 30, "permutation_p_holm": 0.01, "ci95_lo": 0.02, "gain": 0.06, "program_ci95_lo": 0.01}

    def test_rule(self):
        wrong = {"ci95_lo": 0.01}
        self.assertEqual(senses.verdict(self.GOOD, wrong, 0.01), "supported")
        self.assertEqual(senses.verdict({**self.GOOD, "program_ci95_lo": 0}, wrong, 0.01), "supported for these programs only")
        self.assertEqual(senses.verdict({**self.GOOD, "n_terms": 29}, wrong, 0.01), "too few terms")
        for primary, against, p in (({**self.GOOD, "permutation_p_holm": 0.05}, wrong, 0.01), ({**self.GOOD, "ci95_lo": 0}, wrong, 0.01),
                                    ({**self.GOOD, "gain": 0.049}, wrong, 0.01), (self.GOOD, {"ci95_lo": 0}, 0.01), (self.GOOD, wrong, 0.05)):
            self.assertTrue(senses.verdict(primary, against, p).startswith("refuted"))

    def test_the_whole_evaluation_finds_a_planted_meaning_and_no_other(self):
        """Every team has its own style; with ``effect`` the domains also use the term for different things."""
        for effect in (False, True):
            rng, answers = random.Random(5), {}
            meaning = {(t, d): rng.choice("mn") for t in range(80) for d in set(DOMAIN.values())}
            personal = {(t, p): rng.choice("mn") for t in range(80) for p in DOMAIN}
            for lang in senses.LANGS:
                answers[lang] = {f"t{t}": {p: F({(meaning[t, DOMAIN[p]] if effect else personal[t, p]) + rng.choice("112")}) for p in DOMAIN}
                                 for t in range(80)}
            chosen = senses.program_differences(answers)
            sets = {"divergent": {lang: senses.divergent_terms(chosen, lang) for lang in senses.LANGS}}
            rows, summary = senses.evaluate(answers, sets, DOMAIN, 0.25, 1, 300, 30)
            self.assertEqual(summary["divergent"]["verdict"].startswith("supported"), effect, (summary, rows[0]))


if __name__ == "__main__":
    unittest.main()
