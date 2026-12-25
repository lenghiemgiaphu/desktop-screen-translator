"""Rehearsal of the whole user study with INVENTED people. SYNTHETIC - NEVER CITE.

    python study/rehearse.py --out <empty folder>

It walks the same road as the real study: sessions (study/session.py) -> blind scoring pages, two scorers, agreement, final scores
(study/collect.py) -> verdict (study/analyze.py). Two people drop out, one card is interrupted and the tool fails once, so
that the special cases are used too. Every file is marked, and scripts/build_report.py refuses it as a result.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze  # noqa: E402
import collect  # noqa: E402
import plan  # noqa: E402
from session import STUDY, Study, load_settings, write_atomic  # noqa: E402

ASSUMED_RATIO = 0.6                                     # invented: the tool takes 60 % of the time
TIME_SD = math.hypot(plan.SD_PERSON, plan.SD_NOISE)
Truth = Dict[Tuple[str, str], str]


def invent_sessions(study: Study, rng: random.Random) -> Truth:
    """Fill the schedule. Returns the score every answer deserves, which the scorers have to find again."""
    truth: Truth = {}
    study.leave_out("knew the labels")
    withdrawn = False
    while study.next_id():
        number = len(study.sessions())
        session = study.begin(f"g{number // 4 + 1:02d}", rng.choice(("18-29", "30-49", "50+")), rng.choice(("daily", "weekly")),
                              "invented", "paper" if number % 5 == 0 else "typed")
        now = 0.0
        while session.current:
            card = session.current
            with_tool = card["condition"] == "tool"
            seconds = math.exp(math.log(plan.TYPICAL_TIME_S * (ASSUMED_RATIO if with_tool else 1)) + rng.gauss(0, TIME_SD))
            score = rng.choices("012", (1, 1, 8))[0]
            answer = "" if score == "0" and rng.random() < 0.3 else f"invented answer worth {score}"
            session.start_card(now)
            now += seconds
            session.stop_card(now, answer)
            interrupted = number == 3 and card["order"] == 5
            session.close_card(rng.random() < 0.1, with_tool and number == 2 and card["order"] in (1, 7), interrupted,
                               "invented interruption" if interrupted else "")
            if not interrupted:
                truth[(session.participant_id, card["task_id"])] = score
        session.set_sus([min(5, max(1, round(rng.gauss(4 if i % 2 == 0 else 2, 0.8)))) for i in range(10)])
        session.finish("invented")
        if number == 6 and not withdrawn:
            withdrawn = True
            study.withdraw(session)
    return truth


def invent_scores(study: Study, sheet: str, codes: Sequence[str], truth: Truth, rng: random.Random, slips: float) -> None:
    """A scorer who is wrong by one point now and then; writes the file that the scoring page would save."""
    where = json.loads((study.data / "scoring" / "codes.json").read_text(encoding="utf-8"))
    lines = ["code,score"]
    for code in codes:
        score = truth[(where[code]["participant_id"], where[code]["task_id"])]
        if rng.random() < slips:
            score = {"0": "1", "1": rng.choice("02"), "2": "1"}[score]
        lines.append(f"{code},{score}")
    write_atomic(study.data / "scoring" / f"scores-{sheet}.csv", "\n".join(lines) + "\n")


def rehearse(out: Path, seed: int = 1234, slips: float = 0.06) -> Tuple[Study, Truth, dict]:
    rng = random.Random(seed)
    settings = dict(load_settings(), app_version="SYNTHETIC", closing_date="2000-01-31", ethics="SYNTHETIC", answer_key_checked=False)
    study = Study(out / "data", settings, "synthetic", today=lambda: dt.date(2000, 1, 1))
    truth = invent_sessions(study, rng)
    collect.make_sheets(study, rng)
    codes: List[str] = list(json.loads((study.data / "scoring" / "codes.json").read_text(encoding="utf-8")))
    for sheet in ("A", "B"):
        invent_scores(study, sheet, codes, truth, rng, slips)
    invent_scores(study, "final", collect.compare(study)["open"], truth, rng, slips=0)
    return study, truth, collect.finish(study, out / "results")


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1234)
    args = ap.parse_args(argv)
    if args.out.exists() and any(args.out.iterdir()):
        ap.error("--out must be an empty or new folder")
    if STUDY in args.out.resolve().parents or args.out.resolve() == STUDY:
        ap.error("invented people must not be written into study/")
    _, _, record = rehearse(args.out, args.seed)
    print({k: record[k] for k in ("n_withdrawn", "n_knew_labels", "n_tasks_left_out", "scorer_kappa", "n_double_scored")})
    return analyze.main(["--data", str(args.out / "data"), "--out", str(args.out / "results"), "--allow-synthetic"])


if __name__ == "__main__":
    sys.exit(main())
