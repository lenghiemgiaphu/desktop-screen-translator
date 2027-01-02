"""X11: what to do when the model is not sure, on invented labels. The scoring needs torch and is not tested in CI."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from experiments import x7_guide as x7
from experiments import x9_verify as x9
from experiments import x11_unsure as x11


def invented(seed, n=400, noise=.1):
    """Half of the screens lack the control; the verifier knows the right label, the similarity only roughly."""
    rng = np.random.default_rng(seed)
    present = np.arange(2 * n) < n
    place = rng.choice(4, size=2 * n, p=[.7, .15, .1, .05])                  # 3: not among the first three
    hit = (place[:, None] == np.arange(3)) & present[:, None]
    similarity = np.sort(rng.random((2 * n, 3)), axis=1)[:, ::-1] + .2 * hit[:, :1]
    lead = similarity - np.where(np.arange(3) == 0, similarity[:, 1:2], similarity[:, :1])
    program = np.array([f"p{i % 4}" for i in range(n)] * 2)
    asked = np.array([f"Show item {i}" for i in range(n)] * 2)
    return x11.Cases(program, asked, present, hit, similarity, lead, np.where(hit, 4., -4.) + noise * rng.normal(size=hit.shape),
                     asked, np.stack([np.char.replace(asked, "Show", w) for w in ("Hide", "Move", "Other")], axis=1))


class CurveTests(unittest.TestCase):
    confidence, right = np.array([.9, .8, .7, .6]), np.array([1., 0, 1, 0])

    def test_risk_counts_only_the_most_confident(self):
        self.assertEqual(x11.risk_coverage(self.confidence, self.right, (25, 50, 100)), [0, .5, .5])
        self.assertAlmostEqual(x11.area(self.confidence, self.right), (0 + 1 / 2 + 1 / 3 + 1 / 2) / 4)
        self.assertLess(x11.area(self.right, self.right), x11.area(self.confidence, self.right))

    def test_calibration_error(self):
        rows, error = x11.calibration(np.array([.95, .95, .15, 1.]), np.array([1., 0, 0, 1]))
        self.assertEqual([(r["bin"], r["cases"]) for r in rows], [(1, 1), (9, 3)])
        self.assertAlmostEqual(error, .25 * .15 + .75 * abs(2.9 / 3 - 2 / 3))


class KindTests(unittest.TestCase):
    def test_kinds(self):
        for asked, found, expected in (("MTP Device", "MTP devices", "same words"), ("Minimum size", "Maximum size", "opposite word"),
                                       ("Install", "Uninstall", "opposite word"), ("Show", "Hide", "opposite word"), ("Number of rows", "Number of pages", "one other word"),
                                       ("Save", "Save as", "one contains the other"), ("Open the file", "Close file now", "some common words"), ("Cut", "Zoom", "no common word")):
            self.assertEqual(x11.kind(asked, found), expected, (asked, found))
            self.assertIn(expected, x11.KINDS)


class OfferTests(unittest.TestCase):
    def test_top_three_and_their_leads(self):
        labels, best, lead = x11.top(np.array([[.1, .9, .5, .9]]))
        self.assertEqual(labels.tolist(), [[1, 3, 2]])
        np.testing.assert_allclose(best, [[.9, .9, .5]])
        np.testing.assert_allclose(lead, [[0, 0, -.4]])

    def test_the_first_place_agrees_with_x9(self):
        similarity = np.random.default_rng(0).random((30, 31))
        block = [x7.Label(f"t{i}", f"k{i}", f"T{i}", f"L{i}") for i in range(31)]

        def verifier(pairs):
            return {p: float(len(p[1])) + int(p[1][1:]) for p in pairs}
        mine, theirs = (module.score(lambda b: similarity, verifier, {"p": [block]}) for module in (x11, x9))
        np.testing.assert_allclose(mine.features(3)[:, 0], theirs.features)
        self.assertEqual(mine.hit[:, 0].tolist(), (theirs.right > 0).tolist())
        self.assertFalse(mine.hit[~mine.present].any())

    def test_limit_and_marks(self):
        cases = invented(0)
        sure = cases.similarity
        limit = x11.offer_limit(sure, cases)
        self.assertAlmostEqual(float((sure[cases.hit] >= limit).mean()), .9, places=2)
        shown = x11.offers(sure, limit, cases)["shown"]
        self.assertAlmostEqual(float(shown.sum() / cases.hit.sum()), .9, places=2)
        self.assertEqual(shown[~cases.present].sum(), 0)

    def test_the_outcomes_of_each_kind_of_screen_add_up_to_one(self):
        cases = invented(1)
        found = x11.outcomes(cases.similarity[:, 0] > .9, x11.offers(cases.similarity, .6, cases), cases)
        for kind in ("present", "absent"):
            self.assertAlmostEqual(sum(v for k, v in found.items() if k.startswith(kind)), 1)


class ReportTests(unittest.TestCase):
    def test_a_verifier_that_knows_leaves_absent_screens_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            for seed in (1, 2):
                for group in x11.GROUPS:
                    np.savez_compressed(x11._path(Path(folder), "vi", seed, group), **invented(3 if group == "test" else seed)._asdict())
            tables = x11.report(Path(folder), ["vi"], (1, 2), 1, 50)
        rows = {r["arm"]: r for r in tables["offers"]}
        self.assertGreater(rows["verified"]["empty"], rows["plain"]["empty"] + .3)
        self.assertGreater(next(r["gain"] for r in tables["offer_gain"] if r["measure"] == "empty"), .3)
        self.assertEqual({r["policy"] for r in tables["policies"]}, {"one answer or silence", "offers only", "answer, offer or silence"})
        self.assertEqual(next(r["opposite word"] for r in tables["mistakes"]), 1)


if __name__ == "__main__":
    unittest.main()
