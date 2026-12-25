"""Sync-folder merge (id + updated time, three-way), conflict copies, failure paths, rolling backups."""
import json
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from core import sync
from core.glossary import Glossary


def e(en, vi, updated="2026-01-01T10:00:00", **kw):
    d = {"en": en, "vi": vi, "src_lang": "en", "context": "global", "created": "2026-01-01T09:00:00", "updated": updated}
    d.update(kw)
    return d


class MergeTests(unittest.TestCase):
    def test_union_of_independent_additions(self):
        r = sync.merge_snapshots({"GL_0001": e("A", "a")}, {"GL_0002": e("B", "b")}, {})
        self.assertEqual(set(r.merged), {"GL_0001", "GL_0002"})
        self.assertEqual(r.added_from_remote, 1)

    def test_remote_edit_applies_when_local_unchanged(self):
        base = {"GL_0001": e("A", "a")}
        remote = {"GL_0001": e("A", "a2", "2026-02-01T10:00:00")}
        r = sync.merge_snapshots(base, remote, base)
        self.assertEqual(r.merged["GL_0001"]["vi"], "a2")
        self.assertEqual(r.updated_from_remote, 1)

    def test_local_edit_is_kept_when_remote_unchanged(self):
        base = {"GL_0001": e("A", "a")}
        local = {"GL_0001": e("A", "mine", "2026-02-01T10:00:00")}
        r = sync.merge_snapshots(local, base, base)
        self.assertEqual(r.merged["GL_0001"]["vi"], "mine")
        self.assertEqual(r.conflicts, [])

    def test_both_edited_newer_wins_and_loser_is_kept_as_conflict(self):
        base = {"GL_0001": e("A", "a")}
        local = {"GL_0001": e("A", "mine", "2026-02-01T10:00:00")}
        remote = {"GL_0001": e("A", "theirs", "2026-03-01T10:00:00")}
        r = sync.merge_snapshots(local, remote, base)
        self.assertEqual(r.merged["GL_0001"]["vi"], "theirs")
        self.assertEqual(r.conflicts[0][1]["vi"], "mine")
        r = sync.merge_snapshots(remote, local, base)           # roles swapped: still deterministic, still nothing lost
        self.assertEqual(r.merged["GL_0001"]["vi"], "theirs")
        self.assertEqual(r.conflicts[0][1]["vi"], "mine")

    def test_deletion_propagates_only_when_the_entry_was_untouched(self):
        base = {"GL_0001": e("A", "a"), "GL_0002": e("B", "b")}
        local = {"GL_0001": e("A", "a"), "GL_0002": e("B", "edited", "2026-02-01T10:00:00")}
        r = sync.merge_snapshots(local, {}, base)               # remote deleted both
        self.assertNotIn("GL_0001", r.merged)
        self.assertIn("GL_0002", r.merged, "an entry edited here must survive a remote delete")
        self.assertEqual(r.deleted_by_remote, 1)

    def test_local_deletion_is_not_resurrected_but_a_remote_edit_wins(self):
        base = {"GL_0001": e("A", "a"), "GL_0002": e("B", "b")}
        remote = {"GL_0001": e("A", "a"), "GL_0002": e("B", "b2", "2026-02-01T10:00:00")}
        r = sync.merge_snapshots({}, remote, base)
        self.assertNotIn("GL_0001", r.merged)
        self.assertEqual(r.merged["GL_0002"]["vi"], "b2")

    def test_same_id_created_on_two_computers_keeps_both(self):
        r = sync.merge_snapshots({"GL_0001": e("Local", "l")}, {"GL_0001": e("Remote", "r")}, {})
        self.assertEqual(len(r.merged), 2)
        self.assertEqual({v["en"] for v in r.merged.values()}, {"Local", "Remote"})
        self.assertEqual(list(r.reassigned), ["GL_0001"])

    def test_inputs_are_not_mutated(self):
        local, remote = {"GL_0001": e("A", "a")}, {"GL_0002": e("B", "b")}
        sync.merge_snapshots(local, remote, {})
        self.assertEqual(list(local), ["GL_0001"])


class SyncOnceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.g = Glossary(self.dir / "glossary.json", kind="glossary")
        self.remote = self.dir / "cloud" / "glossary.json"
        self.base = self.dir / "glossary.sync-base.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_sync_pushes_local_to_an_empty_folder(self):
        self.g.save_translation("Open", "en", "vi", "Mở")
        rep = sync.sync_once(self.g, self.remote, self.base)
        self.assertTrue(rep.changed_remote and not rep.changed_local)
        self.assertEqual(len(json.loads(self.remote.read_text(encoding="utf-8"))), 1)

    def test_changes_from_another_computer_arrive_and_are_pushed_back_merged(self):
        self.g.save_translation("Open", "en", "vi", "Mở")
        sync.sync_once(self.g, self.remote, self.base)
        data = json.loads(self.remote.read_text(encoding="utf-8"))
        data["GL_0002"] = e("Close", "Đóng")
        self.remote.write_text(json.dumps(data), encoding="utf-8")
        self.g.save_translation("Save", "en", "vi", "Lưu")
        rep = sync.sync_once(self.g, self.remote, self.base)
        self.assertEqual(rep.added, 1)
        self.assertEqual({v["en"] for _i, v in self.g.list_entries()}, {"Open", "Close", "Save"})
        self.assertEqual(len(json.loads(self.remote.read_text(encoding="utf-8"))), 3)

    def test_second_sync_without_changes_writes_nothing(self):
        self.g.save_translation("Open", "en", "vi", "Mở")
        sync.sync_once(self.g, self.remote, self.base)
        mtime = self.remote.stat().st_mtime_ns
        rep = sync.sync_once(self.g, self.remote, self.base)
        self.assertFalse(rep.changed_local or rep.changed_remote)
        self.assertEqual(self.remote.stat().st_mtime_ns, mtime)

    def test_conflict_copy_file_is_written(self):
        self.g.save_translation("Open", "en", "vi", "Mở")
        sync.sync_once(self.g, self.remote, self.base)
        self.g.update_entry("GL_0001", vi="Mở (mine)")
        data = json.loads(self.remote.read_text(encoding="utf-8"))
        data["GL_0001"]["vi"] = "Mở (theirs)"
        data["GL_0001"]["updated"] = "2999-01-01T00:00:00"
        self.remote.write_text(json.dumps(data), encoding="utf-8")
        rep = sync.sync_once(self.g, self.remote, self.base, now=lambda: datetime(2026, 5, 6, 7, 8, 9))
        self.assertEqual(rep.conflicts, 1)
        self.assertEqual(rep.conflict_file, "glossary.conflicts-20260506-070809.json")
        kept = json.loads((self.remote.parent / rep.conflict_file).read_text(encoding="utf-8"))
        self.assertEqual(kept["GL_0001"]["vi"], "Mở (mine)")
        self.assertEqual(self.g.get_entry("GL_0001")["vi"], "Mở (theirs)")

    def test_unreadable_remote_is_never_overwritten(self):
        self.remote.parent.mkdir(parents=True)
        self.remote.write_text("{ this is not json", encoding="utf-8")
        self.g.save_translation("Open", "en", "vi", "Mở")
        with self.assertRaises(sync.SyncError):
            sync.sync_once(self.g, self.remote, self.base)
        self.assertEqual(self.remote.read_text(encoding="utf-8"), "{ this is not json")

    def test_non_object_remote_is_refused(self):
        self.remote.parent.mkdir(parents=True)
        self.remote.write_text("[1, 2]", encoding="utf-8")
        with self.assertRaises(sync.SyncError):
            sync.sync_once(self.g, self.remote, self.base)

    def test_failed_local_save_leaves_remote_and_memory_untouched(self):
        self.remote.parent.mkdir(parents=True)
        self.remote.write_text(json.dumps({"GL_0009": e("Far", "xa")}), encoding="utf-8")
        before = self.remote.read_text(encoding="utf-8")
        with mock.patch.object(Glossary, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                sync.sync_once(self.g, self.remote, self.base)
        self.assertEqual(self.remote.read_text(encoding="utf-8"), before)
        self.assertEqual(len(self.g), 0)

    def test_failed_remote_write_keeps_the_local_data(self):
        self.g.save_translation("Open", "en", "vi", "Mở")
        with mock.patch.object(sync.os, "replace", side_effect=OSError("share offline")):
            with self.assertRaises(OSError):
                sync.sync_once(self.g, self.remote, self.base)
        self.assertEqual(len(self.g), 1)
        self.assertFalse(self.remote.exists())

    def test_remote_gets_a_backup_before_it_is_replaced(self):
        self.g.save_translation("Open", "en", "vi", "Mở")
        sync.sync_once(self.g, self.remote, self.base)
        self.g.save_translation("Save", "en", "vi", "Lưu")
        sync.sync_once(self.g, self.remote, self.base)
        self.assertTrue((self.remote.parent / "glossary.json.bak1").exists())

    def test_external_change_detection(self):
        changed, sig = sync.external_change(self.remote, None)
        self.assertTrue(changed)
        self.remote.parent.mkdir(parents=True)
        self.remote.write_text("{}", encoding="utf-8")
        changed, sig2 = sync.external_change(self.remote, sig)
        self.assertTrue(changed)
        self.assertFalse(sync.external_change(self.remote, sig2)[0])
        self.remote.write_text('{"a": 1}', encoding="utf-8")
        self.assertTrue(sync.external_change(self.remote, sig2)[0])


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "glossary.json").write_text('{"a": 1}', encoding="utf-8")
        (self.dir / "study_log.json").write_text("[]", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_due_logic(self):
        now = datetime(2026, 1, 10, 12)
        self.assertTrue(sync.backup_due(None, 24, now))
        self.assertFalse(sync.backup_due(now - timedelta(hours=3), 24, now))
        self.assertTrue(sync.backup_due(now - timedelta(hours=25), 24, now))
        self.assertFalse(sync.backup_due(None, 0, now))

    def test_backup_contains_only_the_given_existing_files_and_never_config(self):
        files = [self.dir / "glossary.json", self.dir / "study_log.json", self.dir / "missing.json"]
        path = sync.make_backup(files, self.dir / "backups", now=datetime(2026, 1, 1, 1, 2, 3))
        self.assertEqual(path.name, "backup-20260101-010203.zip")
        with zipfile.ZipFile(path) as zf:
            self.assertEqual(sorted(zf.namelist()), ["glossary.json", "study_log.json"])
        self.assertEqual(sync.last_backup_time(self.dir / "backups"), datetime(2026, 1, 1, 1, 2, 3))

    def test_old_backups_are_pruned(self):
        folder = self.dir / "backups"
        for day in range(1, 6):
            sync.make_backup([self.dir / "glossary.json"], folder, keep=3, now=datetime(2026, 1, day, 8))
        names = [p.name for p in sync.list_backups(folder)]
        self.assertEqual(names, ["backup-20260103-080000.zip", "backup-20260104-080000.zip", "backup-20260105-080000.zip"])

    def test_nothing_to_back_up_returns_none(self):
        self.assertIsNone(sync.make_backup([self.dir / "nope.json"], self.dir / "b"))

    def test_restore_keeps_what_it_replaces_and_refuses_path_traversal(self):
        path = sync.make_backup([self.dir / "glossary.json"], self.dir / "backups")
        (self.dir / "glossary.json").write_text('{"changed": true}', encoding="utf-8")
        restored = sync.restore_backup(path, self.dir)
        self.assertEqual(restored, ["glossary.json"])
        self.assertEqual(json.loads((self.dir / "glossary.json").read_text(encoding="utf-8")), {"a": 1})
        self.assertEqual(json.loads((self.dir / "glossary.json.before-restore").read_text(encoding="utf-8")), {"changed": True})
        evil = self.dir / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../outside.txt", "x")
            zf.writestr("sub/inner.txt", "x")
        self.assertEqual(sync.restore_backup(evil, self.dir), [])
        self.assertFalse((self.dir.parent / "outside.txt").exists())

    def test_failed_zip_leaves_no_partial_archive(self):
        with mock.patch.object(sync.zipfile.ZipFile, "write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                sync.make_backup([self.dir / "glossary.json"], self.dir / "backups")
        self.assertEqual(sync.list_backups(self.dir / "backups"), [])
        self.assertEqual([p for p in (self.dir / "backups").iterdir() if p.suffix == ".tmp"], [])


class NothingIsLostTests(unittest.TestCase):
    """A side that cannot be seen is not a side where everything was deleted."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.cloud = self.dir / "cloud"
        self.cloud.mkdir()
        self.remote = self.cloud / "glossary.json"
        self.g = Glossary(self.dir / "glossary.json", kind="glossary")
        for word in ("Open", "Close", "Save"):
            self.g.save_translation(word, "en", "vi", "vi " + word)
        self.watcher = sync.SyncWatcher()

    def run_sync(self, folder=None):
        return self.watcher.run(self.g, folder or self.cloud, self.dir)

    def words(self, glossary=None):
        return {entry["en"] for _id, entry in (glossary or self.g).list_entries()}

    def test_an_unavailable_folder_deletes_nothing_and_syncs_when_it_is_back(self):
        self.run_sync()
        self.cloud.rename(self.dir / "unplugged")
        for _ in range(2):                                                          # it is tried again although nothing changed
            with self.assertRaises(sync.SyncError):
                self.run_sync()
        self.assertEqual(len(self.g), 3)
        self.g.save_translation("Offline", "en", "vi", "x")
        (self.dir / "unplugged").rename(self.cloud)
        self.run_sync()
        self.assertEqual(self.words(Glossary(self.remote)), {"Open", "Close", "Save", "Offline"})

    def test_a_folder_that_was_never_there_is_not_created(self):
        with self.assertRaises(sync.SyncError):
            self.run_sync(self.dir / "not mounted yet")
        self.assertFalse((self.dir / "not mounted yet").exists())

    def test_a_missing_or_emptied_remote_file_is_written_again(self):
        self.run_sync()
        for break_it in (self.remote.unlink, lambda: self.remote.write_text("{}", encoding="utf-8")):
            break_it()
            self.run_sync()
            self.assertEqual((len(self.g), len(Glossary(self.remote))), (3, 3))

    def test_a_lost_local_file_does_not_empty_the_remote_one(self):
        self.run_sync()
        self.g.path.unlink()
        self.g = Glossary(self.g.path, kind="glossary")
        self.run_sync()
        self.assertEqual((len(self.g), len(Glossary(self.remote))), (3, 3))

    def test_a_single_deletion_still_reaches_the_other_side(self):
        self.run_sync()
        self.g.delete_entry("GL_0002")
        self.run_sync()
        self.assertEqual(self.words(Glossary(self.remote)), {"Open", "Save"})

    def test_choosing_another_folder_does_not_delete_what_that_folder_never_had(self):
        self.run_sync()
        other = self.dir / "other"
        other.mkdir()
        Glossary(other / "glossary.json").save_translation("Print", "en", "vi", "In")
        self.run_sync(other)
        self.assertEqual(self.words(), {"Open", "Close", "Save", "Print"})

    def test_an_entry_saved_during_the_merge_is_kept(self):
        Glossary(self.remote).save_translation("Print", "en", "vi", "In")
        merge, saved = sync.merge_snapshots, []

        def slow_merge(*args):
            result = merge(*args)
            if not saved:
                saved.append(self.g.save_translation("Meanwhile", "en", "vi", "x"))
            return result
        with mock.patch.object(sync, "merge_snapshots", slow_merge):
            self.run_sync()
        self.assertEqual(self.words(), {"Open", "Close", "Save", "Print", "Meanwhile"})
        self.assertEqual(self.words(Glossary(self.remote)), self.words())

    def test_an_edit_made_after_the_merge_is_synced_next_time(self):
        write, saved = sync._atomic_write_json, []

        def slow_write(path, *args, **kwargs):
            write(path, *args, **kwargs)
            if not saved:
                saved.append(self.g.save_translation("Meanwhile", "en", "vi", "x"))
        with mock.patch.object(sync, "_atomic_write_json", slow_write):
            self.run_sync()
        self.assertNotIn("Meanwhile", self.words(Glossary(self.remote)))
        self.assertIsNotNone(self.run_sync())
        self.assertIn("Meanwhile", self.words(Glossary(self.remote)))
        self.assertIsNone(self.run_sync())                                          # and then there is nothing left to do

    def test_endless_editing_gives_up_without_changing_anything(self):
        Glossary(self.remote).save_translation("Print", "en", "vi", "In")
        with mock.patch.object(Glossary, "restore", return_value=False):
            with self.assertRaises(sync.SyncError):
                self.run_sync()
        self.assertEqual(self.words(Glossary(self.remote)), {"Print"})


if __name__ == "__main__":
    unittest.main()
