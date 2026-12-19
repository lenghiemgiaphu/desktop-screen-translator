"""Analysis of the user study (RQ5). Stdlib only (matplotlib optional for plots).

    python study/analyze.py --data study/data               # the owner's REAL data (never committed)
    python study/analyze.py --data study/example_data --allow-synthetic   # tests the script; output says SYNTHETIC - NEVER CITE

Inputs (CSV, UTF-8; schemas in study/PROTOCOL.md, section 7):
  tasks.csv  participant_id, task_id, condition (tool|manual), time_s, score        (score 0 / 1 / 2 = wrong / partly / correct)
  sus.csv    participant_id, q1 ... q10 (1-5)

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
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
BANNER_SYNTH = "SYNTHETIC - NEVER CITE"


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


# ------------------------------------------------------------------------------------------------ io
def read_csv(path: Path) -> List[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        lines = [ln for ln in fh if not ln.startswith("#")]
    return list(csv.DictReader(lines))


def sha256_dir(files: Sequence[Path]) -> str:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def analyse(tasks: List[dict], sus_rows: List[dict], seed: int = 1234) -> Dict[str, object]:
    for row in tasks:
        if row["condition"] not in ("tool", "manual"):
            raise ValueError(f"unknown condition {row['condition']!r}")
        if row["score"] not in ("0", "1", "2"):
            raise ValueError(f"score must be 0, 1 or 2, not {row['score']!r}")
        if float(row["time_s"]) < 0:
            raise ValueError("negative time")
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
    sus_scores = []
    for r in sus_rows:
        sus_scores.append(sus_score([int(r[f"q{i}"]) for i in range(1, 11)]))
    out = {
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
    for key in ("order", "task_balance"):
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
    synthetic = "example_data" in str(args.data.resolve()) or args.data.name.startswith("example_")
    if synthetic and not args.allow_synthetic:
        print("refusing: this is the SYNTHETIC fixture; pass --allow-synthetic to test the script", file=sys.stderr)
        return 1
    tasks_f, sus_f = args.data / "tasks.csv", args.data / "sus.csv"
    if not tasks_f.exists() or not sus_f.exists():
        print(f"no study data in {args.data} (expected tasks.csv and sus.csv). The study has not been run.", file=sys.stderr)
        return 1
    try:
        result = analyse(read_csv(tasks_f), read_csv(sus_f), args.seed)
    except (ValueError, KeyError) as exc:
        print(f"invalid data: {exc}", file=sys.stderr)
        return 1
    result["data_sha256"] = sha256_dir([tasks_f, sus_f])
    result["synthetic"] = synthetic
    result["banner"] = BANNER_SYNTH if synthetic else ""
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / ("example_study_analysis.json" if synthetic else "study_analysis.json")
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if synthetic:
        print(BANNER_SYNTH)
    print(json.dumps({k: result[k] for k in ("n_participants", "median_time_s", "success_rate", "success_rate_per_participant",
                                             "wilcoxon", "order", "notes")}, indent=2))
    print("SUS mean:", result["sus"]["mean"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
