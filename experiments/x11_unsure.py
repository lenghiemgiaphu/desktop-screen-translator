"""X11 - what should the guide do when the model is not sure? EXPLORATORY: written after the results of RQ6 to RQ8 were known.

    python -m experiments.x11_unsure score --po-dir <po> --new-dir <new> --models <models> --cache <cache>     # needs torch, about an hour
    python -m experiments.x11_unsure report --cache <cache>                                                   # seconds, needs NumPy only

Finding a control is treated as selective prediction: answer only above a confidence. ``score`` stores the three most similar labels of every screen
of RQ8 with the numbers of both models; ``report`` computes everything else from that file. No model is trained. The cache holds translated labels,
so it stays outside the repository. Questions and measures: docs/research/QUESTIONS.md (follow-up to RQ8), written before the first report was computed.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from experiments import x1_natural as x1
from experiments import x7_guide as x7
from experiments import x9_verify as x9
from experiments.common import provenance, write_result

BANNER = "EXPLORATORY - written after the results of RQ6 to RQ8 were known"
GROUPS = ("fit", "limits", "test")                   # gnumeric; vlc, blender, gnome-control-center; the six programs of RQ8
PLACES = 3
MISS = 0.10                                          # share of the findable calibration targets that may lie below the offer limit
MISSES = (.03, .05, .06, .07, .08, .10)               # looked at after the first report, to choose the limit of RQ10
OFFER_ARMS = {"plain": 1, **x9.ARMS}                 # arm -> number of leading features; plain: similarity alone, as in RQ7
COVERAGE = tuple(range(5, 101, 5))                   # % of all cases
BINS = 10
CONFIDENT = 0.20                                     # the mistakes are read among this share of the most confident cases
OPPOSITES = tuple(frozenset(pair.split()) for pair in (
    "minimum maximum", "min max", "show hide", "install uninstall", "next previous", "first last", "left right", "top bottom", "up down", "start stop",
    "start end", "begin end", "open close", "enable disable", "enabled disabled", "add remove", "import export", "input output", "horizontal vertical",
    "row column", "width height", "on off", "in out", "undo redo", "cut paste", "copy paste", "select deselect", "lock unlock", "before after", "above below",
    "new old", "increase decrease", "raise lower", "forward backward", "encoder decoder", "upload download", "read write", "load save", "more less",
    "ascending descending", "expand collapse", "connect disconnect", "mute unmute", "group ungroup", "source target", "source destination", "from to"))


class Cases(NamedTuple):
    """One row per target and screen; the columns of ``hit``, ``similarity``, ``lead`` and ``opinion`` are the three most similar labels."""
    program: np.ndarray
    term: np.ndarray
    present: np.ndarray
    hit: np.ndarray                                  # this label is the target
    similarity: np.ndarray
    lead: np.ndarray                                 # similarity minus that of the best *other* label of the screen
    opinion: np.ndarray                              # log-odds of the verifier
    asked: np.ndarray                                # English label of the target
    found: np.ndarray                                # English labels of the three

    def only(self, keep: np.ndarray) -> "Cases":
        return Cases(*(column[keep] for column in self))

    def features(self, columns: int) -> np.ndarray:
        """(cases, places, columns): similarity, lead and, as the third, the verifier's opinion."""
        return np.stack([self.similarity, self.lead, self.opinion][:columns], axis=-1)


# ---------------------------------------------------------------------------------------------------- scoring (needs the models)
def top(similarity: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(labels, similarities, leads)`` of the first :data:`PLACES` labels of each row; of equal labels the first is taken, as in X9."""
    order = np.argsort(-similarity, axis=1, kind="stable")[:, :PLACES]
    best = np.take_along_axis(similarity, order, axis=1)
    return order, best, best - np.where(np.arange(PLACES) == 0, best[:, 1:2], best[:, :1])


def score(arm: x7.Arm, verifier: x9.Verifier, blocks: Dict[str, List[x7.Block]]) -> Cases:
    """Present cases first, then absent ones, with the screens of :func:`x9_verify.picks`."""
    rows: Tuple[List[tuple], List[tuple]] = ([], [])
    for program, own in blocks.items():
        for block in own:
            matrix = arm(block)
            size = len(matrix)
            stand_in, target = np.zeros((size, size + 1), dtype=bool), np.eye(size, size + 1, dtype=bool)
            stand_in[:, size] = True
            for present, gone in ((True, stand_in), (False, target)):
                labels, best, lead = top(np.where(gone, -np.inf, matrix))
                for i in range(size):
                    rows[not present].append((program, block[i].term, present, labels[i] == i, best[i], lead[i], block[i].english,
                                              [block[j].english for j in labels[i]], [block[j].local for j in labels[i]]))
    flat = rows[0] + rows[1]
    opinion = verifier(sorted({(r[6], local) for r in flat for local in r[8]}))
    columns = list(zip(*(r[:6] for r in flat)))
    first = [np.array(c) for c in columns]
    return Cases(first[0], first[1], first[2], first[3], first[4], first[5], np.array([[opinion[r[6], local] for local in r[8]] for r in flat]),
                 np.array([r[6] for r in flat]), np.array([r[7] for r in flat]))


def _path(cache: Path, lang: str, seed: int, group: str) -> Path:
    return cache / f"{lang}-{seed}-{group}.npz"


def score_all(world: x7.World, test_blocks: Callable[[str], x9.Group], models, seeds: Sequence[int], langs: Sequence[str], cache: Path) -> None:
    """``test_blocks``: language -> the screens to judge. A language and seed that the cache already holds is skipped."""
    cache.mkdir(parents=True, exist_ok=True)
    for lang in langs:
        groups = {"fit": world.blocks(world.split.development, lang), "limits": world.blocks(world.split.calibration, lang, limit=x7.MAX_CALIBRATION_BLOCKS),
                  "test": test_blocks(lang)}
        labels = [label for group in groups.values() for blocks in group.values() for block in blocks for label in block]
        for seed in seeds:
            if all(_path(cache, lang, seed, g).is_file() for g in GROUPS):
                continue
            started = time.perf_counter()
            arm = models.encoder(seed).arm(labels)
            for name, blocks in groups.items():
                cases = score(arm, models.verifier(seed), blocks)
                if name != "fit":                    # as in RQ6 and RQ8: the confidence is fitted on all terms, the rest uses unseen ones
                    cases = cases.only(np.array([t not in world.seen for t in cases.term], dtype=bool))
                np.savez_compressed(_path(cache, lang, seed, name), **cases._asdict())
            print(lang, seed, f"{time.perf_counter() - started:.0f} s", flush=True)


def load(cache: Path, lang: str, seed: int) -> Dict[str, Cases]:
    out = {}
    for group in GROUPS:
        with np.load(_path(cache, lang, seed, group), allow_pickle=False) as file:
            out[group] = Cases(**{name: file[name] for name in Cases._fields})
    return out


# ---------------------------------------------------------------------------------------------------- selective prediction
def risk_coverage(confidence: np.ndarray, right: np.ndarray, coverage: Sequence[int] = COVERAGE) -> List[float]:
    """Share of wrong answers when only the most confident ``coverage`` % of the cases are answered."""
    wrong = np.cumsum(1 - right[np.argsort(-confidence, kind="stable")]) / np.arange(1, len(right) + 1)
    return [float(wrong[max(1, math.ceil(len(right) * c / 100)) - 1]) for c in coverage]


def area(confidence: np.ndarray, right: np.ndarray) -> float:
    """Area under the risk-coverage curve: the mean share of wrong answers over all coverages."""
    wrong = np.cumsum(1 - right[np.argsort(-confidence, kind="stable")]) / np.arange(1, len(right) + 1)
    return float(wrong.mean())


def calibration(confidence: np.ndarray, right: np.ndarray, bins: int = BINS) -> Tuple[List[dict], float]:
    """Equally wide bins, and the expected calibration error: the mean distance between promised and observed share of right answers."""
    place = np.minimum((confidence * bins).astype(int), bins - 1)
    rows = [{"bin": b, "cases": int((place == b).sum()), "promised": float(confidence[place == b].mean()), "observed": float(right[place == b].mean())}
            for b in range(bins) if (place == b).any()]
    return rows, sum(r["cases"] * abs(r["promised"] - r["observed"]) for r in rows) / len(right)


# ---------------------------------------------------------------------------------------------------- the kind of a mistake
def _words(label: str) -> List[str]:
    """Lower-case words without a plural s."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[^\W_]+", label.lower())]


def _opposite(a: str, b: str) -> bool:
    return frozenset((a, b)) in OPPOSITES or any(x == prefix + y for x, y in ((a, b), (b, a)) for prefix in ("un", "de", "dis", "in", "non", "re"))


def kind(asked: str, found: str) -> str:
    """How the English label of the picked control differs from the one that was asked for. Only words are compared; nobody judged the pairs."""
    a, b = _words(asked), _words(found)
    if sorted(a) == sorted(b):
        return "same words"
    only_a, only_b = list((Counter(a) - Counter(b)).elements()), list((Counter(b) - Counter(a)).elements())
    if len(only_a) == len(only_b) == 1 and _opposite(only_a[0], only_b[0]):
        return "opposite word"
    if len(only_a) == len(a):
        return "no common word"
    if len(only_a) == len(only_b) == 1:
        return "one other word"
    return "one contains the other" if not only_a or not only_b else "some common words"


KINDS = ("same words", "opposite word", "one other word", "one contains the other", "some common words", "no common word")


def mistakes(confidence: np.ndarray, cases: Cases, share: float = CONFIDENT) -> dict:
    """Kinds of the wrong answers among the most confident ``share`` of the cases, next to the kinds of the *second* label of present screens that were
    answered right: what a near label looks like when nothing goes wrong."""
    given = np.argsort(-confidence, kind="stable")[:math.ceil(share * len(confidence))]
    right = cases.hit[:, 0]
    wrong = given[~right[given]]
    fine = np.flatnonzero(cases.present & right)
    found = Counter(kind(a, b) for a, b in zip(cases.asked[wrong], cases.found[wrong, 0]))
    usual = Counter(kind(a, b) for a, b in zip(cases.asked[fine], cases.found[fine, 1]))
    return {"answers": len(given), "wrong": len(wrong), "wrong_on_absent": int((~cases.present[wrong]).sum()),
            **{f"{k}": found[k] / max(1, len(wrong)) for k in KINDS}, **{f"usual: {k}": usual[k] / max(1, len(fine)) for k in KINDS}}


# ---------------------------------------------------------------------------------------------------- offering up to three places
def offer_limit(sure: np.ndarray, cases: Cases, miss: float = MISS) -> float:
    """The highest limit that keeps ``1 - miss`` of the calibration targets that are among the first three."""
    targets = np.sort(sure[cases.hit])
    return float(targets[math.floor(miss * len(targets) + 1e-9)])


def offers(sure: np.ndarray, limit: float, cases: Cases) -> Dict[str, np.ndarray]:
    """Per case: is the target marked, how many places are marked."""
    marked = sure >= limit
    return {"shown": (marked & cases.hit).any(axis=1).astype(float), "places": marked.sum(axis=1).astype(float)}


def outcomes(answered: np.ndarray, offered: Dict[str, np.ndarray], cases: Cases) -> Dict[str, float]:
    """One framed answer if the confidence allows it, otherwise the marked places, otherwise "not found". Shares of present and of absent screens."""
    right, present = cases.hit[:, 0], cases.present
    some, shown = ~answered & (offered["places"] > 0), offered["shown"] > 0
    parts = {"present: one answer, right": answered & right, "present: one answer, wrong": answered & ~right, "present: offer with the control": some & shown,
             "present: offer without it": some & ~shown, "present: silent": ~answered & ~some}
    gone = {"absent: one answer, wrong": answered, "absent: offer": some, "absent: silent": ~answered & ~some}
    return {**{k: float(v[present].mean()) for k, v in parts.items()}, **{k: float(v[~present].mean()) for k, v in gone.items()}}


def place_scores(columns: int, fit: Cases, *wanted: Cases) -> List[np.ndarray]:
    """One score for every place: the logistic regression of RQ6, fitted on all three places. One column is the plain similarity and needs no fit."""
    if columns == 1:
        return [cases.similarity for cases in wanted]
    place = x7.fit_confidence(fit.features(columns).reshape(-1, columns), fit.hit.reshape(-1).astype(float))
    return [place(cases.features(columns).reshape(-1, columns)).reshape(-1, PLACES) for cases in wanted]


def marking(offered: Dict[str, np.ndarray], cases: Cases) -> Dict[str, float]:
    """The three numbers of RQ7."""
    return {"shown": float(offered["shown"][cases.present].mean()), "places": float(offered["places"][cases.present].mean()),
            "empty": float((offered["places"][~cases.present] == 0).mean())}


def empty_at(sure: np.ndarray, cases: Cases, kept: float) -> float:
    """Absent screens left empty at the limit that marks the share ``kept`` of the findable test targets. It uses the solutions, so it compares arms."""
    limit = offer_limit(sure, cases, 1 - kept)
    return float((sure[~cases.present] < limit).all(axis=1).mean())


# ---------------------------------------------------------------------------------------------------- the report
def analyse(groups: Dict[str, Cases]) -> dict:
    """One language and seed."""
    fit, limits, test = (groups[g] for g in GROUPS)
    out: dict = {"arms": {}}
    answered = np.zeros(len(test.present), dtype=bool)
    for name, columns in x9.ARMS.items():
        confidence = x7.fit_confidence(fit.features(columns)[:, 0], fit.hit[:, 0].astype(float))
        sure, right = confidence(test.features(columns)[:, 0]), test.hit[:, 0].astype(float)
        limit = x7.choose_limit(confidence(limits.features(columns)[:, 0]), limits.hit[:, 0].astype(float))
        answered = np.zeros(len(sure), dtype=bool) if limit is None else sure >= limit           # the last arm is the verified one
        bins, error = calibration(sure, right)
        home_bins, home = calibration(confidence(limits.features(columns)[:, 0]), limits.hit[:, 0].astype(float))
        out["arms"][name] = {
            "limit": limit, "answered": answered, "risk": risk_coverage(sure, right), "risk_present": risk_coverage(sure[test.present], right[test.present]),
            "area": area(sure, right), "area_present": area(sure[test.present], right[test.present]), "area_best": area(right, right),
            "bins": bins, "ece": error, "ece_calibration_programs": home, "promised": float(sure.mean()), "observed": float(right.mean()),
            "mistakes": mistakes(sure, test)}
    for name, columns in OFFER_ARMS.items():
        place, judged = place_scores(columns, fit, limits, test)
        out["arms"].setdefault(name, {}).update({
            "offers": offers(judged, offer_limit(place, limits), test), "empty_at": {kept: empty_at(judged, test, kept) for kept in (.80, .85, .90, .95)},
            "misses": {miss: marking(offers(judged, offer_limit(place, limits, miss), test), test) for miss in MISSES}})
    nothing = {k: np.zeros(len(answered)) for k in ("shown", "places")}
    out["policies"] = {"one answer or silence": outcomes(answered, nothing, test),
                       "offers only": outcomes(np.zeros(len(answered), dtype=bool), out["arms"]["verified"]["offers"], test),
                       "answer, offer or silence": outcomes(answered, out["arms"]["verified"]["offers"], test)}
    return out


def _mean(rows: Sequence[dict]) -> dict:
    return {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}


def offer_gain(offered: Dict[str, List[Dict[str, np.ndarray]]], test: Cases, seed: int, reps: int) -> List[dict]:
    """``verified`` minus ``plain`` (each the mean of its training seeds): targets marked on present screens, absent screens left empty."""
    rows = []
    for what, where in (("shown", test.present), ("empty", ~test.present)):
        values = {arm: np.mean([o["shown"] if what == "shown" else o["places"] == 0 for o in runs], axis=0) for arm, runs in offered.items()}
        paired = [SimpleNamespace(program=str(test.program[i]), term=str(test.term[i]), **{a: float(v[i]) for a, v in values.items()}) for i in np.flatnonzero(where)]
        rows.append({"measure": what, **x1.compare(paired, "plain", "verified", seed, reps)})       # type: ignore[arg-type]
    return rows


def report(cache: Path, langs: Sequence[str], seeds: Sequence[int], seed: int, reps: int) -> Dict[str, List[dict]]:
    """Every row is the mean of the training seeds unless it names one."""
    tables: Dict[str, List[dict]] = {name: [] for name in ("curves", "summary", "bins", "mistakes", "offers", "limits", "policies", "offer_gain")}
    for lang in langs:
        data = [load(cache, lang, s) for s in seeds]
        runs = [analyse(groups) for groups in data]
        test = data[0]["test"]                       # programs, terms and screens are the same for every seed
        for arm in x9.ARMS:
            own = [r["arms"][arm] for r in runs]
            for i, c in enumerate(COVERAGE):
                tables["curves"].append({"lang": lang, "arm": arm, "answered": c, "wrong": float(np.mean([a["risk"][i] for a in own])),
                                         "wrong_present_only": float(np.mean([a["risk_present"][i] for a in own]))})
            tables["summary"].append({"lang": lang, "arm": arm, **_mean([{k: a[k] for k in (
                "area", "area_best", "area_present", "ece", "ece_calibration_programs", "promised", "observed")} for a in own])})
            for b in range(BINS):
                rows = [r for a in own for r in a["bins"] if r["bin"] == b]
                if rows:
                    n = sum(r["cases"] for r in rows)
                    tables["bins"].append({"lang": lang, "arm": arm, "from": b / BINS, "cases_of_all_seeds": n,
                                           **{k: sum(r[k] * r["cases"] for r in rows) / n for k in ("promised", "observed")}})
            tables["mistakes"].append({"lang": lang, "arm": arm, **_mean([a["mistakes"] for a in own])})
        for arm in OFFER_ARMS:
            for s, r in zip(seeds, runs):
                tables["limits"] += [{"lang": lang, "arm": arm, "seed": s, "miss": miss, **found} for miss, found in r["arms"][arm]["misses"].items()]
                tables["offers"].append({"lang": lang, "arm": arm, "seed": s, **marking(r["arms"][arm]["offers"], test),
                                         **{f"empty_at_{round(100 * k)}": v for k, v in r["arms"][arm]["empty_at"].items()}})
        for name in runs[0]["policies"]:
            tables["policies"].append({"lang": lang, "policy": name, **_mean([r["policies"][name] for r in runs])})
        tables["offer_gain"] += [{"lang": lang, **row} for row in
                                 offer_gain({arm: [r["arms"][arm]["offers"] for r in runs] for arm in ("plain", "verified")}, test, seed, reps)]
    return {name: [{k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in rows] for name, rows in tables.items()}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("score", "report"))
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--po-dir", type=Path)
    ap.add_argument("--new-dir", type=Path)
    ap.add_argument("--models", type=Path)
    ap.add_argument("--langs", nargs="+", default=list(x9.LANGS), choices=x9.LANGS)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    seeds = json.loads(x9.CONFIG.read_text(encoding="utf-8"))["seeds"]
    if args.command == "report":
        tables = report(args.cache, args.langs, seeds, args.seed, args.reps)
        meta = provenance({"sources": x7.pilot.SOURCES, "encoder": x7.CONFIG, "config": x9.CONFIG, "sources_refusal": x9.PINNED})
        meta.update({"seed": args.seed, "reps": args.reps})
        print(write_result("x11_unsure", meta, dict(tables), dict(tables), BANNER, args.out).name)
        return 0
    if None in (args.po_dir, args.new_dir, args.models):
        ap.error("score needs --po-dir, --new-dir and --models")
    from experiments import x9_model
    from experiments import x1_soft as soft
    problems = [p for source, folder in ((x7.pilot.SOURCES, args.po_dir), (soft.HELDOUT, args.po_dir), (x9.PINNED, args.new_dir))
                for p in x7.pilot.check_files(folder, json.loads(source.read_text(encoding="utf-8"))["programs"])]
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    programs = json.loads(x9.PINNED.read_text(encoding="utf-8"))["programs"]
    models = x9_model.Models(args.models, json.loads(x7.CONFIG.read_text(encoding="utf-8")), json.loads(x9.CONFIG.read_text(encoding="utf-8")))
    score_all(x7.World(args.po_dir, x7.split_programs(x7.load_programs())), lambda lang: x9.new_blocks(args.new_dir, programs, lang), models, seeds, args.langs, args.cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
