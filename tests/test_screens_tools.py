"""Real-screenshot OCR tooling (4.0.1): annotator, consistency checker, deterministic split, frozen test hash, X3.

All images here are GENERATED solid-colour PNGs in a temporary folder: they exercise the tooling, they are not data.
"""
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import annotate_screens as an  # noqa: E402
import screens_tools as st  # noqa: E402
from experiments import stats, x3_ocr  # noqa: E402


def make_png(folder: Path, n: int, size=(120, 60)) -> Path:
    """A solid-colour PNG with the same bytes on every machine.

    The id and the dev/test side of a screenshot come from the SHA-256 of its file. Pillow leaves compression to the zlib it was
    built with, so ``Image.save`` gives other bytes, and another split, on Windows than on Linux. Hence one uncompressed block.
    """
    width, height = size
    raw = (b"\x00" + bytes(((n * 37) % 256, (n * 91) % 256, (n * 53 + 7) % 256)) * width) * height
    assert len(raw) <= 0xFFFF, "one stored deflate block holds at most 65535 bytes"
    stream = b"\x78\x01\x01" + struct.pack("<HH", len(raw), len(raw) ^ 0xFFFF) + raw + struct.pack(">I", zlib.adler32(raw))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path = folder / f"shot{n}.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", stream) + chunk(b"IEND", b""))
    return path


def read_table(out: Path, name: str):
    """Rows of results/x3_ocr_<name>.csv (the first line is the banner when the result is stamped)."""
    import csv
    lines = (out / f"x3_ocr_{name}.csv").read_text(encoding="utf-8").splitlines()
    lines = [ln for ln in lines if not ln.startswith("#")]
    rows = list(csv.DictReader(lines))
    for r in rows:
        for k, v in r.items():
            if v in ("", None):
                r[k] = None
            else:
                try:
                    r[k] = float(v) if k not in ("backend", "category", "id", "lang", "app", "error", "note", "metric", "ci_excludes_0") else v
                except ValueError:
                    pass
    return rows


class MakePngTests(unittest.TestCase):
    def test_the_generated_files_are_valid_and_identical_on_every_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = make_png(Path(tmp), 1)
            with Image.open(path) as im:
                self.assertEqual((im.size, im.convert("RGB").getcolors()), ((120, 60), [(7200, (37, 91, 60))]))
            self.assertEqual(st.sha256_file(path), "1e1745ac736adb12d09c3d7263fc9a54e9bfacc61b7ac13432ef7e889c1354ef")


class Workspace:
    """A temporary data/screens + a pile of generated screenshots, some falling on the dev and some on the test side."""

    def __init__(self, n_images=24):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.root = self.dir / "screens"
        self.cfg = dict(st.DEFAULT_CONFIG)
        self.sources = [make_png(self.dir, n) for n in range(1, n_images + 1)]

    def close(self):
        self.tmp.cleanup()

    def add(self, source, lines=("File", "Edit View", "Settings 12"), category="dialog", status_checked=False):
        rec = an.add(source, category, "en", "Test App", "ann1", list(lines), self.root, confirm_no_personal_data=True,
                     today="2026-12-10")
        if status_checked:
            rows = st.read_annotations(self.root)
            for r in rows:
                if r["id"] == rec["id"]:
                    r.update(status="checked", checker="ann2")
            st.write_annotations(rows, self.root)
        return rec

    def add_all(self, **kw):
        return [self.add(s, lines=("Menu item", "Option enabled"), **kw) for s in self.sources]

    def side(self, rec):
        return st.split_of(rec["id"], self.cfg)


class AnnotatorTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(4)
        self.addCleanup(self.ws.close)

    def test_add_records_everything_the_checker_needs(self):
        rec = self.ws.add(self.ws.sources[0])
        self.assertEqual(rec["id"], "scr-" + rec["sha256"][:12])
        self.assertEqual((rec["width"], rec["height"], rec["status"], rec["contains_personal_data"]), (120, 60, "annotated", False))
        self.assertTrue((self.ws.root / rec["image"]).is_file())
        self.assertEqual(st.check_rows(st.read_annotations(self.ws.root), self.ws.root), [])

    def test_refusals(self):
        src = self.ws.sources[0]
        with self.assertRaises(st.ScreensError):                                   # no confirmation about private content
            an.add(src, "dialog", "en", "App", "ann1", ["File"], self.ws.root)
        self.ws.add(src)
        with self.assertRaises(st.ScreensError):                                   # same image twice
            self.ws.add(src)
        jpg = self.ws.dir / "x.jpg"
        Image.new("RGB", (80, 80), "white").save(jpg)
        with self.assertRaises(st.ScreensError):                                   # lossy format
            an.add(jpg, "dialog", "en", "App", "ann1", ["File"], self.ws.root, confirm_no_personal_data=True)
        with self.assertRaises(st.ScreensError):                                   # bad category-free input: empty lines
            an.add(self.ws.sources[1], "dialog", "en", "App", "ann1", [], self.ws.root, confirm_no_personal_data=True)
        with self.assertRaises(st.ScreensError):                                   # an e-mail address is not an annotator id
            an.add(self.ws.sources[2], "dialog", "en", "App", "me@x.org", ["File"], self.ws.root, confirm_no_personal_data=True)

    def test_cli_reads_lines_from_a_file_and_lists(self):
        lines = self.ws.dir / "expected.txt"
        lines.write_text("Save\n\n  Save As...  \nExport\n", encoding="utf-8")
        argv = ["--data", str(self.ws.root), "add", str(self.ws.sources[0]), "--category", "menu", "--lang", "en", "--app", "Demo",
                "--annotator", "ann1", "--lines-file", str(lines), "--confirm-no-personal-data"]
        self.assertEqual(an.main(argv), 0)
        self.assertEqual(st.read_annotations(self.ws.root)[0]["lines"], ["Save", "Save As...", "Export"])
        self.assertEqual(an.main(["--data", str(self.ws.root), "list"]), 0)

    def test_remove(self):
        rec = self.ws.add(self.ws.sources[0])
        self.assertTrue(an.remove(rec["id"], self.ws.root))
        self.assertFalse(an.remove(rec["id"], self.ws.root))
        self.assertFalse((self.ws.root / rec["image"]).exists())


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(4)
        self.addCleanup(self.ws.close)
        self.rec = self.ws.add(self.ws.sources[0])

    def problems(self):
        return st.check_rows(st.read_annotations(self.ws.root), self.ws.root)

    def mutate(self, **changes):
        rows = st.read_annotations(self.ws.root)
        rows[0].update(changes)
        st.write_annotations(rows, self.ws.root)

    def test_consistent_set_has_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_each_kind_of_inconsistency_is_reported(self):
        cases = {
            "category": ({"category": "nonsense"}, "category"),
            "lang": ({"lang": "xx"}, "lang"),
            "personal": ({"contains_personal_data": True}, "personal"),
            "lines_empty_item": ({"lines": ["ok", "  "]}, "empty"),
            "lines_spaces": ({"lines": [" padded"]}, "leading or trailing"),
            "lines_tab": ({"lines": ["a\tb"]}, "control character"),
            "lines_icon_only": ({"lines": ["***"]}, "no letter or digit"),
            "lines_missing": ({"lines": []}, "non-empty list"),
            "bad_id": ({"id": "scr-000000000000"}, "id must be"),
            "bad_size": ({"width": 999}, "differs from the recorded"),
            "annotator": ({"annotator": "Real Name"}, "annotator"),
        }
        for label, (change, needle) in cases.items():
            with self.subTest(label):
                self.mutate(**change)
                self.assertTrue(any(needle in p for p in self.problems()), (label, self.problems()))
                self.mutate(**{k: self.rec[k] for k in change})                    # restore

    def test_an_edited_image_is_detected_by_its_hash(self):
        Image.new("RGB", (120, 60), "black").save(self.ws.root / self.rec["image"])
        self.assertTrue(any("sha256" in p for p in self.problems()))

    def test_a_missing_image_and_a_missing_field_are_reported(self):
        (self.ws.root / self.rec["image"]).unlink()
        self.assertTrue(any("not found" in p for p in self.problems()))
        rows = st.read_annotations(self.ws.root)
        del rows[0]["lines"]
        st.write_annotations(rows, self.ws.root)
        self.assertTrue(any("missing lines" in p for p in self.problems()))

    def test_cli_check_exit_codes(self):
        self.assertEqual(st.main(["check", "--data", str(self.ws.root)]), 0)
        self.mutate(category="nonsense")
        self.assertEqual(st.main(["check", "--data", str(self.ws.root)]), 1)
        empty = self.ws.dir / "empty"
        self.assertEqual(st.main(["check", "--data", str(empty)]), 0)               # nothing to check is not an error


class PrimaryCategoryRuleTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(8)
        self.addCleanup(self.ws.close)

    def add(self, n, category, app, **kw):
        return an.add(self.ws.sources[n], category, "en", app, "ann1", [f"Line {n}"], self.ws.root,
                      confirm_no_personal_data=True, **kw)

    def test_small_font_needs_a_measured_cap_height_within_the_limit(self):
        for bad in (None, 0, st.MAX_SMALL_CAP_HEIGHT_PX + 1):
            with self.subTest(bad), self.assertRaises(st.ScreensError):
                self.add(0, "small_font", "Services", cap_height_px=bad)
        rec = self.add(0, "small_font", "Services", cap_height_px=st.MAX_SMALL_CAP_HEIGHT_PX)
        self.assertEqual(rec["cap_height_px"], st.MAX_SMALL_CAP_HEIGHT_PX)

    def test_one_application_cannot_dominate_a_primary_category(self):
        for n, label in enumerate(("VS Code", "vs code", "VS  Code")):             # one application, three spellings
            self.add(n, "dark_mode", label)
        with self.assertRaisesRegex(st.ScreensError, "at most 3"):
            self.add(3, "dark_mode", "VS Code")
        self.add(3, "code", "VS Code")                                             # another category is not limited
        self.assertEqual(st.check_rows(st.read_annotations(self.ws.root), self.ws.root), [])
        rows = st.read_annotations(self.ws.root)
        for r in rows:
            r["category"] = "dark_mode"                                            # edited by hand: check still catches it
        self.assertTrue(any("at most 3" in p for p in st.check_rows(rows, self.ws.root)))


class SecondPersonTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(30)
        self.addCleanup(self.ws.close)

    def test_only_another_person_can_check_and_a_correction_is_kept(self):
        rec = self.ws.add(self.ws.sources[0])
        for checker in ("ann1", "ANN1 ", "", "Real Name", "me@x.org"):
            with self.subTest(checker), self.assertRaises(st.ScreensError):
                an.mark_checked(rec["id"], rec["lines"], checker, self.ws.root)
        an.mark_checked(rec["id"], ["File", "Edit View", "Settings 13"], "ann2", self.ws.root)
        row = st.read_annotations(self.ws.root)[0]
        self.assertEqual((row["status"], row["checker"], row["lines"][2]), ("checked", "ann2", "Settings 13"))
        self.assertEqual(st.check_rows([row], self.ws.root), [])
        row["checker"] = "ann1"                                                    # edited by hand
        self.assertTrue(any("needs a checker" in p for p in st.check_rows([row], self.ws.root)))

    def test_after_the_freeze_a_test_image_can_be_confirmed_but_not_corrected(self):
        self.ws.add_all()
        self.assertEqual(st.main(["freeze", "--data", str(self.ws.root)]), 1)       # nobody has checked the text yet
        self.assertEqual(st.main(["freeze", "--allow-unchecked", "--data", str(self.ws.root)]), 0)
        image_id = st.read_frozen(self.ws.root)["test_ids"][0]
        with self.assertRaisesRegex(st.ScreensError, "frozen"):
            an.mark_checked(image_id, ["Other text"], "ann2", self.ws.root)
        an.mark_checked(image_id, ["Menu item", "Option enabled"], "ann2", self.ws.root)
        self.assertEqual(st.check_rows(st.read_annotations(self.ws.root), self.ws.root), [])

    def test_progress_counts_images_and_applications(self):
        self.ws.add(self.ws.sources[0], category="dark_mode")
        self.ws.add(self.ws.sources[1], category="dark_mode", status_checked=True)
        row = next(r for r in st.progress(st.read_annotations(self.ws.root)) if r["category"] == "dark_mode")
        self.assertEqual((row["images"], row["apps"], row["checked"], row["target_images"]), (2, 1, 1, 20))
        self.assertEqual(sum(st.TARGET_IMAGES.values()), 60)

    def test_theme_and_scale_are_validated_when_given(self):
        for bad in ({"theme": "blue"}, {"scale_percent": 20}):
            with self.subTest(bad), self.assertRaises(st.ScreensError):
                an.add(self.ws.sources[0], "menu", "en", "App", "ann1", ["File"], self.ws.root, confirm_no_personal_data=True, **bad)


class SplitTests(unittest.TestCase):
    def test_split_is_a_pure_function_of_the_id(self):
        ids = [f"scr-{i:012x}" for i in range(400)]
        sides = [st.split_of(i) for i in ids]
        self.assertEqual(sides, [st.split_of(i) for i in ids])
        test_share = sides.count("test") / len(sides)
        self.assertAlmostEqual(test_share, st.DEFAULT_CONFIG["test_fraction"], delta=0.08)
        self.assertNotEqual(sides, [st.split_of(i, {"seed": "other", "test_fraction": 0.3}) for i in ids])

    def test_adding_images_never_moves_an_existing_one(self):
        ws = Workspace(12)
        self.addCleanup(ws.close)
        first = [ws.add(s) for s in ws.sources[:6]]
        before = {r["id"]: ws.side(r) for r in first}
        for s in ws.sources[6:]:
            ws.add(s)
        rows = st.read_annotations(ws.root)
        ids = st.split_ids(rows, ws.cfg)
        for rid, side in before.items():
            self.assertIn(rid, ids[side])

    def test_config_is_validated_and_shipped_config_is_the_default(self):
        self.assertEqual(st.read_config(st.DATA), st.DEFAULT_CONFIG)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "split_config.json").write_text(json.dumps({"seed": "", "test_fraction": 0.3}), encoding="utf-8")
            with self.assertRaises(st.ScreensError):
                st.read_config(Path(d))


class FreezeTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(30)
        self.addCleanup(self.ws.close)

    def problems(self):
        return st.check_rows(st.read_annotations(self.ws.root), self.ws.root)

    def test_freeze_refuses_an_empty_test_split_and_an_inconsistent_set(self):
        dev_only = [s for s in self.ws.sources if st.split_of("scr-" + st.sha256_file(s)[:12]) == "dev"][:2]
        for s in dev_only:
            self.ws.add(s)
        with self.assertRaises(st.ScreensError):
            st.freeze(self.ws.root)

    def test_freeze_then_every_change_to_the_test_split_is_caught(self):
        recs = self.ws.add_all()
        doc = st.freeze(self.ws.root, today="2026-12-10")
        self.assertEqual(doc["n_test"] + doc["n_dev"], len(recs))
        self.assertGreater(doc["n_test"], 0)
        self.assertEqual(self.problems(), [])
        # 1. a test annotation edited after the freeze
        test_id = doc["test_ids"][0]
        rows = st.read_annotations(self.ws.root)
        original = [dict(r) for r in rows]
        for r in rows:
            if r["id"] == test_id:
                r["lines"] = r["lines"] + ["Sneaky tweak"]
        st.write_annotations(rows, self.ws.root)
        self.assertTrue(any("test_content_sha256" in p for p in self.problems()))
        # 2. a dev annotation may change freely
        st.write_annotations(original, self.ws.root)
        dev_id = next(r["id"] for r in original if r["id"] not in doc["test_ids"])
        rows = [dict(r, lines=r["lines"] + ["fix"]) if r["id"] == dev_id else r for r in original]
        st.write_annotations(rows, self.ws.root)
        self.assertEqual(self.problems(), [])
        # 3. a frozen test image removed
        st.write_annotations([r for r in original if r["id"] != test_id], self.ws.root)
        self.assertTrue(any("removed or re-assigned" in p for p in self.problems()))
        # 4. a changed split rule
        st.write_annotations(original, self.ws.root)
        (self.ws.root / "split_config.json").write_text(json.dumps({"seed": "other", "test_fraction": 0.3}), encoding="utf-8")
        self.assertTrue(any("split_config.json changed" in p for p in self.problems()))

    def test_a_new_image_on_the_test_side_is_refused_after_the_freeze_and_refreeze_is_explicit(self):
        extra = Workspace(60)
        self.addCleanup(extra.close)
        self.ws.add_all()
        st.freeze(self.ws.root, today="2026-12-10")
        before = st.read_frozen(self.ws.root)["test_content_sha256"]
        late = [s for s in extra.sources[30:] if st.split_of("scr-" + st.sha256_file(s)[:12]) == "test"][0]
        with self.assertRaises(st.ScreensError):
            an.add(late, "dialog", "en", "App", "ann1", ["Late"], self.ws.root, confirm_no_personal_data=True)
        with self.assertRaises(st.ScreensError):
            st.freeze(self.ws.root)                                                # already frozen
        late_dev = [s for s in extra.sources[30:] if st.split_of("scr-" + st.sha256_file(s)[:12]) == "dev"][0]
        an.add(late_dev, "dialog", "en", "App", "ann1", ["Late dev"], self.ws.root, confirm_no_personal_data=True)
        self.assertEqual(self.problems(), [])                                      # a dev image after the freeze is fine
        again = st.freeze(self.ws.root, refreeze=True)
        self.assertEqual(again["refrozen_from_sha256"], before)

    def test_frozen_test_images_cannot_be_removed_silently(self):
        self.ws.add_all()
        doc = st.freeze(self.ws.root)
        with self.assertRaises(st.ScreensError):
            an.remove(doc["test_ids"][0], self.ws.root)


class ScoreTests(unittest.TestCase):
    def test_identical_text_has_zero_error_and_whitespace_is_normalised(self):
        s = x3_ocr.score(["File  Edit", "Save"], ["File Edit", "  Save "])
        self.assertEqual((s["char_edits"], s["word_edits"]), (0, 0))

    def test_known_edit_distances(self):
        s = x3_ocr.score(["Settings"], ["Setings"])                               # one deleted character
        self.assertEqual((s["char_edits"], s["ref_chars"], s["word_edits"], s["ref_words"]), (1, 8, 1, 1))
        s = x3_ocr.score(["open file"], [])
        self.assertEqual((s["char_edits"], s["word_edits"]), (9, 2))


class VerdictTests(unittest.TestCase):
    """The rule of RQ3, on invented intervals."""

    @staticmethod
    def rows(dark, small, n_apps=8):
        return [{"metric": "cer", "category": c, "n_apps": n_apps, "ci95_lo": lo, "ci95_hi": hi}
                for c, (lo, hi) in (("dark_mode", dark), ("small_font", small))]

    def test_every_outcome(self):
        up, across, down = (0.01, 0.05), (-0.01, 0.05), (-0.05, -0.01)
        self.assertEqual(x3_ocr.h3_verdict(self.rows(up, up)), "supported")
        self.assertEqual(x3_ocr.h3_verdict(self.rows(up, across)), "not shown")
        self.assertEqual(x3_ocr.h3_verdict(self.rows(up, (0.0, 0.0))), "not shown")
        self.assertEqual(x3_ocr.h3_verdict(self.rows(up, down)), "refuted")
        self.assertEqual(x3_ocr.h3_verdict(self.rows(up, up, n_apps=4)), "insufficient data")
        self.assertEqual(x3_ocr.h3_verdict(self.rows(up, up)[:1]), "insufficient data")
        self.assertEqual(x3_ocr.h3_verdict([]), "insufficient data")

    def test_wer_does_not_decide(self):
        rows = self.rows((0.01, 0.05), (0.01, 0.05))
        rows += [dict(r, metric="wer", ci95_lo=-0.5, ci95_hi=-0.1) for r in rows]
        self.assertEqual(x3_ocr.h3_verdict(rows), "supported")


class BackendVerdictTests(unittest.TestCase):
    """The rule of RQ3b, on invented error rates."""

    @staticmethod
    def rows(windows, n_apps=8):
        return [{"id": f"{app}-{n}", "app": f"App {app}", "backend": backend, "cer": cer + 0.001 * app}
                for app in range(n_apps) for n in range(2) for backend, cer in (("tesseract", 0.10), ("windows", windows(app)))]

    def verdict(self, windows, decide=True, **kw):
        (row,) = x3_ocr.backend_verdicts(self.rows(windows, **kw), 1234, 500, decide)   # onnx is not installed: no row
        return row["verdict"]

    def test_every_outcome(self):
        self.assertEqual(self.verdict(lambda app: 0.05), "lower error")
        self.assertEqual(self.verdict(lambda app: 0.20), "higher error")
        self.assertEqual(self.verdict(lambda app: 0.05 if app % 2 else 0.15), "no difference shown")
        self.assertEqual(self.verdict(lambda app: 0.05, n_apps=4), "insufficient data")
        self.assertEqual(self.verdict(lambda app: 0.05, decide=False), "not evaluated on dev")

    def test_percentile_is_a_measured_value(self):
        self.assertEqual(x3_ocr.percentile(list(range(1, 21)), 0.95), 19)
        self.assertEqual((x3_ocr.percentile([7.0], 0.95), x3_ocr.percentile([], 0.95)), (7.0, None))


class ClusterBootstrapMeanTests(unittest.TestCase):
    def test_similar_images_of_one_application_widen_the_interval(self):
        values = [0.0, 0.0, 0.0, 0.1, 0.1, 0.1, 0.2, 0.2, 0.2, 0.3, 0.3, 0.3]
        apps = [i // 3 for i in range(12)]
        mean, lo, hi = stats.cluster_bootstrap_mean_ci(values, apps, reps=2000)
        _, item_lo, item_hi = stats.bootstrap_mean_ci(values, reps=2000)
        self.assertAlmostEqual(mean, 0.15)
        self.assertGreater(hi - lo, item_hi - item_lo)

    def test_edge_cases(self):
        self.assertEqual(stats.cluster_bootstrap_mean_ci([], []), (None, None, None))
        self.assertEqual(stats.cluster_bootstrap_mean_ci([0.1, 0.3], ["a", "a"])[1:], (None, None))
        with self.assertRaises(ValueError):
            stats.cluster_bootstrap_mean_ci([0.1], [])


class X3Tests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(30)
        self.addCleanup(self.ws.close)
        self.out = self.ws.dir / "out"

    def perfect(self, image):
        return ["Menu item", "Option enabled"]

    def noisy(self, image):
        return ["Menu itm", "Option enabld"]

    def test_not_run_without_screenshots(self):
        path, reason = x3_ocr.execute("dev", out_dir=self.out, data_root=self.ws.root, runners={"fake": self.perfect})
        self.assertIsNone(path)
        self.assertIn("no annotated screenshots", reason)
        self.assertFalse((self.out / "x3_ocr.json").exists())                      # nothing is written, nothing is invented

    def test_not_run_for_an_inconsistent_set_and_without_a_backend(self):
        self.ws.add_all()
        path, reason = x3_ocr.execute("dev", out_dir=self.out, data_root=self.ws.root, runners={})
        self.assertIsNone(path)
        self.assertIn("no OCR backend", reason)
        rows = st.read_annotations(self.ws.root)
        rows[0]["category"] = "nonsense"
        st.write_annotations(rows, self.ws.root)
        path, reason = x3_ocr.execute("dev", out_dir=self.out, data_root=self.ws.root, runners={"fake": self.perfect})
        self.assertIsNone(path)
        self.assertIn("inconsistent", reason)

    def test_dev_split_runs_and_is_always_stamped(self):
        self.ws.add_all()
        path, reason = x3_ocr.execute("dev", out_dir=self.out, data_root=self.ws.root, quick=True,
                                      runners={"tesseract_raw": self.noisy, "tesseract": self.perfect})
        self.assertEqual(reason, "")
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["banner"], x3_ocr.BANNER_DEV)
        self.assertTrue(doc["not_for_reporting"])
        self.assertEqual(doc["split"], "dev")
        by = {(r["backend"], r["category"]): r for r in read_table(self.out, "summary")}
        self.assertEqual(by[("tesseract", "all")]["cer_micro"], 0.0)
        self.assertGreater(by[("tesseract_raw", "all")]["cer_micro"], 0.0)
        self.assertEqual(by[("tesseract", "all")]["n_images"], doc["n_images"])
        paired = {(r["metric"], r["category"]): r for r in read_table(self.out, "paired_raw_vs_adaptive")}
        for metric in ("cer", "wer"):
            self.assertGreater(paired[(metric, "all")]["mean_raw_minus_adaptive"], 0.0)
            self.assertEqual(paired[(metric, "all")]["n_apps"], 1)
            self.assertIsNone(paired[(metric, "all")]["ci95_lo"])                  # one application: no interval
        self.assertEqual(doc["h3_verdict"], "not evaluated on dev")
        n_dev = len(st.split_ids(st.read_annotations(self.ws.root), self.ws.cfg)["dev"])
        self.assertEqual(doc["n_images"], n_dev)                                   # only the dev images were read

    def test_test_split_needs_a_valid_freeze_and_the_banner_follows_the_annotation_status(self):
        self.ws.add_all()
        path, reason = x3_ocr.execute("test", out_dir=self.out, data_root=self.ws.root, runners={"fake": self.perfect})
        self.assertIsNone(path)
        self.assertIn("not frozen", reason)
        st.freeze(self.ws.root)
        path, _ = x3_ocr.execute("test", out_dir=self.out, data_root=self.ws.root, quick=True, runners={"fake": self.perfect})
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["banner"], x3_ocr.BANNER_UNCHECKED)                   # single annotator, not yet checked
        self.assertEqual(doc["frozen_test_sha256"], st.read_frozen(self.ws.root)["test_content_sha256"])
        rows = st.read_annotations(self.ws.root)
        for r in rows:
            r.update(status="checked", checker="ann2")
        st.write_annotations(rows, self.ws.root)
        # a status change is not part of the frozen content, so the freeze still holds and the banner disappears
        path, _ = x3_ocr.execute("test", out_dir=self.out, data_root=self.ws.root, quick=True, runners={"fake": self.perfect})
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((doc["banner"], doc["not_for_reporting"]), ("", False))

    def test_the_test_split_gives_a_verdict_and_no_wer_for_text_without_spaces(self):
        for n, src in enumerate(self.ws.sources):
            category = st.PRIMARY_CATEGORIES[n % 2]
            an.add(src, category, "ja" if n % 4 == 0 else "en", f"App {n}", "ann1", ["Menu item", "Option enabled"], self.ws.root,
                   confirm_no_personal_data=True, cap_height_px=8)
        st.freeze(self.ws.root)
        path, _ = x3_ocr.execute("test", out_dir=self.out, data_root=self.ws.root, quick=True,
                                 runners={"tesseract_raw": self.noisy, "tesseract": self.perfect})
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["h3_verdict"], "supported")                           # invented engines: tests the wiring only
        for row in read_table(self.out, "per_image"):
            self.assertEqual(row["wer"] is None, row["lang"] == "ja")

    def test_a_backend_that_raises_is_a_result_not_a_crash(self):
        self.ws.add_all()

        def boom(image):
            raise RuntimeError("engine died")
        path, _ = x3_ocr.execute("dev", out_dir=self.out, data_root=self.ws.root, quick=True, runners={"boom": boom})
        row = next(r for r in read_table(self.out, "summary") if r["category"] == "all")
        self.assertEqual(row["n_errors"], row["n_images"])
        self.assertEqual(row["cer_micro"], 1.0)                                    # nothing read = every character wrong

    def test_shipped_data_folder_is_empty_so_x3_is_not_run(self):
        path, reason = x3_ocr.execute("dev", out_dir=self.out, runners={"fake": self.perfect})
        self.assertIsNone(path)
        self.assertIn("no annotated screenshots", reason)


if __name__ == "__main__":
    unittest.main()
