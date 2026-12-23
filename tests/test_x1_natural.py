"""X1 v2 (leave one program out): the arms, ties, verdict rule and the link to the app's own glossary rule, on invented data."""
import itertools
import random
import unittest

from core.glossary import Glossary
from experiments import x1_natural as x1

F = frozenset
DOMAIN = {"a1": "design", "a2": "design", "b1": "ide", "b2": "ide", "b3": "ide", "c1": "office"}


def programs(names=DOMAIN):
    return [{"name": n, "domain": DOMAIN[n], "files": {}, "repository": ""} for n in names]


class ArmTests(unittest.TestCase):
    def test_context_wins_when_the_domain_has_its_own_word(self):
        given = {"a1": F({"layer"}), "a2": F({"layer"}), "b1": F({"tier"}), "b2": F({"tier"}), "b3": F({"tier"})}
        case = x1.make_case("a1", "t", given, DOMAIN)
        self.assertEqual((case.frequent, case.context, case.wrong, case.contested), (0, 1, 0, True))
        self.assertEqual((case.one_same, case.one_other), (1, 0))

    def test_the_held_out_answer_is_never_used_to_predict_itself(self):
        given = {"a1": F({"unique"}), "a2": F({"x"}), "b1": F({"y"})}
        case = x1.make_case("a1", "t", given, DOMAIN)
        self.assertEqual((case.frequent, case.context, case.wrong), (0, 0, 0))

    def test_ties_use_overall_votes_and_then_chance(self):
        self.assertEqual(x1.hit_rate({"a": F({"x"}), "b": F({"y"})}, {"a": F({"x"}), "b": F({"y"}), "c": F({"x"})}, F({"x"})), 1)
        self.assertEqual(x1.hit_rate({"a": F({"x"}), "b": F({"y"})}, {"a": F({"x"}), "b": F({"y"})}, F({"x"})), 0.5)

    def test_cases_need_both_kinds_of_programs(self):
        self.assertIsNone(x1.make_case("a1", "t", {"a1": F({"x"}), "a2": F({"x"})}, DOMAIN))
        self.assertIsNone(x1.make_case("a1", "t", {"a1": F({"x"}), "b1": F({"x"})}, DOMAIN))

    def test_other_team_never_predicts_from_a_team_mate(self):
        answers = {"t": {"a1": F({"x"}), "a2": F({"x"}), "b1": F({"x"}), "b2": F({"y"})}}
        cases = x1.make_cases(answers, DOMAIN, F({"a1", "a2"}))
        self.assertEqual({c.program for c in cases}, {"b1", "b2"})             # a1 / a2 lose their only same-domain program


class EstimatorTests(unittest.TestCase):
    def test_no_bias_when_the_answers_are_dealt_at_random(self):
        """Exact enumeration: over every way to deal the answers, breaking a tie by domain must gain exactly nothing. (The first version lost 1/6.)"""
        names, domain = ("a1", "a2", "b1"), DOMAIN
        answers = {f"t{i}": dict(zip(names, deal)) for i, deal in enumerate(itertools.permutations((F({"x"}), F({"x"}), F({"y"}))))}
        cases = [c for c in x1.make_cases(answers, domain) if c.contested]
        gain = {t: [c.context - c.frequent for c in cases if c.term == t] for t in answers}
        self.assertAlmostEqual(sum(sum(v) / len(v) for v in gain.values()), 0)

    def test_shuffling_keeps_the_programs_and_the_answers_of_a_term(self):
        given = {"a1": F({"x"}), "a2": F({"y"}), "b1": F({"y"})}
        new = x1.shuffled({"t": given}, random.Random(1))["t"]
        self.assertEqual((set(new), sorted(map(sorted, new.values()))), (set(given), sorted(map(sorted, given.values()))))


class InferenceTests(unittest.TestCase):
    def test_no_effect_is_not_reported_as_one_and_a_planted_effect_is_found(self):
        for effect, expected in ((0.0, False), (0.6, True)):
            rng, answers = random.Random(5), {}
            for i in range(300):
                own = {d: rng.choice("xyz") for d in ("design", "ide", "office")}
                answers[f"t{i}"] = {p: F({own[DOMAIN[p]] if rng.random() < effect else rng.choice("xyz")}) for p in DOMAIN}
            cases = [c for c in x1.make_cases(answers, DOMAIN) if c.contested]
            row = x1.compare(cases, "frequent", "context", 1, 500)
            row["permutation_p_holm"] = row["permutation_p"]
            wrong = x1.compare(cases, "wrong", "context", 1, 500)
            self.assertEqual(x1.verdict(row, wrong).startswith("supported"), expected, (effect, row))

    def test_verdict_rule(self):
        good = {"permutation_p_holm": 0.01, "ci95_lo": 0.03, "gain": 0.08, "program_ci95_lo": 0.01}
        ok = {"ci95_lo": 0.02}
        self.assertEqual(x1.verdict(good, ok), "supported")
        self.assertEqual(x1.verdict({**good, "program_ci95_lo": -0.01}, ok), "supported for these programs only")
        self.assertEqual(x1.verdict({**good, "gain": 0.04}, ok), "refuted: real but too small to matter")
        self.assertEqual(x1.verdict({**good, "permutation_p_holm": 0.2}, ok), "refuted: no gain shown")
        self.assertEqual(x1.verdict(good, {"ci95_lo": -0.01}), "refuted: not better than a wrong domain")


class AppRuleTests(unittest.TestCase):
    def test_the_context_arm_follows_the_rule_of_the_real_glossary(self):
        glossary = Glossary(data={"1": {"en": "Layer", "vi": "tier", "context": "ide"}, "2": {"en": "Layer", "vi": "layer", "context": "design"}})
        given = {"a1": F({"layer"}), "a2": F({"layer"}), "b1": F({"tier"}), "b2": F({"tier"})}
        for program in ("a1", "b1"):
            picked = glossary.lookup("Layer", "vi", DOMAIN[program]).translated
            self.assertEqual(x1.make_case(program, "layer", given, DOMAIN).context, float(picked in given[program]))


if __name__ == "__main__":
    unittest.main()
