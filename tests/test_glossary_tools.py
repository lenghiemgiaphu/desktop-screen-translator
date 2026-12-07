"""Duplicate finder / merger, bulk edit, find & replace, import preview + commit (with injected failures)."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import glossary_tools as gt
from core.glossary import Glossary


def sample():
    return {
        "GL_0001": {"en": "Branch", "vi": "Nhánh", "context": "ide", "src_lang": "en", "created": "2026-01-02T10:00:00",
                    "updated": "2026-01-02T10:00:00", "uses": 2, "tags": ["git"], "note": "a"},
        "GL_0002": {"en": "branch", "vi": "Nhánh mã nguồn", "context": "ide", "src_lang": "en",
                    "created": "2026-01-01T10:00:00", "updated": "2026-01-01T10:00:00", "uses": 3, "starred": True,
                    "pinyin": "", "note": "b", "tags": ["vcs", "git"]},
        "GL_0003": {"en": "Branch", "vi": "Chi nhánh", "context": "office", "src_lang": "en"},
        "GL_0004": {"en": "Save", "vi": "Lưu", "context": "global", "src_lang": "en"},
        "GL_0005": {"en": "save", "vi": "Lưu", "src_lang": "en"},
    }


class DuplicateTests(unittest.TestCase):
    def test_same_text_and_context_groups_but_other_context_does_not(self):
        groups = gt.find_duplicates(sample())
        ids = [set(g.entry_ids) for g in groups]
        self.assertIn({"GL_0001", "GL_0002"}, ids)
        self.assertIn({"GL_0004", "GL_0005"}, ids)
        self.assertFalse(any("GL_0003" in g for g in ids), "Branch / Office is a different entry")

    def test_conflicts_only_when_translations_differ(self):
        by_key = {g.key: g for g in gt.find_duplicates(sample())}
        self.assertTrue(by_key["branch"].has_conflict)
        self.assertEqual({e for e, _t in by_key["branch"].conflicts["vi"]}, {"GL_0001", "GL_0002"})
        self.assertFalse(by_key["save"].has_conflict)
        self.assertEqual(gt.find_duplicates(sample())[0].key, "branch", "conflicts are listed first")

    def test_merge_group_unites_metadata_and_honours_the_choice(self):
        before = sample()
        out = gt.merge_group(before, "GL_0001", ["GL_0002"], {"vi": "GL_0002"})
        self.assertNotIn("GL_0002", out)
        kept = out["GL_0001"]
        self.assertEqual(kept["vi"], "Nhánh mã nguồn")
        self.assertEqual(kept["tags"], ["git", "vcs"])
        self.assertEqual((kept["uses"], kept["starred"], kept["created"]), (5, True, "2026-01-01T10:00:00"))
        self.assertEqual(kept["note"], "a | b")
        self.assertIn("GL_0002", before, "input snapshot must not be mutated")

    def test_merge_group_default_keeps_the_kept_entrys_text(self):
        self.assertEqual(gt.merge_group(sample(), "GL_0001", ["GL_0002"])["GL_0001"]["vi"], "Nhánh")
        with self.assertRaises(KeyError):
            gt.merge_group(sample(), "nope", [])

    def test_merge_adds_languages_only_the_other_entry_had(self):
        snap = {"A": {"en": "Run", "vi": "Chạy"}, "B": {"en": "run", "fr": "Courir"}}
        self.assertEqual(gt.merge_group(snap, "A", ["B"])["A"]["fr"], "Courir")


class BulkEditTests(unittest.TestCase):
    def test_set_context_tags_and_star(self):
        out, n = gt.apply_bulk(sample(), ["GL_0001", "GL_0004", "missing"], context=["ide", "browser"],
                               add_tags=["x", "git"], remove_tags=["VCS"], starred=True)
        self.assertEqual(n, 2)
        self.assertEqual(out["GL_0004"]["context"], ["ide", "browser"])
        self.assertEqual(out["GL_0001"]["tags"], ["git", "x"])
        self.assertTrue(out["GL_0004"]["starred"])
        self.assertEqual(out["GL_0003"], sample()["GL_0003"])

    def test_global_context_and_removing_all_tags(self):
        out, _ = gt.apply_bulk(sample(), ["GL_0001"], context="global", remove_tags=["git"])
        self.assertEqual(out["GL_0001"]["context"], "global")
        self.assertNotIn("tags", out["GL_0001"])

    def test_no_op_counts_zero_and_keeps_timestamps(self):
        out, n = gt.apply_bulk(sample(), ["GL_0001"], context="ide")
        self.assertEqual(n, 0)
        self.assertEqual(out["GL_0001"]["updated"], "2026-01-02T10:00:00")


class FindReplaceTests(unittest.TestCase):
    def test_preview_then_apply(self):
        changes = gt.find_replace(sample(), "nhánh", "chi nhánh", langs=["vi"])
        self.assertEqual({c.entry_id for c in changes}, {"GL_0001", "GL_0002", "GL_0003"})
        out = gt.apply_changes(sample(), [c for c in changes if c.entry_id == "GL_0001"])
        self.assertEqual(out["GL_0001"]["vi"], "chi nhánh")
        self.assertEqual(out["GL_0002"]["vi"], "Nhánh mã nguồn")

    def test_case_whole_word_and_regex(self):
        snap = {"A": {"en": "Save as", "vi": "Lưu thành"}, "B": {"en": "Saved", "vi": "Đã lưu"}}
        self.assertEqual(len(gt.find_replace(snap, "save", "X", langs=["en"], whole_word=True)), 1)
        self.assertEqual(len(gt.find_replace(snap, "save", "X", langs=["en"], case_sensitive=True)), 0)
        ch = gt.find_replace(snap, r"(\w+) as", r"\1 to", langs=["en"], use_regex=True)
        self.assertEqual(ch[0].new, "Save to")

    def test_bad_pattern_and_empty_result_are_safe(self):
        with self.assertRaises(ValueError):
            gt.find_replace(sample(), "(", "x", use_regex=True)
        with self.assertRaises(ValueError):
            gt.find_replace(sample(), "", "x")
        self.assertEqual(gt.find_replace({"A": {"en": "x", "vi": "y"}}, "x", ""), [], "never empties a field")

    def test_scope_by_ids(self):
        self.assertEqual({c.entry_id for c in gt.find_replace(sample(), "lưu", "L", ids=["GL_0004"])}, {"GL_0004"})

    def test_stale_changes_are_not_applied(self):
        changes = gt.find_replace(sample(), "Lưu", "Cất", langs=["vi"])
        snap = sample()
        snap["GL_0004"]["vi"] = "Changed meanwhile"
        out = gt.apply_changes(snap, changes)
        self.assertEqual(out["GL_0004"]["vi"], "Changed meanwhile")


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.g = Glossary(self.dir / "glossary.json", kind="glossary")
        self.g.save_translation("Settings", "en", "vi", "Cài đặt")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text, enc="utf-8"):
        p = self.dir / name
        p.write_bytes(text.encode(enc))
        return p

    def test_csv_with_header_semicolons_and_bom(self):
        p = self.write("a.csv", "\ufeffFront;Back;Tags;Context_Tag\nOpen;Mở;ui nav;ide\nSettings;Thiết lập;;\n")
        rows = gt.preview(self.g, gt.parse_file(p, ("en", "vi")))
        self.assertEqual([r.status for r in rows], ["new", "conflict"])
        self.assertEqual(rows[0].tags, ["ui", "nav"])
        self.assertEqual(rows[1].existing_translation, "Cài đặt")

    def test_headerless_csv_and_tsv(self):
        rows = gt.parse_file(self.write("b.csv", "Open,Mở\nClose,Đóng\n"), ("en", "vi"))
        self.assertEqual([(r.source, r.target) for r in rows], [("Open", "Mở"), ("Close", "Đóng")])
        rows = gt.parse_file(self.write("c.tsv", "Open\tMở\nClose\tĐóng\n"), ("en", "vi"))
        self.assertEqual(len(rows), 2)

    def test_anki_plain_text_export(self):
        text = "#separator:tab\n#html:true\n#tags column:3\n<b>Open</b>\tM&nbsp;ở\tui verbs\nClose\tĐóng\t\n"
        rows = gt.parse_file(self.write("anki.txt", text), ("en", "vi"))
        self.assertEqual((rows[0].source, rows[0].target, rows[0].tags), ("Open", "M ở", ["ui", "verbs"]))
        self.assertEqual(len(rows), 2)

    def test_xlsx(self):
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("openpyxl missing")
        wb = Workbook()
        ws = wb.active
        ws.append(["Front", "Back", "Source_Lang", "Target_Lang"])
        ws.append(["你好", "Xin chào", "zh", "vi"])
        p = self.dir / "t.xlsx"
        wb.save(p)
        rows = gt.parse_file(p)
        self.assertEqual((rows[0].source, rows[0].source_lang, rows[0].target), ("你好", "zh", "Xin chào"))

    def test_tmx_and_tbx(self):
        tmx = ('<?xml version="1.0"?><tmx version="1.4"><body><tu><tuv xml:lang="en"><seg>Open</seg></tuv>'
               '<tuv xml:lang="vi"><seg>Mở</seg></tuv><tuv xml:lang="fr"><seg>Ouvrir</seg></tuv></tu></body></tmx>')
        rows = gt.parse_file(self.write("m.tmx", tmx))
        self.assertEqual([(r.target_lang, r.target) for r in rows], [("vi", "Mở"), ("fr", "Ouvrir")])
        tbx = ('<martif><text><body><termEntry><langSet xml:lang="en"><tig><term>Open</term></tig></langSet>'
               '<langSet xml:lang="vi"><tig><term>Mở</term></tig></langSet></termEntry></body></text></martif>')
        self.assertEqual(gt.parse_file(self.write("m.tbx", tbx))[0].target, "Mở")

    def test_xml_with_entities_is_refused(self):
        bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><tmx><body/></tmx>'
        with self.assertRaises(ValueError):
            gt.parse_file(self.write("bomb.tmx", bomb))
        with self.assertRaises(ValueError):
            gt.parse_file(self.write("broken.tmx", "<tmx><body>"))

    def test_json_row_list_and_app_format(self):
        p = self.write("r.json", json.dumps([{"front": "Open", "back": "Mở", "source_lang": "en", "target_lang": "vi"}]))
        self.assertEqual(gt.parse_file(p)[0].target, "Mở")
        p = self.write("d.json", json.dumps({"UI_1": {"en": "Close", "vi": "Đóng", "context": "ide"}}))
        row = gt.parse_file(p)[0]
        self.assertEqual((row.source, row.target, row.context), ("Close", "Đóng", "ide"))

    def test_missing_and_oversized_files(self):
        with self.assertRaises(FileNotFoundError):
            gt.parse_file(self.dir / "nope.csv")
        with mock.patch.object(gt, "MAX_IMPORT_BYTES", 5):
            with self.assertRaises(ValueError):
                gt.parse_file(self.write("big.csv", "Front,Back\nabcdef,ghijkl\n"))

    def test_preview_classifies_without_writing(self):
        rows = [gt.ImportRow(1, "en", "Open", "vi", "Mở"), gt.ImportRow(2, "en", "open", "vi", "Mở"),
                gt.ImportRow(3, "en", "Settings", "vi", "Cài đặt"), gt.ImportRow(4, "en", "Settings", "vi", "Khác"),
                gt.ImportRow(5, "en", "", "vi", "x"), gt.ImportRow(6, "en", "A", "en", "B"),
                gt.ImportRow(7, "e!", "A", "vi", "B"), gt.ImportRow(8, "en", "Settings", "vi", "Khác", context="ide")]
        before = (self.dir / "glossary.json").read_bytes()
        out = gt.preview(self.g, rows)
        self.assertEqual([r.status for r in out], ["new", "duplicate", "duplicate", "conflict", "invalid", "invalid",
                                                    "invalid", "new"])
        self.assertEqual((self.dir / "glossary.json").read_bytes(), before)

    def test_commit_adds_new_rows_with_tags_and_skips_the_rest(self):
        rows = gt.preview(self.g, [gt.ImportRow(1, "en", "Open", "vi", "Mở", tags=["ui"], note="n"),
                                   gt.ImportRow(2, "en", "Settings", "vi", "Khác"),
                                   gt.ImportRow(3, "en", "", "vi", "x")])
        report = gt.commit(self.g, rows)
        self.assertEqual((report.added, report.skipped, len(report.errors)), (1, 1, 1))
        entry = next(e for _i, e in self.g.list_entries() if e.get("en") == "Open")
        self.assertEqual((entry["tags"], entry["note"], entry["origin"]), (["ui"], "n", "import"))
        self.assertEqual(self.g.lookup("Settings", "vi").translated, "Cài đặt")

    def test_commit_overwrites_only_chosen_conflicts(self):
        rows = gt.preview(self.g, [gt.ImportRow(5, "en", "Settings", "vi", "Thiết lập")])
        gt.commit(self.g, rows)
        self.assertEqual(self.g.lookup("Settings", "vi").translated, "Cài đặt")
        report = gt.commit(self.g, rows, overwrite_conflicts=[5])
        self.assertEqual(report.overwritten, 1)
        self.assertEqual(self.g.lookup("Settings", "vi").translated, "Thiết lập")

    def test_a_failing_save_rolls_back_everything_and_reports(self):
        rows = gt.preview(self.g, [gt.ImportRow(1, "en", "Open", "vi", "Mở"), gt.ImportRow(2, "en", "Close", "vi", "Đóng")])
        before = self.g.snapshot()
        with mock.patch.object(Glossary, "save", side_effect=OSError("disk full")):
            report = gt.commit(self.g, rows)
        self.assertEqual(report.added, 0)
        self.assertIn("disk full", report.errors[0])
        self.assertEqual(self.g.snapshot(), before)

    def test_round_trip_through_the_apps_own_csv(self):
        from core.exporter import export_glossary_csv
        out = self.dir / "out.csv"
        export_glossary_csv(self.g, out)
        other = Glossary(self.dir / "other.json", kind="glossary")
        rows = gt.preview(other, gt.parse_file(out))
        report = gt.commit(other, rows)
        self.assertEqual(report.added, 1)
        self.assertEqual(other.lookup("Settings", "vi").translated, "Cài đặt")


if __name__ == "__main__":
    unittest.main()


class FakeGenanki:
    """Records what would be written (genanki itself is an optional dependency)."""

    class Model:
        def __init__(self, mid, name, fields, templates):
            self.id, self.name, self.fields, self.templates = mid, name, fields, templates

    class Deck:
        def __init__(self, did, name):
            self.id, self.name, self.notes = did, name, []

        def add_note(self, note):
            self.notes.append(note)

    class Note:
        def __init__(self, model, fields, tags, guid=None):
            self.model, self.fields, self.tags, self.guid = model, fields, tags, guid

    class Package:
        last = None

        def __init__(self, deck):
            self.deck = deck
            FakeGenanki.Package.last = self

        def write_to_file(self, path):
            Path(path).write_bytes(b"PK-fake")


class ExportExtraTests(unittest.TestCase):
    def setUp(self):
        from core import exporter_extra as ex
        self.ex = ex
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.g = Glossary(self.dir / "g.json", kind="glossary")
        self.g.save_translation("Branch", "en", "vi", "Nhánh", context="ide", pinyin="")
        self.g.save_translation("设置", "zh", "en", "Settings", pinyin="shèzhì")
        eid = next(i for i, e in self.g.list_entries() if e.get("en") == "Branch")
        self.g.update_entry(eid, tags=["git", "dev ops"], note="n", starred=True, due="2026-02-01", interval=6,
                            ease=2.5, reps=2, lapses=1)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_json_round_trip_keeps_every_field(self):
        path = self.dir / "backup.json"
        self.assertEqual(self.ex.export_full_json(self.g.snapshot(), path, "3.0.0"), 2)
        self.assertEqual(self.ex.load_full_json(path), self.g.snapshot())
        other = Glossary(self.dir / "other.json", kind="glossary")
        added, updated = self.ex.restore_full_json(other, path)
        self.assertEqual((added, updated), (2, 0))
        self.assertEqual(other.snapshot(), self.g.snapshot())
        branch = next(e for _i, e in other.list_entries() if e.get("en") == "Branch")
        self.assertEqual((branch["tags"], branch["interval"], branch["lapses"], branch["starred"]),
                         (["git", "dev ops"], 6, 1, True))

    def test_merge_keeps_local_entries_and_replace_swaps_everything(self):
        path = self.dir / "backup.json"
        self.ex.export_full_json(self.g.snapshot(), path)
        other = Glossary(self.dir / "other.json", kind="glossary")
        other.save_translation("Extra", "en", "vi", "Thêm")
        self.ex.restore_full_json(other, path, "merge")
        self.assertEqual(len(other), 3)
        self.ex.restore_full_json(other, path, "replace")
        self.assertEqual(len(other), 2)

    def test_plain_snapshot_files_and_bad_files(self):
        plain = self.dir / "plain.json"
        plain.write_text(json.dumps(self.g.snapshot()), encoding="utf-8")
        self.assertEqual(len(self.ex.load_full_json(plain)), 2)
        for text in ("{ broken", "[1, 2]", json.dumps({"format": self.ex.BACKUP_FORMAT, "version": 99, "entries": {}}),
                     json.dumps({"a": 5})):
            bad = self.dir / "bad.json"
            bad.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError, msg=text):
                self.ex.load_full_json(bad)

    def test_failed_write_leaves_the_old_backup_intact(self):
        path = self.dir / "backup.json"
        self.ex.export_full_json(self.g.snapshot(), path)
        before = path.read_bytes()
        with mock.patch.object(self.ex.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.ex.export_full_json({}, path)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual([p for p in self.dir.iterdir() if p.suffix == ".tmp"], [])

    def test_apkg_notes_carry_tags_and_pinyin(self):
        notes = {n["front"]: n for n in self.ex.apkg_notes(self.g.list_entries())}
        self.assertEqual(notes["Branch"]["tags"], ["git", "dev_ops", "ide"])
        self.assertEqual((notes["设置"]["back"], notes["设置"]["pinyin"]), ("Settings", "shèzhì"))

    def test_apkg_export_with_a_fake_genanki(self):
        out = self.dir / "deck.apkg"
        n = self.ex.export_apkg(self.g.list_entries(), out, "My deck", genanki_module=FakeGenanki)
        self.assertEqual(n, 2)
        deck = FakeGenanki.Package.last.deck
        self.assertEqual((deck.name, len(deck.notes)), ("My deck", 2))
        self.assertEqual(deck.id, self.ex.export_apkg.__globals__["_stable_id"]("cut-deck:My deck"), "deck id is stable")
        self.assertTrue(out.exists())

    def test_apkg_without_genanki_is_a_clear_error(self):
        import sys
        with mock.patch.dict(sys.modules, {"genanki": None}):
            with self.assertRaises(RuntimeError) as ctx:
                self.ex.export_apkg(self.g.list_entries(), self.dir / "x.apkg")
        self.assertIn("genanki", str(ctx.exception))
