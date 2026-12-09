import importlib.util
import itertools
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("study_analyze", ROOT / "study" / "analyze.py")
sa = importlib.util.module_from_spec(spec)
sys.modules["study_analyze"] = sa
spec.loader.exec_module(sa)


class SusTests(unittest.TestCase):
    def test_extremes_and_midpoint(self):
        self.assertEqual(sa.sus_score([5, 1] * 5), 100.0)
        self.assertEqual(sa.sus_score([1, 5] * 5), 0.0)
        self.assertEqual(sa.sus_score([3] * 10), 50.0)

    def test_validation(self):
        for bad in ([3] * 9, [3] * 11, [0] + [3] * 9, [6] + [3] * 9, ["a"] * 10, [3.5] * 10):
            with self.assertRaises(ValueError):
                sa.sus_score(bad)


class WilcoxonTests(unittest.TestCase):
    def test_matches_brute_force_enumeration(self):
        diffs = [1.5, -0.5, 2.0, 3.0, -1.0, 2.0, 0.0]
        res = sa.wilcoxon_signed_rank_exact(diffs)
        nz = [d for d in diffs if d]
        order = sorted(abs(d) for d in nz)
        def midrank(v):
            idx = [i for i, x in enumerate(order) if x == v]
            return sum(idx) / len(idx) + 1
        ranks = [midrank(abs(d)) for d in nz]
        w_obs = min(sum(r for r, d in zip(ranks, nz) if d > 0), sum(r for r, d in zip(ranks, nz) if d < 0))
        count = sum(1 for signs in itertools.product([0, 1], repeat=len(nz))
                    if min(sum(r for r, s in zip(ranks, signs) if s), sum(r for r, s in zip(ranks, signs) if not s)) <= w_obs + 1e-9)
        self.assertAlmostEqual(res["p"], min(1.0, count / 2 ** len(nz)), places=9)
        self.assertEqual(res["n_nonzero"], 6)

    def test_all_zero_and_small_n(self):
        self.assertEqual(sa.wilcoxon_signed_rank_exact([0, 0])["p"], 1.0)
        res = sa.wilcoxon_signed_rank_exact([1, 2, 3, 4, 5])            # n=5: smallest possible p is 0.0625
        self.assertAlmostEqual(res["p"], 0.0625)
        self.assertGreater(res["min_possible_p"], 0.05)

    def test_bootstrap_seeded(self):
        d = [-5, -3, -8, 1, -2, -4]
        self.assertEqual(sa.bootstrap_median_diff(d, 3, 300), sa.bootstrap_median_diff(d, 3, 300))
        self.assertEqual(sa.bootstrap_median_diff([], 1), (None, None))


class AnalyseTests(unittest.TestCase):
    def test_fixture_runs_and_is_flagged_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(sa.main(["--data", str(ROOT / "study" / "example_data")]), 1)            # refuses without the flag
            self.assertEqual(sa.main(["--data", str(ROOT / "study" / "example_data"), "--allow-synthetic", "--out", tmp]), 0)
            out = Path(tmp) / "example_study_analysis.json"
            self.assertTrue(out.exists())
            self.assertIn("NEVER CITE", out.read_text(encoding="utf-8"))
            self.assertFalse((Path(tmp) / "study_analysis.json").exists())                          # never under the real name

    def test_missing_data_means_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(sa.main(["--data", tmp]), 1)

    def test_bad_rows_rejected(self):
        with self.assertRaises(ValueError):
            sa.analyse([{"participant_id": "p", "task_id": "t", "condition": "robot", "time_s": "1", "score": "2"}], [])
        with self.assertRaises(ValueError):
            sa.analyse([{"participant_id": "p", "task_id": "t", "condition": "tool", "time_s": "1", "score": "5"}], [])

    def test_small_pilot_gets_an_honesty_note(self):
        rows = []
        for p in ("a", "b", "c"):
            for cond, t in (("tool", 30), ("manual", 60)):
                rows.append({"participant_id": p, "task_id": "T1", "condition": cond, "time_s": str(t), "score": "2"})
        res = sa.analyse(rows, [])
        self.assertTrue(any("cannot be below" in n for n in res["notes"]))
        self.assertTrue(any("pilot" in n for n in res["notes"]))


if __name__ == "__main__":
    unittest.main()
