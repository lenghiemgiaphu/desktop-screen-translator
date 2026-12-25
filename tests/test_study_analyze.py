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


def row(pid, task, cond, score, time_s="30", order=None):
    r = {"participant_id": pid, "task_id": task, "condition": cond, "time_s": time_s, "score": str(score)}
    if order is not None:
        r["order"] = str(order)
    return r


class PerParticipantSuccessTests(unittest.TestCase):
    def unequal(self):
        # p1: 1 tool task (right), 1 manual task (wrong); p2: 9 tool tasks (all wrong), 1 manual task (right)
        rows = [row("p1", "T1", "tool", 2), row("p1", "T2", "manual", 0)]
        rows += [row("p2", f"T{i}", "tool", 0) for i in range(3, 12)] + [row("p2", "T2", "manual", 2)]
        return rows

    def test_pooled_and_per_participant_rates_differ_when_participants_did_unequal_numbers_of_tasks(self):
        out = sa.analyse(self.unequal(), [])
        self.assertAlmostEqual(out["success_rate"]["tool"], 0.1)                       # pooled: 1 right of 10 tool tasks
        per = out["success_rate_per_participant"]
        self.assertAlmostEqual(per["mean_rate"]["tool"], 0.5)                          # mean of 1.0 and 0.0
        self.assertAlmostEqual(per["mean_rate"]["manual"], 0.5)
        self.assertAlmostEqual(per["mean_paired_difference_tool_minus_manual"], 0.0)
        self.assertIn("POOLED", out["success_rate_note"])

    def test_every_participant_has_a_row_with_counts_and_a_paired_difference(self):
        rows = sa.per_participant_success(self.unequal())
        self.assertEqual([r["participant_id"] for r in rows], ["p1", "p2"])
        p2 = rows[1]
        self.assertEqual((p2["tool"]["n_tasks"], p2["tool"]["n_success"], p2["tool"]["success_rate"]), (9, 0, 0.0))
        self.assertEqual(p2["rate_tool_minus_manual"], -1.0)
        self.assertEqual(rows[0]["rate_tool_minus_manual"], 1.0)

    def test_a_participant_with_one_condition_only_is_excluded_from_the_paired_test(self):
        rows = [row("p1", "T1", "tool", 2), row("p1", "T2", "manual", 0), row("p2", "T1", "tool", 2)]
        per = sa.analyse(rows, [])["success_rate_per_participant"]
        self.assertEqual(per["n_participants_with_both_conditions"], 1)
        self.assertIsNone(sa.per_participant_success(rows)[1]["rate_tool_minus_manual"])

    def test_the_pilot_note_covers_the_success_rate_test(self):
        rows = []
        for i in range(4):
            rows += [row(f"p{i}", "T1", "tool", 2), row(f"p{i}", "T2", "manual", 0)]
        out = sa.analyse(rows, [])
        self.assertTrue(any("success rate" in n and "no significance" in n for n in out["notes"]))

    def test_bootstrap_mean_is_seeded_and_brackets_a_constant(self):
        self.assertEqual(sa.bootstrap_mean_diff([0.25] * 6, 1, 500), (0.25, 0.25))
        self.assertEqual(sa.bootstrap_mean_diff([0.1, 0.5, 0.3, 0.9], 4, 500), sa.bootstrap_mean_diff([0.1, 0.5, 0.3, 0.9], 4, 500))
        self.assertEqual(sa.bootstrap_mean_diff([], 1, 10), (None, None))


class CounterbalancingTests(unittest.TestCase):
    def test_order_not_recorded_is_stated_not_assumed(self):
        out = sa.order_report([row("p1", "T1", "tool", 2), row("p1", "T2", "manual", 2)])
        self.assertFalse(out["recorded"])
        self.assertIn("cannot be checked", out["note"])

    def test_balanced_alternation(self):
        rows = []
        for i, first in enumerate(["tool", "manual", "tool", "manual"]):
            second = "manual" if first == "tool" else "tool"
            rows += [row(f"p{i}", "T1", first, 2, order=1), row(f"p{i}", "T2", second, 2, order=2)]
        out = sa.order_report(rows)
        self.assertEqual((out["tool_first"], out["manual_first"], out["balanced"]), (2, 2, True))
        self.assertEqual(out["note"], "")

    def test_unbalanced_order_gets_a_note_and_reaches_the_analysis_notes(self):
        rows = []
        for i in range(4):
            rows += [row(f"p{i}", "T1", "tool", 2, order=1), row(f"p{i}", "T2", "manual", 2, order=2)]
        out = sa.order_report(rows)
        self.assertEqual((out["tool_first"], out["manual_first"], out["balanced"]), (4, 0, False))
        self.assertIn("not balanced", out["note"])
        self.assertTrue(any("not balanced" in n for n in sa.analyse(rows, [])["notes"]))

    def test_the_first_task_is_found_by_order_not_by_row_position(self):
        rows = [row("p1", "T2", "manual", 2, order=2), row("p1", "T1", "tool", 2, order=1)]   # rows in reverse
        self.assertEqual(sa.order_report(rows)["tool_first"], 1)

    def test_tasks_done_in_one_condition_only_are_listed(self):
        rows = [row("p1", "T1", "tool", 2), row("p2", "T1", "manual", 2), row("p1", "T2", "tool", 2),
                row("p2", "T2", "tool", 1)]
        out = sa.task_balance(rows)
        self.assertEqual(out["tasks_in_one_condition_only"], ["T2"])
        self.assertIn("confounded", out["note"])
        self.assertEqual(out["rows_per_task_and_condition"]["T1"], {"tool": 1, "manual": 1})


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
            for task, cond, t in (("T1", "tool", 30), ("T2", "manual", 60)):
                rows.append({"participant_id": p, "task_id": task, "condition": cond, "time_s": str(t), "score": "2"})
        res = sa.analyse(rows, [])
        self.assertTrue(any("cannot be below" in n for n in res["notes"]))
        self.assertTrue(any("pilot" in n for n in res["notes"]))


if __name__ == "__main__":
    unittest.main()
