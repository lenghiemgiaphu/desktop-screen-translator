"""scripts/make_readme_charts.py: the charts of the README show what results/ says."""
import io
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_readme_charts as charts  # noqa: E402


class ChartTests(unittest.TestCase):
    def test_the_committed_charts_match_the_results(self):
        self.assertEqual(charts.main(["--check"]), 0)

    def test_a_changed_chart_is_noticed(self):
        with tempfile.TemporaryDirectory() as d, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(charts.main(["--out", d]), 0)
            target = Path(d) / "rq1-context.svg"
            target.write_text(target.read_text(encoding="utf-8").replace("-0.9", "+0.9"), encoding="utf-8")
            self.assertEqual(charts.main(["--check", "--out", d]), 1)
        self.assertIn("rq1-context.svg", err.getvalue())

    def test_values_that_the_text_of_the_readme_repeats(self):
        """Spot values from docs/research/QUESTIONS.md, so a wrong row or column would show."""
        context, finding, refusing, unsure = (draw() for draw in charts.CHARTS.values())
        self.assertIn("-0.9  [-3.3, 1.5]", context)
        self.assertIn("+0.4  [-0.5, 1.2]", context)
        self.assertIn("70.7 → 79.4 %  (+8.7)", finding)
        self.assertEqual(finding.count("→") - 1, 8)                       # one row per language; the head has one arrow too
        self.assertIn("6.0 % (over 5 %)", refusing)
        self.assertEqual(unsure.count("<polyline"), 16)
        self.assertIn("EXPLORATORY", unsure)

    def test_the_charts_are_valid_xml_with_a_description(self):
        for draw in charts.CHARTS.values():
            root = ET.fromstring(draw())
            self.assertTrue(root.find("{http://www.w3.org/2000/svg}desc").text)


if __name__ == "__main__":
    unittest.main()
