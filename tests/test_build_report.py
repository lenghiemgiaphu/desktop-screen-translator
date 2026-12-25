import contextlib
import importlib.util
import io
import json
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_report", ROOT / "scripts" / "build_report.py")
br = importlib.util.module_from_spec(spec)
sys.modules["build_report"] = br
spec.loader.exec_module(br)


sys.path.insert(0, str(ROOT / "study"))
import analyze  # noqa: E402  (study/ is not a package)
import plan  # noqa: E402

RESEARCH = ROOT / "docs" / "research"
TEMPLATE = (RESEARCH / "REPORT.template.md").read_text(encoding="utf-8")
REFERENCES = json.loads((RESEARCH / "references.json").read_text(encoding="utf-8"))
PASSAGES = ("abstract", "motivation", "related_work", "discussion", "own_part", "conclusion")
RECORD = {"app_version": "4.3.1", "closing_date": "2027-02-21", "first_session": "2027-02-01", "last_session": "2027-02-14",
          "stopped_because": "target reached", "n_pilot": 3, "n_withdrawn": 0, "n_knew_labels": 1, "n_tasks_left_out": 2, "n_double_scored": 288,
          "scorer_kappa": 0.8, "answer_key_checked": True, "ethics": "Test sentence.", "deviations": []}


def invented_analysis(people=24):
    """The analysis of simulated participants, in the shape that study/analyze.py writes."""
    tasks = [dict({"known_before": "0", "order": str(i % 12 + 1)}, **{k: str(v) for k, v in row.items()})
             for i, row in enumerate(plan.simulate(people, plan.SCENARIOS[2], random.Random(1)))]
    ids = sorted({r["participant_id"] for r in tasks})
    sus = [dict({"participant_id": p}, **{f"q{i}": "4" if i % 2 else str(1 + n % 3) for i in range(1, 11)}) for n, p in enumerate(ids)]
    persons = [{"participant_id": p, "group": f"g{n // 4}", "age_band": "50+" if n < 2 else "18-29", "computer_use": "daily"} for n, p in enumerate(ids)]
    return json.loads(json.dumps(dict(analyze.analyse(tasks, sus, 1234, persons), banner="", synthetic=False)))


def write(path, doc):
    path.write_text(json.dumps(doc), encoding="utf-8")


class BuildReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_current_repo_fails_because_nothing_reportable_exists(self):
        out = self.dir / "R.md"
        rc = br.main(["--out", str(out), "--results", str(self.dir), "--study-results", str(self.dir)])
        self.assertEqual(rc, 1)
        self.assertFalse(out.exists())

    def test_missing_unknown_and_draft_are_refused(self):
        with self.assertRaises(br.ReportError):
            br.load_result(self.dir / "nope.json")
        write(self.dir / "d.json", {"banner": "NOT FOR REPORTING", "meta": {}})
        with self.assertRaises(br.ReportError):
            br.load_result(self.dir / "d.json")
        write(self.dir / "s.json", {"banner": "", "synthetic": True, "meta": {}})
        with self.assertRaises(br.ReportError):
            br.load_result(self.dir / "s.json")
        with self.assertRaises(br.ReportError):
            br.render("{{unknown.name}}", {})

    def test_stale_result_is_detected_by_hash(self):
        data = self.dir / "in.txt"
        data.write_text("v1", encoding="utf-8")
        write(self.dir / "r.json", {"banner": "", "meta": {"input_sha256": {"in": br._sha(data)}}})
        self.assertIsInstance(br.load_result(self.dir / "r.json", {"in": data}), dict)
        data.write_text("v2", encoding="utf-8")
        with self.assertRaises(br.ReportError) as ctx:
            br.load_result(self.dir / "r.json", {"in": data})
        self.assertIn("stale", str(ctx.exception))

    def test_render_fills_and_reports_every_problem(self):
        reg = {"a": lambda: "1", "b": lambda: (_ for _ in ()).throw(br.ReportError("missing"))}
        self.assertEqual(br.render("x {{a}} y {{ a }}", reg), "x 1 y 1")
        with self.assertRaises(br.ReportError) as ctx:
            br.render("{{a}} {{b}} {{c}}", reg)
        self.assertIn("b: missing", str(ctx.exception))
        self.assertIn("c: no registered source", str(ctx.exception))

    def test_the_shipped_results_fill_every_template(self):
        templates = [ROOT / "docs" / "research" / "REPORT.template.md", *(ROOT / "docs" / "portfolio").glob("*.template.md")]
        self.assertEqual(len(templates), 3)
        for template in templates:                      # also fails when an input file no longer matches its recorded hash
            out = self.dir / template.name
            self.assertEqual(br.main(["--template", str(template), "--out", str(out)]), 0)
            self.assertNotIn("{{", out.read_text(encoding="utf-8"))

    def test_the_report_repeats_the_numbers_of_the_result_tables(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        questions = (ROOT / "docs" / "research" / "QUESTIONS.md").read_text(encoding="utf-8")
        for name, written in (("natural.vi", "**-0.9** [-3.3, 1.5]"), ("natural.zh_CN", "**-1.6** [-3.7, 0.6]"), ("soft", "**+0.4** [-0.5, 1.2]"),
                              ("senses.marked", "**-1.4** [-3.9, 1.3]"), ("senses.divergent", "**-2.2** [-4.8, 0.5]"),
                              ("guide.vi", "+8.7 [7.4, 10.0]"), ("guide.zh_CN", "+8.0 [6.9, 9.1]"),
                              ("shortlist.ja", "+6.3 [5.5, 7.0]"), ("shortlist.ko", "+9.5 [8.6, 10.5]"), ("shortlist.fr", "+4.1 [3.4, 4.7]"),
                              ("shortlist.de", "+6.4 [5.5, 7.3]"), ("shortlist.es", "+3.9 [3.3, 4.5]"), ("shortlist.ru", "+6.5 [5.7, 7.3]"),
                              ("refusing.vi", "+10.4 [9.7, 11.0]"), ("refusing.zh_CN", "+11.4 [10.6, 12.3]"), ("refusing.ja", "+15.0 [14.0, 16.0]"),
                              ("refusing.ko", "+20.3 [19.2, 21.3]"), ("refusing.fr", "+9.5 [8.6, 10.4]"), ("refusing.de", "+10.2 [9.4, 11.0]"),
                              ("refusing.es", "+7.8 [7.0, 8.6]"), ("refusing.ru", "+9.4 [8.6, 10.2]")):
            self.assertIn(written, questions)
            self.assertEqual(reg[name + ".effect"](), written.replace("*", "").replace("+", ""))

    def test_the_sentences_between_the_tables_still_fit_the_numbers(self):
        """The report explains the tables in words, and no build can fill these in."""
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())

        def interval(name):
            return [float(x) for x in reg[name]().strip("[]").split(", ")]
        for name in ("natural.zh_CN", "soft.hard", "senses.marked", "senses.divergent"):
            self.assertLess(interval(name + ".programs")[1], 0, name)              # 5.3 and 8.1: worse when programs are resampled
        for name in ("natural.vi", "natural.vi.wrong"):
            low, high = interval(name + ".programs")
            self.assertTrue(low < 0 < high, name)                                   # 5.1: may depend on a few programs
        low, high = interval("soft.programs")
        self.assertTrue(0 < low and high < 1)                                       # 5.2
        for lang in ("vi", "zh_CN"):
            context, frequent = map(int, reg[f"natural.{lang}.terms"]().split(" / "))
            self.assertLess(context, frequent)                                      # 5.1
        rows = json.loads((ROOT / "results" / "x7_guide.json").read_text(encoding="utf-8"))["refusing"]
        seeds = [r["present_right"] for r in rows if r["lang"] == "vi" and r["terms"] == "unseen" and r["arm"].startswith("tuned")]
        self.assertGreater(float(reg["guide.vi.baseline_right"]().split()[0]), 100 * max(seeds))        # 6.1
        self.assertLess(float(reg["guide.vi.baseline_wrong"]().split()[0]), 5)
        held = [lang for lang in br.SHORTLIST_LANGS if reg[f"shortlist.{lang}.verdict_a"]() == reg[f"shortlist.{lang}.verdict_b"]() == "supported"]
        self.assertEqual(len(held), 4)                                              # 6.2
        rows = json.loads((ROOT / "results" / "x9_verify.json").read_text(encoding="utf-8"))["refusing"]
        over = {r["lang"] for r in rows if r["arm"] == "similarity" and (r["wrong_share"] or 0) > 0.05}
        self.assertEqual(over, {"zh_CN", "es"})                                     # 6.3

    def test_a_missing_limit_is_not_written_as_zero(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        self.assertEqual(reg["guide.vi.present_right"](), "7.6 % / no limit / no limit")
        self.assertEqual(reg["refusing.vi.reach"](), "31.5 / 40.8 %")

    def test_synthetic_results_cannot_be_quoted(self):
        for name in ("x2_translation_memory", "x4_watch"):
            with self.assertRaises(br.ReportError):
                br.load_result(ROOT / "results" / f"{name}.json")

    def test_numbers_are_written_without_surprises(self):
        self.assertEqual([br.points(x) for x in (-0.0001, 0.05994, "-0.0141")], ["0.0", "6.0", "-1.4"])
        self.assertEqual([br.p_value(x) for x in (0.00005, 0.0412, 0.45)], ["< 0.001", "= 0.041", "= 0.45"])
        for fmt in (br.pct, br.points, br.p_value):
            with self.assertRaises(br.ReportError):
                fmt(None)

    def test_final_refuses_author_notes_and_uncommitted_code(self):
        for name in br.REPORTED:
            write(self.dir / f"{name}.json", {"banner": "", "meta": {"commit": "abc123"}})
        self.assertEqual(br.open_items("All written.", self.dir), [])
        self.assertEqual(br.open_items("x *(author: write\nthis (soon).)* y", self.dir), ["author: write this (soon)."])
        write(self.dir / "x1_soft.json", {"banner": "", "meta": {"commit": "abc123+dirty"}})
        self.assertEqual(len(br.open_items("", self.dir)), 1)
        out = self.dir / "final.md"
        note = self.dir / "passages.md"
        note.write_text("".join(f"## {name}\n*(author: open)*\n" for name in PASSAGES), encoding="utf-8")
        self.assertEqual(br.main(["--final", "--passages", str(note), "--study-results", str(self.dir), "--out", str(out)]), 1)
        self.assertFalse(out.exists())


class StudyReportTests(unittest.TestCase):
    """The way from the user study to the final paper, tried with invented people before the study exists."""

    @classmethod
    def setUpClass(cls):
        cls.analysis = invented_analysis()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.passages = self.dir / "passages.md"
        self.passages.write_text("".join(f"## {name}\nWritten.\n" for name in PASSAGES), encoding="utf-8")
        write(self.dir / "study_analysis.json", self.analysis)
        write(self.dir / "study_record.json", RECORD)

    def build(self, *flags):
        """(exit code, text of the report, messages)"""
        out, said = self.dir / "out.md", io.StringIO()
        out.unlink(missing_ok=True)
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = br.main(["--passages", str(self.passages), "--study-results", str(self.dir), "--study-data", str(self.dir / "data"), "--out", str(out), *flags])
        return code, out.read_text(encoding="utf-8") if out.exists() else "", said.getvalue()

    def test_only_the_user_study_separates_a_written_paper_from_the_final_one(self):
        """RQ3 (text recognition on real screens) is not run either; it is a stated limit and must not block the paper."""
        self.assertFalse((ROOT / "results" / "x3_ocr_real_screens.json").exists())
        (self.dir / "study_analysis.json").unlink()
        code, text, said = self.build("--final")
        self.assertEqual((code, text), (1, ""))
        self.assertIn("1 open items\n  - RQ5", said)
        write(self.dir / "study_analysis.json", self.analysis)
        code, text, said = self.build("--final")
        self.assertEqual(code, 0, said)
        self.assertIn("draws no conclusion about how well the application reads real screens", " ".join(text.split()))
        for leftover in ("{{", "<!--", "author:", "NOT RUN", "Draft", "SYNTHETIC", "[@"):
            self.assertNotIn(leftover, text)

    def test_every_verdict_has_its_own_text(self):
        openings = {"supported": "H5 is supported.", "not shown": "H5 is not shown.", "refuted": "H5 is refuted:", "insufficient data": "No verdict is given,"}
        for verdict, opening in openings.items():
            doc = json.loads(json.dumps(self.analysis))
            doc["verdict"]["H5"] = verdict
            if verdict == "insufficient data":                           # then analyze.py gives no intervals at all
                doc["verdict"] = {"n_included": 8, "excluded_too_few_tasks": [], **dict.fromkeys(("H5", "H5a_time", "H5b_success", "H5c_sus"), verdict)}
            write(self.dir / "study_analysis.json", doc)
            code, text, said = self.build("--final")
            self.assertEqual(code, 0, said)
            self.assertEqual([o for o in openings.values() if o in text], [opening])
            for name in ("ONE_PAGER_EN", "ONE_PAGER_VI"):
                self.assertEqual(self.build("--template", str(ROOT / "docs" / "portfolio" / f"{name}.template.md"))[0], 0)

    def test_the_criteria_in_the_paper_are_those_of_the_analysis(self):
        method = TEMPLATE[TEMPLATE.index("### 4.3 Study C"):TEMPLATE.index("## 5 Results of study A")]
        for written in (f"at most {analyze.MAX_TIME_RATIO:.2f}", f"lies above -{100 * analyze.MAX_SUCCESS_LOSS:.0f} points", f"lies above {analyze.SUS_BENCHMARK:.0f}",
                        f"counts as {analyze.TIME_CAP_S:.0f} seconds", f"Below {analyze.MIN_PARTICIPANTS} participants"):
            self.assertIn(written, method)
        self.assertEqual(analyze.MIN_TASKS_PER_CONDITION, 4)
        self.assertIn(f"target is {br.TARGET_PARTICIPANTS} adults", method)

    def test_the_record_of_the_sessions_is_checked(self):
        self.assertEqual(set(br.RECORD_KEYS), set(RECORD))
        write(self.dir / "study_record.json", {**RECORD, "scorer_kappa": None})
        self.assertIn("kappa undefined", self.build()[1])
        for wrong in ({"closing_date": None}, {"last_session": "2027-03-01"}, {"first_session": "1/2/2027"}, {"n_pilot": -1}, {"scorer_kappa": 80},
                      {"stopped_because": "tired"}, {"answer_key_checked": "yes"}, {"deviations": "none"}, {"synthetic": True}):
            write(self.dir / "study_record.json", {**RECORD, **wrong})
            with self.assertRaises(br.ReportError, msg=str(wrong)):
                br.load_record(self.dir, 24)
        write(self.dir / "study_record.json", RECORD)
        with self.assertRaises(br.ReportError):
            br.load_record(self.dir, 20)                                 # "target reached" with 20 people
        (self.dir / "study_record.json").unlink()
        self.assertEqual(self.build()[0], 1)

    def test_synthetic_and_stale_studies_are_refused(self):
        write(self.dir / "study_analysis.json", {**self.analysis, "synthetic": True})
        self.assertEqual(self.build()[0], 1)
        data = self.dir / "data"
        data.mkdir()
        (data / "tasks.csv").write_text("a", encoding="utf-8")
        write(self.dir / "study_analysis.json", {**self.analysis, "data_sha256": br.study_data_hash(data)})
        self.assertEqual(self.build()[0], 0)
        (data / "tasks.csv").write_text("b", encoding="utf-8")
        self.assertIn("stale", self.build()[2])

    def test_a_rehearsal_is_stamped_and_takes_no_real_data(self):
        write(self.dir / "example_study_analysis.json", self.analysis)
        self.assertEqual(self.build("--rehearsal")[0], 1)                # not marked as synthetic
        write(self.dir / "example_study_analysis.json", {**self.analysis, "synthetic": True, "banner": "SYNTHETIC - NEVER CITE"})
        self.assertEqual(self.build("--rehearsal")[0], 1)                # and the record is missing
        write(self.dir / "example_study_record.json", {**RECORD, "synthetic": True})
        code, text, _ = self.build("--rehearsal")
        self.assertEqual(code, 0)
        self.assertIn("> **SYNTHETIC - NEVER CITE.**", text)
        self.assertIn("## 7 Results of study C (SYNTHETIC - NEVER CITE)", text)

    def test_one_or_two_people_are_not_counted_in_public(self):
        self.assertEqual(br.counts({"50+": 2, "18-29": 22}), "18-29: 22, 50+: fewer than 3")

    def test_a_typed_number_without_a_source_keeps_the_paper_open(self):
        self.passages.write_text(self.passages.read_text(encoding="utf-8").replace("Written.", "It rose by 99.7 points and by {{natural.vi.effect}}.", 1), encoding="utf-8")
        code, _, said = self.build("--final")
        self.assertEqual(code, 1)
        self.assertIn("the number 99.7 appears nowhere else", said)
        self.assertIn("1 open items", said)


class TextTests(unittest.TestCase):
    def test_conditions(self):
        reg = {"x": lambda: "a", "y": lambda: "b"}
        text = "1\n<!-- if x = a | c -->\n2\n<!-- if y != b -->\n3\n<!-- end -->\n<!-- end -->\n<!-- if x = b -->\n<!-- if unknown = 1 -->\n4\n<!-- end -->\n<!-- end -->\n5"
        self.assertEqual(br.choose_outcome(text, reg), "1\n2\n5")
        for broken in ("<!-- end -->", "<!-- if x = a -->", "<!-- if unknown = 1 -->\n<!-- end -->"):
            with self.assertRaises(br.ReportError):
                br.choose_outcome(broken, reg)

    def test_only_known_and_cited_sources_are_listed(self):
        refs = {"a1": {"short": "A, 1", "entry": "A entry"}, "b2": {"short": "B, 2", "entry": "B entry"}, "c3": {"short": "C, 3", "entry": "C entry"}}
        self.assertEqual(br.cite("x [@b2; @a1].\n{{references}}", refs), "x (B, 2; A, 1).\n* A entry\n* B entry")
        with self.assertRaises(br.ReportError):
            br.cite("[@nobody2020]", refs)

    def test_the_list_of_sources_is_complete(self):
        for key, ref in REFERENCES.items():
            self.assertIn(ref["opened"], ("text", "abstract", "record"), key)
            self.assertTrue(ref["says"] and ref["entry"].endswith((".", "/")) or "http" in ref["entry"], key)
            self.assertIn(ref["short"][-4:], ref["entry"], key)

    def test_the_passages_of_the_author_have_a_place_in_the_paper(self):
        self.assertEqual(tuple(br.load_passages(RESEARCH / "author_passages.md")), PASSAGES)
        self.assertEqual(sorted(re.findall(r"\{\{author\.(\w+)\}\}", TEMPLATE)), sorted(PASSAGES))

    def test_every_gain_over_programs_is_above_zero_as_the_paper_says(self):
        for name, table in (("x8_shortlist", "finding"), ("x9_verify", "gain")):
            rows = json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))[table]
            self.assertTrue(all(r["program_ci95_lo"] > 0 for r in rows), name)


if __name__ == "__main__":
    unittest.main()
