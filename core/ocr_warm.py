"""Start Tesseract before its image exists, so its language models are loaded while the user still selects the area.

``tesseract stdin stdout`` loads its models first and only then reads the image from its input. Loading takes most of the
time of a small capture (docs/PERFORMANCE.md), and the hotkey tells us early that an image will come. The program, its
options and the pixels are the same as in the ordinary way through a temporary file, so the recognised text is the same.

This is only a head start. When a started process cannot be used, the caller takes the ordinary way.
"""
from __future__ import annotations

import io
import logging
import subprocess
import threading
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image

log = logging.getLogger(__name__)

MAX_WAIT_S = 60.0                  # a process that got no image by then (cancelled capture) is stopped: it holds > 100 MB
IDLE_S = 30 * 60.0                 # the same when processes are kept ready: nobody captured anything for this long
MAX_FAILURES = 3                   # after so many processes that did not work, only the ordinary way is used

Key = Tuple[str, str, int]         # Tesseract program, languages, page segmentation mode


class WarmProcess:
    """One Tesseract process that waits for one image."""

    def __init__(self, key: Key):
        from pytesseract import pytesseract as wrapper
        command, languages, psm = key
        options = wrapper.subprocess_args()               # hides the console window on Windows
        options["stderr"] = subprocess.DEVNULL            # nobody reads it while the process waits
        self._parse = wrapper.file_to_dict
        self._process = subprocess.Popen([command, "stdin", "stdout", "-l", languages, "--psm", str(psm),
                                          "-c", "tessedit_create_tsv=1"], **options)

    def read(self, image: Image.Image, timeout: float) -> Dict[str, list]:
        """The same dictionary as ``pytesseract.image_to_data``. Raises when the process does not give one."""
        png = io.BytesIO()
        image.save(png, format="PNG")
        try:
            out, _ = self._process.communicate(png.getvalue(), timeout=timeout)
        finally:
            self.stop()
        table = out.decode("utf-8").replace("\r\n", "\n")  # Windows writes text to a pipe with its own line ends
        if self._process.returncode or not table.startswith("level\t"):
            raise RuntimeError(f"Tesseract gave no table (exit code {self._process.returncode})")
        return self._parse(table, "\t", -1)

    def stop(self) -> None:
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait()
        for pipe in (self._process.stdin, self._process.stdout):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:                           # the rest of an image that a stopped process did not read
                    pass


class WarmStart:
    """The processes that wait for the next image. Used from several threads.

    ``keep``: a used process is replaced at once, so the next capture finds one that has finished loading, even when the
    selection takes less time than the loading."""

    def __init__(self, max_wait: float = MAX_WAIT_S, idle: float = IDLE_S):
        self.keep = False
        self._max_wait, self._idle = max_wait, idle
        self._waiting: Dict[Key, WarmProcess] = {}
        self._wanted: List[Key] = []
        self._lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._failures = 0

    def start(self, command: str, languages: str, psms: Sequence[int]) -> None:
        """Have one process waiting for each mode in ``psms``; those for another program or other languages are stopped."""
        with self._lock:
            keys = [(command, languages, psm) for psm in psms]
            self._wanted = keys
            old = self._fill()
        self._stop(old)

    def finished(self) -> None:
        """An image was read: replace the used processes, or stop what is left. Does not delay the caller."""
        if self.keep:
            threading.Thread(target=self._renew, daemon=True).start()
        else:
            self.clear()

    def _renew(self) -> None:
        with self._lock:
            old = self._fill()
        self._stop(old)

    def _fill(self) -> List[WarmProcess]:
        """Start what is wanted and missing; returns what is no longer wanted. The caller holds the lock."""
        old = [self._waiting.pop(key) for key in list(self._waiting) if key not in self._wanted]
        try:
            for key in self._wanted if self._failures < MAX_FAILURES else ():
                if key not in self._waiting:
                    self._waiting[key] = WarmProcess(key)
        except OSError as exc:
            log.info("Tesseract could not be started early: %s", type(exc).__name__)
        self._restart_timer()
        return old

    def read(self, command: str, languages: str, psm: int, image: Image.Image, timeout: float) -> Optional[Dict[str, list]]:
        """The result of a waiting process, or ``None``: none fits or it failed."""
        key = (command, languages, psm)
        with self._lock:
            process = self._waiting.pop(key, None)
        if process is None:
            return None
        try:
            table = process.read(image, timeout)
            self._failures = 0                            # only failures in a row count: the application runs for weeks
            return table
        except Exception as exc:  # noqa: BLE001 - the ordinary way follows and reports a real problem
            log.warning("Tesseract started early did not work (%s)", type(exc).__name__)
            # A time-out costs the user half a minute: never risk it twice.
            self._failures += MAX_FAILURES if isinstance(exc, subprocess.TimeoutExpired) else 1
            return None

    def clear(self) -> None:
        """Stop everything that is waiting, until the next :meth:`start`."""
        with self._lock:
            self._wanted = []
            old = self._fill()
        self._stop(old)

    def _restart_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._waiting:
            self._timer = threading.Timer(self._idle if self.keep else self._max_wait, self.clear)
            self._timer.daemon = True
            self._timer.start()

    @staticmethod
    def _stop(processes: List[WarmProcess]) -> None:
        for process in processes:
            process.stop()
