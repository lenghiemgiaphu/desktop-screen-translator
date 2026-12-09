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

    def test_every_template_placeholder_has_a_registered_source(self):
        text = (ROOT / "docs" / "research" / "REPORT.template.md").read_text(encoding="utf-8")
        import re
        names = set(re.findall(r"\{\{\s*([\w.]+)\s*\}\}", text))
        reg = br.build_registry(self.dir, self.dir, {})
        self.assertEqual(sorted(names - set(reg)), [])


if __name__ == "__main__":
    unittest.main()
