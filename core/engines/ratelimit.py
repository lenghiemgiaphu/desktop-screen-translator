"""Token-bucket style pacing shared by every translation engine (Qt-free)."""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional


class RateLimiter:
    """Paces requests to ``rate`` per second. ``acquire`` returns False when the wait would exceed ``max_wait``."""

    def __init__(self, rate: float = 4.0, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.interval = 1.0 / max(rate, 0.1)
        self.clock, self.sleep = clock, sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def acquire(self, max_wait: Optional[float] = None) -> bool:
        with self._lock:
            now = self.clock()
            slot = max(now, self._next)
            wait = slot - now
            if max_wait is not None and wait > max_wait:
                return False
            self._next = slot + self.interval
        if wait > 0:
            self.sleep(wait)
        return True
