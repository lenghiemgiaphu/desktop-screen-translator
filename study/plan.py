"""Planning aids for the user study (RQ5). Stdlib only; reads and writes no participant data.

    python study/plan.py size                       # how often would each verdict appear? (SIMULATED people)
    python study/plan.py schedule --participants 24  # who does which tasks, in which order

``size`` runs the verdict rules of study/analyze.py on invented participants. Its output is about the DESIGN, never a result:
the assumptions below were chosen by judgement, not measured, and the pilot should be used to question them.
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze  # noqa: E402  (the folder is not a package)

# Task sets of study/task_cards.md: two cards per application in each set.
SET_1 = ("T1", "T2", "T5", "T6", "T9", "T10")
SET_2 = ("T3", "T4", "T7", "T8", "T11", "T12")
# (condition done first, set done with the tool)
SEQUENCES = (("tool", 1), ("manual", 1), ("tool", 2), ("manual", 2))

# ASSUMED, not measured. Standard deviations are on the log-time or logit scale.
TYPICAL_TIME_S = 45.0
SD_PERSON, SD_BENEFIT, SD_TASK, SD_NOISE = 0.35, 0.25, 0.35, 0.45
SD_PERSON_SKILL, SD_TASK_DIFFICULTY = 0.5, 0.6
PRACTICE = -0.10            # the second half is a little faster

# (label, time ratio tool / manual, success rate manual, success rate tool)
SCENARIOS = (
    ("no effect", 1.0, 0.80, 0.80),
    ("30 % faster, same correctness", 0.7, 0.80, 0.80),
    ("40 % faster, same correctness", 0.6, 0.80, 0.80),
    ("30 % faster, more correct", 0.7, 0.75, 0.85),
    ("40 % faster, but less correct", 0.6, 0.80, 0.65),
)


def conditions(sequence: Tuple[str, int]) -> List[Tuple[str, Tuple[str, ...]]]:
    """The two halves of one session, in order: (condition, tasks)."""
    first, tool_set = sequence
    sets = {"tool": SET_1 if tool_set == 1 else SET_2, "manual": SET_2 if tool_set == 1 else SET_1}
    second = "manual" if first == "tool" else "tool"
    return [(first, sets[first]), (second, sets[second])]


def schedule(participants: int, seed: int) -> List[Dict[str, str]]:
    """Every block of four participants contains each sequence once, in random order; tasks are shuffled within a half."""
    rng = random.Random(seed)
    rows: List[Dict[str, str]] = []
    block: List[Tuple[str, int]] = []
    for number in range(1, participants + 1):
        if not block:
            block = rng.sample(SEQUENCES, len(SEQUENCES))
        order = 0
        for condition, tasks in conditions(block.pop()):
            for task in rng.sample(tasks, len(tasks)):
                order += 1
                rows.append({"participant_id": f"p{number:02d}", "order": str(order), "task_id": task, "condition": condition})
    return rows


def simulate(participants: int, scenario: Tuple[str, float, float, float], rng: random.Random) -> List[dict]:
    """One invented study in the format of tasks.csv."""
    _, ratio, p_manual, p_tool = scenario
    logit = {"manual": math.log(p_manual / (1 - p_manual)), "tool": math.log(p_tool / (1 - p_tool))}
    slow = {t: rng.gauss(0, SD_TASK) for t in SET_1 + SET_2}
    easy = {t: rng.gauss(0, SD_TASK_DIFFICULTY) for t in SET_1 + SET_2}
    rows = []
    for i in range(participants):
        speed, skill = rng.gauss(0, SD_PERSON), rng.gauss(0, SD_PERSON_SKILL)
        benefit = math.log(ratio) + rng.gauss(0, SD_BENEFIT)
        for half, (condition, tasks) in enumerate(conditions(SEQUENCES[i % 4])):
            for task in tasks:
                log_time = (math.log(TYPICAL_TIME_S) + speed + slow[task] + PRACTICE * half + rng.gauss(0, SD_NOISE)
                            + (benefit if condition == "tool" else 0.0))
                correct = rng.random() < 1 / (1 + math.exp(-(logit[condition] + skill + easy[task])))
                rows.append({"participant_id": f"sim{i:02d}", "task_id": task, "condition": condition,
                             "time_s": str(math.exp(log_time)), "score": "2" if correct else "0"})
    return rows


def verdict_shares(participants: int, scenario: Tuple[str, float, float, float], reps: int, seed: int) -> Dict[str, float]:
    rng = random.Random(f"{seed}/{participants}/{scenario[0]}")
    seen = Counter(str(analyze.h5_verdict(simulate(participants, scenario, rng), {})["H5"]) for _ in range(reps))
    return {v: seen[v] / reps for v in ("supported", "not shown", "refuted")}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    size = sub.add_parser("size")
    size.add_argument("--reps", type=int, default=2000)
    size.add_argument("--seed", type=int, default=1234)
    plan = sub.add_parser("schedule")
    plan.add_argument("--participants", type=int, default=24)
    plan.add_argument("--seed", type=int, default=1234)
    args = ap.parse_args(argv)
    if args.command == "schedule":
        print("participant_id,order,task_id,condition")
        for row in schedule(args.participants, args.seed):
            print(",".join(row.values()))
        return 0
    print("SIMULATED participants, assumed effects - a check of the design, not a result")
    print("| Assumed truth | n | supported | not shown | refuted |")
    print("| :-- | --: | --: | --: | --: |")
    cases = [(scenario, n) for scenario in SCENARIOS for n in (12, 16, 24, 32)]
    with ProcessPoolExecutor() as pool:
        jobs = [pool.submit(verdict_shares, n, scenario, args.reps, args.seed) for scenario, n in cases]
        for (scenario, n), job in zip(cases, jobs):
            print(f"| {scenario[0]} | {n} | " + " | ".join(f"{100 * v:.0f} %" for v in job.result().values()) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
