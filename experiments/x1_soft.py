"""X1 v3 - the application domain as a soft weight (RQ1c). Uses the cases and rules of :mod:`experiments.x1_natural`.

    python -m experiments.x1_soft tune --po-dir <dir>     # development languages (vi, zh-CN) only; prints the table
    python -m experiments.x1_soft test --po-dir <dir>     # held-out languages, with the frozen weight of configs/x1_soft.json

Hypothesis, grid, selection rule and refutation criteria: docs/research/QUESTIONS.md (RQ1c), written before tuning and before the test
languages were downloaded. No translation is written to the results.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, FrozenSet, List, NamedTuple, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments import stats  # noqa: E402
from experiments import x1_natural as x1  # noqa: E402
from experiments.common import provenance, write_result  # noqa: E402

pilot = x1.pilot
GRID = (0, 0.1, 0.25, 0.5, 1, 2, 4)
DEV_LANGS = ("vi", "zh_CN")
TEST_LANGS = ("ja", "ko", "fr", "de", "es", "ru")
CONFIG = ROOT / "experiments" / "configs" / "x1_soft.json"
HELDOUT = ROOT / "data" / "uict_natural" / "sources_heldout.json"
MIN_GAIN = 0.01
MIN_LANGS = 5


class SoftCase(NamedTuple):
    lang: str
    program: str
    term: str
    frequent: float
    context: float
    soft: float
    soft_wrong: float


def soft_rate(favoured: x1.Given, others: x1.Given, gold: FrozenSet[str], weight: float) -> float:
    """Chance that the best answer by ``votes(others) + weight * votes(favoured)`` is in ``gold`` (ties: a random pick)."""
    overall, extra = x1.votes(others), x1.votes(favoured)
    score = {a: round(v + weight * extra.get(a, 0.0), 9) for a, v in overall.items()}
    best = max(score.values())
    top = [a for a, v in score.items() if v == best]
    return sum(a in gold for a in top) / len(top)


def make_soft_cases(answers: pilot.Answers, domain: Dict[str, str], lang: str, weight: float) -> List[SoftCase]:
    """The contested cases of RQ1b with the soft arms added."""
    out = []
    for case in x1.make_cases(answers, domain):
        if not case.contested:
            continue
        given = answers[case.term]
        others = {p: a for p, a in given.items() if p != case.program}
        groups: Dict[str, x1.Given] = defaultdict(dict)
        for p, a in others.items():
            groups[domain[p]][p] = a
        same, gold = groups.pop(domain[case.program]), given[case.program]
        out.append(SoftCase(lang, case.program, case.term, case.frequent, case.context, soft_rate(same, others, gold, weight),
                            sum(soft_rate(g, others, gold, weight) for g in groups.values()) / len(groups)))
    return out


def term_mean(cases: Sequence[SoftCase], arm: str) -> float:
    by_term: Dict[str, List[float]] = defaultdict(list)
    for c in cases:
        by_term[c.term].append(getattr(c, arm))
    return sum(sum(v) / len(v) for v in by_term.values()) / len(by_term)


def choose_weight(rates: Dict[float, Sequence[float]]) -> float:
    """Highest mean over the development languages; the smaller weight on a tie."""
    return min(rates, key=lambda w: (-round(sum(rates[w]) / len(rates[w]), 9), w))


def verdict(primary: dict, against_wrong: dict, positive_langs: int, shuffle_p: float = 0.0) -> str:
    if primary["permutation_p"] >= 0.05 or primary["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if primary["gain"] < MIN_GAIN:
        return "refuted: gain below 1 point"
    if positive_langs < MIN_LANGS:
        return "refuted: not consistent across languages"
    if against_wrong["ci95_lo"] <= 0:
        return "refuted: not better than a wrong domain"
    if shuffle_p >= 0.05:
        return "refuted: not better than shuffled answers"
    return "supported"


def shuffle_check(answers: Dict[str, pilot.Answers], domain: Dict[str, str], weight: float, seed: int, times: int) -> dict:
    """The pooled gain of ``soft`` when the answers of every term are dealt out at random; the mean shows any bias of the estimator."""
    def gain(world: Dict[str, pilot.Answers]) -> float:
        cases = [c for lang, a in world.items() for c in make_soft_cases(a, domain, lang, weight)]
        return term_mean(cases, "soft") - term_mean(cases, "frequent")
    rng = random.Random(seed)
    observed = gain(answers)
    null = [gain({lang: x1.shuffled(a, rng) for lang, a in answers.items()}) for _ in range(times)]
    return {"observed": round(observed, 6), "shuffled_mean": round(sum(null) / times, 6), "times": times,
            "p": (1 + sum(g >= observed for g in null)) / (times + 1)}


def evaluate(by_lang: Dict[str, List[SoftCase]], seed: int, reps: int, shuffle_p: float = 0.0) -> Tuple[List[dict], str]:
    pooled = [c for cases in by_lang.values() for c in cases]
    rows = [{"lang": "pooled", **x1.compare(pooled, a, b, seed, reps)}
            for a, b in (("frequent", "soft"), ("soft_wrong", "soft"), ("frequent", "context"))]
    single: Dict[str, List[dict]] = {"soft": [], "context": []}
    for lang, cases in by_lang.items():
        for arm, found in single.items():
            found.append({"lang": lang, **x1.compare(cases, "frequent", arm, seed, reps)})
    for found in single.values():
        for row, p in zip(found, stats.holm([r["permutation_p"] for r in found])):
            row["permutation_p_holm"] = p
        rows += found
    result = verdict(rows[0], rows[1], sum(r["gain"] > 0 for r in single["soft"]), shuffle_p)
    for row in rows:
        row.setdefault("permutation_p_holm", None)
        row.update({k: round(v, 6) for k, v in row.items() if isinstance(v, float)})
    return rows, result


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("tune", "test"))
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    sources = pilot.SOURCES if args.command == "tune" else HELDOUT
    programs = json.loads(sources.read_text(encoding="utf-8"))["programs"]
    problems = pilot.check_files(args.po_dir, programs)
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    domain = {p["name"]: p["domain"] for p in programs}
    langs = DEV_LANGS if args.command == "tune" else TEST_LANGS
    answers = {lang: pilot.load_answers(args.po_dir, programs, lang)[0] for lang in langs}
    if args.command == "tune":
        rates = {w: [term_mean(make_soft_cases(answers[lang], domain, lang, w), "soft") for lang in langs] for w in GRID}
        print(json.dumps({"langs": langs, "rates": {str(w): [round(r, 6) for r in v] for w, v in rates.items()},
                          "chosen": choose_weight(rates)}, indent=1))
        return 0
    weight = json.loads(CONFIG.read_text(encoding="utf-8"))["weight"]
    # terms with fewer than 3 programs make no case, terms with one answer are not contested: neither changes the gain
    shared = {lang: {t: g for t, g in a.items() if len(g) > 2 and len(set().union(*g.values())) > 1} for lang, a in answers.items()}
    check = shuffle_check(shared, domain, weight, args.seed, 200)
    rows, result = evaluate({lang: make_soft_cases(answers[lang], domain, lang, weight) for lang in langs}, args.seed, args.reps, check["p"])
    meta = provenance({"sources": sources, "config": CONFIG})
    meta.update({"seed": args.seed, "reps": args.reps, "weight": weight})
    path = write_result("x1_soft", meta, {"verdict": result, "shuffle_check": check, "comparisons": rows}, {"comparisons": rows}, "", args.out)
    print(result, "->", path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
