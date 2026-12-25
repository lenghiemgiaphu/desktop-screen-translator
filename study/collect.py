"""From the session records to the files of the analysis (RQ5), with blind scoring in between. Stdlib only.

    python study/collect.py status      # how many sessions; shows no time and no answer
    python study/collect.py sheets      # after recruiting has stopped: two scoring pages without id and condition
    python study/collect.py compare     # after both scorers: agreement, and a page with the differences only
    python study/collect.py finish      # writes tasks.csv, sus.csv, participants.csv and study_record.json
    python study/analyze.py             # the verdict

The scoring pages are single HTML files that work offline. Each one saves a file (scores-A.csv, scores-B.csv, scores-final.csv)
that has to be moved to study/data/scoring/. ``sheets`` refuses to run while people are still being recruited, and there is
no tasks.csv before ``finish``: nobody can look at the result early by accident.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyze import BANNER_SYNTH  # noqa: E402
from scripts.uict_tools import cohen_kappa  # noqa: E402
from session import STUDY, Study, StudyError, load_settings, write_atomic  # noqa: E402


# --------------------------------------------------------------------------------------- scoring pages
def scoring_page(study: Study, sheet: str, items: List[dict]) -> Path:
    data = {"sheet": sheet, "synthetic": study.kind == "synthetic", "items": items}
    # "<" is escaped so that an answer can never close the script element.
    text = (STUDY / "scoring_page.html").read_text(encoding="utf-8").replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
    path = study.data / "scoring" / f"scoring-{sheet}.html"
    write_atomic(path, text)
    return path


def make_sheets(study: Study, rng: random.Random) -> List[Path]:
    """Answers grouped by card (easier to score alike), shuffled inside a card, in another order for each scorer."""
    if not study.recruiting_closed():
        raise StudyError("Chưa dừng tuyển người nên chưa được chấm điểm.")
    if study.unfinished():
        raise StudyError("Còn một buổi chưa xong.")
    if study.kind == "main" and study.settings.get("answer_key_checked") is not True:
        raise StudyError("Đáp án chưa được người bản ngữ xác nhận.")
    if (study.data / "scoring" / "codes.json").exists():
        raise StudyError("Phiếu chấm đã được tạo trước đó. Không tạo lại, vì mã câu trả lời sẽ thay đổi.")
    answers = [(s.participant_id, c) for s in study.sessions() for c in s.record["cards"] if c["state"] == "done" and c["answer"]]
    numbers = rng.sample(range(1000, 10000), len(answers))
    codes = {f"a{n}": {"participant_id": pid, "task_id": c["task_id"]} for n, (pid, c) in zip(numbers, answers)}
    items = []
    for code, (_, card) in zip(codes, answers):
        info = study.cards[card["task_id"]]
        items.append({"code": code, "card": card["task_id"], "program": info["program"], "label": info["label"],
                      "meaning": info["meaning"], "answer": card["answer"]})
    paths = []
    for sheet in ("A", "B"):
        cards = rng.sample(sorted({i["card"] for i in items}), len({i["card"] for i in items}))
        paths.append(scoring_page(study, sheet, sorted(rng.sample(items, len(items)), key=lambda i: cards.index(i["card"]))))
    write_atomic(study.data / "scoring" / "items.json", json.dumps(items, ensure_ascii=False, indent=1) + "\n")
    write_atomic(study.data / "scoring" / "codes.json", json.dumps(codes, indent=1) + "\n")
    return paths


def read_scores(path: Path, expected: Sequence[str]) -> Dict[str, str]:
    if not path.exists():
        raise StudyError(f"Chưa có file {path.name} trong {path.parent}.")
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    scores = {r["code"]: r["score"] for r in rows}
    if len(rows) != len(scores) or set(scores) != set(expected) or set(scores.values()) - {"0", "1", "2"}:
        raise StudyError(f"{path.name} không khớp với phiếu chấm: thiếu, thừa hoặc sai điểm.")
    return scores


def compare(study: Study) -> dict:
    """Agreement before any discussion, and the page for the discussion."""
    folder = study.data / "scoring"
    if not (folder / "items.json").exists():
        raise StudyError("Chưa có phiếu chấm. Hãy chạy lệnh sheets trước.")
    items = json.loads((folder / "items.json").read_text(encoding="utf-8"))
    codes = [i["code"] for i in items]
    a, b = read_scores(folder / "scores-A.csv", codes), read_scores(folder / "scores-B.csv", codes)
    different = [dict(i, scores=[a[i["code"]], b[i["code"]]]) for i in items if a[i["code"]] != b[i["code"]]]
    if different:
        scoring_page(study, "final", different)
    return {"kappa": cohen_kappa([a[c] for c in codes], [b[c] for c in codes]), "n": len(codes), "different": len(different),
            "agreed": {c: a[c] for c in codes if a[c] == b[c]}, "open": [i["code"] for i in different]}


# ------------------------------------------------------------------------------------- analysis files
def write_table(study: Study, name: str, header: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    path = study.data / name
    temporary = path.with_name(name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as fh:
        if study.kind == "synthetic":
            fh.write(f"# {BANNER_SYNTH}\n")                    # analyze.py recognises this line
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    temporary.replace(path)


def finish(study: Study, results: Path) -> dict:
    """Join the scores to the sessions. An empty answer is 0 without a scorer (scoring_rubric.md)."""
    agreement = compare(study)
    scores = dict(agreement["agreed"])
    if agreement["open"]:
        scores.update(read_scores(study.data / "scoring" / "scores-final.csv", agreement["open"]))
    codes = json.loads((study.data / "scoring" / "codes.json").read_text(encoding="utf-8"))
    by_card = {(v["participant_id"], v["task_id"]): scores[code] for code, v in codes.items()}
    sessions = study.sessions()
    tasks: List[List[object]] = []
    for s in sessions:
        for c in s.record["cards"]:
            if c["state"] == "done":
                note = "; ".join(filter(None, ["tool failed" if c["tool_failed"] else "", c["note"]]))
                tasks.append([s.participant_id, c["order"], c["task_id"], c["condition"], c["time_s"],
                              by_card[(s.participant_id, c["task_id"])] if c["answer"] else "0", c["known_before"], note])
    write_table(study, "tasks.csv", ("participant_id", "order", "task_id", "condition", "time_s", "score", "known_before", "note"), tasks)
    write_table(study, "sus.csv", ["participant_id"] + [f"q{i}" for i in range(1, 11)],
                [[s.participant_id] + s.record["sus"] for s in sessions if s.record["sus"]])
    write_table(study, "participants.csv", ("participant_id", "group", "age_band", "computer_use"),
                [[s.participant_id, s.record["group"], s.record["age_band"], s.record["computer_use"]] for s in sessions])
    left_out, dates = study.left_out(), sorted(s.record["date"] for s in sessions)
    deviations = list(study.settings["deviations"])
    for key, what in (("cards_hash", "task cards or answer key"), ("app_version", "app version")):
        if len({s.record[key] for s in sessions}) > 1:
            deviations.append(f"The {what} changed between the first and the last main session.")
    record = {
        "app_version": study.settings["app_version"], "closing_date": study.settings["closing_date"],
        "first_session": dates[0], "last_session": dates[-1],
        "stopped_because": "target reached" if study.next_id() is None else "closing date",
        "n_pilot": len(list((study.data / "pilot" / "sessions").glob("*.json"))),
        "n_withdrawn": left_out["withdrew"], "n_knew_labels": left_out["knew the labels"],
        "n_tasks_left_out": sum(c["state"] == "left out" for s in sessions for c in s.record["cards"]),
        "scorer_kappa": agreement["kappa"], "n_double_scored": agreement["n"],
        "ethics": study.settings["ethics"], "answer_key_checked": study.settings["answer_key_checked"],
        "deviations": deviations}
    if study.kind == "synthetic":
        record.update(synthetic=True, banner=BANNER_SYNTH)
    write_atomic(results / ("example_study_record.json" if study.kind == "synthetic" else "study_record.json"),
                 json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return record


def status(study: Study) -> str:
    sessions = study.sessions()
    groups: Dict[str, int] = {}
    for s in sessions:
        groups[s.record["group"]] = groups.get(s.record["group"], 0) + 1
    lines = [f"Buổi chính thức: {len(sessions)} / {study.settings['participants']}",
             "Mỗi nhóm: " + (", ".join(f"{g}: {n}" for g, n in sorted(groups.items())) or "chưa có"),
             "Không tham gia: " + ", ".join(f"{reason}: {n}" for reason, n in study.left_out().items()),
             f"Ngày kết thúc: {study.settings['closing_date'] or 'CHƯA CHỐT'}"]
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("status", "sheets", "compare", "finish"))
    ap.add_argument("--data", type=Path, default=STUDY / "data")
    ap.add_argument("--out", type=Path, default=STUDY / "results")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")                 # an old Windows console cannot print Vietnamese otherwise
    study = Study(args.data, load_settings())
    try:
        if args.command == "status":
            print(status(study))
        elif args.command == "sheets":
            for path in make_sheets(study, random.SystemRandom()):
                print("Đã tạo", path)
        elif args.command == "compare":
            result = compare(study)
            kappa = "không xác định" if result["kappa"] is None else f"{result['kappa']:.2f}"
            print(f"{result['n']} câu trả lời, {result['different']} câu lệch điểm, kappa = {kappa}")
            print("Mở scoring/scoring-final.html và cùng thống nhất." if result["different"] else "Chạy tiếp lệnh finish.")
        else:
            finish(study, args.out)
            print("Xong. Chạy tiếp: python study/analyze.py")
    except StudyError as exc:
        print(exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
