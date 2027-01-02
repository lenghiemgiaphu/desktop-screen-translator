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


class ClusterStatsTests(unittest.TestCase):
    """UICT items are clustered by term (167 items, 65 terms): the item-level tests overstate the evidence."""

    @staticmethod
    def clustered_case():
        """10 terms x 10 items. In 3 terms every item flips from wrong (A) to right (B); the other 7 terms are
        identical in A and B. Item level: 30 discordant pairs, all one way. Term level: 3 of 3 informative terms."""
        a, b, c = [], [], []
        for t in range(10):
            for _ in range(10):
                a.append(t >= 3)
                b.append(True)
                c.append(f"term{t}")
        return a, b, c

    def test_clustering_changes_the_answer(self):
        a, b, c = self.clustered_case()
        _both, only_a, only_b, _neither = stats.paired_counts(a, b)
        item_p = stats.mcnemar_exact(only_a, only_b)
        self.assertLess(item_p, 1e-6)                                          # item level: "overwhelming" evidence
        diffs = stats.term_diffs(a, b, c)
        pos, neg, ties, sign_p = stats.term_sign_test(diffs)
        self.assertEqual((pos, neg, ties), (3, 0, 7))
        self.assertAlmostEqual(sign_p, 0.25)                                   # term level: 2 / 2**3, not significant
        self.assertAlmostEqual(stats.sign_flip_permutation_test(diffs), 0.25)
        _m, ilo, ihi = stats.bootstrap_diff_ci(a, b, reps=2000)
        mean, clo, chi = stats.cluster_bootstrap_diff_ci(a, b, c, reps=2000)
        self.assertAlmostEqual(mean, 0.3)
        self.assertLess(ihi - ilo, 0.25)
        self.assertGreater(chi - clo, 0.5)                                     # the cluster interval is much wider
        self.assertLessEqual(clo, 0.0 + 1e-9)                                  # and includes "no effect"

    def test_singleton_clusters_reduce_to_the_item_level_tests(self):
        a = [True, False, False, True, False, False, False, True, False, False]
        b = [True, True, True, True, True, False, True, True, False, True]
        singles = list(range(len(a)))
        _both, only_a, only_b, _n = stats.paired_counts(a, b)
        diffs = stats.term_diffs(a, b, singles)
        pos, neg, _ties, sign_p = stats.term_sign_test(diffs)
        self.assertEqual((pos, neg), (only_b, only_a))
        self.assertAlmostEqual(sign_p, stats.mcnemar_exact(only_a, only_b))
        self.assertAlmostEqual(stats.sign_flip_permutation_test(diffs), stats.mcnemar_exact(only_a, only_b))
        _m, ilo, ihi = stats.bootstrap_diff_ci(a, b, seed=7, reps=4000)
        _m, clo, chi = stats.cluster_bootstrap_diff_ci(a, b, singles, seed=7, reps=4000)
        self.assertAlmostEqual(ilo, clo, delta=0.11)
        self.assertAlmostEqual(ihi, chi, delta=0.11)

    def test_cluster_statistics_are_seeded_and_validated(self):
        a, b, c = self.clustered_case()
        self.assertEqual(stats.cluster_bootstrap_diff_ci(a, b, c, seed=3, reps=300),
                         stats.cluster_bootstrap_diff_ci(a, b, c, seed=3, reps=300))
        self.assertNotEqual(stats.cluster_bootstrap_diff_ci(a, b, c, seed=3, reps=300),
                            stats.cluster_bootstrap_diff_ci(a, b, c, seed=4, reps=300))
        with self.assertRaises(ValueError):
            stats.cluster_table(a, b, c[:-1])
        with self.assertRaises(ValueError):
            stats.cluster_table(a, b[:-1], c)
        self.assertEqual(stats.cluster_bootstrap_diff_ci([], [], []), (None, None, None))
        self.assertEqual(stats.cluster_bootstrap_ci([], []), (None, None, None))

    def test_single_condition_cluster_interval_is_wider_than_wilson_when_clustered(self):
        x = [True] * 50 + [False] * 50                      # two terms of 50 identical items each
        clusters = ["good"] * 50 + ["bad"] * 50
        acc, lo, hi = stats.cluster_bootstrap_ci(x, clusters, reps=2000)
        wlo, whi = stats.wilson(50, 100)
        self.assertAlmostEqual(acc, 0.5)
        self.assertGreater(hi - lo, whi - wlo)

    def test_permutation_monte_carlo_matches_exact_and_is_never_zero(self):
        diffs = [1.0, 0.5, 0.25, 1.0, -0.25, 0.75, 1.0, 0.5, 0.0, 0.5, 1.0, 0.25, -0.5, 0.75]
        exact = stats.sign_flip_permutation_test(diffs, exact_limit=20)
        mc = stats.sign_flip_permutation_test(diffs, seed=5, reps=20000, exact_limit=0)
        self.assertAlmostEqual(exact, mc, delta=0.01)
        self.assertGreater(stats.sign_flip_permutation_test([1.0] * 30, seed=1, reps=500, exact_limit=0), 0.0)
        self.assertEqual(stats.sign_flip_permutation_test([0.0, 0.0]), 1.0)

    def test_design_effect_is_terms_over_items(self):
        a, b, c = self.clustered_case()
        self.assertAlmostEqual(stats.design_effect(a, c), 0.1)
        self.assertIsNone(stats.design_effect([], []))


_SHARED = {}


def shared_quick_run():
    """One quick X1 run over the shipped draft items (seed 3), shared by the tests that only read it: the lookup layer
    is slow without rapidfuzz, so repeating the run in every test made the suite several minutes long."""
    if not _SHARED:
        items = uict_tools.load_items(uict_tools.DEFAULT_ITEMS)
        _SHARED["items"] = items
        _SHARED["payload"], _SHARED["tables"] = x1_context.run(items, 3, quick=True)
    return _SHARED["items"], _SHARED["payload"], _SHARED["tables"]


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
        a, ta = x1_context.run(self.items[:40], 5, quick=True)
        b, tb = x1_context.run(self.items[:40], 5, quick=True)
        self.assertEqual(ta["comparisons"], tb["comparisons"])
        self.assertEqual(ta["conditions"], tb["conditions"])

    def test_context_modes(self):
        gh = next(i for i in self.items if i["variant"] == "web" and i["domain"] == "ide")
        self.assertEqual(x1_context.domain_for(gh, "none"), "general")
        self.assertEqual(x1_context.domain_for(gh, "process"), "browser")          # chrome.exe alone says "browser"
        self.assertEqual(x1_context.domain_for(gh, "full"), "ide")                  # the site says IDE

    def test_oracle_with_full_context_resolves_every_sense(self):
        _items, _payload, tables = shared_quick_run()
        rows = [r for r in tables["conditions"] if r["kb"] == "oracle" and r["context"] == "full" and r["subset"] == "all"]
        self.assertTrue(all(r["coverage"] == 1.0 for r in rows))                    # coverage is perfect by construction

    def test_shipped_kb_is_not_perfect_so_the_oracle_caveat_matters(self):
        _items, payload, _ = shared_quick_run()
        self.assertLess(payload["shipped_kb_coverage_vi_full_context"]["shipped_db"], 0.6)


class X1ClusterAwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items, cls.payload, cls.tables = shared_quick_run()

    def test_n_items_and_n_terms_are_reported_everywhere(self):
        self.assertEqual(self.payload["n_items"], len(self.items))
        self.assertEqual(self.payload["n_terms"], uict_tools.n_terms(self.items))
        self.assertLess(self.payload["n_terms"], self.payload["n_items"])                # the clustering is real
        for table in ("conditions", "comparisons"):
            for row in self.tables[table]:
                self.assertIn("n_items", row)
                self.assertIn("n_terms", row)
                self.assertLessEqual(row["n_terms"], row["n_items"])
                self.assertNotIn("n", row)

    def test_seen_and_unseen_partition_the_items_and_come_from_a_computed_field(self):
        for kb in x1_context.KBS:
            for lang in x1_context.LANGS:
                pick = lambda subset: next(r for r in self.tables["conditions"] if r["kb"] == kb and r["lang"] == lang  # noqa: E731
                                           and r["context"] == "full" and r["subset"] == subset)
                self.assertEqual(pick("seen")["n_items"] + pick("unseen")["n_items"], pick("all")["n_items"])
        overlap = uict_tools.overlap_summary(self.items)
        self.assertEqual(self.payload["kb_overlap"]["seen"], overlap["seen"])
        self.assertTrue(all("kb_overlap" not in i for i in self.items))                  # never stored in the data

    def test_primary_columns_are_cluster_aware_and_item_level_ones_are_labelled_secondary(self):
        comp = self.tables["comparisons"][0]
        for key in ("diff_cluster_ci95_lo", "diff_cluster_ci95_hi", "term_sign_p", "cluster_permutation_p", "holm_p",
                    "terms_B_better", "terms_A_better", "terms_tied"):
            self.assertIn(key, comp)
        for key in comp:
            if key.startswith("item_level_"):
                self.assertTrue(key.endswith("_SECONDARY"), key)
        self.assertNotIn("mcnemar_p", comp)                                              # the unlabelled name is gone
        cond = self.tables["conditions"][0]
        self.assertIn("accuracy_cluster_ci95_lo", cond)
        self.assertIn("accuracy_item_wilson_ci95_lo_SECONDARY", cond)

    def test_holm_uses_the_exact_term_sign_test(self):
        rows = self.tables["comparisons"]
        adjusted = stats.holm([r["term_sign_p"] for r in rows])
        for r, a in zip(rows, adjusted):
            self.assertAlmostEqual(r["holm_p"], a, delta=abs(a) * 1e-3 + 1e-12)

    def test_headline_blocks_are_labelled(self):
        h = self.payload["headline"]
        self.assertIn("MECHANISM TEST", h["primary__mechanism_test_oracle_on_unseen_terms"]["label"])
        self.assertIn("ORACLE-FREE", h["oracle_free__shipped_kb_on_unseen_terms"]["label"])
        self.assertIn("COVERAGE-DEPENDENT", h["coverage_dependent__shipped_kb_on_seen_terms"]["label"])
        for lang in x1_context.LANGS:
            primary = h["primary__mechanism_test_oracle_on_unseen_terms"][lang]
            self.assertLessEqual(primary["n_terms"], primary["n_items"])

    def test_item_rows_carry_the_term_and_the_overlap_flag(self):
        row = self.tables["items"][0]
        self.assertIn("term", row)
        self.assertIn(row["kb_overlap"], (True, False))

    def test_run_all_status_reports_the_dataset_even_when_x1_is_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_all.main(["--quick", "--out", tmp])
            doc = json.loads((Path(tmp) / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["experiments"]["x1_context"]["status"], "NOT RUN")
            self.assertEqual(doc["dataset"]["n_items"], len(self.items))
            self.assertEqual(doc["dataset"]["n_terms"], uict_tools.n_terms(self.items))
            self.assertEqual(doc["dataset"]["by_status"], {"draft_ai": len(self.items)})

    def test_draft_run_still_says_not_for_reporting_and_reports_counts_in_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_all.main(["--quick", "--allow-draft", "--out", tmp])
            doc = json.loads((Path(tmp) / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["experiments"]["x1_context"]["n_terms"], uict_tools.n_terms(self.items))
            x1 = json.loads((Path(tmp) / "x1_context.json").read_text(encoding="utf-8"))
            self.assertEqual(x1["banner"], "NOT FOR REPORTING")


class X2Tests(unittest.TestCase):
    def test_adversarial_stream_is_wrong_only_in_the_family_declared_unsolved(self):
        stream = x2_tm.make_adversarial_stream(400, 11)
        self.assertEqual(stream, x2_tm.make_adversarial_stream(400, 11))
        for lang in x2_tm.ADV_LANGS:
            row, wrong = x2_tm.replay(stream, lang)
            self.assertEqual({x2_tm.classify_wrong(w[0], lang) for w in wrong}, {"adversarial:http_error"}, lang)
            self.assertLess(row["calls_cache_plus_tm"], row["calls_cache_only"], lang)            # and it still saves calls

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
            self.assertIn("SYNTHETIC", doc["banner"])                                 # so that build_report refuses to quote it
            self.assertTrue(doc["not_for_reporting"])


class RunAllTests(unittest.TestCase):
    def test_status_lists_every_unrun_experiment_with_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_all.main(["--quick", "--out", tmp]), 0)
            status = json.loads((Path(tmp) / "status.json").read_text(encoding="utf-8"))["experiments"]
            self.assertEqual(status["x1_context"]["status"], "NOT RUN")                # draft data, no flag
            for key in ("x3_ocr_real_screens", "x5_windows_profile"):
                self.assertEqual(status[key]["status"], "NOT RUN")
                self.assertTrue(status[key]["reason"])
            for key in ("x1_natural", "x1_soft", "x1_senses", "x4_watch", "x7_guide", "x8_shortlist", "x9_verify", "x11_unsure", "x12_offers", "x13_engine_context"):
                self.assertEqual(status[key]["status"], "ran separately", key)         # a tracked result must not be called NOT RUN
                self.assertTrue((run_all.RESULTS / status[key]["file"]).is_file())
            self.assertEqual(status["x2_translation_memory"]["status"], "ran")


if __name__ == "__main__":
    unittest.main()
