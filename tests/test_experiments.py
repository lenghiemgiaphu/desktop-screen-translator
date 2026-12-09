"""Statistics + experiment plumbing (all deterministic, no network, no Tesseract)."""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from experiments import stats, x1_context, x2_tm, run_all  # noqa: E402
import uict_tools  # noqa: E402


class StatsTests(unittest.TestCase):
    def test_mcnemar_exact_known_values(self):
        self.assertEqual(stats.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(stats.mcnemar_exact(5, 5), 1.0)
        # b=0, c=10 -> two-sided p = 2 * (1/2)^10
        self.assertAlmostEqual(stats.mcnemar_exact(0, 10), 2 / 1024)
        self.assertAlmostEqual(stats.mcnemar_exact(10, 0), stats.mcnemar_exact(0, 10))
        # b=2, c=8: tail = (1+10+45)/1024 -> p = 112/1024
        self.assertAlmostEqual(stats.mcnemar_exact(2, 8), 112 / 1024)

    def test_paired_counts(self):
        self.assertEqual(stats.paired_counts([1, 1, 0, 0], [1, 0, 1, 0]), (1, 1, 1, 1))
        with self.assertRaises(ValueError):
            stats.paired_counts([True], [True, False])

    def test_holm(self):
        adj = stats.holm([0.01, 0.04, 0.03])
        self.assertEqual([round(x, 4) for x in adj], [0.03, 0.06, 0.06])
        self.assertEqual(stats.holm([]), [])
        self.assertTrue(all(0 <= x <= 1 for x in stats.holm([0.9, 0.8, 0.7])))

    def test_wilson(self):
        lo, hi = stats.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)
        self.assertEqual(stats.wilson(0, 0), (None, None))
        lo, hi = stats.wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertGreater(hi, 0.2)

    def test_bootstrap_is_seeded_and_covers_the_true_difference(self):
        a = [True] * 30 + [False] * 70
        b = [True] * 60 + [False] * 40
        r1 = stats.bootstrap_diff_ci(a, b, seed=7, reps=800)
        r2 = stats.bootstrap_diff_ci(a, b, seed=7, reps=800)
        self.assertEqual(r1, r2)
        mean, lo, hi = r1
        self.assertAlmostEqual(mean, 0.3)
        self.assertTrue(lo < 0.3 < hi)
        self.assertEqual(stats.bootstrap_diff_ci([], [], 1), (None, None, None))

    def test_effect_sizes(self):
        self.assertAlmostEqual(stats.cohens_h(0.5, 0.5), 0.0)
        self.assertAlmostEqual(stats.cohens_h(0.0, 1.0), math.pi)
        self.assertGreater(stats.discordant_odds_ratio(1, 9), 1)


class X1Tests(unittest.TestCase):
    def setUp(self):
        self.items = uict_tools.load_items(uict_tools.DEFAULT_ITEMS)

    def test_refuses_draft_items_without_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(uict_tools.DatasetError):
                x1_context.execute(uict_tools.DEFAULT_ITEMS, 1, True, False, Path(tmp))

    def test_draft_run_is_stamped_in_json_and_every_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = x1_context.execute(uict_tools.DEFAULT_ITEMS, 1, True, True, Path(tmp))
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(doc["banner"], "NOT FOR REPORTING")
            self.assertTrue(doc["not_for_reporting"])
            for csv_file in Path(tmp).glob("x1_context_*.csv"):
                self.assertTrue(csv_file.read_text(encoding="utf-8").startswith("# NOT FOR REPORTING"), csv_file.name)
            self.assertEqual(doc["mt_only"]["status"], "NOT RUN")
            self.assertIn("oracle_caveat", doc["design"])
            self.assertGreater(doc["design"]["comparisons_run"], 0)

    def test_deterministic_for_a_seed(self):
        a, ta = x1_context.run(self.items[:60], 5, quick=True)
        b, tb = x1_context.run(self.items[:60], 5, quick=True)
        self.assertEqual(ta["comparisons"], tb["comparisons"])
        self.assertEqual(ta["conditions"], tb["conditions"])

    def test_context_modes(self):
        gh = next(i for i in self.items if i["variant"] == "web" and i["domain"] == "ide")
        self.assertEqual(x1_context.domain_for(gh, "none"), "general")
        self.assertEqual(x1_context.domain_for(gh, "process"), "browser")          # chrome.exe alone says "browser"
        self.assertEqual(x1_context.domain_for(gh, "full"), "ide")                  # the site says IDE

    def test_oracle_with_full_context_resolves_every_sense(self):
        _payload, tables = x1_context.run(self.items, 3, quick=True)
        rows = [r for r in tables["conditions"] if r["kb"] == "oracle" and r["context"] == "full" and r["subset"] == "all"]
        self.assertTrue(all(r["coverage"] == 1.0 for r in rows))                    # coverage is perfect by construction

    def test_shipped_kb_is_not_perfect_so_the_oracle_caveat_matters(self):
        payload, _ = x1_context.run(self.items, 3, quick=True)
        self.assertLess(payload["shipped_kb_coverage_vi_full_context"]["shipped_db"], 0.6)


class X2Tests(unittest.TestCase):
    def test_fake_engine_rules(self):
        t = x2_tm.FakeEngine.translate
        self.assertEqual(t("3 files changed", "vi"), "3 tệp đã thay đổi")
        self.assertEqual(t("Page 3 of 10", "ja"), "10ページ中3ページ目")
        self.assertEqual(t("22 files changed", "ru"), "22 файла изменено")
        self.assertEqual(t("1,234 results found", "vi"), "Tìm thấy 1.234 kết quả")
        self.assertEqual(t("unknown thing", "vi"), "vi:unknown thing")

    def test_streams_are_deterministic(self):
        self.assertEqual(x2_tm.make_stream("mixed", 50, 9), x2_tm.make_stream("mixed", 50, 9))
        self.assertNotEqual(x2_tm.make_stream("mixed", 50, 9), x2_tm.make_stream("mixed", 50, 10))

    def test_tm_never_costs_more_calls_than_the_cache_and_saves_on_templates(self):
        stream = x2_tm.make_stream("templated", 200, 4)
        row, _wrong = x2_tm.replay(stream, "vi")
        self.assertLessEqual(row["calls_cache_plus_tm"], row["calls_cache_only"])
        self.assertLess(row["calls_cache_plus_tm"], row["calls_cache_only"])
        self.assertEqual(row["lines"], 200)

    def test_plain_repeats_are_identical(self):
        row, wrong = x2_tm.replay(["Settings", "Save", "Settings", "Save"], "ru")
        self.assertEqual(row["agreement_cache_plus_tm"], 1.0)
        self.assertEqual(wrong, [])

    def test_result_files_carry_the_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = x2_tm.execute(1, True, Path(tmp))
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("fake engine", doc["limits"])
            self.assertEqual(doc["banner"], "")                                       # synthetic, but labelled by `limits`


class RunAllTests(unittest.TestCase):
    def test_status_lists_every_unrun_experiment_with_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_all.main(["--quick", "--out", tmp]), 0)
            status = json.loads((Path(tmp) / "status.json").read_text(encoding="utf-8"))["experiments"]
            self.assertEqual(status["x1_context"]["status"], "NOT RUN")                # draft data, no flag
            for key in ("x3_ocr_real_screens", "x4_watch_gating", "x5_windows_profile"):
                self.assertEqual(status[key]["status"], "NOT RUN")
                self.assertTrue(status[key]["reason"])
            self.assertEqual(status["x2_translation_memory"]["status"], "ran")


if __name__ == "__main__":
    unittest.main()
