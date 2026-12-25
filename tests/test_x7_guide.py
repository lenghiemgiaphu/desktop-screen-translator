"""X7 (RQ6): split, screens, refusal limit and verdicts, on invented labels. The neural part needs torch and is not tested in CI."""
import functools
import math
import unittest
from unittest import mock

import numpy as np

from experiments import stats
from experiments import x7_errors
from experiments import x7_guide as x7


def label(name, local=None):
    return x7.Label(name, local or name[::-1], name, local or name[::-1])


def po(*pairs):
    return "\n\n".join(f'msgid "{a}"\nmsgstr "{b}"' for a, b in pairs)


class DataTests(unittest.TestCase):
    def test_the_split_is_the_one_written_in_rq6(self):
        split = x7.split_programs(x7.load_programs())
        self.assertEqual(split.test, ("evince", "gitg", "inkscape", "audacity"))
        self.assertEqual(split.calibration, ("vlc", "blender", "gnome-control-center"))
        self.assertEqual(split.development, ("gnumeric",))
        groups = [set(g) for g in split]
        self.assertEqual(len(set().union(*groups)), sum(map(len, groups)))              # no program is in two groups
        self.assertEqual(sum(map(len, groups)), 17)

    def test_labels_are_cleaned_and_unique(self):
        found = x7.read_labels(po(("_Save As…", "Lưu _thành…"), ("Save as", "Ghi thành"), ("Store as", "Lưu thành"), ("GIMP", "GIMP"),
                                  ("A sentence that is much too long to be a label.", "Câu dài"), ("Open", "Mở")), "vi")
        self.assertEqual([(x.term, x.english, x.local) for x in found], [("save as", "Save As", "Lưu thành"), ("open", "Open", "Mở")])

    def test_blocks_do_not_overlap_and_the_limit_spreads_them(self):
        labels = [label(f"l{i}") for i in range(100)]
        blocks = x7.make_blocks(labels, size=9)
        self.assertEqual((len(blocks), {len(b) for b in blocks}), (10, {10}))
        self.assertEqual(len({x.term for b in blocks for x in b}), 100)
        self.assertEqual([b[0].term for b in x7.make_blocks(labels, 9, limit=2)], ["l0", "l50"])
        self.assertEqual(x7.make_blocks(labels[:9], 9), [])


class ScreenTests(unittest.TestCase):
    def test_present_and_absent_screens(self):
        similarity = np.array([[.9, .1, .3], [.8, .2, .7]])                # 2 targets, the third label is the stand-in
        present, absent = x7.outcomes(similarity)
        self.assertEqual(present.right.tolist(), [1, 0])
        np.testing.assert_allclose(present.lead, [.8, .6])                 # the stand-in is not on the present screen
        self.assertEqual(absent.right.tolist(), [0, 0])
        np.testing.assert_allclose(absent.best, [.3, .8])                  # the target is not on the absent screen
        with self.assertRaises(ValueError):
            x7.outcomes(np.zeros((2, 2)))

    def test_a_tie_is_a_random_pick(self):
        present, _absent = x7.outcomes(np.array([[1., 1, 1, 0], [0, 1, 1, 0], [1, 1, 0, 0]]))
        np.testing.assert_allclose(present.right, [1 / 3, 1 / 2, 0])

    def test_text_arms(self):
        block = [x7.Label("save", "luu", "Save", "Lưu"), x7.Label("open", "mo", "Open", "Mở"), x7.Label("undo", "hoan tac", "Undo", "Hoàn tác")]
        self.assertEqual(x7.text_arm({"save": "luu", "open": "mo"})(block)[[0, 1], [0, 1]].tolist(), [100, 100])
        self.assertLess(x7.lexical_arm(block).max(), 100)
        self.assertEqual(x7.most_used([[label("a", "x")], [label("a", "y")], [label("a", "y")], [label("b", "q")], [label("b", "p")]]), {"a": "y", "b": "p"})

    def test_score_keeps_cases_and_programs_together(self):
        blocks = {"p": [[label("a"), label("b"), label("c")]], "q": [[label("d"), label("e"), label("f")]]}
        cases = x7.score(lambda block: np.eye(2, 3), blocks)
        self.assertEqual((cases.program, cases.term), (["p", "p", "q", "q"] * 2, ["a", "b", "d", "e"] * 2))
        self.assertEqual(cases.right.tolist(), [1] * 4 + [0] * 4)
        self.assertEqual(cases.only(np.array([t == "d" for t in cases.term])).present.tolist(), [True, False])


class RefusingTests(unittest.TestCase):
    def test_the_exact_bound(self):
        self.assertAlmostEqual(stats.clopper_pearson_upper(0, 59), 1 - .05 ** (1 / 59), places=9)
        self.assertAlmostEqual(stats.clopper_pearson_upper(2, 10), 0.5069, places=4)                    # textbook value
        self.assertEqual((stats.clopper_pearson_upper(3, 3), stats.clopper_pearson_upper(0, 0)), (1.0, 1.0))

    def test_confidence_orders_right_before_wrong(self):
        rng = np.random.default_rng(0)
        right = (rng.random(600) < .5).astype(float)
        features = np.column_stack([right + rng.normal(0, .5, 600), rng.normal(0, 1, 600)])
        confidence = x7.fit_confidence(features, right)(features)
        self.assertGreater(confidence[right == 1].mean(), confidence[right == 0].mean() + .3)
        self.assertAlmostEqual(confidence.mean(), right.mean(), places=2)
        self.assertTrue(np.isfinite(x7.fit_confidence(np.column_stack([right, np.ones(600)]), right).weights).all())          # separable, constant feature

    def test_the_limit_stops_at_the_first_failure(self):
        confidence = np.linspace(1, 0, 2000)
        right = np.ones(2000)
        right[1000:] = 0
        limit = x7.choose_limit(confidence, right)
        given = confidence >= limit
        self.assertTrue(1000 <= given.sum() <= 1050)
        early = np.ones(2000)
        early[200:400] = 0                                                # a bad stretch near the top: later good answers must not rescue it
        self.assertLess((confidence >= x7.choose_limit(confidence, early)).sum(), 250)
        self.assertIsNone(x7.choose_limit(confidence, np.zeros(2000)))
        self.assertIsNone(x7.choose_limit(np.ones(2000), right))           # all scores equal: no way to separate
        self.assertIsNone(x7.choose_limit(confidence[:150], right[:150]))  # too few cases

    def test_refusal_counts(self):
        cases = x7.Scored(["p"] * 4, list("abab"), np.array([True, True, False, False]), np.array([1., 1, 0, 0]), np.zeros((4, 2)))
        row = x7.refusal(np.array([.9, .2, .8, .1]), cases, .5)
        self.assertEqual((row["answers"], row["wrong_share"], row["present_right"], row["absent_refused"]), (2, .5, .5, .5))
        self.assertEqual(x7.refusal(np.zeros(4), cases, None)["present_right"], 0)


class VerdictTests(unittest.TestCase):
    def test_finding(self):
        good = {"permutation_p_holm": .001, "ci95_lo": .06, "gain": .1, "program_ci95_lo": .02}
        self.assertEqual(x7.verdict_finding(good), "supported")
        self.assertEqual(x7.verdict_finding({**good, "program_ci95_lo": -.01}), "supported for these programs only")
        for change in ({"permutation_p_holm": .05}, {"ci95_lo": 0}, {"gain": .049}):
            self.assertTrue(x7.verdict_finding({**good, **change}).startswith("refuted"), change)

    def test_every_seed_must_refuse_well(self):
        good = {"limit": .9, "wrong_share": .04, "present_right": .7}
        self.assertEqual(x7.verdict_refusing([good] * 3), "supported")
        for change in ({"limit": None}, {"wrong_share": .051}, {"wrong_share": None}, {"present_right": .59}):
            self.assertTrue(x7.verdict_refusing([good, good, {**good, **change}]).startswith("refuted"), change)

    def test_the_comparator_is_the_best_baseline_and_seeds_are_averaged(self):
        def cases(right):
            n = len(right)
            return x7.Scored(["p", "q"] * n, [str(i) for i in range(n)] * 2, np.arange(2 * n) < n, np.array(right + [0] * n, dtype=float), np.zeros((2 * n, 2)))
        scored = {name: cases([0, 0, 0, 0]) for name in ("lexical", *x7.BASELINES)}
        scored["embed"], scored["lexical"] = cases([1, 0, 0, 0]), cases([1, 1, 1, 0])
        scored.update(tuned_1=cases([1, 1, 1, 1]), tuned_2=cases([1, 1, 0, 0]))
        rows = x7.finding(scored, ["tuned_1", "tuned_2"], 1, 200)
        primary = [r for r in rows if r["primary"]]
        self.assertEqual([r["a"] for r in primary], ["embed"])             # lexical is better here but is not one of the five
        self.assertTrue(math.isclose(primary[0]["rate_b"], .75) and math.isclose(primary[0]["gain"], .5))
        self.assertEqual(len(rows), 1 + len(x7.BASELINES))


class RunTests(unittest.TestCase):
    def test_a_whole_run_on_invented_programs(self):
        """A perfect model must be found and must be allowed to answer; its invented numbers stay in this test."""
        class World:
            split = x7.Split(("t1", "t2"), ("c",), ("d",), ())
            training = {lang: [] for lang in x7.LANGS}
            seen = {"t1 5"}
            unseen = x7.World.unseen

            def blocks(self, programs, lang, size=x7.SCREEN, limit=None):
                # one Chinese character per label, so that the text arms find nothing
                return {p: x7.make_blocks([label(f"{p} {i}", chr(0x4e00 + i)) for i in range(310)], size, limit) for p in programs}

        class Models:
            def translate(self, texts, lang, translator):
                return {t: "?" for t in texts}

            def encoder(self, seed):
                class Fake:
                    def arm(self, labels, translation=None):
                        rng = np.random.default_rng(seed or 0)
                        return lambda block: rng.random((len(block) - 1, len(block))) + (np.eye(len(block) - 1, len(block)) if seed else 0)
                return Fake()
        few = functools.partial(stats.sign_flip_permutation_test, reps=200)                 # 20000 flips for 42 comparisons take half a minute
        with mock.patch.object(stats, "sign_flip_permutation_test", few):
            found = x7.run_test(World(), Models(), (1, 2, 3), 1, 50)
        self.assertEqual(set(found["verdicts"]), {f"{h} {lang}" for h in ("H6a", "H6b") for lang in x7.LANGS})
        for lang in x7.LANGS:
            self.assertEqual(found["verdicts"][f"H6a {lang}"], "supported")
            self.assertEqual(found["verdicts"][f"H6b {lang}"], "supported")
        self.assertEqual(sum(r["primary"] and r["terms"] == "unseen" for r in found["finding"]), 2)
        unseen = next(r for r in found["finding"] if r["terms"] == "unseen" and r["lang"] == "vi")
        self.assertEqual(unseen["n_terms"], 2 * 300 - 1)                   # 't1 5' was seen in training


class ErrorTests(unittest.TestCase):
    def test_first_places(self):
        similarity = np.array([[.5, .9, .1, 9], [.2, .8, .3, 9], [.9, .8, .1, 9]])               # the stand-in is not on the screen
        self.assertEqual(x7_errors.in_first(similarity, 1).tolist(), [False, True, False])
        self.assertEqual(x7_errors.in_first(similarity, 2).tolist(), [True, True, False])

    def test_wrong_answers_by_kind_of_screen(self):
        cases = x7.Scored(["p"] * 4, list("abab"), np.array([True, True, False, False]), np.array([1., 0, 0, 0]), np.zeros((4, 2)))
        half, whole = x7_errors.wrong_by_screen(np.array([.9, .1, .8, .2]), cases, (.5, 1))
        self.assertEqual((half["answers"], half["wrong_share"], half["wrong_on_absent_screens"]), (2, .5, 1))
        self.assertEqual((whole["wrong_share"], whole["wrong_on_absent_screens"]), (.75, .6667))


if __name__ == "__main__":
    unittest.main()
