"""X1 v4 - does the application domain help on terms with several MEANINGS? (RQ1d). Uses the cases of :mod:`experiments.x1_natural`.

    python scripts/uict_natural_pilot.py fetch --po-dir <dir>                   # once: vi and zh-CN
    python -m experiments.x1_senses fetch --po-dir <dir>                        # once: the six languages of RQ1c
    python -m experiments.x1_senses run --po-dir <dir>

A meaning is detected in the languages other than the target (style differs language by language, meaning differs in most of them). Term sets,
score, tests and refutation criteria: docs/research/QUESTIONS.md (RQ1d), written before this file. No translation is written to the results.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments import stats  # noqa: E402
from experiments import x1_natural as x1  # noqa: E402
from experiments import x1_soft as soft  # noqa: E402
from experiments.common import provenance, write_result  # noqa: E402

pilot = x1.pilot
LANGS = soft.DEV_LANGS + soft.TEST_LANGS
MIN_GAIN = 0.05
MIN_TERMS = 30
MARKED_MIN_LANGS = 3
DIVERGENT_MIN_LANGS = 4
RELABELLINGS = 500

# term -> (a pair of contexts of one program, or a pair of programs) -> language -> "the two translations differ"
Differences = Dict[str, Dict[Tuple[str, ...], Dict[str, bool]]]


class SenseCase(NamedTuple):
    lang: str
    program: str
    term: str
    frequent: float
    context: float
    wrong: float
    soft: float
    ceiling: float


def context_differences(contexts: Dict[str, Dict[str, Dict[str, Dict[str, str]]]]) -> Differences:
    """From ``language -> term -> program -> msgctxt -> answer``."""
    out: Differences = defaultdict(lambda: defaultdict(dict))
    for lang, terms in contexts.items():
        for term, programs in terms.items():
            for program, by_context in programs.items():
                for a, b in combinations(sorted(by_context), 2):
                    out[term][(program, a, b)][lang] = by_context[a] != by_context[b]
    return out


def program_differences(answers: Dict[str, pilot.Answers]) -> Differences:
    out: Differences = defaultdict(lambda: defaultdict(dict))
    for lang, terms in answers.items():
        for term, given in terms.items():
            for a, b in combinations(sorted(given), 2):
                out[term][(a, b)][lang] = not given[a] & given[b]
    return out


def marked_terms(differences: Differences, target: str) -> FrozenSet[str]:
    """Terms whose developers separate two meanings, judged without the target language."""
    def separates(by_lang: Dict[str, bool]) -> bool:
        seen = [d for lang, d in by_lang.items() if lang != target]
        return sum(seen) >= MARKED_MIN_LANGS and 2 * sum(seen) >= len(seen)
    return frozenset(t for t, pairs in differences.items() if any(separates(p) for p in pairs.values()))


def divergent_terms(differences: Differences, target: str) -> FrozenSet[str]:
    """Terms that two programs translate differently in every other language, judged without the target language."""
    def separates(by_lang: Dict[str, bool]) -> bool:
        seen = [d for lang, d in by_lang.items() if lang != target]
        return len(seen) >= DIVERGENT_MIN_LANGS and all(seen)
    return frozenset(t for t, pairs in differences.items() if any(separates(p) for p in pairs.values()))


def make_sense_cases(answers: pilot.Answers, domain: Dict[str, str], lang: str, weight: float, terms: Optional[Iterable[str]] = None,
                     same_team: FrozenSet[str] = frozenset()) -> List[SenseCase]:
    """Contested cases of RQ1b. A guess earns 1 / (number of answers of the held-out program): the user looks at one of its meanings."""
    if terms is not None:
        answers = {t: answers[t] for t in terms if t in answers}
    out = []
    for case in x1.make_cases(answers, domain, same_team):
        if not case.contested:
            continue
        given = answers[case.term]
        gold = given[case.program]
        others = {p: a for p, a in given.items() if p != case.program and not {p, case.program} <= same_team}
        same = {p: a for p, a in others.items() if domain[p] == domain[case.program]}
        n = len(gold)
        out.append(SenseCase(lang, case.program, case.term, case.frequent / n, case.context / n, case.wrong / n,
                             soft.soft_rate(same, others, gold, weight) / n, 1 / n))
    return out


def relabel_check(answers: Dict[str, pilot.Answers], domain: Dict[str, str], seed: int, times: int) -> dict:
    """The gain of ``context`` when the domain labels are dealt out at random among the programs, the same way in all languages."""
    def gain(labels: Dict[str, str]) -> float:
        cases = [c for lang, a in answers.items() for c in make_sense_cases(a, labels, lang, 0)]
        return soft.term_mean(cases, "context") - soft.term_mean(cases, "frequent") if cases else 0.0      # type: ignore[arg-type]
    rng, names, labels = random.Random(seed), sorted(domain), [domain[p] for p in sorted(domain)]
    observed, null = gain(domain), []
    for _ in range(times):
        rng.shuffle(labels)
        null.append(gain(dict(zip(names, labels))))
    return {"observed": round(observed, 6), "relabelled_mean": round(sum(null) / times, 6), "times": times,
            "p": (1 + sum(g >= observed for g in null)) / (times + 1)}


def verdict(primary: dict, against_wrong: dict, relabel_p: float) -> str:
    """The rule fixed in QUESTIONS.md, RQ1d."""
    if primary["n_terms"] < MIN_TERMS:
        return "too few terms"
    if primary["permutation_p_holm"] >= 0.05 or primary["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if primary["gain"] < MIN_GAIN:
        return "refuted: real but too small to matter"
    if against_wrong["ci95_lo"] <= 0:
        return "refuted: not better than a wrong domain"
    if relabel_p >= 0.05:
        return "refuted: not better than random domain labels"
    return "supported" if primary["program_ci95_lo"] > 0 else "supported for these programs only"


def evaluate(answers: Dict[str, pilot.Answers], sets: Dict[str, Dict[str, FrozenSet[str]]], domain: Dict[str, str], weight: float,
             seed: int, reps: int, times: int, same_team: FrozenSet[str] = frozenset()) -> Tuple[List[dict], Dict[str, dict]]:
    """``sets``: name -> target language -> terms. Returns the comparison table and one summary per primary set."""
    rows: List[dict] = []
    summary: Dict[str, dict] = {}
    primary: Dict[str, dict] = {}
    against: Dict[str, dict] = {}

    def add(name: str, lang: str, cases: Sequence[SenseCase], a: str, b: str) -> dict:
        row = {"set": name, "lang": lang, **x1.compare(cases, a, b, seed, reps), "permutation_p_holm": None}      # type: ignore[arg-type]
        rows.append(row)
        return row

    for name, terms in sets.items():
        chosen = {lang: {t: a for t, a in answers[lang].items() if t in terms[lang]} for lang in answers}
        by_lang = {lang: make_sense_cases(a, domain, lang, weight) for lang, a in chosen.items()}
        pooled = [c for cases in by_lang.values() for c in cases]
        if not pooled:
            summary[name] = {"verdict": "too few terms", "n_terms": 0}
            continue
        primary[name] = add(name, "pooled", pooled, "frequent", "context")
        against[name] = add(name, "pooled", pooled, "wrong", "context")
        add(name, "pooled", pooled, "frequent", "soft")
        for lang, cases in by_lang.items():
            if cases:
                add(name, lang, cases, "frequent", "context")
        team = [c for lang, a in chosen.items() for c in make_sense_cases(a, domain, lang, weight, same_team=same_team)]
        if same_team and team:
            add(f"{name}, other_team", "pooled", team, "frequent", "context")
        summary[name] = {"n_terms": primary[name]["n_terms"], "ceiling": round(soft.term_mean(pooled, "ceiling"), 6),      # type: ignore[arg-type]
                         "relabel_check": relabel_check(chosen, domain, seed, times)}
    for name, p in zip(primary, stats.holm([r["permutation_p"] for r in primary.values()])):
        primary[name]["permutation_p_holm"] = p
        summary[name]["verdict"] = verdict(primary[name], against[name], summary[name]["relabel_check"]["p"])
    rest = [c for lang, a in answers.items()
            for c in make_sense_cases(a, domain, lang, weight, [t for t in a if not any(t in s[lang] for s in sets.values())])]
    if rest:
        add("neither (contrast)", "pooled", rest, "frequent", "context")
    for row in rows:
        row.update({k: round(v, 6) for k, v in row.items() if isinstance(v, float)})
    return rows, summary


def load(po_dir: Path, sources: Sequence[Sequence[dict]]) -> Tuple[Dict[str, pilot.Answers], Dict[str, Dict[str, Dict[str, Dict[str, str]]]]]:
    """``(answers, contexts)`` per language; ``contexts`` is the input of :func:`context_differences`."""
    answers: Dict[str, pilot.Answers] = {}
    contexts: Dict[str, Dict[str, Dict[str, Dict[str, str]]]] = {}
    for lang in LANGS:
        programs = next(ps for ps in sources if any(lang in p["files"] for p in ps))
        answers[lang] = pilot.load_answers(po_dir, programs, lang)[0]
        found: Dict[str, Dict[str, Dict[str, str]]] = defaultdict(lambda: defaultdict(dict))
        for program in programs:
            if lang not in program["files"]:
                continue
            text = (po_dir / program["name"] / f"{lang}.po").read_text(encoding="utf-8", errors="replace")
            for entry in pilot.parse_po(text):
                term, answer = pilot.normalise_term(entry.source), pilot.normalise_answer(entry.target, lang)
                if term is not None and answer and answer != pilot.normalise_answer(term, lang):
                    found[term][program["name"]].setdefault(entry.context, answer)
        contexts[lang] = found
    return answers, contexts


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("fetch", "run"))
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    sources = [json.loads(p.read_text(encoding="utf-8"))["programs"] for p in (pilot.SOURCES, soft.HELDOUT)]
    if args.command == "fetch":
        pilot.fetch(args.po_dir, sources[1])
        return 0
    problems = [problem for programs in sources for problem in pilot.check_files(args.po_dir, programs)]
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    domain = {p["name"]: p["domain"] for programs in sources for p in programs}
    gnome = frozenset(p["name"] for programs in sources for p in programs if "/GNOME/" in p.get("repository", ""))
    answers, contexts = load(args.po_dir, sources)
    by_context, by_program = context_differences(contexts), program_differences(answers)
    sets = {"marked": {lang: marked_terms(by_context, lang) for lang in LANGS},
            "divergent": {lang: divergent_terms(by_program, lang) for lang in LANGS}}
    weight = json.loads(soft.CONFIG.read_text(encoding="utf-8"))["weight"]
    rows, summary = evaluate(answers, sets, domain, weight, args.seed, args.reps, RELABELLINGS, gnome)
    meta = provenance({"sources": pilot.SOURCES, "sources_heldout": soft.HELDOUT, "config": soft.CONFIG})
    meta.update({"seed": args.seed, "reps": args.reps, "weight": weight})
    path = write_result("x1_senses", meta, {"summary": summary, "comparisons": rows}, {"comparisons": rows}, "", args.out)
    print(json.dumps({name: s["verdict"] for name, s in summary.items()}), "->", path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
