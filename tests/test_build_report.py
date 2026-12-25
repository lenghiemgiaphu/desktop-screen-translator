import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_report", ROOT / "scripts" / "build_report.py")
br = importlib.util.module_from_spec(spec)
sys.modules["build_report"] = br
spec.loader.exec_module(br)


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
        self.assertEqual(reg["refusing.vi.reach"](), "31.5 % / 40.8 %")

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
        self.assertEqual(br.main(["--final", "--out", str(out)]), 1)      # today's template still has passages for the author
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
