"""Verdict rules of RQ5 (study/analyze.py) and the schedule of the user study (study/plan.py). Invented numbers only."""
import json
import math
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "study"))

import analyze as sa  # noqa: E402
import plan  # noqa: E402


def study(tool_time=30.0, manual_time=60.0, tool_wrong=0, manual_wrong=0, n=12, tasks=6):
    """n participants with slightly different speeds; the first ``*_wrong`` tasks of a condition are answered wrongly."""
    rows = []
    for p in range(n):
        for condition, seconds, wrong in (("tool", tool_time, tool_wrong), ("manual", manual_time, manual_wrong)):
            for t in range(tasks):
                jitter = 1 + 0.02 * (p % 4) * (1 if condition == "tool" else -1)
                rows.append({"participant_id": f"p{p:02d}", "task_id": f"{condition}{t}", "condition": condition,
                             "time_s": str(seconds * jitter), "score": "0" if t < wrong else "2"})
    return rows


class VerdictTests(unittest.TestCase):
    def test_a_clear_gain_without_loss_is_supported(self):
        out = sa.h5_verdict(study(), {})
        self.assertEqual((out["H5"], out["H5a_time"], out["H5b_success"]), ("supported",) * 3)
        self.assertAlmostEqual(out["time_ratio"][0], 0.53, places=2)

    def test_a_fast_tool_that_makes_answers_wrong_is_refuted(self):
        rows = study(tool_time=20, tool_wrong=3)
        rows[0]["score"] = "2"                                       # so that the differences are not all equal
        out = sa.h5_verdict(rows, {})
        self.assertEqual((out["H5"], out["H5b_success"]), ("refuted", "refuted"))

    def test_a_certain_gain_below_20_percent_is_refuted(self):
        out = sa.h5_verdict(study(tool_time=54), {})
        self.assertLess(out["time_ratio"][2], 1.0)                   # faster for certain, but not by enough
        self.assertEqual((out["H5"], out["H5a_time"], out["H5b_success"]), ("refuted", "refuted", "supported"))

    def test_the_rules_at_their_limits(self):
        limit = math.log(0.80)
        self.assertEqual(sa.judge_time((limit - 0.01, -0.5, -0.01)), "supported")
        self.assertEqual(sa.judge_time((limit - 0.01, -0.5, 0.01)), "not shown")
        self.assertEqual(sa.judge_time((limit + 0.01, -0.5, -0.01)), "not shown")
        self.assertEqual(sa.judge_time((0.0, limit + 0.01, 0.2)), "refuted")
        self.assertEqual(sa.judge_success((0.0, -0.14, 0.14)), "supported")
        self.assertEqual(sa.judge_success((0.0, -0.16, 0.16)), "not shown")
        self.assertEqual(sa.judge_success((-0.05, -0.09, -0.01)), "refuted")       # small but certain loss
        self.assertEqual([sa.judge_sus(x) for x in ((75, 69, 81), (70, 64, 76), (60, 55, 65))],
                         ["supported", "not shown", "refuted"])

    def test_both_parts_are_needed(self):
        self.assertEqual(sa.combine("supported", "supported"), "supported")
        self.assertEqual(sa.combine("supported", "not shown"), "not shown")
        self.assertEqual(sa.combine("refuted", "supported"), "refuted")
        self.assertEqual(sa.combine("not shown", "refuted"), "refuted")

    def test_too_few_participants_or_tasks_give_no_verdict(self):
        self.assertEqual(sa.h5_verdict(study(n=11), {})["H5"], "insufficient data")
        rows = [r for r in study() if not (r["participant_id"] == "p00" and r["task_id"] in ("tool0", "tool1", "tool2"))]
        out = sa.h5_verdict(rows, {})
        self.assertEqual((out["H5"], out["excluded_too_few_tasks"]), ("insufficient data", ["p00"]))

    def test_sus_needs_enough_people_and_does_not_change_h5(self):
        scores = {f"p{i:02d}": 85.0 + i % 3 for i in range(12)}
        self.assertEqual(sa.h5_verdict(study(), scores)["H5c_sus"], "supported")
        self.assertEqual(sa.h5_verdict(study(), dict(list(scores.items())[:5]))["H5c_sus"], "insufficient data")
        self.assertEqual(sa.h5_verdict(study(tool_time=54), scores)["H5"], "refuted")

    def test_wrong_partly_right_and_late_answers_count_as_the_cap(self):
        for score, seconds in (("0", "5"), ("1", "5"), ("2", "400")):
            self.assertAlmostEqual(math.exp(sa.log_time_to_correct({"score": score, "time_s": seconds})), 180.0)

    def test_t_critical_matches_published_tables(self):
        for df, value in ((2, 4.303), (11, 2.201), (23, 2.069), (120, 1.980)):
            self.assertAlmostEqual(sa.t_critical(df), value, places=3)

    def test_known_labels_are_left_out_only_when_recorded_for_every_row(self):
        rows = study()
        self.assertIsNone(sa.secondary_results(rows)["time_ratio_without_known_labels"])
        for r in rows:
            r["known_before"] = "1" if r["task_id"].endswith("0") else "0"
        out = sa.secondary_results(rows)
        self.assertTrue(out["known_before_recorded"])
        self.assertIsNotNone(out["time_ratio_without_known_labels"])

    def test_groups_are_the_unit_of_the_sample_report(self):
        rows = study()
        people = [{"participant_id": f"p{i:02d}", "group": f"g{i // 4}", "age_band": "18-29"} for i in range(12)]
        out = sa.analyse(rows, [], people=people)["sample"]
        self.assertEqual(out["group_sizes"], {"g0": 4, "g1": 4, "g2": 4})
        self.assertEqual((out["age_band"], out["computer_use"]), ({"18-29": 12}, {"not recorded": 12}))
        self.assertAlmostEqual(out["time_ratio_over_groups"][0], 0.53, places=2)
        self.assertTrue(any("participants.csv is missing" in n for n in sa.analyse(rows, [])["notes"]))
        with self.assertRaises(ValueError):
            sa.analyse(rows, [], people=people[1:])

    def test_duplicate_rows_and_zero_times_are_rejected(self):
        rows = study()
        with self.assertRaises(ValueError):
            sa.analyse(rows + [dict(rows[0])], [])
        with self.assertRaises(ValueError):
            sa.analyse([dict(rows[0], time_s="0")], [])
        sus = {"participant_id": "p00", **{f"q{i}": "3" for i in range(1, 11)}}
        with self.assertRaises(ValueError):
            sa.analyse(rows, [sus, sus])


class ScheduleTests(unittest.TestCase):
    def test_every_block_of_four_is_balanced(self):
        rows = plan.schedule(24, 1234)
        self.assertEqual(rows, plan.schedule(24, 1234))
        self.assertEqual(Counter(r["participant_id"] for r in rows), {f"p{i:02d}": 12 for i in range(1, 25)})
        report = sa.order_report(rows)
        self.assertEqual((report["tool_first"], report["manual_first"]), (12, 12))
        cells = Counter((r["task_id"], r["condition"]) for r in rows)
        self.assertEqual(set(cells.values()), {12})
        first_block = {(r["condition"], r["task_id"] in plan.SET_1) for r in rows[:48] if r["order"] == "1"}
        self.assertEqual(len(first_block), 4)

    def test_cards_sets_and_answer_key_agree_and_avoid_the_bundled_database(self):
        cards = re.findall(r"^\| (T\d+) \| (\d) \| ([^|]+) \| ([^|]+) \|", (ROOT / "study/task_cards.md").read_text(encoding="utf-8"), re.M)
        key = re.findall(r"^\| (T\d+) \| ([^|]+) \|", (ROOT / "study/answer_key_DRAFT.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual([(c, label) for c, _, _, label in cards], key)
        for number, tasks in (("1", plan.SET_1), ("2", plan.SET_2)):
            self.assertEqual(tuple(c for c, s, _, _ in cards if s == number), tasks)
            programs = Counter(p.split()[0] for _, s, p, _ in cards if s == number)
            self.assertEqual(set(programs.values()), {2})
        bundled = {e["en"].lower() for e in json.loads((ROOT / "database.json").read_text(encoding="utf-8")).values()}
        self.assertEqual([label for _, _, _, label in cards if label.lower() in bundled], [])

    def test_the_simulation_uses_the_real_verdict(self):
        shares = plan.verdict_shares(12, ("large gain", 0.3, 0.6, 0.95), reps=20, seed=1)
        self.assertAlmostEqual(sum(shares.values()), 1.0)
        self.assertGreater(shares["supported"], 0.8)


if __name__ == "__main__":
    unittest.main()
