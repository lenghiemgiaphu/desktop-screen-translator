"""X12 - up to three marked places on programs that no experiment has used: does the verifier make the offers better, and are they usable? (RQ10)

    python -m experiments.x12_offers pin --new-dir <new>                                                          # once, after the criteria are on GitHub
    python -m experiments.x12_offers test --po-dir <po> --new-dir <new> --models <models> --cache <cache>         # once, from a clean commit

Models, screens, calibration programs and scores are those of X9 and X11; no model is trained. Hypotheses and refutation criteria:
docs/research/QUESTIONS.md (RQ10), written before any of the new programs was opened.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from experiments import stats
from experiments import x1_soft as soft
from experiments import x7_guide as x7
from experiments import x8_shortlist as x8
from experiments import x9_verify as x9
from experiments import x11_unsure as x11
from experiments.common import git_commit, provenance, write_result

CANDIDATES = x7.ROOT / "data" / "uict_natural" / "candidates_offers.json"
PINNED = x7.ROOT / "data" / "uict_natural" / "sources_offers.json"            # written by ``pin``
MISS = 0.05                                          # chosen on the used programs of RQ8 (X11, table "limits")
MIN_GAIN = 0.05
MAX_LOSS = 0.05                                      # how much more rarely ``verified`` may mark the control


def verdict_gain(empty: dict, shown: dict) -> str:
    """H10a. ``empty`` and ``shown``: rows of :func:`x11_unsure.offer_gain`; ``empty`` carries the Holm-adjusted p."""
    if empty["permutation_p_holm"] >= 0.05 or empty["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if empty["gain"] < MIN_GAIN:
        return "refuted: gain below 5 points"
    if shown["ci95_lo"] <= -MAX_LOSS:
        return "refuted: the control may be marked too much more rarely"
    return "supported" if empty["program_ci95_lo"] > 0 else "supported for these programs only"


def judge(cache: Path, langs: Sequence[str], seeds: Sequence[int], seed: int, reps: int) -> dict:
    """``langs``: the judged languages. H10b uses the bounds of H7b (:func:`x8_shortlist.verdict_marking`)."""
    marking: List[dict] = []
    gains: List[dict] = []
    verdicts: Dict[str, str] = {}
    for lang in langs:
        offered: Dict[str, List[dict]] = {"plain": [], "verified": []}
        for s in seeds:
            fit, limits, test = (x11.load(cache, lang, s)[g] for g in x11.GROUPS)
            for arm, own in offered.items():
                place, judged = x11.place_scores(x11.OFFER_ARMS[arm], fit, limits, test)
                limit = x11.offer_limit(place, limits, MISS)
                own.append(x11.offers(judged, limit, test))
                marking.append({"lang": lang, "arm": arm, "seed": s, "limit": limit, "n_cases": int(test.present.sum()), **x11.marking(own[-1], test)})
        gains += [{"lang": lang, **row} for row in x11.offer_gain(offered, test, seed, reps)]
    empty = [r for r in gains if r["measure"] == "empty"]
    for row, p in zip(empty, stats.holm([r["permutation_p"] for r in empty])):
        row["permutation_p_holm"] = p
    for row in gains:
        row.setdefault("permutation_p_holm", None)
    for row in empty:
        lang = row["lang"]
        verdicts[f"H10a {lang}"] = verdict_gain(row, next(r for r in gains if r["lang"] == lang and r["measure"] == "shown"))
        verdicts[f"H10b {lang}"] = x8.verdict_marking([r for r in marking if r["lang"] == lang and r["arm"] == "verified"])
    tables = {"gain": gains, "marking": marking}
    return {"verdicts": dict(sorted(verdicts.items())),
            **{name: [{k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in rows] for name, rows in tables.items()}}


def _fail(*problems: str) -> int:
    sys.stderr.write("\n".join(problems) + "\n")
    return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("pin", "test"))
    ap.add_argument("--new-dir", type=Path, required=True)
    ap.add_argument("--po-dir", type=Path)
    ap.add_argument("--models", type=Path)
    ap.add_argument("--cache", type=Path, help="an empty folder outside the repository; a run that was cut off goes on from it")
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.command == "pin":
        if PINNED.exists():
            return _fail(f"{PINNED.name} exists: the programs are chosen once.")
        found = x9.pin(args.new_dir, json.loads(CANDIDATES.read_text(encoding="utf-8"))["programs"])
        found["note"] = found["note"].replace("RQ8", "RQ10")
        PINNED.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(found["log"], indent=1))
        return 0
    if None in (args.po_dir, args.models, args.cache):
        ap.error("test needs --po-dir, --models and --cache")
    if git_commit().endswith("+dirty"):
        return _fail("The test runs only from a clean commit, so that the history shows what was fixed first.")
    programs = json.loads(PINNED.read_text(encoding="utf-8"))["programs"] if PINNED.is_file() else []
    problems = [p for source in (x7.pilot.SOURCES, soft.HELDOUT)
                for p in x7.pilot.check_files(args.po_dir, json.loads(source.read_text(encoding="utf-8"))["programs"])]
    problems += x7.pilot.check_files(args.new_dir, programs)
    if len(programs) < x9.MIN_PROGRAMS:
        problems.append(f"RQ10 needs at least {x9.MIN_PROGRAMS} new programs")
    if problems:
        return _fail(*problems)
    from experiments import x9_model
    config = json.loads(x9.CONFIG.read_text(encoding="utf-8"))
    models = x9_model.Models(args.models, json.loads(x7.CONFIG.read_text(encoding="utf-8")), config)
    started = time.perf_counter()
    test = {lang: x9.new_blocks(args.new_dir, programs, lang) for lang in x9.LANGS}
    judged = [lang for lang in x9.LANGS if len(test[lang]) >= x9.MIN_PROGRAMS]
    x11.score_all(x7.World(args.po_dir, x7.split_programs(x7.load_programs())), test.__getitem__, models, config["seeds"], judged, args.cache)
    found = judge(args.cache, judged, config["seeds"], args.seed, args.reps)
    found["verdicts"].update({f"{h} {lang}": "not judged: too few new programs" for h in ("H10a", "H10b") for lang in x9.LANGS if lang not in judged})
    meta = provenance({"sources": x7.pilot.SOURCES, "sources_heldout": soft.HELDOUT, "encoder": x7.CONFIG, "config": x9.CONFIG, "sources_offers": PINNED})
    meta.update({"seed": args.seed, "reps": args.reps, "models": models.versions()})
    path = write_result("x12_offers", meta, found, {k: found[k] for k in ("gain", "marking")}, "", args.out)
    print(json.dumps(found["verdicts"], indent=1))
    print(path.name, f"{time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
