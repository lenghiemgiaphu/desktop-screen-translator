"""scripts/make_diagrams.py: the diagrams match the results, and say NOT RUN where nothing was run."""
import io
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_diagrams as diagrams  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"


class DiagramTests(unittest.TestCase):
    def test_the_committed_diagrams_are_up_to_date(self):
        self.assertEqual(diagrams.main(["--check"]), 0)
        self.assertEqual({p.name for p in diagrams.OUT.iterdir()}, set(diagrams.DIAGRAMS))

    def test_a_changed_diagram_is_noticed(self):
        with tempfile.TemporaryDirectory() as d, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(diagrams.main(["--out", d]), 0)
            target = Path(d) / "research-map.svg"
            target.write_text(target.read_text(encoding="utf-8").replace("0 of 8", "8 of 8"), encoding="utf-8")
            self.assertEqual(diagrams.main(["--check", "--out", d]), 1)
        self.assertIn("research-map.svg", err.getvalue())

    def test_the_dots_agree_with_the_text_of_the_research_file(self):
        """Counts from docs/research/QUESTIONS.md: RQ1b-d refuted, H6a 2/2, H6b 0/2, H7a 6/6, H7b 4/6, H8a 5/8, H8b 0/8."""
        found = re.findall(r">(\d) of (\d)[^<]*<", diagrams.research_map())
        self.assertEqual(found, [("0", "2"), ("0", "1"), ("0", "2"), ("2", "2"), ("0", "2"), ("6", "6"), ("4", "6"), ("5", "8"), ("0", "8")])

    def test_what_was_not_run_is_marked(self):
        self.assertEqual(diagrams.research_map().count(">NOT RUN<"), 2)                 # RQ5 and RQ3
        self.assertNotIn("Not run", diagrams.research_process())                       # the final paper shows it after the study

    def test_an_unclear_verdict_stops_the_script(self):
        with mock.patch.object(diagrams, "verdicts", return_value={"H6a vi": "not judged"}), self.assertRaises(ValueError):
            diagrams.outcomes("x7_guide.json", "H6a")

    def test_the_diagrams_are_valid_xml_with_a_description(self):
        for draw in diagrams.DIAGRAMS.values():
            root = ET.fromstring(draw())
            self.assertTrue(root.find(f"{SVG}title").text and root.find(f"{SVG}desc").text)
            self.assertGreaterEqual(min(int(t.get("font-size")) for t in root.iter(f"{SVG}text")), 13)


if __name__ == "__main__":
    unittest.main()
