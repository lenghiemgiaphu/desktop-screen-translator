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
    """The processes that wait for the next capture. Used from several threads."""

    def __init__(self, max_wait: float = MAX_WAIT_S):
        self._max_wait = max_wait
        self._waiting: Dict[Key, WarmProcess] = {}
        self._lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._broken = False                              # it failed once here: do not lose time with it again

    def start(self, command: str, languages: str, psms: Sequence[int]) -> None:
        """Replace whatever is waiting by a process for each mode in ``psms``."""
        keys = [(command, languages, psm) for psm in psms]
        with self._lock:
            if self._broken:
                return
            old = [self._waiting.pop(key) for key in list(self._waiting) if key not in keys]
            try:
                for key in keys:
                    if key not in self._waiting:
                        self._waiting[key] = WarmProcess(key)
            except OSError as exc:
                log.info("Tesseract could not be started early: %s", type(exc).__name__)
            self._restart_timer()
        self._stop(old)

    def read(self, command: str, languages: str, psm: int, image: Image.Image, timeout: float) -> Optional[Dict[str, list]]:
        """The result of a waiting process, or ``None``: none fits or it failed."""
        with self._lock:
            process = self._waiting.pop((command, languages, psm), None)
        if process is None:
            return None
        try:
            return process.read(image, timeout)
        except Exception as exc:  # noqa: BLE001 - the ordinary way follows and reports a real problem
            log.warning("Tesseract started early did not work (%s); not used again in this session", type(exc).__name__)
            self._broken = True
            return None

    def clear(self) -> None:
        """Stop what is still waiting."""
        with self._lock:
            old = list(self._waiting.values())
            self._waiting.clear()
            self._restart_timer()
        self._stop(old)

    def _restart_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._waiting:
            self._timer = threading.Timer(self._max_wait, self.clear)
            self._timer.daemon = True
            self._timer.start()

    @staticmethod
    def _stop(processes: List[WarmProcess]) -> None:
        for process in processes:
            process.stop()
