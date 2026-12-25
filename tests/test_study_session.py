"""Session records, blind scoring and the rehearsal of the user study (RQ5). Invented people only."""
import csv
import datetime as dt
import json
import random
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "study"))
sys.path.insert(0, str(ROOT))

import analyze  # noqa: E402
import collect  # noqa: E402
import rehearse  # noqa: E402
import session as ss  # noqa: E402
from scripts import build_report  # noqa: E402

READY = {"participants": 4, "schedule_seed": 1, "closing_date": "2000-02-01", "app_version": "0.0", "ethics": "none needed",
         "program_versions": {"VS Code": "1"}, "answer_key_checked": True, "deviations": []}
PERSON = ("g01", "18-29", "daily", "dictionary", "typed")


class SessionCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"
        self.day = dt.date(2000, 1, 1)

    def study(self, kind="main", **changes):
        return ss.Study(self.data, dict(READY, **changes), kind, today=lambda: self.day)

    def complete(self, session, seconds=10.0, answer="x"):
        while session.current:
            session.start_card(0.0)
            session.stop_card(seconds, answer)
            session.close_card(False)
        session.set_sus([3] * 10)
        session.finish()


class RuleTests(SessionCase):
    def test_the_committed_settings_name_what_is_missing_and_block_a_main_session(self):
        blank = {"closing_date": None, "app_version": None, "ethics": None, "answer_key_checked": False,
                 "program_versions": {"Krita": None}}
        self.assertEqual(ss.missing_settings(dict(READY, **blank)),
                         ["closing_date", "app_version", "ethics", "program_versions: Krita", "answer_key_checked"])
        with self.assertRaises(ss.StudyError):
            self.study(**blank).begin(*PERSON)
        self.assertEqual(self.study("pilot", **blank).begin(*PERSON).participant_id, "test01")

    def test_the_next_free_line_is_taken_and_a_withdrawal_frees_it(self):
        study = self.study()
        first = study.begin(*PERSON)
        self.assertEqual(first.participant_id, "p01")
        with self.assertRaises(ss.StudyError):                       # one session at a time
            study.begin(*PERSON)
        self.complete(first)
        second = study.begin(*PERSON)
        self.assertEqual(second.participant_id, "p02")
        study.withdraw(second)
        self.assertEqual((study.next_id(), study.left_out()["withdrew"]), ("p02", 1))
        self.assertEqual([p.name for p in study.sessions_dir.iterdir()], ["p01.json"])

    def test_group_limit_and_group_code(self):
        study = self.study(participants=8)
        for _ in range(ss.MAX_PER_GROUP):
            self.complete(study.begin(*PERSON))
        with self.assertRaises(ss.StudyError):
            study.begin(*PERSON)
        with self.assertRaises(ss.StudyError):
            study.begin("Uncle", *PERSON[1:])
        study.begin("g02", *PERSON[1:])

    def test_recruiting_stops_at_the_closing_date_or_when_the_schedule_is_full(self):
        study = self.study()
        self.day = dt.date(2000, 2, 1)
        self.assertFalse(study.recruiting_closed())                  # the last day still counts
        self.day = dt.date(2000, 2, 2)
        with self.assertRaises(ss.StudyError):
            study.begin(*PERSON)

    def test_the_time_stops_at_the_cap(self):
        session = self.study().begin(*PERSON)
        session.start_card(100.0)
        session.stop_card(400.0, " late ")
        self.assertEqual({k: session.current[k] for k in ("time_s", "timed_out", "answer")},
                         {"time_s": 180.0, "timed_out": True, "answer": "late"})

    def test_a_card_that_was_running_during_a_crash_is_left_out_and_the_session_goes_on(self):
        study = self.study()
        session = study.begin(*PERSON)
        session.start_card(0.0)
        again = study.unfinished()
        self.assertEqual(again.record["cards"][0]["state"], "left out")
        self.assertEqual(again.current["order"], 2)

    def test_an_interruption_needs_a_reason(self):
        session = self.study().begin(*PERSON)
        session.start_card(0.0)
        session.stop_card(5.0, "x")
        with self.assertRaises(ss.StudyError):
            session.close_card(False, interrupted=True)
        session.close_card(False, tool_failed=True)
        self.assertEqual(session.record["cards"][0]["state"], "done")    # a failure of the tool counts

    def test_every_card_has_an_expected_meaning(self):
        cards = ss.load_cards()
        self.assertEqual(len(cards), 12)
        self.assertTrue(all(c["meaning"] and c["place"] for c in cards.values()))


class ScoringTests(SessionCase):
    def test_no_scoring_before_recruiting_has_stopped(self):
        study = self.study()
        self.complete(study.begin(*PERSON))
        with self.assertRaises(ss.StudyError):
            collect.make_sheets(study, random.Random(1))

    def test_the_pages_hide_person_and_condition_and_survive_markup(self):
        study = self.study(participants=4)
        for _ in range(4):
            self.complete(study.begin(*PERSON), answer="</script><b>x")
        for path in collect.make_sheets(study, random.Random(1)):
            page = path.read_text(encoding="utf-8")
            self.assertEqual(page.count("</script>"), 2)
            block = json.loads(page.split('type="application/json">')[1].split("</script>")[0])
            self.assertEqual(len(block["items"]), 48)
            self.assertEqual(set(block["items"][0]), {"code", "card", "program", "label", "meaning", "answer"})
            self.assertNotRegex(json.dumps(block), r'"p0\d"|manual|"tool"|time_s')
        with self.assertRaises(ss.StudyError):                       # new codes would orphan the scores
            collect.make_sheets(study, random.Random(1))

    def test_scores_that_do_not_fit_the_sheet_are_refused(self):
        path = self.data / "scores-A.csv"
        for text in ("code,score\na1,2\n", "code,score\na1,2\na2,3\n", "code,score\na1,2\na2,1\na2,1\n"):
            ss.write_atomic(path, text)
            with self.assertRaises(ss.StudyError):
                collect.read_scores(path, ["a1", "a2"])


class RehearsalTests(SessionCase):
    def test_the_whole_way_gives_back_the_true_scores_and_stays_synthetic(self):
        out = self.data.parent
        study, truth, record = rehearse.rehearse(out, slips=0)
        with (out / "data" / "tasks.csv").open(encoding="utf-8", newline="") as fh:
            self.assertIn("NEVER CITE", fh.readline())
            rows = list(csv.DictReader(fh))
        self.assertEqual({(r["participant_id"], r["task_id"]): r["score"] for r in rows},
                         truth)
        self.assertEqual(len(rows), 24 * 12 - record["n_tasks_left_out"])
        self.assertEqual((record["n_withdrawn"], record["n_knew_labels"], record["n_tasks_left_out"]), (1, 1, 1))
        self.assertEqual(record["scorer_kappa"], 1.0)
        self.assertEqual(sum("tool failed" in r["note"] for r in rows), Counter(
            c["tool_failed"] for s in study.sessions() for c in s.record["cards"] if c["state"] == "done")[True])

        results = out / "results"
        self.assertEqual(analyze.main(["--data", str(out / "data"), "--out", str(results)]), 1)      # refused without the flag
        self.assertEqual(analyze.main(["--data", str(out / "data"), "--out", str(results), "--allow-synthetic"]), 0)
        self.assertEqual(sorted(p.name for p in results.iterdir()), ["example_study_analysis.json", "example_study_record.json"])
        for path in results.iterdir():
            with self.assertRaises(build_report.ReportError):
                build_report.load_result(path)

    def test_scorers_who_differ_settle_it_on_a_second_page(self):
        study, _, record = rehearse.rehearse(self.data.parent)
        self.assertTrue(0.5 < record["scorer_kappa"] < 1)
        page = (study.data / "scoring" / "scoring-final.html").read_text(encoding="utf-8")
        self.assertEqual(page.count('"scores": ['), collect.compare(study)["different"])

    def test_invented_people_cannot_be_written_into_the_study_folder(self):
        with self.assertRaises(SystemExit):
            rehearse.main(["--out", str(ROOT / "study" / "data")])


if __name__ == "__main__":
    unittest.main()
