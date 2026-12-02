"""Crash detection via the session lock file (``core/session_guard.py``)."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from core.session_guard import SessionGuard, pid_alive


def _dead_pid() -> int:
    """A pid that certainly is not running."""
    pid = 4_000_000
    while pid_alive(pid):
        pid += 1
    return pid


class SessionGuardTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.lock = Path(self.dir.name) / "session.lock"

    def tearDown(self):
        self.dir.cleanup()

    def test_first_run_is_reported_clean(self):
        self.assertIs(SessionGuard(self.lock).begin(), True)
        self.assertTrue(self.lock.exists())

    def test_clean_exit_removes_the_lock(self):
        guard = SessionGuard(self.lock)
        guard.begin()
        guard.end()
        self.assertFalse(self.lock.exists())
        self.assertIs(SessionGuard(self.lock).begin(), True)

    def test_leftover_lock_of_a_dead_process_means_crash(self):
        self.lock.write_text(json.dumps({"pid": _dead_pid()}), encoding="utf-8")
        self.assertIs(SessionGuard(self.lock).begin(), False)

    def test_lock_of_a_live_process_is_unknown_not_a_crash(self):
        # e.g. the previous instance is still shutting down after "replace existing instance"
        parent = os.getppid() if os.getppid() > 1 else os.getpid() + 0
        other = parent if parent != os.getpid() else 1
        if not pid_alive(other) or other == os.getpid():
            self.skipTest("no second live process available")
        self.lock.write_text(json.dumps({"pid": other}), encoding="utf-8")
        self.assertIsNone(SessionGuard(self.lock).begin())

    def test_garbage_lock_is_unknown(self):
        self.lock.write_text("not json", encoding="utf-8")
        self.assertIsNone(SessionGuard(self.lock).begin())

    def test_end_does_not_remove_a_newer_instances_lock(self):
        old = SessionGuard(self.lock)
        old.begin()
        self.lock.write_text(json.dumps({"pid": os.getpid() + 1}), encoding="utf-8")   # new instance took over
        old.end()
        self.assertTrue(self.lock.exists())

    def test_unwritable_location_never_raises(self):
        guard = SessionGuard(Path(self.dir.name) / "missing-dir" / "session.lock")
        self.assertIsNone(guard.begin())
        guard.end()


if __name__ == "__main__":
    unittest.main()
