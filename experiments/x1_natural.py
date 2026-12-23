"""X1 v2 - does the application domain predict the human translation of a held-out program? (RQ1b)

    python scripts/uict_natural_pilot.py fetch --po-dir <dir>     # once: the pinned PO files, outside the repository
    python -m experiments.x1_natural --po-dir <dir>

Hypothesis, arms, analysis set and refutation criteria were fixed in docs/research/QUESTIONS.md (RQ1b) before this file was written. No
translation is written to the results, only counts and rates: the PO files belong to their authors.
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
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import uict_natural_pilot as pilot  # noqa: E402

from experiments import stats  # noqa: E402
from experiments.common import provenance, write_result  # noqa: E402

MIN_GAIN = 0.05
Given = Dict[str, FrozenSet[str]]                    # program -> its answers for one term


class Case(NamedTuple):
    program: str
    term: str
    contested: bool
    frequent: float
    context: float
    wrong: float
    one_same: float
    one_other: float


def votes(given: Given) -> Dict[str, float]:
    """Each program has one vote, shared between its answers."""
    out: Dict[str, float] = defaultdict(float)
    for answers in given.values():
        for a in answers:
            out[a] += 1 / len(answers)
    return out


def hit_rate(voters: Given, everyone: Given, gold: FrozenSet[str]) -> float:
    """Chance that the most used answer of ``voters`` (ties: most used by ``everyone``, then a random pick) is in ``gold``."""
    local, overall = votes(voters), votes(everyone)
    best = max((round(local[a], 9), round(overall[a], 9)) for a in local)
    top = [a for a in local if (round(local[a], 9), round(overall[a], 9)) == best]
    return sum(a in gold for a in top) / len(top)


def make_case(program: str, term: str, given: Given, domain: Dict[str, str]) -> Optional[Case]:
    others = {p: a for p, a in given.items() if p != program}
    groups: Dict[str, Given] = defaultdict(dict)
    for p, a in others.items():
        groups[domain[p]][p] = a
    same = groups.pop(domain[program], None)
    if not same or not groups:
        return None
    gold = given[program]
    rest = [a for g in groups.values() for a in g.values()]
    return Case(program, term, len(set().union(*given.values())) > 1, hit_rate(others, others, gold), hit_rate(same, others, gold),
                sum(hit_rate(g, others, gold) for g in groups.values()) / len(groups),
                sum(bool(a & gold) for a in same.values()) / len(same), sum(bool(a & gold) for a in rest) / len(rest))


def make_cases(answers: pilot.Answers, domain: Dict[str, str], same_team: FrozenSet[str] = frozenset()) -> List[Case]:
    """``same_team``: programs that must not be predicted from each other.

    ``contested`` is a property of the TERM (its programs, the held-out one included, use at least two answers). The first run decided it per case from
    the other programs only. That kept both cases of a term when the domain was right but one when it was wrong, and since each term
    counts once, it pushed ``context`` about 2 to 3 points down (found with shuffled data; Amendments in QUESTIONS.md)."""
    cases = []
    for term, given in sorted(answers.items()):
        contested = len(set().union(*given.values())) > 1
        for program in sorted(given):
            pool = {p: a for p, a in given.items() if p == program or not {p, program} <= same_team}
            case = make_case(program, term, pool, domain)
            if case:
                cases.append(case._replace(contested=contested))
    return cases


def shuffled(answers: pilot.Answers, rng: random.Random) -> pilot.Answers:
    """The answers of every term dealt out again among the same programs: a world where the domain cannot matter."""
    out = {}
    for term, given in answers.items():
        dealt = list(given.values())
        rng.shuffle(dealt)
        out[term] = dict(zip(given, dealt))
    return out


def program_ci(cases: Sequence[Case], a: str, b: str, seed: int, reps: int) -> Tuple[float, float]:
    """95 % CI of the mean of ``b - a`` over cases when whole held-out programs are resampled."""
    table: Dict[str, List[float]] = defaultdict(lambda: [0, 0.0])
    for c in cases:
        table[c.program][0] += 1
        table[c.program][1] += getattr(c, b) - getattr(c, a)
    rng, rows = random.Random(seed), list(table.values())
    means = []
    for _ in range(reps):
        picked = rng.choices(rows, k=len(rows))
        means.append(sum(r[1] for r in picked) / sum(r[0] for r in picked))
    means.sort()
    return means[int(0.025 * reps)], means[min(reps - 1, int(0.975 * reps))]


def compare(cases: Sequence[Case], a: str, b: str, seed: int, reps: int) -> dict:
    """``b`` minus ``a``: every term counts once."""
    by_term: Dict[str, List[Case]] = defaultdict(list)
    for c in cases:
        by_term[c.term].append(c)

    def rate(arm: str) -> List[float]:
        return [sum(getattr(c, arm) for c in cs) / len(cs) for cs in by_term.values()]
    ra, rb = rate(a), rate(b)
    diffs = [y - x if abs(y - x) > 1e-12 else 0.0 for x, y in zip(ra, rb)]
    gain, lo, hi = stats.bootstrap_mean_ci(diffs, seed, reps)
    better, worse, ties, p = stats.term_sign_test(diffs)
    p_mean = stats.sign_flip_permutation_test(diffs, seed)
    p_lo, p_hi = program_ci(cases, a, b, seed, reps)
    return {"a": a, "b": b, "n_terms": len(by_term), "n_cases": len(cases), "n_programs": len({c.program for c in cases}),
            "rate_a": sum(ra) / len(ra), "rate_b": sum(rb) / len(rb), "gain": gain, "ci95_lo": lo, "ci95_hi": hi,
            "terms_b_better": better, "terms_a_better": worse, "terms_equal": ties, "permutation_p": p_mean, "sign_test_p": p,
            "program_ci95_lo": p_lo, "program_ci95_hi": p_hi}


def verdict(primary: dict, against_wrong: dict) -> str:
    """The rule fixed in QUESTIONS.md, RQ1b."""
    if primary["permutation_p_holm"] >= 0.05 or primary["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if against_wrong["ci95_lo"] <= 0:
        return "refuted: not better than a wrong domain"
    if primary["gain"] < MIN_GAIN:
        return "refuted: real but too small to matter"
    return "supported" if primary["program_ci95_lo"] > 0 else "supported for these programs only"


def run(po_dir: Path, programs: Sequence[dict], seed: int, reps: int) -> Tuple[List[dict], List[dict], Dict[str, str]]:
    domain = {p["name"]: p["domain"] for p in programs}
    gnome = frozenset(p["name"] for p in programs if "/GNOME/" in p.get("repository", ""))
    rows, per_program, primaries = [], [], {}
    for lang in pilot.LANGS:
        answers, _declared, _spelling = pilot.load_answers(po_dir, programs, lang)
        everything = make_cases(answers, domain)
        sets = {"contested": [c for c in everything if c.contested], "all": everything,
                "other_team": [c for c in make_cases(answers, domain, gnome) if c.contested]}
        for name, cases in sets.items():
            if not cases:
                continue
            for a, b in (("frequent", "context"), ("wrong", "context"), ("one_other", "one_same")):
                row = {"lang": lang, "set": name, **compare(cases, a, b, seed, reps)}
                rows.append(row)
                if name == "contested":
                    primaries[(lang, a)] = row
        for program in sorted({c.program for c in sets["contested"]}):
            own = [c for c in sets["contested"] if c.program == program]
            per_program.append({"lang": lang, "program": program, "domain": domain[program], "n_cases": len(own),
                                **{arm: round(sum(getattr(c, arm) for c in own) / len(own), 4) for arm in ("frequent", "context", "wrong")}})
    langs = [lang for lang in pilot.LANGS if (lang, "frequent") in primaries]
    for lang, p in zip(langs, stats.holm([primaries[(lang, "frequent")]["permutation_p"] for lang in langs])):
        primaries[(lang, "frequent")]["permutation_p_holm"] = p
    verdicts = {lang: verdict(primaries[(lang, "frequent")], primaries[(lang, "wrong")]) for lang in langs}
    for row in rows:
        row.setdefault("permutation_p_holm", None)
        row.update({k: round(v, 6) for k, v in row.items() if isinstance(v, float)})
    return rows, per_program, verdicts


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    programs = json.loads(pilot.SOURCES.read_text(encoding="utf-8"))["programs"]
    problems = pilot.check_files(args.po_dir, programs)
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    rows, per_program, verdicts = run(args.po_dir, programs, args.seed, args.reps)
    meta = provenance({"sources": pilot.SOURCES})
    meta.update({"seed": args.seed, "reps": args.reps})
    payload = {"verdicts": verdicts, "comparisons": rows, "disclosure": "A pilot on the same files had shown higher agreement inside a domain "
               "before the hypothesis was written; see QUESTIONS.md, RQ1b."}
    path = write_result("x1_natural", meta, payload, {"comparisons": rows, "programs": per_program}, "", args.out)
    print(json.dumps(verdicts, ensure_ascii=False), "->", path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
