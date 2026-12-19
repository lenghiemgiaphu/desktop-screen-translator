import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import uict_tools as ut  # noqa: E402


def item(i, status="draft_ai", **kw):
    base = {"id": f"T-{i}", "term": "Branch", "domain": "ide", "process": "code.exe", "cue": "c",
            "ambiguity_type": "polysemy", "gold": {"vi": ["Nhánh"], "zh-CN": ["分支"]},
            "status": status, "annotators": ["ai_draft_1"]}
    base.update(kw)
    return base


class DatasetFileTests(unittest.TestCase):
    def test_shipped_draft_file_is_valid_and_all_draft(self):
        items = ut.load_items(ut.DEFAULT_ITEMS)
        self.assertGreater(len(items), 100)
        self.assertTrue(all(i["status"] == "draft_ai" for i in items))      # nothing is claimed as reviewed

    def test_shipped_draft_is_regenerated_by_the_script(self):
        spec2 = importlib.util.spec_from_file_location("b", ROOT / "scripts" / "build_uict_draft.py")
        b = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(b)
        built = b.build()
        shipped = ut.read_jsonl(ut.DEFAULT_ITEMS)
        self.assertEqual(json.loads(json.dumps(built, sort_keys=True)), json.loads(json.dumps(shipped, sort_keys=True)))


class KbOverlapTests(unittest.TestCase):
    """kb_overlap is computed from the shipped KBs, never typed, never stored."""

    def make_root(self, tmp: Path) -> Path:
        (tmp / "starter_packs").mkdir()
        (tmp / "database.json").write_text(json.dumps({"UI_1": {"en": "Branch", "vi": "Nhánh"},
                                                       "UI_2": {"en": "  PAGE ", "vi": "Trang"}}), encoding="utf-8")
        (tmp / "starter_packs" / "p.cutpack.json").write_text(
            json.dumps({"manifest": {}, "entries": {"PK_1": {"en": "Merge", "vi": "Hợp nhất"}, "PK_2": {"vi": "x"}}}),
            encoding="utf-8")
        return tmp

    def test_overlap_is_computed_per_kb_and_ignores_case_and_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.make_root(Path(d))
            items = [item(1, term="branch"), item(2, term="Page"), item(3, term="merge"), item(4, term="Quest")]
            out = ut.annotate_kb_overlap(items, root)
            self.assertEqual([o["kb_overlap"] for o in out], [
                {"database": True, "packs": False, "any": True}, {"database": True, "packs": False, "any": True},
                {"database": False, "packs": True, "any": True}, {"database": False, "packs": False, "any": False}])
            self.assertNotIn("kb_overlap", items[0])                          # the inputs are not modified
            summary = ut.overlap_summary(items, root)
            self.assertEqual((summary["seen"]["n_items"], summary["unseen"]["n_items"], summary["n_terms"]), (3, 1, 4))

    def test_a_stored_kb_overlap_is_a_validation_error(self):
        problems = ut.validate_items([item(1, kb_overlap={"any": False})])
        self.assertTrue(any("kb_overlap" in p for p in problems))

    def test_the_shipped_file_stores_no_overlap_and_the_counts_add_up(self):
        items = ut.load_items(ut.DEFAULT_ITEMS)
        self.assertTrue(all("kb_overlap" not in i for i in items))
        s = ut.overlap_summary(items)
        self.assertEqual(s["seen"]["n_items"] + s["unseen"]["n_items"], len(items))
        self.assertEqual(s["n_terms"], len({ut.term_key(i["term"]) for i in items}))
        self.assertGreater(s["seen"]["n_items"], 0)                            # the contamination the datasheet warns about

    def test_stats_reports_n_items_and_n_terms(self):
        st = ut.stats([item(1), item(2, term="branch"), item(3, term="Page")])
        self.assertEqual((st["n_items"], st["n_terms"]), (3, 2))


class BalanceAndHonestyTests(unittest.TestCase):
    """4.0.1 targets: browser and academic >= 25 items each, >= 150 distinct terms, nothing marked reviewed."""

    @classmethod
    def setUpClass(cls):
        cls.items = ut.load_items(ut.DEFAULT_ITEMS)
        cls.stats = ut.stats(cls.items)

    def test_domain_balance_and_distinct_terms(self):
        self.assertGreaterEqual(self.stats["by_domain"]["browser"], 25)
        self.assertGreaterEqual(self.stats["by_domain"]["academic"], 25)
        self.assertGreaterEqual(self.stats["n_terms"], 150)
        self.assertEqual(set(self.stats["by_domain"]), set(ut.DOMAINS))

    def test_every_item_is_an_unchecked_draft(self):
        for i in self.items:
            self.assertEqual(i["status"], "draft_ai", i["id"])
            self.assertFalse(i["source"]["verified"], i["id"])
            self.assertIs(i["source"]["checked_against_documentation"], False, i["id"])
            self.assertEqual(i["annotators"], ["ai_draft_1"], i["id"])
            self.assertNotIn("reviewers", i)

    def test_the_first_167_ids_are_stable_and_ids_are_unique(self):
        ids = [i["id"] for i in self.items]
        self.assertEqual(ids[:167], [f"UICT-{n:04d}" for n in range(1, 168)])
        self.assertEqual(len(ids), len(set(ids)))

    def test_datasheet_states_the_true_counts(self):
        import re
        text = (ROOT / "data" / "uict" / "DATASHEET.md").read_text(encoding="utf-8")
        m = re.search(r"(\d+) items, (\d+) distinct terms, (\d+) terms with >= 2", text)
        self.assertIsNotNone(m, "DATASHEET.md must state 'N items, M distinct terms, K terms with >= 2 domains'")
        self.assertEqual(tuple(int(x) for x in m.groups()),
                         (self.stats["n_items"], self.stats["n_terms"], self.stats["terms_with_2plus_domains"]))
        seen = ut.overlap_summary(self.items)["seen"]
        self.assertIn(f"{seen['n_items']} items / {seen['n_terms']} terms", text)
        for domain, n in self.stats["by_domain"].items():
            self.assertIn(f"{domain} {n}", text)


class ValidationTests(unittest.TestCase):
    def test_good_item_passes(self):
        self.assertEqual(ut.validate_items([item(1)]), [])

    def test_problems_are_reported(self):
        bad = item(1, status="maybe", domain="space")
        del bad["cue"]
        problems = " | ".join(ut.validate_items([bad, item(1)]))
        for needle in ("status", "domain", "missing cue", "duplicate id"):
            self.assertIn(needle, problems)

    def test_reviewed_needs_reviewers_and_ids_are_not_names(self):
        self.assertTrue(ut.validate_items([item(1, status="reviewed")]))
        self.assertTrue(ut.validate_items([item(2, annotators=["Nguyen Van A"])]))
        self.assertTrue(ut.validate_items([item(3, annotators=["a@b.c"])]))
        self.assertEqual(ut.validate_items([item(4, status="reviewed", reviewers=["rev_1"])]), [])

    def test_empty_gold_rejected(self):
        self.assertTrue(ut.validate_items([item(1, gold={"vi": [""]})]))
        self.assertTrue(ut.validate_items([item(2, gold={"fr": ["x"]})]))


class KappaTests(unittest.TestCase):
    def test_known_values(self):
        a = ["accept"] * 8 + ["reject"] * 2
        self.assertAlmostEqual(ut.cohen_kappa(a, a), 1.0)
        # textbook 2x2 table (50 items): yes/yes 20, no/no 15, A yes-B no 5, A no-B yes 10 -> po 0.7, pe 0.5, kappa 0.4
        r1 = ["y"] * 20 + ["n"] * 15 + ["y"] * 5 + ["n"] * 10
        r2 = ["y"] * 20 + ["n"] * 15 + ["n"] * 5 + ["y"] * 10
        self.assertAlmostEqual(ut.cohen_kappa(r1, r2), 0.4, places=6)
        # hand-checked small case: po 0.6, pe 0.5 -> 0.2
        self.assertAlmostEqual(ut.cohen_kappa(["y"] * 5 + ["n"] * 5, ["y"] * 4 + ["n"] * 3 + ["y"] * 3), 0.2, places=6)

    def test_undefined_without_variation(self):
        self.assertIsNone(ut.cohen_kappa(["accept"] * 5, ["accept"] * 5))
        self.assertIsNone(ut.cohen_kappa([], []))

    def test_agreement_uses_first_two_reviewers_only(self):
        rows = []
        for i in range(4):
            for lang in ("vi", "zh-CN"):
                rows.append({"id": f"T-{i}", "lang": lang, "reviewer": "r1", "verdict": "accept" if i < 3 else "reject"})
                rows.append({"id": f"T-{i}", "lang": lang, "reviewer": "r2", "verdict": "accept" if i < 2 else "reject"})
        res = ut.agreement(rows, 8)
        self.assertEqual(res["double_reviewed_items"], 4)
        self.assertEqual(res["double_review_fraction"], 0.5)
        self.assertEqual(res["languages"]["vi"]["pairs"], 4)
        self.assertEqual(res["languages"]["vi"]["raw_agreement"], 0.75)

    def test_bad_review_row_is_an_error(self):
        with self.assertRaises(ut.DatasetError):
            ut.agreement([{"id": "x", "lang": "vi", "reviewer": "r", "verdict": "maybe"}], 1)


class PromoteAndGuardTests(unittest.TestCase):
    def test_promotion_needs_all_languages_and_no_reject(self):
        items = [item(1), item(2), item(3)]
        reviews = [
            {"id": "T-1", "lang": "vi", "reviewer": "r1", "verdict": "accept"},
            {"id": "T-1", "lang": "zh-CN", "reviewer": "r1", "verdict": "accept"},
            {"id": "T-2", "lang": "vi", "reviewer": "r1", "verdict": "accept"},                      # zh missing
            {"id": "T-3", "lang": "vi", "reviewer": "r1", "verdict": "accept"},
            {"id": "T-3", "lang": "zh-CN", "reviewer": "r1", "verdict": "reject"},
        ]
        out, n = ut.promote(items, reviews)
        self.assertEqual(n, 1)
        self.assertEqual([i["status"] for i in out], ["reviewed", "draft_ai", "draft_ai"])
        self.assertEqual(out[0]["reviewers"], ["r1"])

    def test_edit_replaces_gold(self):
        items = [item(1)]
        reviews = [{"id": "T-1", "lang": "vi", "reviewer": "r1", "verdict": "edit", "replacement": " Nhánh mã "},
                   {"id": "T-1", "lang": "zh-CN", "reviewer": "r1", "verdict": "accept"}]
        out, n = ut.promote(items, reviews)
        self.assertEqual(out[0]["gold"]["vi"], ["Nhánh mã"])
        with self.assertRaises(ut.DatasetError):
            ut.promote([item(2)], [{"id": "T-2", "lang": "vi", "reviewer": "r", "verdict": "edit"},
                                   {"id": "T-2", "lang": "zh-CN", "reviewer": "r", "verdict": "accept"}])

    def test_reviewed_only_refuses_drafts(self):
        with self.assertRaises(ut.DatasetError):
            ut.reviewed_only([item(1)])
        items, banner = ut.reviewed_only([item(1)], allow_draft=True)
        self.assertEqual(banner, ut.BANNER_DRAFT)
        ok = [item(2, status="reviewed", reviewers=["r"])]
        self.assertEqual(ut.reviewed_only(ok), (ok, ""))

    def test_cli_refuses_synthetic_fixture_and_stamps_export(self):
        self.assertEqual(ut.main(["promote", "--reviews", str(ROOT / "data" / "uict" / "example_reviews.jsonl"),
                                  "--items", str(ut.DEFAULT_ITEMS)]), 1)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.jsonl"
            self.assertEqual(ut.main(["export", "--out", str(out)]), 1)                      # no reviewed items
            self.assertEqual(ut.main(["export", "--out", str(out), "--allow-draft"]), 0)
            self.assertTrue(all(r["_banner"] == ut.BANNER_DRAFT for r in ut.read_jsonl(out)))

    def test_synthetic_fixture_is_labelled_in_every_row(self):
        rows = ut.read_jsonl(ROOT / "data" / "uict" / "example_reviews.jsonl")
        self.assertTrue(rows and all("NEVER CITE" in r["_synthetic"] for r in rows))


class NormTests(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(ut.norm("  Nhánh  Mã. "), "nhánh mã")
        self.assertEqual(ut.norm("分支。"), "分支")
        self.assertEqual(ut.norm("e\u0301"), ut.norm("\u00e9"))             # NFKC makes composed == decomposed


if __name__ == "__main__":
    unittest.main()
