"""The synthetic benchmark generators (scripts/benchmark.py) must be deterministic and well-formed."""
import importlib.util
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("benchmark", ROOT / "scripts" / "benchmark.py")
benchmark = importlib.util.module_from_spec(spec)
sys.modules["benchmark"] = benchmark          # @dataclass resolves annotations through sys.modules
spec.loader.exec_module(benchmark)


class NewCaseTests(unittest.TestCase):
    def case_ids(self):
        return [c[0] for c in benchmark.CASES]

    def test_cases_are_registered(self):
        for case_id in ("dark_ide", "dark_code", "stem_expr"):
            self.assertIn(case_id, self.case_ids())

    def test_dark_code_has_one_block_per_stripped_line(self):
        rng = random.Random("x")
        for _ in range(12):
            sample = benchmark.case_dark_code(rng)
            self.assertEqual(sample.expected_blocks, len(sample.expected_lines))
            self.assertTrue(all(l == l.strip() and l for l in sample.expected_lines))
            self.assertGreaterEqual(sample.expected_blocks, 3)
            self.assertEqual(sample.image.mode, "RGB")

    def test_every_code_snippet_is_really_nested(self):
        for snippet in benchmark.CODE_SNIPPETS:
            self.assertEqual(len(snippet[0]) - len(snippet[0].lstrip()), 0)
            self.assertTrue(any(l.startswith("  ") for l in snippet[1:]), snippet)

    def test_stem_cases_use_ascii_notation_only(self):
        for line in benchmark.STEM_LINES:
            self.assertTrue(line.isascii(), line)
        sample = benchmark.case_stem(random.Random("y"))
        self.assertEqual(sample.expected_blocks, len(sample.expected_lines))
        self.assertTrue(4 <= sample.expected_blocks <= 6)

    def test_generators_are_deterministic_for_a_seed(self):
        for gen in (benchmark.case_dark_code, benchmark.case_stem):
            a, b = gen(random.Random("seed")), gen(random.Random("seed"))
            self.assertEqual(a.expected_lines, b.expected_lines)
            self.assertEqual(a.image.tobytes(), b.image.tobytes())


if __name__ == "__main__":
    unittest.main()
