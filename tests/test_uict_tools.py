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
