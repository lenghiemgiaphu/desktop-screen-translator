"""X9 - a second model that checks the answer: is the label that was found really the one that was asked for? (RQ8)

    python -m experiments.x9_model train --po-dir <po> --models <models> --seed 1        # and seeds 2, 3; about 45 minutes each
    python -m experiments.x9_verify dev --po-dir <po> --models <models>                  # programs that RQ6 already used for its settings
    python -m experiments.x9_verify pin --new-dir <new>                                  # downloads new programs: only after the owner agreed
    python -m experiments.x9_verify test --po-dir <po> --new-dir <new> --models <models> # once, from a clean commit

X7 picks the most similar label. It could not refuse, because "Install Service" and "Uninstall Service" are very similar. Here the picks of X7 stay as
they are, and a verifier that reads both labels together gives one more number for the decision to answer or to refuse. Both arms therefore give the
same answer on every screen and differ only in when they stay silent. Hypotheses and refutation criteria: docs/research/QUESTIONS.md (RQ8).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from experiments import stats
from experiments import x1_natural as x1
from experiments import x1_soft as soft
from experiments import x7_guide as x7
from experiments.common import git_commit, provenance, write_result

CONFIG = x7.ROOT / "experiments" / "configs" / "x9_verify.json"
CANDIDATES = x7.ROOT / "data" / "uict_natural" / "candidates_refusal.json"
PINNED = x7.ROOT / "data" / "uict_natural" / "sources_refusal.json"           # written by ``pin``
LANGS = (*x7.LANGS, *soft.TEST_LANGS)                # all eight are judged
REQUIRED = x7.LANGS                                  # a new program must have enough labels in these
PROGRAMS, MIN_PROGRAMS = 6, 4                        # programs to look for, and the fewest that a language needs to be judged
MIN_SCREENS = 5
MIN_LABELS = MIN_SCREENS * (x7.SCREEN + 1)
MAX_BLOCKS = 50                                      # per program and language, so that no program outweighs the others
MIN_GAIN = 0.05
ARMS = {"similarity": 2, "verified": 3}              # arm -> number of leading features it uses

Pair = Tuple[str, str]                               # English label, label on the screen
Verifier = Callable[[Sequence[Pair]], Dict[Pair, float]]


# ---------------------------------------------------------------------------------------------------- one screen
class Picks(NamedTuple):
    """One row per target: the most similar label of a screen."""
    label: np.ndarray                                # its place in the block
    best: np.ndarray
    lead: np.ndarray


def picks(similarity: np.ndarray) -> Tuple[Picks, Picks]:
    """``(present, absent)`` for the matrix of one block, with the screens of :func:`x7_guide.outcomes`. Of equal labels the first is taken."""
    size = len(similarity)
    hidden = np.eye(size, size + 1, dtype=bool)
    stand_in = np.zeros_like(hidden)
    stand_in[:, size] = True

    def pick(gone: np.ndarray) -> Picks:
        screen = np.where(gone, -np.inf, similarity)
        order = np.argsort(-screen, axis=1, kind="stable")[:, :2]
        best, second = np.take_along_axis(screen, order, axis=1).T
        return Picks(order[:, 0], best, best - second)
    return pick(stand_in), pick(hidden)


def score(arm: x7.Arm, verifier: Verifier, blocks: Dict[str, List[x7.Block]]) -> x7.Scored:
    """All cases with the features best similarity, lead and the verifier's opinion of the picked label."""
    found: Tuple[List[tuple], List[tuple]] = ([], [])
    for program, own in blocks.items():
        for block in own:
            for present, part in zip((True, False), picks(arm(block))):
                found[not present].extend(
                    (program, block[i].term, present, present and j == i, best, lead, (block[i].english, block[j].local))
                    for i, (j, best, lead) in enumerate(zip(part.label.tolist(), part.best.tolist(), part.lead.tolist())))
    rows = found[0] + found[1]
    opinion = verifier(sorted({row[6] for row in rows}))
    return x7.Scored([r[0] for r in rows], [r[1] for r in rows], np.array([r[2] for r in rows], dtype=bool), np.array([r[3] for r in rows], dtype=float),
                     np.array([(r[4], r[5], opinion[r[6]]) for r in rows]))


# ---------------------------------------------------------------------------------------------------- refusing
def answered(columns: int, fitted: x7.Scored, calibration: x7.Scored, cases: x7.Scored) -> Tuple[Optional[float], np.ndarray, np.ndarray]:
    """``(limit, confidence, given)``: the procedure of RQ6 with the first ``columns`` features."""
    confidence = x7.fit_confidence(fitted.features[:, :columns], fitted.right)
    limit = x7.choose_limit(confidence(calibration.features[:, :columns]), calibration.right)
    sure = confidence(cases.features[:, :columns])
    return limit, sure, np.zeros(len(sure), dtype=bool) if limit is None else sure >= limit


def reach(confidence: np.ndarray, cases: x7.Scored) -> float:
    """Right answers on present screens if the limit were known that gives exactly the allowed share of wrong answers on these cases.
    It uses the solutions, so it compares arms and promises nothing."""
    order = np.argsort(-confidence, kind="stable")
    wrong = np.cumsum(1 - cases.right[order]) / np.arange(1, len(order) + 1)
    allowed = np.flatnonzero(wrong <= x7.MAX_WRONG)
    return float(cases.right[order[:allowed[-1] + 1]].sum() / cases.present.sum()) if len(allowed) else 0.0


def verdict_gain(row: dict, refusals: Sequence[dict]) -> str:
    """``refusals``: the rows of the verified arm, one per training seed."""
    if any(r["wrong_share"] is not None and r["wrong_share"] > x7.MAX_WRONG for r in refusals):
        return "refuted: more than 5 % wrong answers"
    if row["permutation_p_holm"] >= 0.05 or row["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if row["gain"] < MIN_GAIN:
        return "refuted: gain below 5 points"
    return "supported" if row["program_ci95_lo"] > 0 else "supported for these programs only"


# ---------------------------------------------------------------------------------------------------- the runs
Group = Dict[str, List[x7.Block]]


def _labels(groups: Sequence[Group]) -> List[x7.Label]:
    return [label for group in groups for blocks in group.values() for block in blocks for label in block]


def run(world: x7.World, test_blocks: Callable[[str], Group], models, seeds: Sequence[int], seed: int, reps: int, langs: Sequence[str],
        calibration: Sequence[str], min_programs: int = MIN_PROGRAMS) -> dict:
    """``test_blocks``: language -> the screens to judge; ``calibration``: the programs that set the limit."""
    gains, refusals, per_program, verdicts = [], [], [], {}
    for lang in langs:
        fit = world.blocks(world.split.development, lang)
        limits = world.blocks(calibration, lang, limit=x7.MAX_CALIBRATION_BLOCKS)
        test = test_blocks(lang)
        if len(test) < min_programs:
            verdicts[f"H8a {lang}"] = verdicts[f"H8b {lang}"] = "not judged: too few new programs"
            continue
        given: Dict[str, List[np.ndarray]] = {arm: [] for arm in ARMS}
        for s in seeds:
            arm = models.encoder(s).arm(_labels([fit, limits, test]))
            fitted, calibrated, cases = (score(arm, models.verifier(s), group) for group in (fit, limits, test))
            calibrated, cases = world.unseen(calibrated), world.unseen(cases)
            for name, columns in ARMS.items():
                limit, confidence, answers = answered(columns, fitted, calibrated, cases)
                refusals.append({"lang": lang, "arm": name, "seed": s, "calibration_cases": len(calibrated.term), "test_cases": len(cases.term),
                                 **x7.refusal(confidence, cases, limit), "reach": reach(confidence, cases)})
                given[name].append((cases.right * answers)[cases.present])
                for program in test:
                    own = np.array([p == program for p in cases.program], dtype=bool)
                    wrong = float(((1 - cases.right) * answers)[own].sum())
                    per_program.append({"lang": lang, "arm": name, "seed": s, "program": program, "present_cases": int((own & cases.present).sum()),
                                        "answers": int(answers[own].sum()), "wrong": int(wrong), "right": int((cases.right * answers)[own].sum())})
        # the present cases are the same for every seed: only the encoder differs
        columns_of = {name: np.mean(parts, axis=0) for name, parts in given.items()}
        where = np.flatnonzero(cases.present)
        paired = [SimpleNamespace(program=cases.program[i], term=cases.term[i], **{a: float(v[k]) for a, v in columns_of.items()})
                  for k, i in enumerate(where)]
        gains.append({"lang": lang, **x1.compare(paired, "similarity", "verified", seed, reps)})       # type: ignore[arg-type]
    for row, p in zip(gains, stats.holm([r["permutation_p"] for r in gains])):
        row["permutation_p_holm"] = p
        verified = [r for r in refusals if r["lang"] == row["lang"] and r["arm"] == "verified"]
        verdicts[f"H8a {row['lang']}"] = verdict_gain(row, verified)
        verdicts[f"H8b {row['lang']}"] = x7.verdict_refusing(verified)

    def rounded(rows: Sequence[dict]) -> List[dict]:
        return [{k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in rows]
    return {"verdicts": dict(sorted(verdicts.items())), "gain": rounded(gains), "refusing": rounded(refusals), "per_program": per_program}


# ---------------------------------------------------------------------------------------------------- new programs
def _download(url: str) -> Optional[bytes]:
    if not url.startswith("https://"):
        raise ValueError("only https sources are allowed")
    try:
        with urllib.request.urlopen(url, timeout=90) as reply:  # noqa: S310 # nosec B310 - https is checked above
            return reply.read()
    except urllib.error.HTTPError as problem:
        if problem.code == 404:                      # the program has no such translation; any other failure must stop the run
            return None
        raise


def _head(repository: str) -> str:
    out = subprocess.run(["git", "ls-remote", repository, "HEAD"], capture_output=True, text=True, timeout=90, check=True)      # nosec B603 B607
    return out.stdout.split()[0]


def pin(new_dir: Path, candidates: Sequence[dict], download=_download, head=_head) -> dict:
    """Go down the fixed list and keep the first ``PROGRAMS`` programs with enough labels in ``REQUIRED``. Nothing is scored."""
    kept: List[dict] = []
    log: List[dict] = []
    for program in candidates:
        if len(kept) == PROGRAMS:
            break
        commit = head(program["repository"])
        files, counts = {}, {}
        for lang in LANGS:
            url = program["raw"].format(commit=commit, lang=lang)
            data = download(url)
            if data is not None:
                files[lang] = (url, data)
                counts[lang] = len(x7.read_labels(data.decode("utf-8", errors="replace"), lang))
            if lang in REQUIRED and counts.get(lang, 0) < MIN_LABELS:
                break
        enough = all(counts.get(lang, 0) >= MIN_LABELS for lang in REQUIRED)
        log.append({"name": program["name"], "kept": enough, "labels": counts})
        if not enough:
            continue
        for lang, (_url, data) in files.items():
            path = new_dir / program["name"] / f"{lang}.po"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        kept.append({"name": program["name"], "repository": program["repository"], "commit": commit,
                     "files": {lang: {"url": url, "sha256": hashlib.sha256(data).hexdigest()} for lang, (url, data) in files.items()}})
    return {"note": "New test programs of RQ8, chosen by the rule written there. Translations belong to their authors; none is copied into this repository.",
            "log": log, "programs": kept}


def new_blocks(new_dir: Path, programs: Sequence[dict], lang: str) -> Group:
    group = {p["name"]: x7.make_blocks(x7.load_labels(new_dir, p["name"], lang), limit=MAX_BLOCKS) for p in programs if lang in p["files"]}
    return {name: blocks for name, blocks in group.items() if len(blocks) >= MIN_SCREENS}


def _fail(*problems: str) -> int:
    sys.stderr.write("\n".join(problems) + "\n")
    return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("dev", "pin", "test"))
    ap.add_argument("--po-dir", type=Path)
    ap.add_argument("--new-dir", type=Path)
    ap.add_argument("--models", type=Path)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.command != "dev" and args.new_dir is None or args.command != "pin" and (args.po_dir is None or args.models is None):
        ap.error("dev needs --po-dir and --models, pin needs --new-dir, test needs all three")
    if args.command == "pin":
        if PINNED.exists():
            return _fail(f"{PINNED.name} exists: the programs are chosen once.")
        found = pin(args.new_dir, json.loads(CANDIDATES.read_text(encoding="utf-8"))["programs"])
        PINNED.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(found["log"], indent=1))
        return 0
    if args.command == "test" and git_commit().endswith("+dirty"):
        return _fail("The test runs only from a clean commit, so that the history shows what was fixed first.")
    problems = [p for source in (x7.pilot.SOURCES, soft.HELDOUT)
                for p in x7.pilot.check_files(args.po_dir, json.loads(source.read_text(encoding="utf-8"))["programs"])]
    programs = json.loads(PINNED.read_text(encoding="utf-8"))["programs"] if args.command == "test" and PINNED.is_file() else []
    if args.command == "test":
        problems += x7.pilot.check_files(args.new_dir, programs)
        if len(programs) < MIN_PROGRAMS:
            problems.append(f"RQ8 needs at least {MIN_PROGRAMS} new programs")
    if problems:
        return _fail(*problems)
    from experiments import x9_model
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    models = x9_model.Models(args.models, json.loads(x7.CONFIG.read_text(encoding="utf-8")), config)
    split = x7.split_programs(x7.load_programs())
    world = x7.World(args.po_dir, split)
    started = time.perf_counter()
    meta = provenance({"sources": x7.pilot.SOURCES, "sources_heldout": soft.HELDOUT, "encoder": x7.CONFIG, "config": CONFIG, "sources_refusal": PINNED})
    meta.update({"seed": args.seed, "reps": args.reps, "models": models.versions()})
    if args.command == "dev":                        # each calibration program is judged with the limit of the two others
        runs = {p: run(world, lambda lang, p=p: world.blocks([p], lang, limit=MAX_BLOCKS), models, config["seeds"], args.seed, 200, LANGS,
                       [q for q in split.calibration if q != p], 1) for p in split.calibration}
        rows = [{"program": p, **row} for p, found in runs.items() for row in found["refusing"]]
        path = write_result("x9_verify_dev", meta, {"refusing": rows}, {"refusing": rows}, "DEVELOPMENT PROGRAMS - used to choose settings, not a result", args.out)
    else:
        found = run(world, lambda lang: new_blocks(args.new_dir, programs, lang), models, config["seeds"], args.seed, args.reps, LANGS, split.calibration)
        found["seconds_per_answer"] = models.time_per_answer(config["seeds"][0])
        path = write_result("x9_verify", meta, found, {k: found[k] for k in ("gain", "refusing", "per_program")}, "", args.out)
        print(json.dumps(found["verdicts"], indent=1))
    print(path.name, f"{time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
