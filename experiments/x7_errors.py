"""X7, after the test: where do the wrong answers come from? EXPLORATORY: written after the result of RQ6 was known, so it confirms nothing.

    python -m experiments.x7_errors --po-dir <po> --models <models>

For the trained encoders and the best baseline of each language: the share of targets among the first three labels, and the share of wrong answers when
only the most confident part of all cases is answered, split into screens that hold the target and screens that do not. No limit is chosen here.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

from experiments import x7_guide as x7
from experiments.common import provenance, write_result

BEST_BASELINE = {"vi": "translate_embed_nllb", "zh_CN": "translate_embed_opus"}          # from results/x7_guide_finding.csv
ANSWERED = (0.05, 0.1, 0.2, 0.3, 0.5)
BANNER = "EXPLORATORY - written after the test result was known"


def in_first(similarity: np.ndarray, places: int) -> np.ndarray:
    """Is the target among the first ``places`` labels of its present screen? Labels as similar as the target count as before it."""
    own = np.arange(len(similarity))
    screen = similarity[:, :len(similarity)]
    return (screen >= screen[own, own][:, None] - 1e-9).sum(axis=1) <= places


def wrong_by_screen(confidence: np.ndarray, cases: x7.Scored, answered: Sequence[float] = ANSWERED) -> List[dict]:
    order = np.argsort(-confidence, kind="stable")
    rows = []
    for share in answered:
        given = order[:max(1, int(share * len(order)))]
        wrong, absent = 1 - cases.right[given], ~cases.present[given]
        rows.append({"answered": share, "answers": len(given), "wrong_share": round(float(wrong.mean()), 4),
                     "wrong_on_absent_screens": round(float((wrong * absent).sum() / max(wrong.sum(), 1e-9)), 4)})
    return rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    from experiments import x7_model
    config = json.loads(x7.CONFIG.read_text(encoding="utf-8"))
    models = x7_model.Models(args.models, config)
    split = x7.split_programs(x7.load_programs())
    world = x7.World(args.po_dir, split)
    first: List[dict] = []
    wrong: List[dict] = []
    for lang in x7.LANGS:
        groups: Dict[str, dict] = {"development": world.blocks(split.development, lang), "test": world.blocks(split.test, lang)}
        labels = [label for blocks in groups.values() for own in blocks.values() for block in own for label in block]
        arms = x7.build_arms(world, lang, models, config["seeds"], labels)
        for name in [BEST_BASELINE[lang], *(f"tuned_{s}" for s in config["seeds"])]:
            fitted = x7.score(arms[name], groups["development"])
            confidence = x7.fit_confidence(fitted.features, fitted.right)
            cases = world.unseen(x7.score(arms[name], groups["test"]))
            wrong += [{"lang": lang, "arm": name, **row} for row in wrong_by_screen(confidence(cases.features), cases)]
            hits: Dict[int, List[bool]] = {1: [], 3: []}
            for own in groups["test"].values():
                for block in own:
                    similarity = arms[name](block)
                    unseen = np.array([label.term not in world.seen for label in block[:-1]], dtype=bool)
                    for places, found in hits.items():
                        found += in_first(similarity, places)[unseen].tolist()
            first += [{"lang": lang, "arm": name, "places": places, "n_cases": len(found), "rate": round(float(np.mean(found)), 4)}
                      for places, found in hits.items()]
    tables = {"first": first, "wrong": wrong}
    path = write_result("x7_errors", provenance({"config": x7.CONFIG}), tables, tables, BANNER, args.out)
    print(path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
