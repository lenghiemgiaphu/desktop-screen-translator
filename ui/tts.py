"""Non-blocking, injection-safe text-to-speech (Windows PowerShell + System.Speech).

Qt-free on purpose: the engine is a small state machine around one child process, so it can
be unit-tested without a display. Design rules (each one has a test in ``tests/test_tts.py``):

* **The text never touches a command line.** What is spoken (OCR output is untrusted input) is
  written to the child's *stdin* as UTF-8. The PowerShell program itself is a constant, passed as
  ``-EncodedCommand``; the only other input is a language hint that must pass a strict allow-list
  and travels in an environment variable, never in the command text. ``shell=True`` is never used.
* **No overlapping voices, no zombies.** A new utterance first terminates the previous process;
  ``stop()`` is idempotent and waits at most ``STOP_WAIT_S`` seconds.
* **Never in the way.** Speaking happens in a separate process (no GUI freeze, no console flash:
  ``CREATE_NO_WINDOW``). On non-Windows systems, or without PowerShell, the engine reports
  ``available == False`` and every call is a harmless no-op.
"""
from __future__ import annotations

import base64
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from typing import Callable, List, Optional

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000           # subprocess.CREATE_NO_WINDOW (Windows only)
STOP_WAIT_S = 0.3                       # upper bound for stop(): terminate, wait, then kill
MAX_SPOKEN_CHARS = 1500                 # keeps one utterance short and the stdin payload small
LANG_ENV_VAR = "CUT_TTS_LANG"

# Voice-language prefixes that may be passed on; anything else falls back to the default voice.
ALLOWED_LANG_PREFIXES = frozenset({"en", "zh", "ja", "ko", "vi", "fr", "de", "es", "it", "pt", "ru", "th",
                                   "id", "nl", "pl", "tr", "ar", "hi"})
_LANG_RE = re.compile(r"^([A-Za-z]{2,3})(?:[-_]([A-Za-z]{2}))?$")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# The whole program that runs in the child. It is a constant: no user data is ever formatted into it.
# Text arrives on stdin (UTF-8, no BOM); the voice hint arrives in an environment variable and is
# re-validated here with a case-sensitive pattern before it is used.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  Add-Type -AssemblyName System.Speech
  [Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
  $text = [Console]::In.ReadToEnd()
  if ([string]::IsNullOrWhiteSpace($text)) { exit 0 }
  $lang = $env:CUT_TTS_LANG
  $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
  try {
    if ($lang -cmatch '^[a-z]{2,3}(-[A-Z]{2})?$') {
      $voice = $synth.GetInstalledVoices() |
        Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like ($lang + '*') } |
        Select-Object -First 1
      if ($voice) { $synth.SelectVoice($voice.VoiceInfo.Name) }
    }
  } catch { }
  $synth.Speak($text)
  $synth.Dispose()
} catch { exit 1 }
"""


def normalize_lang(lang: object) -> str:
    """Validated voice hint (``"zh-CN"``, ``"en"``) or ``""`` for "use the default voice"."""
    if not isinstance(lang, str):
        return ""
    match = _LANG_RE.match(lang.strip())
    if not match or match.group(1).lower() not in ALLOWED_LANG_PREFIXES:
        return ""
    prefix = match.group(1).lower()
    return f"{prefix}-{match.group(2).upper()}" if match.group(2) else prefix


def clean_text(text: object, limit: int = MAX_SPOKEN_CHARS) -> str:
    """What may be spoken: printable text, control characters removed, bounded length."""
    if not isinstance(text, str):
        return ""
    text = _CONTROL_CHARS.sub(" ", text).strip()
    return text[:limit].strip()


def build_command(powershell: str) -> List[str]:
    """argv of the child. Constant apart from the executable path; contains no user data."""
    encoded = base64.b64encode(_PS_SCRIPT.strip().encode("utf-16-le")).decode("ascii")
    return [powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


def find_powershell() -> Optional[str]:
    """Windows PowerShell 5.1 (ships with Windows, has System.Speech); ``None`` elsewhere."""
    found = shutil.which("powershell")
    if found:
        return found
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    candidate = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return candidate if os.path.isfile(candidate) else None


class SpeechEngine:
    """One shared speaker: ``speak`` replaces whatever is being said, ``stop`` silences it."""

    def __init__(self, popen: Callable = subprocess.Popen, platform: Optional[str] = None,
                 find_exe: Callable[[], Optional[str]] = find_powershell):
        self._popen = popen
        self._platform = platform if platform is not None else sys.platform
        self._exe = find_exe() if self._platform == "win32" else None
        self._proc = None
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self._exe is not None

    def is_speaking(self) -> bool:
        proc = self._proc
        return proc is not None and proc.poll() is None

    def speak(self, text: str, lang: str = "en") -> bool:
        """Start speaking ``text``; returns ``False`` when nothing was started."""
        spoken = clean_text(text)
        if not spoken or not self.available:
            return False
        env = {**os.environ, LANG_ENV_VAR: normalize_lang(lang)}
        with self._lock:
            self._stop_locked()                      # never two voices at once
            try:
                proc = self._popen(build_command(self._exe), stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env=env, creationflags=CREATE_NO_WINDOW, shell=False)
            except (OSError, ValueError) as exc:
                log.warning("could not start speech: %s", exc)
                return False
            self._proc = proc
            try:
                proc.stdin.write(spoken.encode("utf-8"))
                proc.stdin.close()
            except (OSError, ValueError) as exc:     # the child died before reading
                log.warning("could not send text to the speech process: %s", exc)
                self._stop_locked()
                return False
        return True

    def stop(self) -> None:
        """Silence any active speech (bounded wait, safe to call repeatedly)."""
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=STOP_WAIT_S * 2 / 3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:                              # reap it so no zombie is left behind
                        proc.wait(timeout=STOP_WAIT_S / 3)
                    except subprocess.TimeoutExpired:
                        pass
                except OSError:
                    pass
        finally:
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except (OSError, ValueError):
                pass
