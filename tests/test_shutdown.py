"""P0.4 - Ctrl+C / exceptions must never escape the native event filter (fake filter, no Qt needed)."""
import logging
import signal
import threading
import unittest

from core import shutdown


class GuardNativeFilterTests(unittest.TestCase):
    def test_normal_result_passes_through(self):
        guarded = shutdown.guard_native_filter(lambda t, m: (True, 7))
        self.assertEqual(guarded(b"windows_generic_MSG", 1), (True, 7))

    def test_keyboard_interrupt_becomes_a_quit_request(self):
        calls = []

        def raising(t, m):
            raise KeyboardInterrupt
        guarded = shutdown.guard_native_filter(raising, on_interrupt=lambda: calls.append("quit"))
        self.assertEqual(guarded("x", 0), (False, 0))          # event not consumed, nothing raised
        self.assertEqual(calls, ["quit"])

    def test_ordinary_exception_is_swallowed_and_logged_once(self):
        def raising(t, m):
            raise RuntimeError("bug")
        logger = logging.getLogger("test.shutdown")
        with self.assertLogs(logger, level="ERROR") as cm:
            guarded = shutdown.guard_native_filter(raising, logger=logger)
            for _ in range(50):
                self.assertEqual(guarded("x", 0), (False, 0))
        self.assertEqual(len(cm.records), 1)                    # not 50: no log flooding at message rate

    def test_failing_quit_callback_does_not_escape(self):
        def raising(t, m):
            raise KeyboardInterrupt

        def bad_quit():
            raise RuntimeError("quit failed")
        guarded = shutdown.guard_native_filter(raising, on_interrupt=bad_quit, logger=logging.getLogger("test.shutdown2"))
        with self.assertLogs("test.shutdown2", level="ERROR"):
            self.assertEqual(guarded("x", 0), (False, 0))

    def test_systemexit_is_not_swallowed(self):
        def raising(t, m):
            raise SystemExit(0)
        with self.assertRaises(SystemExit):
            shutdown.guard_native_filter(raising)("x", 0)


class SigintHandlerTests(unittest.TestCase):
    def test_handler_calls_quit_and_restores(self):
        calls = []
        previous = shutdown.install_sigint_handler(lambda: calls.append(1))
        try:
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
            self.assertEqual(calls, [1])
        finally:
            signal.signal(signal.SIGINT, previous)

    def test_not_main_thread_is_a_noop(self):
        result = []
        t = threading.Thread(target=lambda: result.append(shutdown.install_sigint_handler(lambda: None)))
        t.start()
        t.join()
        self.assertEqual(result, [None])


class LeaveTests(unittest.TestCase):
    def test_the_process_is_ended_only_while_a_job_is_running(self):
        ended = []
        shutdown.leave(0, busy=False, end_process=ended.append)
        self.assertEqual(ended, [])
        shutdown.leave(3, busy=True, end_process=ended.append)
        self.assertEqual(ended, [3])


if __name__ == "__main__":
    unittest.main()
