"""P0.5 - restore_backup must refuse zip bombs and oversized archives before writing anything."""
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from core import sync


class RestoreLimitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _zip(self, name, members, compression=zipfile.ZIP_DEFLATED):
        path = self.dir / name
        with zipfile.ZipFile(path, "w", compression) as zf:
            for n, data in members:
                zf.writestr(n, data)
        return path

    def test_too_many_members(self):
        path = self._zip("many.zip", [(f"f{i}.json", "{}") for i in range(sync.MAX_RESTORE_MEMBERS + 1)])
        with self.assertRaises(sync.SyncError):
            sync.restore_backup(path, self.dir)

    def test_highly_compressed_member_is_refused(self):
        path = self._zip("bomb.zip", [("glossary.json", b"0" * 5_000_000)])     # ~5 MB of zeros -> ratio > 1000
        target = self.dir / "dest"
        target.mkdir()
        with self.assertRaises(sync.SyncError) as ctx:
            sync.restore_backup(path, target)
        self.assertIn("compression ratio", str(ctx.exception))
        self.assertEqual(list(target.iterdir()), [])                           # nothing written

    def test_member_over_size_limit(self):
        path = self._zip("big.zip", [("glossary.json", b"x" * 2048)], compression=zipfile.ZIP_STORED)
        with mock.patch.object(sync, "MAX_RESTORE_MEMBER_BYTES", 1024):
            with self.assertRaises(sync.SyncError):
                sync.restore_backup(path, self.dir)

    def test_total_size_limit(self):
        path = self._zip("tot.zip", [("a.json", b"x" * 600), ("b.json", b"y" * 600)], compression=zipfile.ZIP_STORED)
        with mock.patch.object(sync, "MAX_RESTORE_TOTAL_BYTES", 1000):
            with self.assertRaises(sync.SyncError):
                sync.restore_backup(path, self.dir)

    def test_validation_happens_before_any_write(self):
        """A bad second member must not leave the first one half-restored."""
        path = self._zip("mixed.zip", [("glossary.json", b'{"ok": 1}'), ("history.json", b"x" * 2048)],
                         compression=zipfile.ZIP_STORED)
        dest = self.dir / "d"
        dest.mkdir()
        with mock.patch.object(sync, "MAX_RESTORE_MEMBER_BYTES", 1024):
            with self.assertRaises(sync.SyncError):
                sync.restore_backup(path, dest)
        self.assertFalse((dest / "glossary.json").exists())

    def test_header_that_lies_about_size_is_caught_while_reading(self):
        path = self._zip("lie.zip", [("glossary.json", b"z" * 4096)], compression=zipfile.ZIP_STORED)
        real_open = zipfile.ZipFile.open

        class _Info:       # same member, but the header claims 10 bytes
            filename = "glossary.json"
            file_size = 10
            compress_size = 10

            def is_dir(self):
                return False
        # Reading is capped by `limit`, independent of the header, so 4096 real bytes exceed a 100-byte cap.
        with zipfile.ZipFile(path) as zf:
            real = zf.infolist()[0]
            fake = _Info()
            with mock.patch.object(zipfile.ZipFile, "open", lambda self_, info, *a, **k: real_open(self_, real)):
                with self.assertRaises(sync.SyncError):
                    sync._read_member_capped(zf, fake, 100)

    def test_not_a_zip(self):
        bad = self.dir / "bad.zip"
        bad.write_bytes(b"not a zip at all")
        with self.assertRaises(sync.SyncError):
            sync.restore_backup(bad, self.dir)

    def test_normal_backup_still_restores(self):
        (self.dir / "glossary.json").write_text('{"a": 1}', encoding="utf-8")
        path = sync.make_backup([self.dir / "glossary.json"], self.dir / "backups")
        (self.dir / "glossary.json").write_text("{}", encoding="utf-8")
        self.assertEqual(sync.restore_backup(path, self.dir), ["glossary.json"])


if __name__ == "__main__":
    unittest.main()
