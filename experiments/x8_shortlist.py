"""X8 - up to three marked places instead of one answer (RQ7).

    python -m experiments.x8_shortlist --po-dir <po> --models <models>          # once, from a clean commit

The models, labels, blocks and split are those of X7; the trained weights are not trained again. New are the question (is the named control among the
marked places, and is nothing marked when it is absent?) and the data: the four test programs in six languages that X7 never scored.
Hypotheses and refutation criteria: docs/research/QUESTIONS.md (RQ7), written before this file was run on any program.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence

import numpy as np

from experiments import stats
from experiments import x1_soft as soft
from experiments import x7_guide as x7
from experiments.common import git_commit, provenance, write_result

LANGS = soft.TEST_LANGS
BASELINES = ("embed", "translate_nllb", "translate_embed_nllb")            # Opus-MT would need six more downloads
PLACES = 3
MISS = 0.10                         # share of the calibration targets that may lie below the limit
MIN_GAIN = 0.03
MIN_SHOWN = 0.85
MAX_PLACES = 2.0
MIN_EMPTY = 0.40


class Marks(NamedTuple):
    """One row per target of a block."""
    ranked: np.ndarray              # chance that the target is among the first three of its present screen
    shown: np.ndarray               # the same, but only labels at or above the limit are marked
    places: np.ndarray              # number of marks on the present screen
    empty: np.ndarray               # nothing is marked on the absent screen


def limit_for(targets: Sequence[float], miss: float = MISS) -> float:
    """The highest limit that keeps at least ``1 - miss`` of the calibration targets."""
    ordered = np.sort(np.asarray(targets, dtype=float))
    return float(ordered[math.floor(miss * len(ordered) + 1e-9)])


def marks(similarity: np.ndarray, limit: float) -> Marks:
    size = len(similarity)
    own = np.eye(size, size + 1, dtype=bool)
    present, absent = similarity[:, :size], similarity[~own].reshape(size, size)
    target = np.diag(present)
    better = (present > target[:, None] + 1e-9).sum(axis=1)
    equal = (np.abs(present - target[:, None]) <= 1e-9).sum(axis=1)         # ties are marked in random order; the target is one of them
    ranked = np.clip((PLACES - better) / equal, 0, 1)
    return Marks(ranked, ranked * (target >= limit), np.minimum(PLACES, (present >= limit).sum(axis=1)).astype(float),
                 (absent < limit).all(axis=1).astype(float))


def verdict_finding(row: dict) -> str:
    if row["permutation_p_holm"] >= 0.05 or row["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if row["gain"] < MIN_GAIN:
        return "refuted: gain below 3 points"
    return "supported" if row["program_ci95_lo"] > 0 else "supported for these programs only"


def verdict_marking(rows: Sequence[dict]) -> str:
    """``rows``: one per training seed; every seed must pass."""
    if any(r["shown"] < MIN_SHOWN for r in rows):
        return "refuted: the control is marked too rarely"
    if any(r["places"] > MAX_PLACES for r in rows):
        return "refuted: too many places are marked"
    if any(r["empty"] < MIN_EMPTY for r in rows):
        return "refuted: places are marked too often when the control is absent"
    return "supported"


def build_arms(lang: str, models, seeds: Sequence[int], labels: Sequence[x7.Label]) -> Dict[str, x7.Arm]:
    translated = models.translate(sorted({label.english for label in labels}), lang, "nllb")
    by_term = {label.term: translated[label.english] for label in labels}
    arms = {"embed": models.encoder(None).arm(labels),
            "translate_nllb": x7.text_arm({t: x7.pilot.normalise_answer(v, lang) for t, v in by_term.items()}),
            "translate_embed_nllb": models.encoder(None).arm(labels, by_term)}
    arms.update({f"tuned_{seed}": models.encoder(seed).arm(labels) for seed in seeds})
    return arms


def _unseen(world: x7.World, block: x7.Block) -> np.ndarray:
    return np.array([label.term not in world.seen for label in block[:-1]], dtype=bool)


def run(world: x7.World, models, seeds: Sequence[int], seed: int, reps: int, langs: Sequence[str] = LANGS) -> dict:
    primary, others, marking, verdicts = [], [], [], {}
    tuned = [f"tuned_{s}" for s in seeds]
    for lang in langs:
        calibration = world.blocks(world.split.calibration, lang, limit=x7.MAX_CALIBRATION_BLOCKS)
        test = world.blocks(world.split.test, lang)
        arms = build_arms(lang, models, seeds, [x for g in (calibration, test) for blocks in g.values() for block in blocks for x in block])
        ranked: Dict[str, x7.Scored] = {}
        for name, arm in arms.items():
            limit = limit_for([v for blocks in calibration.values() for block in blocks for v in np.diag(arm(block))[_unseen(world, block)]])
            names: List[str] = []
            terms: List[str] = []
            found: List[Marks] = []
            for program, blocks in test.items():
                for block in blocks:
                    keep = _unseen(world, block)
                    found.append(Marks(*(column[keep] for column in marks(arm(block), limit))))
                    kept = [label.term for label, k in zip(block, keep) if k]
                    names += [program] * len(kept)
                    terms += kept
            ranked_all, shown, places, empty = (np.concatenate(column) for column in zip(*found))
            ranked[name] = x7.Scored(names, terms, np.ones(len(terms), dtype=bool), ranked_all, np.zeros((len(terms), 2)))
            marking.append({"lang": lang, "arm": name, "limit": limit, "n_cases": len(terms), "shown": float(shown.mean()),
                            "places": float(places.mean()), "empty": float(empty.mean())})
        for row in x7.finding(ranked, tuned, seed, reps):
            (primary if row["primary"] else others).append({"lang": lang, **row})
        verdicts[f"H7b {lang}"] = verdict_marking([r for r in marking if r["lang"] == lang and r["arm"] in tuned])
    for row, p in zip(primary, stats.holm([r["permutation_p"] for r in primary])):
        row["permutation_p_holm"] = p
        verdicts[f"H7a {row['lang']}"] = verdict_finding(row)
    for row in others:
        row["permutation_p_holm"] = None

    def rounded(rows: Sequence[dict]) -> List[dict]:
        return [{k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in rows]
    return {"verdicts": dict(sorted(verdicts.items())), "finding": rounded(primary + others), "marking": rounded(marking)}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if git_commit().endswith("+dirty"):
        sys.stderr.write("The test runs only from a clean commit, so that the history shows what was fixed first.\n")
        return 1
    problems = x7.pilot.check_files(args.po_dir, json.loads(soft.HELDOUT.read_text(encoding="utf-8"))["programs"])
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    from experiments import x7_model
    config = json.loads(x7.CONFIG.read_text(encoding="utf-8"))
    models = x7_model.Models(args.models, config)
    split = x7.split_programs(x7.load_programs())
    started = time.perf_counter()
    found = run(x7.World(args.po_dir, split), models, config["seeds"], args.seed, args.reps)
    meta = provenance({"sources_heldout": soft.HELDOUT, "config": x7.CONFIG})
    meta.update({"seed": args.seed, "reps": args.reps, "split": split._asdict(), "models": models.versions()})
    path = write_result("x8_shortlist", meta, found, {k: found[k] for k in ("finding", "marking")}, "", args.out)
    print(json.dumps(found["verdicts"], indent=1))
    print(path.name, f"{time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
