"""Clean shutdown helpers (Qt-free, so they are unit-testable without a display).

Why this exists: the owner's app.log showed ``KeyboardInterrupt`` raised *inside* the native event filter
(logged CRITICAL three times). Python only runs signal handlers between bytecodes of the main thread; while
Qt's C++ event loop runs, Ctrl+C is delivered late, and then surfaces inside whatever Python callback Qt happens
to be calling - here the native filter. An exception that escapes a Qt virtual method is fatal or lost, so:

* ``guard_native_filter`` makes a filter exception-safe: it never raises into Qt and turns a KeyboardInterrupt into
  a quit request;
* ``install_sigint_handler`` installs a SIGINT handler that asks the application to quit, plus (in main.py) a small
  timer so the interpreter regains control every ~200 ms and the handler actually runs;
* ``leave`` ends the process when a job is still waiting for the network or for OCR.
"""
from __future__ import annotations

import logging
import os
import signal
import sys
from typing import Any, Callable, Optional, Tuple, Union

log = logging.getLogger(__name__)

FilterResult = Tuple[bool, int]
NOT_HANDLED: FilterResult = (False, 0)


def guard_native_filter(handler: Callable[..., FilterResult],
                        on_interrupt: Optional[Callable[[], None]] = None,
                        logger: Optional[logging.Logger] = None) -> Callable[..., FilterResult]:
    """Wrap ``handler(event_type, message)`` so that it can never raise into Qt.

    * ``KeyboardInterrupt`` -> ``on_interrupt()`` (ask the app to quit), event not consumed;
    * any other ``Exception`` -> logged (once per exception type, to avoid flooding at message rate), event not consumed.
    """
    lg = logger or log
    seen: set = set()

    def guarded(event_type, message) -> FilterResult:
        try:
            return handler(event_type, message)
        except KeyboardInterrupt:
            lg.info("interrupt received inside the native event filter; quitting")
            if on_interrupt is not None:
                try:
                    on_interrupt()
                except Exception:  # noqa: BLE001 - a failing quit callback must not escape either
                    lg.exception("quit callback failed")
            return NOT_HANDLED
        except Exception as exc:  # noqa: BLE001 - the whole point: never raise into Qt
            key = type(exc).__name__
            if key not in seen:
                seen.add(key)
                lg.exception("native event filter failed (%s); further identical errors are not logged", key)
            return NOT_HANDLED

    return guarded


def install_sigint_handler(quit_callback: Callable[[], None]) -> Optional[Union[Callable[..., Any], int]]:
    """Install a SIGINT handler that calls ``quit_callback``. Returns the previous handler as ``signal.signal`` reports it (a callable, or the
    SIG_DFL / SIG_IGN constants), or None if unavailable.

    ``signal.signal`` only works in the main thread; elsewhere (or on exotic platforms) this is a no-op.
    """
    def _handler(signum, frame):  # noqa: ARG001
        try:
            quit_callback()
        except Exception:  # noqa: BLE001
            log.exception("quit callback failed")

    try:
        return signal.signal(signal.SIGINT, _handler)
    except (ValueError, OSError):
        return None


def leave(code: int, busy: bool, end_process: Callable[[int], None] = os._exit) -> None:
    """Last step of the application, after everything was saved.

    Qt's thread pool waits for its running jobs when the process ends, without a limit. A request that waits for a dead
    network would keep the closed application in memory, where it still answers as "already running"."""
    if not busy:
        return                                    # the normal way out
    log.info("a background job is still running; ending the process without it")
    logging.shutdown()
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:                # a windowed build has none
                stream.flush()
        except (OSError, ValueError):
            pass
    end_process(code)
