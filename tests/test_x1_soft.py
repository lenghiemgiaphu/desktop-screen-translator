"""X1 v3 (soft domain weight): the ranking rule, the selection of the weight and the verdict, on invented data."""
import random
import unittest

from experiments import x1_natural as x1
from experiments import x1_soft as soft

F = frozenset
DOMAIN = {"a1": "design", "a2": "design", "a3": "design", "b1": "ide", "b2": "ide", "b3": "ide", "c1": "office"}


class SoftRuleTests(unittest.TestCase):
    OTHERS = {"a2": F({"layer"}), "b1": F({"tier"}), "b2": F({"tier"}), "c1": F({"tier"})}

    def test_weight_zero_is_the_frequent_arm_and_a_large_weight_the_domain(self):
        same = {"a2": F({"layer"})}
        self.assertEqual([soft.soft_rate(same, self.OTHERS, F({"layer"}), w) for w in (0, 1, 2, 4)], [0, 0, 0.5, 1])
        answers = {"t": {**self.OTHERS, "a1": F({"layer"})}}
        for case in soft.make_soft_cases(answers, DOMAIN, "xx", 0):
            self.assertEqual((case.soft, case.soft_wrong), (case.frequent, case.frequent))

    def test_a_small_weight_only_breaks_ties(self):
        others = {"a2": F({"x"}), "b1": F({"y"})}
        self.assertEqual(soft.soft_rate({"a2": F({"x"})}, others, F({"x"}), 0), 0.5)
        self.assertEqual(soft.soft_rate({"a2": F({"x"})}, others, F({"x"}), 0.1), 1)

    def test_choice_of_the_weight(self):
        self.assertEqual(soft.choose_weight({0: [0.4, 0.6], 0.5: [0.6, 0.5], 1: [0.5, 0.6]}), 0.5)      # tie: the smaller one
        self.assertEqual(soft.choose_weight({0: [0.5], 1: [0.5]}), 0)

    def test_verdict_rule(self):
        good, wrong = {"permutation_p": 0.01, "ci95_lo": 0.005, "gain": 0.02}, {"ci95_lo": 0.001}
        self.assertEqual(soft.verdict(good, wrong, 5), "supported")
        for primary, against, langs in (({**good, "permutation_p": 0.05}, wrong, 6), ({**good, "ci95_lo": 0}, wrong, 6), ({**good, "gain": 0.009}, wrong, 6),
                                        (good, wrong, 4), (good, {"ci95_lo": 0}, 6)):
            self.assertTrue(soft.verdict(primary, against, langs).startswith("refuted"))

    def test_the_whole_evaluation_finds_a_planted_effect_and_no_other(self):
        for effect, expected in ((0.0, False), (0.7, True)):
            rng, by_lang = random.Random(3), {}
            for lang in soft.TEST_LANGS:
                answers = {}
                for i in range(60):
                    own = {d: rng.choice("xyz") for d in ("design", "ide", "office")}
                    answers[f"t{i}"] = {p: F({own[DOMAIN[p]] if rng.random() < effect else rng.choice("xyz")}) for p in DOMAIN}
                by_lang[lang] = soft.make_soft_cases(answers, DOMAIN, lang, 1)
            rows, result = soft.evaluate(by_lang, 1, 300)
            self.assertEqual(result == "supported", expected, (effect, result, rows[0]))
            self.assertEqual(len(rows), 3 + 2 * len(soft.TEST_LANGS))

    def test_development_and_test_languages_do_not_overlap(self):
        self.assertFalse(set(soft.DEV_LANGS) & set(soft.TEST_LANGS))
        self.assertEqual(soft.DEV_LANGS, x1.pilot.LANGS)


if __name__ == "__main__":
    unittest.main()
