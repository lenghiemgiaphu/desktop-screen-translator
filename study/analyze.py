"""Analysis of the user study (RQ5). Stdlib only (matplotlib optional for plots).

    python study/analyze.py --data study/data               # the owner's REAL data (never committed)
    python study/analyze.py --data study/example_data --allow-synthetic   # tests the script; output says SYNTHETIC - NEVER CITE

Inputs (CSV, UTF-8; schemas in study/PROTOCOL.md, section 7):
  tasks.csv  participant_id, task_id, condition (tool|manual), time_s, score        (score 0 / 1 / 2 = wrong / partly / correct)
  sus.csv    participant_id, q1 ... q10 (1-5)
  participants.csv (optional)  participant_id, group, age_band, computer_use   (group = household or circle of friends)

Outputs: results printed + study/results/study_analysis.json (stamped with the data hash, n, and a `synthetic` flag that
scripts/build_report.py refuses).

Statistics: SUS (Brooke 1996 scoring); per-participant median task time per condition; success = score == 2; exact
paired Wilcoxon signed-rank on per-participant median times; matched-pairs rank-biserial correlation as effect size;
seeded bootstrap CI of the median paired difference. With n < 6 the exact two-sided p cannot go below 0.05 - the script
says so instead of reporting significance.

Success rates (4.0.1): the pooled rate over all tasks is DESCRIPTIVE only (a participant who did more tasks weighs more and
the tasks of one participant are not independent). The inferential number is the PER-PARTICIPANT success rate per condition
and its paired difference (exact Wilcoxon + bootstrap CI of the mean difference), one value per participant. The script also
reports the order counterbalancing (which condition each participant did first, if `order` is recorded) and whether every
task was done under both conditions across participants (a task done in only one condition confounds difficulty with
condition).

Verdict on H5 (`h5_verdict`): the criteria of docs/research/QUESTIONS.md, RQ5, applied by code so that nobody has to interpret
the numbers after seeing them. Everything else in the output is secondary.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
BANNER_SYNTH = "SYNTHETIC - NEVER CITE"

# Criteria of RQ5. Fixed before any participant; a change needs a row in the Amendments table of docs/research/QUESTIONS.md.
TIME_CAP_S = 180.0          # a task stops here, and a wrong or partly right answer counts as this long
MAX_TIME_RATIO = 0.80       # H5a: the tool must save at least 20 % of the time to a correct answer
MAX_SUCCESS_LOSS = 0.15     # H5b: losing one task in six (0.167) would already be too much
SUS_BENCHMARK = 68.0        # H5c
MIN_PARTICIPANTS = 12       # below this no verdict is given
MIN_TASKS_PER_CONDITION = 4  # of 6; a participant with fewer is left out of the verdict and counted


# ----------------------------------------------------------------------------------------------- SUS
def sus_score(answers: Sequence[int]) -> float:
    """Brooke's System Usability Scale: odd items score-1, even items 5-score, sum * 2.5 (0-100)."""
    if len(answers) != 10 or any((not isinstance(a, int)) or not 1 <= a <= 5 for a in answers):
        raise ValueError("SUS needs ten integer answers between 1 and 5")
    total = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
    return total * 2.5


# ----------------------------------------------------------------------------------------- statistics
def wilcoxon_signed_rank_exact(diffs: Sequence[float]) -> Dict[str, object]:
    """Exact two-sided Wilcoxon signed-rank test (zeros dropped, ties get mid-ranks) via a subset-sum DP."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return {"n_nonzero": 0, "W_plus": 0.0, "W_minus": 0.0, "p": 1.0, "rank_biserial": 0.0, "min_possible_p": 1.0}
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d) if x > 0)
    w_minus = sum(r for r, x in zip(ranks, d) if x < 0)
    twice = [int(round(2 * r)) for r in ranks]                       # integer ranks (halves doubled)
    total = sum(twice)
    ways = [0] * (total + 1)
    ways[0] = 1
    for r in twice:
        for s in range(total, r - 1, -1):
            ways[s] += ways[s - r]
    observed = int(round(2 * min(w_plus, w_minus)))
    tail = sum(ways[: observed + 1]) / float(2 ** n)
    p = min(1.0, 2 * tail)
    rb = (w_plus - w_minus) / (w_plus + w_minus) if (w_plus + w_minus) else 0.0
    return {"n_nonzero": n, "W_plus": w_plus, "W_minus": w_minus, "p": p, "rank_biserial": rb,
            "min_possible_p": min(1.0, 2 / float(2 ** n))}


def bootstrap_median_diff(diffs: Sequence[float], seed: int = 1234, reps: int = 5000) -> Tuple[Optional[float], Optional[float]]:
    if not diffs:
        return None, None
    rng = random.Random(seed)
    n = len(diffs)
    meds = sorted(statistics.median([diffs[rng.randrange(n)] for _ in range(n)]) for _ in range(reps))
    return meds[int(0.025 * reps)], meds[min(reps - 1, int(0.975 * reps))]


def bootstrap_mean_diff(diffs: Sequence[float], seed: int = 1234, reps: int = 5000) -> Tuple[Optional[float], Optional[float]]:
    """Seeded percentile CI of the mean of per-participant differences (participants are the resampled unit)."""
    if not diffs:
        return None, None
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(list(diffs), k=n)) / n for _ in range(reps))
    return means[int(0.025 * reps)], means[min(reps - 1, int(0.975 * reps))]


def per_participant_success(tasks: Sequence[dict]) -> List[Dict[str, object]]:
    """One row per participant: tasks done and success rate (score == 2) in each condition, and the paired difference
    (tool - manual) when the participant did both."""
    cells: Dict[Tuple[str, str], List[int]] = defaultdict(list)
    for r in tasks:
        cells[(r["participant_id"], r["condition"])].append(1 if r["score"] == "2" else 0)
    rows: List[Dict[str, object]] = []
    for pid in sorted({p for p, _ in cells}):
        row: Dict[str, object] = {"participant_id": pid}
        rates: Dict[str, Optional[float]] = {}
        for cond in ("tool", "manual"):
            v = cells.get((pid, cond), [])
            row[cond] = {"n_tasks": len(v), "n_success": sum(v), "success_rate": sum(v) / len(v) if v else None}
            rates[cond] = sum(v) / len(v) if v else None
        row["rate_tool_minus_manual"] = (None if rates["tool"] is None or rates["manual"] is None
                                         else rates["tool"] - rates["manual"])
        rows.append(row)
    return rows


def order_report(tasks: Sequence[dict]) -> Dict[str, object]:
    """Counterbalancing check. Needs the optional ``order`` column (execution order of the task within the participant,
    1, 2, 3 ...). Without it, order effects cannot be assessed and the report says so."""
    if not tasks or any(not str(r.get("order") or "").strip() for r in tasks):
        return {"recorded": False, "note": "order not recorded for every row: order / learning effects cannot be checked"}
    first: Dict[str, Tuple[int, str]] = {}
    for r in tasks:
        o = int(r["order"])
        if r["participant_id"] not in first or o < first[r["participant_id"]][0]:
            first[r["participant_id"]] = (o, r["condition"])
    counts = {"tool_first": sum(1 for _, c in first.values() if c == "tool"),
              "manual_first": sum(1 for _, c in first.values() if c == "manual")}
    gap = abs(counts["tool_first"] - counts["manual_first"])
    return {"recorded": True, **counts, "balanced": gap <= 1,
            "note": "" if gap <= 1 else f"the condition done first differs by {gap} participants: order is not balanced, "
                                       f"learning effects may be mixed with the condition"}


def task_balance(tasks: Sequence[dict]) -> Dict[str, object]:
    """Number of rows per (task, condition); tasks done under only one condition confound task difficulty with condition."""
    cells: Dict[str, Dict[str, int]] = defaultdict(lambda: {"tool": 0, "manual": 0})
    for r in tasks:
        cells[r["task_id"]][r["condition"]] += 1
    one_sided = sorted(t for t, c in cells.items() if c["tool"] == 0 or c["manual"] == 0)
    return {"rows_per_task_and_condition": {t: cells[t] for t in sorted(cells)}, "tasks_in_one_condition_only": one_sided,
            "note": "" if not one_sided else "tasks " + ", ".join(one_sided) + " were done under one condition only: "
                                                "their difficulty is confounded with the condition"}


# ------------------------------------------------------------------------------------- verdict on H5
@lru_cache(maxsize=None)
def t_critical(df: int, level: float = 0.95) -> float:
    """Two-sided critical value of Student's t (Simpson integration and bisection, so that no SciPy is needed)."""
    scale = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)

    def central_area(t: float, steps: int = 2000) -> float:
        h = t / steps
        total = sum((1 if i in (0, steps) else 4 if i % 2 else 2) * (1 + (i * h) ** 2 / df) ** (-(df + 1) / 2)
                    for i in range(steps + 1))
        return 2 * scale * total * h / 3

    lo, hi = 0.0, 20.0                                              # 20 is enough for df >= 2 at 95 %
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if central_area(mid) < level else (lo, mid)
    return (lo + hi) / 2


def t_interval(values: Sequence[float]) -> Optional[Tuple[float, float, float]]:
    """(mean, lower, upper) of the 95 % t interval, or None with fewer than 3 values."""
    if len(values) < 3:
        return None
    mean = statistics.fmean(values)
    half = t_critical(len(values) - 1) * statistics.stdev(values) / math.sqrt(len(values))
    return mean, mean - half, mean + half


def is_correct(row: dict) -> float:
    return 1.0 if row["score"] == "2" else 0.0


def log_time_to_correct(row: dict) -> float:
    """Log seconds; an answer that is not fully correct counts as the cap, so a fast wrong answer is never an advantage."""
    return math.log(min(float(row["time_s"]), TIME_CAP_S) if row["score"] == "2" else TIME_CAP_S)


def paired_differences(tasks: Sequence[dict], value: Callable[[dict], float], unit: str = "participant_id",
                       min_rows: int = 1) -> List[float]:
    """Mean with the tool minus mean without it, one number per unit that has enough rows in both conditions."""
    cells: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: {"tool": [], "manual": []})
    for r in tasks:
        cells[r[unit]][r["condition"]].append(value(r))
    return [statistics.fmean(c["tool"]) - statistics.fmean(c["manual"]) for _, c in sorted(cells.items())
            if min(len(c["tool"]), len(c["manual"])) >= min_rows]


def judge_time(interval: Tuple[float, float, float]) -> str:
    """H5a, on the log scale."""
    mean, lo, hi = interval
    if hi < 0 and mean <= math.log(MAX_TIME_RATIO):
        return "supported"
    return "refuted" if lo > math.log(MAX_TIME_RATIO) else "not shown"


def judge_success(interval: Tuple[float, float, float]) -> str:
    """H5b. A loss that is certain refutes it even when the loss is small, so this is checked first."""
    _, lo, hi = interval
    if hi < 0:
        return "refuted"
    return "supported" if lo > -MAX_SUCCESS_LOSS else "not shown"


def judge_sus(interval: Tuple[float, float, float]) -> str:
    """H5c."""
    _, lo, hi = interval
    return "supported" if lo > SUS_BENCHMARK else "refuted" if hi < SUS_BENCHMARK else "not shown"


def combine(time_verdict: str, success_verdict: str) -> str:
    """H5 needs both parts, so no correction for multiple tests is needed; one refuted part refutes it."""
    parts = (time_verdict, success_verdict)
    return "refuted" if "refuted" in parts else "supported" if parts == ("supported", "supported") else "not shown"


def ratio_with_interval(diffs: Sequence[float]) -> Optional[List[float]]:
    interval = t_interval(diffs)
    return None if interval is None else [math.exp(x) for x in interval]


def h5_verdict(tasks: Sequence[dict], sus_by_participant: Dict[str, float]) -> Dict[str, object]:
    """Apply the criteria of RQ5. Intervals are [estimate, lower, upper]; time ratios are tool / manual."""
    counts = Counter((r["participant_id"], r["condition"]) for r in tasks)
    everyone = sorted({r["participant_id"] for r in tasks})
    included = [p for p in everyone if min(counts[(p, "tool")], counts[(p, "manual")]) >= MIN_TASKS_PER_CONDITION]
    rows = [r for r in tasks if r["participant_id"] in included]
    out: Dict[str, object] = {"n_included": len(included), "excluded_too_few_tasks": sorted(set(everyone) - set(included))}
    if len(included) < MIN_PARTICIPANTS:
        out["H5"] = out["H5a_time"] = out["H5b_success"] = out["H5c_sus"] = "insufficient data"
        return out

    time_diffs = paired_differences(rows, log_time_to_correct)
    success_diffs = paired_differences(rows, is_correct)
    time_interval, success_interval = t_interval(time_diffs), t_interval(success_diffs)
    assert time_interval is not None and success_interval is not None       # guaranteed by MIN_PARTICIPANTS
    out["H5a_time"], out["H5b_success"] = judge_time(time_interval), judge_success(success_interval)
    out["H5"] = combine(str(out["H5a_time"]), str(out["H5b_success"]))
    out["time_ratio"] = [math.exp(x) for x in time_interval]
    out["success_difference"] = list(success_interval)

    sus = [sus_by_participant[p] for p in included if p in sus_by_participant]
    sus_interval = t_interval(sus) if len(sus) >= MIN_PARTICIPANTS else None
    out["H5c_sus"] = judge_sus(sus_interval) if sus_interval else "insufficient data"
    out["sus_mean"] = list(sus_interval) if sus_interval else None

    return out


def secondary_results(tasks: Sequence[dict]) -> Dict[str, object]:
    """Announced in advance, never part of the verdict. Intervals are [estimate, lower, upper]."""
    known_recorded = bool(tasks) and all(str(r.get("known_before") or "").strip() in ("0", "1") for r in tasks)
    new_labels = [r for r in tasks if r["known_before"].strip() == "0"] if known_recorded else []
    return {
        "time_ratio_over_tasks": ratio_with_interval(paired_differences(tasks, log_time_to_correct, unit="task_id")),
        "time_ratio_wrong_answers_not_penalised": ratio_with_interval(
            paired_differences(tasks, lambda r: math.log(min(float(r["time_s"]), TIME_CAP_S)))),
        "time_ratio_without_known_labels": ratio_with_interval(paired_differences(new_labels, log_time_to_correct)),
        "known_before_recorded": known_recorded,
        "success_difference_partly_right_counts": t_interval(
            paired_differences(tasks, lambda r: 0.0 if r["score"] == "0" else 1.0)),
    }


def sample_report(tasks: Sequence[dict], people: Sequence[dict]) -> Dict[str, object]:
    """Who took part, and the two primary measures with the group as the unit: people of one household are not independent."""
    info = {r["participant_id"]: r for r in people}
    ids = {r["participant_id"] for r in tasks}
    if not info:
        return {"recorded": False, "note": "participants.csv is missing: groups of acquaintances cannot be checked"}
    if len(info) != len(people):
        raise ValueError("participants.csv has more than one row for a participant")
    missing = sorted(p for p in ids if not str(info.get(p, {}).get("group") or "").strip())
    if missing:
        raise ValueError("participants.csv has no group for " + ", ".join(missing))
    rows = [dict(r, group=info[r["participant_id"]]["group"].strip()) for r in tasks]
    sizes = Counter(info[p]["group"].strip() for p in ids)
    return {"recorded": True, "note": "", "group_sizes": dict(sizes),
            "age_band": dict(Counter(info[p].get("age_band") or "not recorded" for p in ids)),
            "computer_use": dict(Counter(info[p].get("computer_use") or "not recorded" for p in ids)),
            "time_ratio_over_groups": ratio_with_interval(paired_differences(rows, log_time_to_correct, unit="group")),
            "success_difference_over_groups": t_interval(paired_differences(rows, is_correct, unit="group"))}


# ------------------------------------------------------------------------------------------------ io
def read_csv(path: Path) -> List[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        lines = [ln for ln in fh if not ln.startswith("#")]
    return list(csv.DictReader(lines))


def is_synthetic(folder: Path) -> bool:
    """The fixture folder, or any file that starts with the banner written by study/collect.py for invented people."""
    if "example_data" in str(folder.resolve()) or folder.name.startswith("example_"):
        return True
    return any(BANNER_SYNTH in path.read_text(encoding="utf-8").split("\n", 1)[0] for path in folder.glob("*.csv"))


def sha256_dir(files: Sequence[Path]) -> str:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def analyse(tasks: List[dict], sus_rows: List[dict], seed: int = 1234, people: Sequence[dict] = ()) -> Dict[str, object]:
    for row in tasks:
        if row["condition"] not in ("tool", "manual"):
            raise ValueError(f"unknown condition {row['condition']!r}")
        if row["score"] not in ("0", "1", "2"):
            raise ValueError(f"score must be 0, 1 or 2, not {row['score']!r}")
        if not float(row["time_s"]) > 0:
            raise ValueError("time_s must be above 0")
    for (pid, task), count in Counter((r["participant_id"], r["task_id"]) for r in tasks).items():
        if count > 1:
            raise ValueError(f"participant {pid} has {count} rows for task {task}")
    per: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    success: Dict[str, List[int]] = defaultdict(list)
    for r in tasks:
        per[(r["participant_id"], r["condition"])].append(float(r["time_s"]))
        success[r["condition"]].append(1 if r["score"] == "2" else 0)
    participants = sorted({p for p, _ in per})
    complete = [p for p in participants if (p, "tool") in per and (p, "manual") in per]
    med_tool = [statistics.median(per[(p, "tool")]) for p in complete]
    med_manual = [statistics.median(per[(p, "manual")]) for p in complete]
    diffs = [t - m for t, m in zip(med_tool, med_manual)]           # negative = tool faster
    wil = wilcoxon_signed_rank_exact(diffs)
    lo, hi = bootstrap_median_diff(diffs, seed)
    per_part = per_participant_success(tasks)
    paired_rates = [r for r in per_part if r["rate_tool_minus_manual"] is not None]
    rate_diffs = [float(r["rate_tool_minus_manual"]) for r in paired_rates]       # positive = tool better
    rate_wil = wilcoxon_signed_rank_exact(rate_diffs)
    rlo, rhi = bootstrap_mean_diff(rate_diffs, seed)
    sus_by_participant: Dict[str, float] = {}
    for r in sus_rows:
        if r["participant_id"] in sus_by_participant:
            raise ValueError(f"participant {r['participant_id']} has more than one SUS row")
        sus_by_participant[r["participant_id"]] = sus_score([int(r[f"q{i}"]) for i in range(1, 11)])
    sus_scores = list(sus_by_participant.values())
    out = {
        "verdict": h5_verdict(tasks, sus_by_participant),
        "secondary": secondary_results(tasks),
        "sample": sample_report(tasks, people),
        "n_participants": len(participants), "n_complete_pairs": len(complete),
        "median_time_s": {"tool": statistics.median(med_tool) if med_tool else None,
                          "manual": statistics.median(med_manual) if med_manual else None},
        "median_paired_difference_s_tool_minus_manual": statistics.median(diffs) if diffs else None,
        "bootstrap_ci95_median_diff_s": [lo, hi],
        "success_rate": {c: (sum(v) / len(v) if v else None) for c, v in success.items()},
        "success_rate_note": "success_rate is POOLED over tasks (descriptive only); use success_rate_per_participant",
        "per_participant": per_part,
        "success_rate_per_participant": {
            "n_participants_with_both_conditions": len(paired_rates),
            "mean_rate": {c: (statistics.mean([float(r[c]["success_rate"]) for r in per_part if r[c]["success_rate"] is not None])
                              if any(r[c]["success_rate"] is not None for r in per_part) else None)
                          for c in ("tool", "manual")},
            "mean_paired_difference_tool_minus_manual": statistics.mean(rate_diffs) if rate_diffs else None,
            "bootstrap_ci95_mean_diff": [rlo, rhi], "wilcoxon": rate_wil},
        "order": order_report(tasks), "task_balance": task_balance(tasks),
        "wilcoxon": wil,
        "sus": {"n": len(sus_scores), "mean": statistics.mean(sus_scores) if sus_scores else None,
                "median": statistics.median(sus_scores) if sus_scores else None,
                "sd": statistics.stdev(sus_scores) if len(sus_scores) > 1 else None, "scores": sus_scores},
        "notes": [],
    }
    if wil["n_nonzero"] and wil["min_possible_p"] >= 0.05:
        out["notes"].append(f"with {wil['n_nonzero']} non-zero pairs the exact two-sided p cannot be below "
                            f"{wil['min_possible_p']:.3f}: no significance can be claimed (pilot sample)")
    if rate_wil["n_nonzero"] and rate_wil["min_possible_p"] >= 0.05:
        out["notes"].append(f"success rate: with {rate_wil['n_nonzero']} participants whose rate differs the exact p cannot be "
                            f"below {rate_wil['min_possible_p']:.3f}: no significance can be claimed")
    for key in ("order", "task_balance", "sample"):
        if out[key].get("note"):
            out["notes"].append(out[key]["note"])
    if len(complete) < 12:
        out["notes"].append("fewer than 12 complete participants: report as a pilot / descriptive only")
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=ROOT / "study" / "data")
    ap.add_argument("--out", type=Path, default=ROOT / "study" / "results")
    ap.add_argument("--allow-synthetic", action="store_true")
    ap.add_argument("--seed", type=int, default=1234)
    args = ap.parse_args(argv)
    synthetic = is_synthetic(args.data)
    if synthetic and not args.allow_synthetic:
        print("refusing: these data are SYNTHETIC; pass --allow-synthetic to test the script", file=sys.stderr)
        return 1
    tasks_f, sus_f = args.data / "tasks.csv", args.data / "sus.csv"
    if not tasks_f.exists() or not sus_f.exists():
        print(f"no study data in {args.data} (expected tasks.csv and sus.csv). The study has not been run.", file=sys.stderr)
        return 1
    people_f = args.data / "participants.csv"
    try:
        result = analyse(read_csv(tasks_f), read_csv(sus_f), args.seed, read_csv(people_f) if people_f.exists() else [])
    except (ValueError, KeyError) as exc:
        print(f"invalid data: {exc}", file=sys.stderr)
        return 1
    result["data_sha256"] = sha256_dir([f for f in (tasks_f, sus_f, people_f) if f.exists()])
    result["synthetic"] = synthetic
    result["banner"] = BANNER_SYNTH if synthetic else ""
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / ("example_study_analysis.json" if synthetic else "study_analysis.json")
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if synthetic:
        print(BANNER_SYNTH)
    print(json.dumps({k: result[k] for k in ("verdict", "n_participants", "median_time_s", "success_rate", "success_rate_per_participant",
                                             "wilcoxon", "order", "notes")}, indent=2))
    print("SUS mean:", result["sus"]["mean"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
