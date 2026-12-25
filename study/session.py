"""Records of the user study (RQ5): settings, schedule, one file per participant. Stdlib only, no window.

study/session_window.py shows the steps on the screen, study/collect.py turns the records into the files of the analysis.
Everything is written to ``study/data/`` (git-ignored) after every step, so a crash or a flat battery loses one card at most.

Rules that are applied here, so that nobody has to remember them during a session:
* no main session before the settings are complete (closing date, app version, checked answer key, ethics);
* the next participant always gets the next free line of the schedule;
* at most four people per household or circle of friends;
* a card stops at 180 seconds; a card that was running when the program closed counts as interrupted from outside.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan  # noqa: E402  (the folder is not a package)
from analyze import TIME_CAP_S  # noqa: E402

STUDY = Path(__file__).resolve().parent
MAX_PER_GROUP = 4
AGE_BANDS = ("18-29", "30-49", "50+")
COMPUTER_USE = ("daily", "weekly")
ANSWER_MODES = ("typed", "paper")               # one mode per person, the same for all 12 cards
LEFT_OUT_REASONS = ("not eligible", "knew the labels", "withdrew")


class StudyError(RuntimeError):
    """A rule of the protocol does not allow this step. The text is shown to the facilitator, so it is Vietnamese."""


# ------------------------------------------------------------------------------------ fixed materials
def load_settings(path: Path = STUDY / "settings.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def missing_settings(settings: dict) -> List[str]:
    """What still has to be decided before the first main session."""
    missing = [key for key in ("closing_date", "app_version", "ethics") if not settings.get(key)]
    missing += [f"program_versions: {name}" for name, version in settings["program_versions"].items() if not version]
    if settings.get("answer_key_checked") is not True:
        missing.append("answer_key_checked")
    return missing


def load_cards(folder: Path = STUDY) -> Dict[str, Dict[str, str]]:
    """Task id -> program, label, place and expected meaning."""
    cards = {}
    for line in (folder / "task_cards.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if re.fullmatch(r"T\d+", cells[0]):
            cards[cells[0]] = {"program": cells[2], "label": cells[3], "place": cells[4]}
    for line in (folder / "answer_key_DRAFT.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells[0] in cards:
            cards[cells[0]]["meaning"] = cells[2]
    return cards


def cards_hash(cards: Dict[str, Dict[str, str]]) -> str:
    """Changes when a card or its expected meaning changes; every session records it."""
    return hashlib.sha256(json.dumps(cards, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(temporary, path)


# --------------------------------------------------------------------------------------- one session
class Session:
    """One participant. Every change is saved at once."""

    def __init__(self, path: Path, record: dict):
        self.path, self.record = path, record
        self._started: Optional[float] = None

    @classmethod
    def load(cls, path: Path) -> "Session":
        session = cls(path, json.loads(path.read_text(encoding="utf-8")))
        for card in session.record["cards"]:
            if card["state"] == "running":
                card.update(state="left out", note="the session program was closed while this card was running")
                session.save()
        return session

    def save(self) -> None:
        write_atomic(self.path, json.dumps(self.record, ensure_ascii=False, indent=1) + "\n")

    @property
    def participant_id(self) -> str:
        return self.record["participant_id"]

    @property
    def current(self) -> Optional[dict]:
        """The first card that still needs something, or None when all 12 are finished."""
        return next((c for c in self.record["cards"] if c["state"] in ("waiting", "running", "stopped")), None)

    def start_card(self, now: float) -> None:
        card = self.current
        assert card is not None and card["state"] == "waiting"
        card["state"] = "running"
        self._started = now
        self.save()

    def stop_card(self, now: float, answer: str) -> None:
        """The participant said "done", or the time is over."""
        card = self.current
        assert card is not None and card["state"] == "running" and self._started is not None
        seconds = now - self._started
        card.update(state="stopped", time_s=round(min(max(seconds, 0.1), TIME_CAP_S), 1),
                    timed_out=seconds >= TIME_CAP_S, answer=answer.strip())
        self._started = None
        self.save()

    def close_card(self, known_before: bool, tool_failed: bool = False, interrupted: bool = False, note: str = "",
                   paper_answer: Optional[str] = None) -> None:
        """The questions after a card. Only an interruption from outside leaves a card out; a failure of the tool does not."""
        card = self.current
        assert card is not None and card["state"] == "stopped"
        if interrupted and not note.strip():
            raise StudyError("Hãy ghi lý do bị gián đoạn vào ô ghi chú.")
        if paper_answer is not None:
            card["answer"] = paper_answer.strip()
        card.update(state="left out" if interrupted else "done", known_before=int(known_before),
                    tool_failed=bool(tool_failed), note=" ".join(note.split()))
        self.save()

    def set_sus(self, answers: List[int]) -> None:
        if len(answers) != 10 or any(a not in (1, 2, 3, 4, 5) for a in answers):
            raise StudyError("Cần trả lời đủ 10 câu.")
        self.record["sus"] = list(answers)
        self.save()

    def finish(self, comment: str = "") -> None:
        """Also used when somebody stops early but lets us keep the data: the open cards stay without an answer."""
        self.record["comment"] = " ".join(comment.split())
        self.record["status"] = "stopped early" if self.current else "finished"
        self.save()


# ------------------------------------------------------------------------------------------- the study
class Study:
    """The folder with all sessions. ``kind`` is main, pilot or synthetic."""

    def __init__(self, data: Path, settings: dict, kind: str = "main", today: Callable[[], dt.date] = dt.date.today):
        self.data, self.settings, self.kind, self.today = data, settings, kind, today
        self.cards = load_cards()

    @property
    def sessions_dir(self) -> Path:
        return self.data / "sessions"

    def sessions(self) -> List[Session]:
        return [Session(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(self.sessions_dir.glob("*.json"))]

    def schedule(self) -> List[Dict[str, str]]:
        """Drawn once and then read from the file, so that nothing can change it during the study."""
        path = self.data / "schedule.csv"
        if not path.exists():
            rows = plan.schedule(self.settings["participants"], self.settings["schedule_seed"])
            if self.kind == "pilot":
                rows = [dict(r, participant_id="test" + r["participant_id"][1:]) for r in rows]
            write_atomic(path, "\n".join([",".join(rows[0])] + [",".join(r.values()) for r in rows]) + "\n")
        with path.open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    def unfinished(self) -> Optional[Session]:
        """A session that was open when the program closed; its running card is marked as interrupted."""
        for session in self.sessions():
            if session.record["status"] == "running":
                return Session.load(session.path)
        return None

    def next_id(self) -> Optional[str]:
        used = {s.participant_id for s in self.sessions()}
        return next((r["participant_id"] for r in self.schedule() if r["participant_id"] not in used), None)

    def recruiting_closed(self) -> bool:
        if self.next_id() is None:
            return True
        closing = self.settings.get("closing_date")
        return bool(closing) and self.today() > dt.date.fromisoformat(closing)

    def check_can_start(self) -> None:
        if self.kind == "main":
            missing = missing_settings(self.settings)
            if missing:
                raise StudyError("Chưa thể bắt đầu buổi chính thức. Hãy điền vào study/settings.json: " + ", ".join(missing))
            if self.recruiting_closed():
                raise StudyError("Đã đủ người hoặc đã quá ngày kết thúc. Không nhận thêm người nữa.")
        if self.unfinished():
            raise StudyError("Còn một buổi chưa xong. Hãy hoàn thành buổi đó trước.")
        if self.next_id() is None:
            raise StudyError("Lịch đã hết dòng trống.")

    def begin(self, group: str, age_band: str, computer_use: str, usual_way: str, answer_mode: str) -> Session:
        self.check_can_start()
        group = group.strip().lower()
        if not re.fullmatch(r"g\d\d", group):
            raise StudyError("Mã nhóm phải có dạng g01, g02, ... Không ghi tên.")
        if age_band not in AGE_BANDS or computer_use not in COMPUTER_USE or answer_mode not in ANSWER_MODES:
            raise StudyError("Hãy chọn nhóm tuổi, mức dùng máy tính và cách trả lời.")
        if not usual_way.strip():
            raise StudyError("Hãy ghi cách tra cứu quen thuộc của người tham gia.")
        size = Counter(s.record["group"] for s in self.sessions())[group]
        if self.kind != "pilot" and size >= MAX_PER_GROUP:
            raise StudyError(f"Nhóm {group} đã đủ {MAX_PER_GROUP} người.")
        participant = self.next_id()
        cards = [{"order": int(r["order"]), "task_id": r["task_id"], "condition": r["condition"], "state": "waiting"}
                 for r in self.schedule() if r["participant_id"] == participant]
        session = Session(self.sessions_dir / f"{participant}.json", {
            "participant_id": participant, "kind": self.kind, "status": "running", "date": self.today().isoformat(),
            "app_version": self.settings.get("app_version"), "cards_hash": cards_hash(self.cards),
            "group": group, "age_band": age_band, "computer_use": computer_use, "usual_way": " ".join(usual_way.split()),
            "answer_mode": answer_mode, "cards": cards, "sus": None, "comment": ""})
        session.save()
        return session

    def left_out(self) -> Dict[str, int]:
        """People without data, as counts only."""
        path = self.data / "left_out.json"
        counts = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        return {reason: counts.get(reason, 0) for reason in LEFT_OUT_REASONS}

    def leave_out(self, reason: str) -> None:
        counts = self.left_out()
        counts[reason] += 1
        write_atomic(self.data / "left_out.json", json.dumps(counts, indent=1) + "\n")

    def withdraw(self, session: Session) -> None:
        """Delete everything about this person and count one withdrawal. The line of the schedule becomes free again."""
        self.leave_out("withdrew")
        session.path.unlink()
