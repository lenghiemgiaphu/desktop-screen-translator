"""X9 (RQ8): refusing with a verifier, on invented labels. The neural part needs torch and is not tested in CI."""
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


def label(program, i):
    return x7.Label(f"{program} {i}", chr(0x4e00 + i), f"{program} {i}", chr(0x4e00 + i))


class ScreenTests(unittest.TestCase):
    similarity = np.array([[.9, .1, .3], [.8, .2, .7]])                      # 2 targets, the third label is the stand-in

    def test_picks_agree_with_the_screens_of_x7(self):
        for mine, theirs in zip(x9.picks(self.similarity), x7.outcomes(self.similarity)):
            np.testing.assert_allclose(mine.best, theirs.best)
            np.testing.assert_allclose(mine.lead, theirs.lead)
        present, absent = x9.picks(self.similarity)
        self.assertEqual((present.label.tolist(), absent.label.tolist()), ([0, 0], [2, 0]))

    def test_the_verifier_sees_the_picked_label(self):
        block = [label("p", i) for i in range(3)]
        cases = x9.score(lambda b: self.similarity, lambda pairs: {p: float(p == ("p 0", block[0].local)) for p in pairs}, {"p": [block]})
        self.assertEqual(cases.term, ["p 0", "p 1"] * 2)
        self.assertEqual(cases.present.tolist(), [True, True, False, False])
        self.assertEqual(cases.right.tolist(), [1, 0, 0, 0])
        self.assertEqual(cases.features[:, 2].tolist(), [1, 0, 0, 0])

    def test_reach_stops_at_five_percent_wrong(self):
        right = np.array([1.] * 19 + [0, 0] + [1] * 5)                       # 1 of 20 is allowed, 2 of 26 is not
        cases = x7.Scored(["p"] * 26, ["t"] * 26, np.ones(26, dtype=bool), right, np.zeros((26, 3)))
        self.assertAlmostEqual(x9.reach(-np.arange(26.), cases), 19 / 26)
        self.assertEqual(x9.reach(np.arange(26.), cases._replace(right=np.zeros(26))), 0)


class VerdictTests(unittest.TestCase):
    good = {"permutation_p_holm": .001, "ci95_lo": .05, "gain": .06, "program_ci95_lo": .01}

    def test_gain(self):
        fine = [{"wrong_share": .05}] * 3
        self.assertEqual(x9.verdict_gain(self.good, fine), "supported")
        self.assertEqual(x9.verdict_gain({**self.good, "program_ci95_lo": 0}, fine), "supported for these programs only")
        for change in ({"permutation_p_holm": .05}, {"ci95_lo": 0}, {"gain": .049}):
            self.assertTrue(x9.verdict_gain({**self.good, **change}, fine).startswith("refuted"), change)

    def test_more_answers_do_not_count_when_too_many_are_wrong(self):
        self.assertEqual(x9.verdict_gain(self.good, [{"wrong_share": .04}, {"wrong_share": None}, {"wrong_share": .051}]),
                         "refuted: more than 5 % wrong answers")


class PinTests(unittest.TestCase):
    def test_the_first_programs_with_enough_labels_are_kept(self):
        def po(n):
            return "\n\n".join(f'msgid "Word {chr(97 + i // 26)}{chr(97 + i % 26)}"\nmsgstr "Chữ {i}"' for i in range(n)).encode()
        sizes = {"a": 200, "b": 100, "c": None, **{f"d{i}": 200 for i in range(9)}}
        listed = [{"name": n, "repository": n, "raw": "https://x/" + n + "/{commit}/{lang}"} for n in sizes]
        asked = []

        def download(url):
            asked.append(url)
            size = sizes[url.split("/")[3]]
            return None if size is None or url.endswith("/ko") else po(size)
        with tempfile.TemporaryDirectory() as folder:
            found = x9.pin(Path(folder), listed, download, lambda repository: "c0")
            self.assertEqual([p["name"] for p in found["programs"]], ["a", "d0", "d1", "d2", "d3", "d4"])
            self.assertFalse((Path(folder) / "b").exists())
            self.assertEqual(x7.pilot.check_files(Path(folder), found["programs"]), [])
            self.assertEqual({len(blocks) for blocks in x9.new_blocks(Path(folder), found["programs"], "vi").values()}, {200 // 31})
            self.assertEqual(x9.new_blocks(Path(folder), found["programs"], "ko"), {})
        self.assertFalse([u for u in asked if "/d5/" in u])                  # nothing is opened after the sixth
        self.assertEqual([p["kept"] for p in found["log"]], [True, False, False] + [True] * 5)

    def test_no_candidate_was_used_before(self):
        names = [p["name"] for p in json.loads(x9.CANDIDATES.read_text(encoding="utf-8"))["programs"]]
        self.assertFalse(set(names) & set(x7.load_programs()))
        self.assertEqual(len(names), len(set(names)))


class RunTests(unittest.TestCase):
    def run_invented(self, opinion, programs=("n1", "n2", "n3", "n4")):
        """The encoder always finds the right label but is equally sure of a wrong one; ``opinion``: pair -> number."""
        class World:
            split = x7.Split(("t",), ("c1", "c2"), ("d",), ())

            def blocks(self, programs, lang, size=x7.SCREEN, limit=None):
                return {p: x7.make_blocks([label(p, i) for i in range(310)], size, limit) for p in programs}

            def unseen(self, cases):
                return cases

        class Encoder:
            def arm(self, labels):
                rng = np.random.default_rng(0)
                return lambda block: 2 * rng.random((30, 1)) + rng.random((30, 31)) ** 30 + np.eye(30, 31)

        class Models:
            def encoder(self, seed):
                return Encoder()

            def verifier(self, seed):
                return lambda pairs: {p: opinion(p) for p in pairs}
        world = World()
        with mock.patch.object(stats, "sign_flip_permutation_test", functools.partial(stats.sign_flip_permutation_test, reps=200)):
            return x9.run(world, lambda lang: world.blocks(programs if lang != "ja" else programs[1:], lang), Models(), (1, 2), 1, 50, ("vi", "zh_CN", "ja"), ("c1", "c2"))

    def test_a_good_verifier_is_supported(self):
        found = self.run_invented(lambda pair: float(chr(0x4e00 + int(pair[0].split()[1])) == pair[1]))
        self.assertEqual(found["verdicts"], {f"{h} {lang}": "supported" if lang != "ja" else "not judged: too few new programs"      # ja has three
                                             for h in ("H8a", "H8b") for lang in ("vi", "zh_CN", "ja")})
        self.assertEqual([r["lang"] for r in found["gain"]], ["vi", "zh_CN"])
        self.assertEqual({r["present_cases"] for r in found["per_program"]}, {300})

    def test_a_blind_verifier_is_refuted(self):
        found = self.run_invented(lambda pair: 0.0)
        self.assertTrue(all(v.startswith("refuted") for h, v in found["verdicts"].items() if "ja" not in h), found["verdicts"])


if __name__ == "__main__":
    unittest.main()
