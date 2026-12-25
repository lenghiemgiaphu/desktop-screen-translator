"""X8 (RQ7): marking up to three places, on invented labels. The numbers of the invented run stay in this test."""
import functools
import unittest
from unittest import mock

import numpy as np

from experiments import stats
from experiments import x7_guide as x7
from experiments import x8_shortlist as x8


class MarkTests(unittest.TestCase):
    def test_the_limit_keeps_nine_of_ten_targets(self):
        targets = np.arange(100) / 100
        self.assertAlmostEqual(x8.limit_for(targets), .10)
        self.assertEqual((targets >= x8.limit_for(targets)).mean(), .9)
        self.assertEqual(x8.limit_for([.5]), .5)

    def test_present_and_absent_screens(self):
        similarity = np.array([[.9, .1, .2, .3, .8], [.7, .1, .6, .5, .2], [.1, .2, .4, .3, .2], [.1, .1, .1, .6, .1]])
        found = x8.marks(similarity, .5)
        self.assertEqual(found.ranked.tolist(), [1, 0, 1, 1])
        self.assertEqual(found.shown.tolist(), [1, 0, 0, 1])               # the third target is first, but below the limit
        self.assertEqual(found.places.tolist(), [1, 3, 0, 1])
        self.assertEqual(found.empty.tolist(), [0, 0, 1, 1])               # on the first absent screen the stand-in (.8) is marked

    def test_ties_are_marked_in_random_order(self):
        found = x8.marks(np.zeros((4, 5)), 0)
        self.assertEqual((found.ranked.tolist(), found.places.tolist()), ([.75] * 4, [3] * 4))


class VerdictTests(unittest.TestCase):
    def test_finding(self):
        good = {"permutation_p_holm": .001, "ci95_lo": .02, "gain": .04, "program_ci95_lo": .01}
        self.assertEqual(x8.verdict_finding(good), "supported")
        self.assertEqual(x8.verdict_finding({**good, "program_ci95_lo": 0}), "supported for these programs only")
        for change in ({"permutation_p_holm": .05}, {"ci95_lo": 0}, {"gain": .029}):
            self.assertTrue(x8.verdict_finding({**good, **change}).startswith("refuted"), change)

    def test_every_seed_must_mark_well(self):
        good = {"shown": .85, "places": 2.0, "empty": .4}
        self.assertEqual(x8.verdict_marking([good] * 3), "supported")
        for change in ({"shown": .84}, {"places": 2.1}, {"empty": .39}):
            self.assertTrue(x8.verdict_marking([good, good, {**good, **change}]).startswith("refuted"), change)


class RunTests(unittest.TestCase):
    def test_the_data_was_not_scored_before(self):
        self.assertFalse(set(x8.LANGS) & set(x7.LANGS))
        self.assertTrue(set(x8.BASELINES) <= set(x7.BASELINES))            # x7.finding picks the best baseline by these names

    def test_a_whole_run_on_invented_programs(self):
        class World:
            split = x7.Split(("t1", "t2"), ("c",), ("d",), ())
            seen = {"t1 5"}

            def blocks(self, programs, lang, size=x7.SCREEN, limit=None):
                return {p: x7.make_blocks([x7.Label(f"{p} {i}", chr(0x4e00 + i), f"{p} {i}", chr(0x4e00 + i)) for i in range(310)], size, limit)
                        for p in programs}

        class Models:
            def translate(self, texts, lang, translator):
                return {t: "?" for t in texts}

            def encoder(self, seed):
                class Fake:
                    def arm(self, labels, translation=None):
                        rng = np.random.default_rng(seed or 0)
                        return lambda block: rng.random((len(block) - 1, len(block))) + (2 * np.eye(len(block) - 1, len(block)) if seed else 0)
                return Fake()
        with mock.patch.object(stats, "sign_flip_permutation_test", functools.partial(stats.sign_flip_permutation_test, reps=200)):
            found = x8.run(World(), Models(), (1, 2, 3), 1, 50, ("ja", "ko"))
        self.assertEqual(found["verdicts"], {f"{h} {lang}": "supported" for h in ("H7a", "H7b") for lang in ("ja", "ko")})
        self.assertEqual({r["n_cases"] for r in found["marking"]}, {2 * 300 - 1})             # 't1 5' was seen in training
        self.assertEqual(sum(r["primary"] for r in found["finding"]), 2)


if __name__ == "__main__":
    unittest.main()
