"""X7 - which label on a screen in another language does an English instruction name, and when is it better to refuse? (RQ6)

    python scripts/uict_natural_pilot.py fetch --po-dir <po>        # once: vi and zh-CN
    python -m experiments.x1_senses fetch --po-dir <po>             # once: the six other languages
    python -m experiments.x7_model train --po-dir <po> --models <models> --seed 1     # and seeds 2, 3; needs torch and transformers
    python -m experiments.x7_guide dev --po-dir <po> --models <models>                # development program only
    python -m experiments.x7_guide test --po-dir <po> --models <models>               # once, from a clean commit

Screens, arms, statistics and refutation criteria: docs/research/QUESTIONS.md (RQ6), written before this file. This file holds everything that needs no
neural network: the split, the screens, the refusal limit and the verdicts. An arm is a function that turns a block of labels into a matrix of
similarities; :mod:`experiments.x7_model` provides the ones that need a model. No translation is written to the results.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.glossary import ratio  # noqa: E402
from experiments import stats  # noqa: E402
from experiments import x1_natural as x1  # noqa: E402
from experiments import x1_soft as soft  # noqa: E402
from experiments.common import git_commit, provenance, write_result  # noqa: E402

pilot = x1.pilot
CONFIG = ROOT / "experiments" / "configs" / "x7_guide.json"
LANGS = soft.DEV_LANGS                               # vi and zh_CN are tested; training uses all eight languages
TRANSLATORS = ("opus", "nllb")
BASELINES = ("embed", *(f"{method}_{t}" for t in TRANSLATORS for method in ("translate", "translate_embed")))
SCREEN = 30
MAX_CALIBRATION_BLOCKS = 50
MIN_GAIN = 0.05
MAX_WRONG = 0.05
MIN_RIGHT = 0.60
MIN_ANSWERS = 200


class Label(NamedTuple):
    term: str               # normalised English
    key: str                # normalised translation
    english: str            # as shown to the user
    local: str


Block = Sequence[Label]                              # size + 1 neighbours; the last one is the stand-in of the absent screens
Arm = Callable[[Block], np.ndarray]                  # (size, size + 1): similarity of the English label i and the translated label j


class Split(NamedTuple):
    test: Tuple[str, ...]
    calibration: Tuple[str, ...]
    development: Tuple[str, ...]
    training: Tuple[str, ...]


# ---------------------------------------------------------------------------------------------------- data
def load_programs() -> Dict[str, Dict[str, dict]]:
    """program -> language -> pinned file, from both source lists."""
    out: Dict[str, Dict[str, dict]] = defaultdict(dict)
    for path in (pilot.SOURCES, soft.HELDOUT):
        for program in json.loads(path.read_text(encoding="utf-8"))["programs"]:
            out[program["name"]].update(program["files"])
    return dict(out)


def split_programs(programs: Dict[str, Dict[str, dict]]) -> Split:
    """The split of RQ6: programs with both tested languages in the order of the SHA-256 of their names."""
    both = sorted((p for p, files in programs.items() if all(lang in files for lang in LANGS)),
                  key=lambda name: hashlib.sha256(name.encode()).hexdigest())
    rest = [p for p in programs if p not in both]
    return Split(tuple(both[:4]), tuple(both[4:7]), tuple(both[7:8]), tuple(sorted(both[8:] + rest)))


def read_labels(po_text: str, lang: str) -> List[Label]:
    """Translated short labels in file order; of equal terms or equal translations the first is kept."""
    terms: Set[str] = set()
    keys: Set[str] = set()
    out: List[Label] = []
    for entry in pilot.parse_po(po_text):
        term = pilot.normalise_term(entry.source)
        key = pilot.normalise_answer(entry.target, lang)
        if term is None or not key or key == pilot.normalise_answer(term, lang) or term in terms or key in keys:
            continue
        terms.add(term)
        keys.add(key)
        out.append(Label(term, key, pilot.strip_marks(entry.source), pilot.strip_marks(entry.target)))
    return out


def load_labels(po_dir: Path, program: str, lang: str) -> List[Label]:
    return read_labels((po_dir / program / f"{lang}.po").read_text(encoding="utf-8", errors="replace"), lang)


def make_blocks(labels: Sequence[Label], size: int = SCREEN, limit: Optional[int] = None) -> List[Block]:
    """Runs of ``size + 1`` neighbours that do not overlap; with ``limit`` evenly spaced ones."""
    blocks = [labels[i:i + size + 1] for i in range(0, len(labels) - size, size + 1)]
    if limit is not None and len(blocks) > limit:
        blocks = [blocks[i * len(blocks) // limit] for i in range(limit)]
    return blocks


# ---------------------------------------------------------------------------------------------------- arms without a model
def _ratios(wanted: Sequence[str], block: Block) -> np.ndarray:
    return np.array([[ratio(w, label.key) if w else 0 for label in block] for w in wanted], dtype=float)


def lexical_arm(block: Block) -> np.ndarray:
    return _ratios([label.term for label in block[:-1]], block)


def text_arm(translation: Dict[str, str]) -> Arm:
    """Similarity with a translation or with the English label, whichever is higher: the method of ``core/guide.py``.
    ``translation``: English term -> normalised translation."""
    def arm(block: Block) -> np.ndarray:
        return np.maximum(lexical_arm(block), _ratios([translation.get(label.term, "") for label in block[:-1]], block))
    return arm


def most_used(training: Sequence[Sequence[Label]]) -> Dict[str, str]:
    """term -> the translation that most training programs use (ties: alphabetical order)."""
    votes: Dict[str, Counter] = defaultdict(Counter)
    for labels in training:
        for label in labels:
            votes[label.term][label.key] += 1
    return {term: min(found, key=lambda k: (-found[k], k)) for term, found in votes.items()}


# ---------------------------------------------------------------------------------------------------- one screen
class Outcome(NamedTuple):
    """One row per target; ``right`` is the chance that the best label is the target (ties: a random pick)."""
    right: np.ndarray
    best: np.ndarray
    lead: np.ndarray


def _pick(similarity: np.ndarray, targets: Optional[np.ndarray]) -> Outcome:
    ordered = np.sort(similarity, axis=1)
    best, lead = ordered[:, -1], ordered[:, -1] - ordered[:, -2]
    if targets is None:
        return Outcome(np.zeros(len(best)), best, lead)
    tied = similarity >= best[:, None] - 1e-9
    return Outcome(tied[np.arange(len(best)), targets] / tied.sum(axis=1), best, lead)


def outcomes(similarity: np.ndarray) -> Tuple[Outcome, Outcome]:
    """``(present, absent)`` for the matrix of one block."""
    size = similarity.shape[0]
    if similarity.shape != (size, size + 1):
        raise ValueError("an arm must return a (size, size + 1) matrix")
    own = np.eye(size, size + 1, dtype=bool)
    absent = similarity[~own].reshape(size, size)            # the target is gone, the stand-in is there
    return _pick(similarity[:, :size], np.arange(size)), _pick(absent, None)


class Scored(NamedTuple):
    """All cases of one arm on one group of programs: first every present case, then every absent case."""
    program: List[str]
    term: List[str]
    present: np.ndarray
    right: np.ndarray
    features: np.ndarray                             # best similarity, lead

    def only(self, keep: np.ndarray) -> "Scored":
        return Scored([p for p, k in zip(self.program, keep) if k], [t for t, k in zip(self.term, keep) if k],
                      self.present[keep], self.right[keep], self.features[keep])


def score(arm: Arm, blocks: Dict[str, List[Block]]) -> Scored:
    """``blocks``: program -> blocks."""
    names, terms = [], []
    found: Tuple[List[Outcome], List[Outcome]] = ([], [])
    for program, own in blocks.items():
        for block in own:
            for part, outcome in zip(found, outcomes(arm(block))):
                part.append(outcome)
            names += [program] * (len(block) - 1)
            terms += [label.term for label in block[:-1]]
    both = found[0] + found[1]
    n = len(names)
    return Scored(names * 2, terms * 2, np.arange(2 * n) < n, np.concatenate([o.right for o in both]),
                  np.stack([np.concatenate([o.best for o in both]), np.concatenate([o.lead for o in both])], axis=1))


# ---------------------------------------------------------------------------------------------------- refusing
class Confidence(NamedTuple):
    """Logistic regression on the standardised features."""
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray                              # the last one is the intercept

    def __call__(self, features: np.ndarray) -> np.ndarray:
        z = np.column_stack([(features - self.mean) / self.scale, np.ones(len(features))]) @ self.weights
        return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit_confidence(features: np.ndarray, right: np.ndarray, ridge: float = 1e-3) -> Confidence:
    mean, scale = features.mean(axis=0), features.std(axis=0)
    scale = np.where(scale > 0, scale, 1.0)
    x = np.column_stack([(features - mean) / scale, np.ones(len(features))])
    w = np.zeros(x.shape[1])
    for _ in range(50):                              # Newton's method; the ridge keeps it finite when the classes separate
        p = 1 / (1 + np.exp(-np.clip(x @ w, -30, 30)))
        step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + ridge * np.eye(len(w)), x.T @ (right - p) - ridge * w)
        w = w + step
        if np.abs(step).max() < 1e-8:
            break
    return Confidence(mean, scale, w)


def _count_wrong(right: np.ndarray) -> int:
    """Wrong answers; the random picks of ties add up to a fraction, which is rounded up."""
    return math.ceil(float((1 - right).sum()) - 1e-6)


def choose_limit(confidence: np.ndarray, right: np.ndarray) -> Optional[float]:
    """The most lenient limit reached before the 95 % bound of the wrong share first exceeds ``MAX_WRONG``, or ``None``."""
    order = np.sort(confidence)[::-1]
    limit = None
    for percent in range(1, 101):
        n = math.ceil(len(order) * percent / 100)
        if n < MIN_ANSWERS:
            continue
        given = confidence >= order[n - 1]           # equal scores cannot be separated: all of them are answers
        if stats.clopper_pearson_upper(_count_wrong(right[given]), int(given.sum())) > MAX_WRONG:
            break
        limit = float(order[n - 1])
    return limit


def refusal(confidence: np.ndarray, cases: Scored, limit: Optional[float]) -> dict:
    """What happens to all cases when answers below ``limit`` are withheld."""
    if limit is None:
        return {"limit": None, "answers": 0, "wrong_share": None, "wrong_share_upper95": None, "present_right": 0.0, "absent_refused": 1.0}
    given = confidence >= limit
    answers, wrong = int(given.sum()), _count_wrong(cases.right[given])
    return {"limit": limit, "answers": answers, "wrong_share": wrong / answers if answers else None,
            "wrong_share_upper95": stats.clopper_pearson_upper(wrong, answers) if answers else None,
            "present_right": float((cases.right * given)[cases.present].mean()), "absent_refused": float(1 - given[~cases.present].mean())}


# ---------------------------------------------------------------------------------------------------- verdicts
def verdict_finding(row: dict) -> str:
    if row["permutation_p_holm"] >= 0.05 or row["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if row["gain"] < MIN_GAIN:
        return "refuted: gain below 5 points"
    return "supported" if row["program_ci95_lo"] > 0 else "supported for these programs only"


def verdict_refusing(rows: Sequence[dict]) -> str:
    """``rows``: one per training seed."""
    if any(r["limit"] is None for r in rows):
        return "refuted: no limit reaches 5 % wrong answers"
    if any(r["wrong_share"] is None or r["wrong_share"] > MAX_WRONG for r in rows):
        return "refuted: more than 5 % wrong answers"
    if any(r["present_right"] < MIN_RIGHT for r in rows):
        return "refuted: too few right answers"
    return "supported"


def finding(scored: Dict[str, Scored], tuned: Sequence[str], seed: int, reps: int) -> List[dict]:
    """``tuned`` (mean of its seeds) minus every other arm on the present cases; every term counts once. The comparator of H6a is
    the best baseline, marked ``primary``."""
    first = next(iter(scored.values()))
    n = int(first.present.sum())
    columns = {name: s.right[:n] for name, s in scored.items() if name not in tuned}
    columns["tuned"] = np.mean([scored[name].right[:n] for name in tuned], axis=0)
    cases = [SimpleNamespace(program=first.program[i], term=first.term[i], **{a: float(v[i]) for a, v in columns.items()}) for i in range(n)]
    rows = [x1.compare(cases, a, "tuned", seed, reps) for a in columns if a != "tuned"]            # type: ignore[arg-type]
    best = max((r for r in rows if r["a"] in BASELINES), key=lambda r: r["rate_a"])
    for row in rows:
        row["primary"] = row is best
    return rows


# ---------------------------------------------------------------------------------------------------- the runs
class World:
    """The labels of all programs that a run may look at."""

    def __init__(self, po_dir: Path, split: Split):
        self.po_dir, self.split = po_dir, split
        self.training = {lang: [load_labels(po_dir, p, lang) for p in split.training if (po_dir / p / f"{lang}.po").is_file()] for lang in LANGS}
        # "seen" looks at every language: a model trained on the French pair has seen the English term too
        files = [(p, f.stem) for p in split.training for f in sorted((po_dir / p).glob("*.po"))]
        self.seen = {label.term for p, lang in files for label in load_labels(po_dir, p, lang)}

    def blocks(self, programs: Sequence[str], lang: str, size: int = SCREEN, limit: Optional[int] = None) -> Dict[str, List[Block]]:
        return {p: make_blocks(load_labels(self.po_dir, p, lang), size, limit) for p in programs}

    def unseen(self, cases: Scored) -> Scored:
        return cases.only(np.array([t not in self.seen for t in cases.term], dtype=bool))


def build_arms(world: World, lang: str, models, seeds: Sequence[int], labels: Sequence[Label]) -> Dict[str, Arm]:
    """All arms for one language. ``models``: :class:`experiments.x7_model.Models`; ``labels``: every label that will be scored."""
    english = sorted({label.english for label in labels})
    arms: Dict[str, Arm] = {"lexical": lexical_arm, "memory": text_arm(most_used(world.training[lang])), "embed": models.encoder(None).arm(labels)}
    for name in TRANSLATORS:
        translated = models.translate(english, lang, name)
        by_term = {label.term: translated[label.english] for label in labels}
        arms[f"translate_{name}"] = text_arm({t: pilot.normalise_answer(v, lang) for t, v in by_term.items()})
        arms[f"translate_embed_{name}"] = models.encoder(None).arm(labels, by_term)
    for seed in seeds:
        arms[f"tuned_{seed}"] = models.encoder(seed).arm(labels)
    return arms


def _flat(groups: Sequence[Dict[str, List[Block]]]) -> List[Label]:
    return [label for group in groups for blocks in group.values() for block in blocks for label in block]


def run_dev(world: World, models, seeds: Sequence[int]) -> List[dict]:
    """Share of right answers on the present screens of the development program; used to choose the training settings."""
    rows = []
    for lang in LANGS:
        blocks = world.blocks(world.split.development, lang)
        for name, arm in build_arms(world, lang, models, seeds, _flat([blocks])).items():
            cases = score(arm, blocks)
            for terms, part in (("unseen", world.unseen(cases)), ("all", cases)):
                rows.append({"lang": lang, "arm": name, "terms": terms, "n_cases": int(part.present.sum()),
                             "rate": round(float(part.right[part.present].mean()), 6)})
    return rows


def run_test(world: World, models, seeds: Sequence[int], seed: int, reps: int) -> dict:
    primary, others, refusals, per_program, verdicts = [], [], [], [], {}
    tuned = [f"tuned_{s}" for s in seeds]
    for lang in LANGS:
        dev = world.blocks(world.split.development, lang)
        calibration = world.blocks(world.split.calibration, lang, limit=MAX_CALIBRATION_BLOCKS)
        test, large = world.blocks(world.split.test, lang), world.blocks(world.split.test, lang, 2 * SCREEN)
        arms = build_arms(world, lang, models, seeds, _flat([dev, calibration, test, large]))
        scored = {name: score(arm, test) for name, arm in arms.items()}
        unseen = {name: world.unseen(s) for name, s in scored.items()}
        for terms, group in (("unseen", unseen), ("all", scored), ("unseen, 60 labels", {n: world.unseen(score(a, large)) for n, a in arms.items()})):
            for row in finding(group, tuned, seed, reps):
                (primary if row["primary"] and terms == "unseen" else others).append({"lang": lang, "terms": terms, **row})
        for name, cases in unseen.items():
            for program in world.split.test:
                own = cases.only(np.array([p == program for p in cases.program], dtype=bool) & cases.present)
                per_program.append({"lang": lang, "arm": name, "program": program, "n_cases": len(own.term),
                                    "rate": round(float(own.right.mean()), 6) if own.term else None})
        for name, arm in arms.items():
            fitted = score(arm, dev)
            confidence = fit_confidence(fitted.features, fitted.right)
            chosen = world.unseen(score(arm, calibration))
            limit = choose_limit(confidence(chosen.features), chosen.right)
            for terms, cases in (("unseen", unseen[name]), ("all", scored[name])):
                refusals.append({"lang": lang, "arm": name, "terms": terms, "calibration_cases": len(chosen.term), "test_cases": len(cases.term),
                                 **refusal(confidence(cases.features), cases, limit)})
        verdicts[f"H6b {lang}"] = verdict_refusing([r for r in refusals if r["lang"] == lang and r["terms"] == "unseen" and r["arm"] in tuned])
    for row, p in zip(primary, stats.holm([r["permutation_p"] for r in primary])):
        row["permutation_p_holm"] = p
        verdicts[f"H6a {row['lang']}"] = verdict_finding(row)
    for row in others:
        row["permutation_p_holm"] = None
    rounded = [{k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in primary + others]
    refusals = [{k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in refusals]
    return {"verdicts": dict(sorted(verdicts.items())), "finding": rounded, "refusing": refusals, "per_program": per_program}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("dev", "test"))
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.command == "test" and (not CONFIG.is_file() or not args.out and git_commit().endswith("+dirty")):
        sys.stderr.write("The test runs only with a frozen configuration and from a clean commit, so that the history shows what was fixed first.\n")
        return 1
    programs = load_programs()
    for source in (pilot.SOURCES, soft.HELDOUT):
        problems = pilot.check_files(args.po_dir, json.loads(source.read_text(encoding="utf-8"))["programs"])
        if problems:
            sys.stderr.write("\n".join(problems) + "\n")
            return 1
    from experiments import x7_model
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    models = x7_model.Models(args.models, config)
    split = split_programs(programs)
    world = World(args.po_dir, split)
    started = time.perf_counter()
    meta = provenance({"sources": pilot.SOURCES, "sources_heldout": soft.HELDOUT, "config": CONFIG})
    meta.update({"seed": args.seed, "reps": args.reps, "config": config, "split": split._asdict(), "models": models.versions()})
    if args.command == "dev":
        rows = run_dev(world, models, config["seeds"])
        path = write_result("x7_guide_dev", meta, {"rates": rows}, {"rates": rows}, "DEVELOPMENT PROGRAM - used to choose settings, not a result", args.out)
    else:
        found = run_test(world, models, config["seeds"], args.seed, args.reps)
        found["seconds_per_screen"] = models.time_per_screen(config["seeds"][0])
        path = write_result("x7_guide", meta, found, {k: found[k] for k in ("finding", "refusing", "per_program")}, "", args.out)
        print(json.dumps(found["verdicts"], indent=1))
    print(path.name, f"{time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
