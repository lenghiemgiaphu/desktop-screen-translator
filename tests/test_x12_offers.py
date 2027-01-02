"""X12 (RQ10): offers of up to three places, on invented labels. The scoring needs torch and is not tested in CI."""
import functools
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from experiments import stats
from experiments import x7_guide as x7
from experiments import x9_verify as x9
from experiments import x11_unsure as x11
from experiments import x12_offers as x12
from tests.test_x11_unsure import invented


class VerdictTests(unittest.TestCase):
    empty = {"permutation_p_holm": .001, "ci95_lo": .05, "gain": .06, "program_ci95_lo": .01}

    def test_gain(self):
        fine = {"ci95_lo": -.049}
        self.assertEqual(x12.verdict_gain(self.empty, fine), "supported")
        self.assertEqual(x12.verdict_gain({**self.empty, "program_ci95_lo": 0}, fine), "supported for these programs only")
        for change in ({"permutation_p_holm": .05}, {"ci95_lo": 0}, {"gain": .049}):
            self.assertTrue(x12.verdict_gain({**self.empty, **change}, fine).startswith("refuted"), change)
        self.assertEqual(x12.verdict_gain(self.empty, {"ci95_lo": -.05}), "refuted: the control may be marked too much more rarely")

    def judge(self, noise, blind=False):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(stats, "sign_flip_permutation_test", functools.partial(stats.sign_flip_permutation_test, reps=200)):
            for seed in (1, 2):
                for group in x11.GROUPS:
                    cases = invented(3 if group == "test" else seed, noise=noise)
                    if blind:
                        cases = cases._replace(opinion=np.zeros_like(cases.opinion))
                    np.savez_compressed(x11._path(Path(folder), "vi", seed, group), **cases._asdict())
            return x12.judge(Path(folder), ["vi"], (1, 2), 1, 50)

    def test_a_good_verifier_is_supported(self):
        found = self.judge(.1)
        self.assertEqual(found["verdicts"], {"H10a vi": "supported", "H10b vi": "supported"})
        self.assertEqual(len(found["marking"]), 4)

    def test_a_blind_verifier_is_refuted(self):
        self.assertTrue(self.judge(.1, blind=True)["verdicts"]["H10a vi"].startswith("refuted"))


class DataTests(unittest.TestCase):
    def test_no_candidate_was_used_before(self):
        names = [p["name"] for p in json.loads(x12.CANDIDATES.read_text(encoding="utf-8"))["programs"]]
        opened = {p["name"] for p in json.loads(x9.PINNED.read_text(encoding="utf-8"))["log"]}
        self.assertFalse(set(names) & (set(x7.load_programs()) | opened))
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
