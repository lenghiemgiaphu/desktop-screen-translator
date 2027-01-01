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
PAPER = br.PAPER.read_text(encoding="utf-8")
SHORT = (br.PAPER.parent / "technical-report.tex").read_text(encoding="utf-8")          # the two-column edition
REFERENCES = json.loads((RESEARCH / "references.json").read_text(encoding="utf-8"))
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

    def test_a_missing_result_stops_the_check(self):
        with contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(br.main(["--results", str(self.dir), "--study-results", str(self.dir)]), 1)
        self.assertIn("result missing", said.getvalue())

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
        templates = list((ROOT / "docs" / "portfolio").glob("*.template.md"))
        self.assertEqual(len(templates), 2)
        for template in templates:                      # also fails when an input file no longer matches its recorded hash
            out = self.dir / template.name
            self.assertEqual(br.main(["--template", str(template), "--out", str(out)]), 0)
            self.assertNotIn("{{", out.read_text(encoding="utf-8"))

    def test_the_paper_agrees_with_the_results(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        self.assertEqual(br.check_paper(PAPER, reg), [])
        named = {name for line in PAPER.split("\n") for found in [br.QUOTED.search(line)] if found for name in found.group(1).split()}
        for name in ("natural.vi.effect", "soft.effect", "senses.marked.effect", "guide.zh_CN.effect", "shortlist.ko.verdict_b", "refusing.ru.verdict_b"):
            self.assertIn(name, named)                  # the names were not simply deleted
        self.assertGreater(len(named), 200)

    def test_the_short_edition_agrees_with_the_results_and_the_paper(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        self.assertEqual(br.check_paper(SHORT, reg), [])
        self.assertTrue(br.check_paper(SHORT.replace("{59.5,59.7,59.5}", "{60.5,59.7,59.5}", 1), reg))                  # a dot of the chart
        for prefix in ("guide.vi", "guide.zh_CN", *(f"shortlist.{lang}" for lang in br.SHORTLIST_LANGS),
                       *(f"refusing.{lang}" for lang in ("vi", "zh_CN", *br.SHORTLIST_LANGS))):
            self.assertEqual(reg[f"{prefix}.p_holm"](), "< 0.001", prefix)          # the caption says it once for all of them
        # One file with the values of the user study serves both editions, and both say what the other says about the sources.
        self.assertLessEqual(set(br.NAMED.findall(SHORT)), set(br.NAMED.findall(PAPER)))
        entries, full = (dict(re.findall(r"\\bibitem\{(\w+)\}\n(.+)", tex)) for tex in (SHORT, PAPER))
        self.assertEqual({key for group in re.findall(r"\\cite\{([^}]+)\}", SHORT) for key in group.split(",")}, set(entries))
        self.assertLessEqual(entries.items(), full.items())
        self.assertIn("\\caption{SYNTHETIC", SHORT)

    def test_a_changed_number_in_the_paper_is_noticed(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        for old, new in (("$-0.9$ [$-3.3$, 1.5]", "$-0.8$ [$-3.3$, 1.5]"),            # table
                         (r"\gain{2}{Vietnamese, contested terms}{-0.9}", r"\gain{2}{Vietnamese, contested terms}{0.9}"),       # chart
                         ("No claim of novelty", "It rose by 99.7 points. No claim of novelty"),                                  # no source
                         ("refuted: too few right answers", "supported"),                                                         # verdict
                         ("%= soft.weight", "%= soft.nothing")):
            self.assertIn(old, PAPER)
            self.assertTrue(br.check_paper(PAPER.replace(old, new, 1), reg), new)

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

    def test_synthetic_numbers_stay_in_their_section(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        start = PAPER.index(r"\section{Checks on synthetic data}")
        section = PAPER[start:PAPER.index(r"\section{", start + 1)]
        captions = re.findall(r"\\caption\{(.{9})", section)
        self.assertEqual(captions, ["SYNTHETIC"] * 3)
        self.assertNotIn("synthetic.", "".join(re.findall(r"%=.*", PAPER.replace(section, ""))))
        self.assertEqual(reg["synthetic.watch.video.read"](), "8.5 / 1.9")          # a half is rounded up, as in QUESTIONS.md
        moved = PAPER.replace("No claim of novelty", "The memory saves 97.2\\% of the requests. %= synthetic.tm.templated.vi.saved\nNo claim of novelty", 1)
        self.assertIn("synthetic data", " ".join(br.check_paper(moved, reg)))
        unmarked = self.dir / "x.csv"
        unmarked.write_text("a,b\n1,2\n", encoding="utf-8")
        with self.assertRaises(br.ReportError):
            br.load_synthetic(unmarked)

    def test_the_parameters_in_the_paper_are_those_of_the_code(self):
        reg = br.build_registry(ROOT / "results", self.dir, br.default_input_roots())
        self.assertGreater(len(re.findall(r"code\.\w+\.\w+", PAPER)), 20)
        self.assertEqual(reg["code.ocr_engine.TIGHT_GAP_FACTOR"](), "0.55")
        self.assertTrue(br.check_paper(PAPER.replace("line heights & 0.55 &", "line heights & 0.65 &", 1), reg))

    def test_numbers_are_written_without_surprises(self):
        self.assertEqual([br.points(x) for x in (-0.0001, 0.05994, "-0.0141")], ["0.0", "6.0", "-1.4"])
        self.assertEqual([br.p_value(x) for x in (0.00005, 0.0412, 0.45)], ["< 0.001", "= 0.041", "= 0.45"])
        for fmt in (br.pct, br.points, br.p_value):
            with self.assertRaises(br.ReportError):
                fmt(None)

    def test_final_refuses_author_notes_and_uncommitted_code(self):
        for name in br.REPORTED:
            write(self.dir / f"{name}.json", {"banner": "", "meta": {"commit": "abc123"}})
        done = "\\newif\\ifdraft     \\draftfalse % \\drafttrue shows notes\n\\begin{document}\nAll written."
        self.assertEqual(br.open_items(done, self.dir), [])
        self.assertEqual(br.open_items(done + "\\todoauthor{write this}", self.dir), ["author: write this"])
        self.assertEqual(len(br.open_items(done.replace("     \\draftfalse", " \\drafttrue"), self.dir)), 1)
        write(self.dir / "x1_soft.json", {"banner": "", "meta": {"commit": "abc123+dirty"}})
        self.assertEqual(len(br.open_items(done, self.dir)), 1)


class StudyReportTests(unittest.TestCase):
    """The way from the user study to the final paper, tried with invented people before the study exists."""

    @classmethod
    def setUpClass(cls):
        cls.analysis = invented_analysis()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.paper = self.dir / "paper.tex"
        finished = re.sub(r"\\todoauthor\{.+\}", "Written.", PAPER).replace("     \\drafttrue", " \\draftfalse").replace("\\studyrunfalse", "\\studyruntrue", 1)
        self.paper.write_text(finished, encoding="utf-8")
        write(self.dir / "study_analysis.json", self.analysis)
        write(self.dir / "study_record.json", RECORD)

    def build(self, *flags):
        """(exit code, text of study-values.tex, messages)"""
        out, said = self.dir / br.STUDY_VALUES, io.StringIO()
        if "--final" not in flags:
            out.unlink(missing_ok=True)
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            code = br.main(["--paper", str(self.paper), "--study-results", str(self.dir), "--study-data", str(self.dir / "data"), *flags])
        return code, out.read_text(encoding="utf-8") if out.exists() else "", said.getvalue()

    def test_only_the_user_study_separates_a_written_paper_from_the_final_one(self):
        """RQ3 (text recognition on real screens) is not run either; it is a stated limit and must not block the paper."""
        self.assertFalse((ROOT / "results" / "x3_ocr_real_screens.json").exists())
        self.assertIn("draws no conclusion about how well the application reads real screens", PAPER)
        (self.dir / "study_analysis.json").unlink()
        code, _, said = self.build("--final")
        self.assertEqual(code, 1)
        self.assertIn("1 open items\n  - RQ5", said)
        write(self.dir / "study_analysis.json", self.analysis)
        self.assertIn("missing or outdated", self.build("--final")[2])
        self.assertEqual(self.build("--study")[0], 0)
        code, _, said = self.build("--final")
        self.assertEqual(code, 0, said)
        self.paper.write_text(self.paper.read_text(encoding="utf-8").replace("\\studyruntrue ", "\\studyrunfalse "), encoding="utf-8")
        self.assertIn("does not show the study", self.build("--final")[2])

    def test_every_verdict_has_its_own_text(self):
        openings = {"supported": "H5 is supported.", "not shown": "H5 is not shown.", "refuted": "H5 is refuted:", "insufficient data": "No verdict is given,"}
        for verdict, opening in openings.items():
            self.assertEqual(PAPER.count(opening), 1)
            self.assertIn(f"\\whenstudy{{H5}}{{{verdict}}}{{%\n{opening}", PAPER)
            doc = json.loads(json.dumps(self.analysis))
            doc["verdict"]["H5"] = verdict
            if verdict == "insufficient data":                           # then analyze.py gives no intervals at all
                doc["verdict"] = {"n_included": 8, "excluded_too_few_tasks": [], **dict.fromkeys(("H5", "H5a_time", "H5b_success", "H5c_sus"), verdict)}
            write(self.dir / "study_analysis.json", doc)
            code, text, said = self.build("--study")
            self.assertEqual(code, 0, said)
            self.assertIn(f"\\setstudy{{H5}}{{{verdict}}}\n", text)
            for name in ("ONE_PAGER_EN", "ONE_PAGER_VI"):
                self.assertEqual(self.build("--template", str(ROOT / "docs" / "portfolio" / f"{name}.template.md"), "--out", str(self.dir / "page.md"))[0], 0)

    def test_the_criteria_in_the_paper_are_those_of_the_analysis(self):
        method = PAPER[PAPER.index(r"\label{sec:study-c}"):PAPER.index(r"\label{sec:results-a}")].replace("$", "")
        for written in (f"at most {analyze.MAX_TIME_RATIO:.2f}", f"lies above -{100 * analyze.MAX_SUCCESS_LOSS:.0f} points", f"lies above {analyze.SUS_BENCHMARK:.0f}",
                        f"counts as {analyze.TIME_CAP_S:.0f} seconds", f"Below {analyze.MIN_PARTICIPANTS} participants"):
            self.assertIn(written, method)
        self.assertEqual(analyze.MIN_TASKS_PER_CONDITION, 4)
        self.assertIn(f"target is {br.TARGET_PARTICIPANTS} adults", method)

    def test_the_record_of_the_sessions_is_checked(self):
        self.assertEqual(set(br.RECORD_KEYS), set(RECORD))
        write(self.dir / "study_record.json", {**RECORD, "scorer_kappa": None})
        self.assertIn(r"\setstudy{scorer_kappa}{undefined}", self.build("--study")[1])
        for wrong in ({"closing_date": None}, {"last_session": "2027-03-01"}, {"first_session": "1/2/2027"}, {"n_pilot": -1}, {"scorer_kappa": 80},
                      {"stopped_because": "tired"}, {"answer_key_checked": "yes"}, {"deviations": "none"}, {"synthetic": True}):
            write(self.dir / "study_record.json", {**RECORD, **wrong})
            with self.assertRaises(br.ReportError, msg=str(wrong)):
                br.load_record(self.dir, 24)
        write(self.dir / "study_record.json", RECORD)
        with self.assertRaises(br.ReportError):
            br.load_record(self.dir, 20)                                 # "target reached" with 20 people
        (self.dir / "study_record.json").unlink()
        self.assertEqual(self.build("--study")[0], 1)

    def test_synthetic_and_stale_studies_are_refused(self):
        write(self.dir / "study_analysis.json", {**self.analysis, "synthetic": True})
        self.assertEqual(self.build("--study")[0], 1)
        data = self.dir / "data"
        data.mkdir()
        (data / "tasks.csv").write_text("a", encoding="utf-8")
        write(self.dir / "study_analysis.json", {**self.analysis, "data_sha256": br.study_data_hash(data)})
        self.assertEqual(self.build("--study")[0], 0)
        (data / "tasks.csv").write_text("b", encoding="utf-8")
        self.assertIn("stale", self.build("--study")[2])

    def test_a_rehearsal_is_stamped_and_takes_no_real_data(self):
        rehearsal = ("--rehearsal", "--out", str(self.dir / br.STUDY_VALUES))
        write(self.dir / "example_study_analysis.json", self.analysis)
        self.assertEqual(self.build(*rehearsal)[0], 1)                   # not marked as synthetic
        write(self.dir / "example_study_analysis.json", {**self.analysis, "synthetic": True, "banner": "SYNTHETIC - NEVER CITE"})
        self.assertEqual(self.build(*rehearsal)[0], 1)                   # and the record is missing
        write(self.dir / "example_study_record.json", {**RECORD, "synthetic": True})
        code, text, _ = self.build(*rehearsal)
        self.assertEqual(code, 0)
        self.assertIn("\n\\synthetictrue\n", text)                       # the paper prints its warning on every page
        self.assertIn(r"\ifsynthetic\textbf{SYNTHETIC -- NEVER CITE}", PAPER)
        self.assertNotIn("synthetic", self.build("--study")[1].lower())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            br.main(["--rehearsal"])                                     # never into the paper's own folder by default

    def test_one_or_two_people_are_not_counted_in_public(self):
        self.assertEqual(br.counts({"50+": 2, "18-29": 22}), "18-29: 22, 50+: fewer than 3")


class TextTests(unittest.TestCase):
    def test_conditions(self):
        reg = {"x": lambda: "a", "y": lambda: "b"}
        text = "1\n<!-- if x = a | c -->\n2\n<!-- if y != b -->\n3\n<!-- end -->\n<!-- end -->\n<!-- if x = b -->\n<!-- if unknown = 1 -->\n4\n<!-- end -->\n<!-- end -->\n5"
        self.assertEqual(br.choose_outcome(text, reg), "1\n2\n5")
        for broken in ("<!-- end -->", "<!-- if x = a -->", "<!-- if unknown = 1 -->\n<!-- end -->"):
            with self.assertRaises(br.ReportError):
                br.choose_outcome(broken, reg)

    def test_values_as_latex(self):
        for value, tex in (("-1.4 [-3.9, 1.3]", "$-1.4$ [$-3.9$, 1.3]"), ("5.3 / 5.0 %", r"5.3 / 5.0\%"), ("< 0.001", "$< 0.001$"),
                           ("2027-02-14", "2027-02-14"), ("a_b & c", r"a\_b \& c")):
            self.assertEqual(br.tex_value(value), tex)

    def test_every_cited_source_is_listed_and_was_checked(self):
        cited = {key for group in re.findall(r"\\cite\{([^}]+)\}", PAPER) for key in group.split(",")}
        entries = dict(re.findall(r"\\bibitem\{(\w+)\}\n(.+)", PAPER))
        self.assertEqual(cited, set(entries))
        for key, entry in entries.items():
            source = REFERENCES[key]["entry"]                                       # as in the record of the checks
            self.assertIn(source.split("http")[1] if "http" in source else source.split(", ")[0], entry, key)
            self.assertIn(REFERENCES[key]["short"][-4:], entry, key)

    def test_the_list_of_sources_is_complete(self):
        for key, ref in REFERENCES.items():
            self.assertIn(ref["opened"], ("text", "abstract", "record"), key)
            self.assertTrue(ref["says"] and ref["entry"].endswith((".", "/")) or "http" in ref["entry"], key)
            self.assertIn(ref["short"][-4:], ref["entry"], key)

    def test_every_gain_over_programs_is_above_zero_as_the_paper_says(self):
        for name, table in (("x8_shortlist", "finding"), ("x9_verify", "gain")):
            rows = json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))[table]
            self.assertTrue(all(r["program_ci95_lo"] > 0 for r in rows), name)


if __name__ == "__main__":
    unittest.main()
