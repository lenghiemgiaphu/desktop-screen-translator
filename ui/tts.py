"""Non-blocking, injection-safe text-to-speech (WinRT OneCore voices, PowerShell System.Speech fallback).

Qt-free on purpose: the engine is a small state machine around one utterance (a child process
or one in-memory WAV), so it can be unit-tested without a display. Design rules (each one has a
test in ``tests/test_tts.py``):

* **The text never touches a command line.** What is spoken (OCR output is untrusted input) is
  written to the child's *stdin* as UTF-8. The PowerShell program itself is a constant, passed as
  ``-EncodedCommand``; the only other input is a language hint that must pass a strict allow-list
  and travels in an environment variable, never in the command text. ``shell=True`` is never used.
* **No overlapping voices, no zombies.** A new utterance first terminates the previous process;
  ``stop()`` is idempotent and waits at most ``STOP_WAIT_S`` seconds.
* **Never in the way.** Speaking happens in a separate process (no GUI freeze, no console flash:
  ``CREATE_NO_WINDOW``). On non-Windows systems, or without PowerShell, the engine reports
  ``available == False`` and every call is a harmless no-op.

Backends (``backend="auto" | "winrt" | "sapi5"``):

* **WinRT OneCore** (optional ``winrt-Windows.Media.SpeechSynthesis``): synthesis runs in a daemon
  thread and the WAV is played from memory, so nothing spoken is written to disk. A generation
  counter discards synthesis results that were superseded by ``speak()`` / ``stop()``.
* **SAPI5** (PowerShell child): used when WinRT is unavailable, when ``popen`` / ``find_exe`` are
  injected without ``winrt_modules``, and (``auto`` only) when WinRT synthesis fails.
"""
from __future__ import annotations

import asyncio
import base64
import ctypes
import importlib
import io
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from typing import Callable, List, Optional

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000           # subprocess.CREATE_NO_WINDOW (Windows only)
STOP_WAIT_S = 0.3                       # upper bound for stop(): terminate, wait, then kill
MAX_SPOKEN_CHARS = 1500                 # keeps one utterance short and the stdin payload small
LANG_ENV_VAR = "CUT_TTS_LANG"
RATE_ENV_VAR = "CUT_TTS_RATE"
BACKENDS = ("auto", "winrt", "sapi5")
MIN_RATE, MAX_RATE = 0.5, 2.0

# winmm PlaySound flags
_SND_ASYNC, _SND_NODEFAULT, _SND_MEMORY = 0x0001, 0x0002, 0x0004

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
  $rate = $env:CUT_TTS_RATE
  try {
    if ($rate -cmatch '^-?[0-9]{1,2}$') { $synth.Rate = [Math]::Max(-10, [Math]::Min(10, [int]$rate)) }
  } catch { }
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


def clamp_rate(rate: object) -> float:
    """Speech rate limited to ``[0.5, 2.0]``; anything that is not a finite number means ``1.0``."""
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate):
        return 1.0
    return float(min(MAX_RATE, max(MIN_RATE, rate)))


def sapi_rate(rate: float) -> int:
    """``0.5..2.0`` mapped to SAPI5's integer ``-10..10`` scale."""
    return max(-10, min(10, int(round((clamp_rate(rate) - 1.0) * 10))))


def _load_winrt_modules():
    """The WinRT projection modules, or ``None`` (not Windows / not installed)."""
    if not sys.platform.startswith("win"):
        return None
    try:
        return {name: importlib.import_module(path) for name, path in (
            ("speech", "winrt.windows.media.speechsynthesis"), ("streams", "winrt.windows.storage.streams"))}
    except Exception:  # noqa: BLE001 - missing or broken optional dependency
        return None


class _WinmmPlayer:
    """Asynchronous playback of an in-memory WAV through ``winmm.PlaySoundW``.

    ``winsound.PlaySound`` refuses ``SND_MEMORY | SND_ASYNC`` (``RuntimeError``), so the Win32 call is made
    directly. Windows reads the buffer while it plays: the reference is kept until playback is stopped.
    """

    def __init__(self):
        self._buffer = None

    def _call(self, sound, flags: int) -> bool:
        func = ctypes.WinDLL("winmm").PlaySoundW
        func.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        func.restype = ctypes.c_int
        return bool(func(sound, None, flags))

    def play(self, data: bytes) -> None:
        self.stop()
        buffer = ctypes.create_string_buffer(data, len(data))
        if not self._call(ctypes.addressof(buffer), _SND_MEMORY | _SND_ASYNC | _SND_NODEFAULT):
            raise OSError("PlaySound could not play the synthesized audio")
        self._buffer = buffer

    def stop(self) -> None:
        if self._buffer is not None:
            self._call(None, 0)
            self._buffer = None


_PLAYER = _WinmmPlayer()          # PlaySound is process-wide, so there is exactly one buffer holder


def wav_seconds(data: bytes) -> float:
    """Playing time of a WAV file (``0.0`` when it cannot be parsed)."""
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            return wav.getnframes() / float(wav.getframerate())
    except (wave.Error, EOFError, ZeroDivisionError):
        return 0.0


def _pick_voice(voices, lang: str, hint: str):
    """Installed OneCore voice for ``lang`` (preferring ``hint``); ``None`` keeps the default voice.

    A hint is ignored when it names a voice of another language: an English voice cannot read Chinese.
    """
    voices = list(voices)
    wanted = lang.lower()
    matching = voices
    if wanted:
        exact = [v for v in voices if str(v.language).lower() == wanted]
        prefix = wanted.split("-")[0]
        matching = exact or [v for v in voices if str(v.language).lower().split("-")[0] == prefix]
    needle = hint.strip().casefold()
    if needle:
        for voice in matching:
            if needle in str(voice.display_name).casefold() or needle in str(voice.id).casefold():
                return voice
    return matching[0] if wanted and matching else None


class SpeechEngine:
    """One shared speaker: ``speak`` replaces whatever is being said, ``stop`` silences it."""

    def __init__(self, popen: Callable = subprocess.Popen, platform: Optional[str] = None,
                 find_exe: Callable[[], Optional[str]] = find_powershell, *,
                 backend: str = "auto", rate: float = 1.0, voice: str = "", winrt_modules=None,
                 play_wav: Optional[Callable[[bytes], None]] = None,
                 stop_wav: Optional[Callable[[], None]] = None):
        self._popen = popen
        self._platform = platform if platform is not None else sys.platform
        self._exe = find_exe() if self._platform == "win32" else None
        self._proc = None
        self._lock = threading.Lock()
        # An injected process layer means "exercise the SAPI5 path": never reach for the real WinRT then.
        self._may_load_winrt = (winrt_modules is None and popen is subprocess.Popen
                                and find_exe is find_powershell)
        self._winrt = winrt_modules
        real_windows = sys.platform.startswith("win")
        self._play_wav = play_wav or (_PLAYER.play if real_windows else None)
        self._stop_wav = stop_wav or (_PLAYER.stop if real_windows else None)
        self._generation = 0
        self._synthesizing = False
        self._playing_until = 0.0
        self._worker: Optional[threading.Thread] = None
        self.backend, self.rate, self.voice = "auto", 1.0, ""
        self.configure(backend=backend, rate=rate, voice=voice)

    def configure(self, *, backend: Optional[str] = None, rate: Optional[float] = None,
                  voice: Optional[str] = None) -> None:
        """Apply the user's settings; they take effect with the next ``speak``."""
        if backend is not None:
            self.backend = backend if backend in BACKENDS else "auto"
        if rate is not None:
            self.rate = clamp_rate(rate)
        if voice is not None:
            self.voice = voice.strip()[:120] if isinstance(voice, str) else ""

    def _winrt_ready(self) -> bool:
        if self.backend == "sapi5" or self._platform != "win32" or self._play_wav is None:
            return False
        if self._winrt is None and self._may_load_winrt:
            self._winrt = _load_winrt_modules()
            self._may_load_winrt = False                 # try the import once only
        return self._winrt is not None

    @property
    def available(self) -> bool:
        return self._exe is not None or self._winrt_ready()

    def is_speaking(self) -> bool:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            return True
        return self._synthesizing or time.monotonic() < self._playing_until

    def speak(self, text: str, lang: str = "en", *, rate: Optional[float] = None) -> bool:
        """Start speaking ``text``; returns ``False`` when nothing was started."""
        spoken = clean_text(text)
        if not spoken or not self.available:
            return False
        hint = normalize_lang(lang)
        speed = self.rate if rate is None else clamp_rate(rate)
        with self._lock:
            self._stop_locked()                      # never two voices at once
            if not self._winrt_ready():
                return self._start_sapi_locked(spoken, hint, speed)
            self._synthesizing = True
            self._worker = threading.Thread(
                target=self._speak_winrt, args=(self._generation, spoken, hint, speed, self.voice, self.backend),
                name="tts-winrt", daemon=True)
            self._worker.start()
        return True

    def stop(self) -> None:
        """Silence any active speech (bounded wait, safe to call repeatedly)."""
        with self._lock:
            self._stop_locked()

    # ------------------------------------------------------------------ WinRT
    async def _synthesize(self, text: str, lang: str, rate: float, voice_hint: str) -> bytes:
        speech, streams = self._winrt["speech"], self._winrt["streams"]
        synthesizer_class = speech.SpeechSynthesizer
        synthesizer = synthesizer_class()
        voice = _pick_voice(synthesizer_class.all_voices, lang, voice_hint)
        if voice is not None:
            synthesizer.voice = voice
        synthesizer.options.speaking_rate = rate
        stream = await synthesizer.synthesize_text_to_stream_async(text)
        size = int(stream.size)
        reader = streams.DataReader(stream.get_input_stream_at(0))
        await reader.load_async(size)
        data = bytearray(size)
        reader.read_bytes(data)                          # fills the buffer in place
        return bytes(data)

    def _speak_winrt(self, generation: int, text: str, lang: str, rate: float, voice_hint: str,
                     backend: str) -> None:
        """Worker thread: synthesize, then play unless a newer ``speak`` / ``stop`` arrived meanwhile."""
        try:
            data = asyncio.run(self._synthesize(text, lang, rate, voice_hint))
            if not data:
                raise RuntimeError("empty audio stream")
            with self._lock:
                if generation != self._generation:
                    return
                self._play_wav(data)
                self._synthesizing = False
                self._playing_until = time.monotonic() + wav_seconds(data)
        except Exception as exc:  # noqa: BLE001 - WinRT raises many types; speech must never crash the app
            log.warning("WinRT speech failed: %s: %s", type(exc).__name__, exc)
            with self._lock:
                if generation != self._generation:
                    return
                self._synthesizing = False
                if backend == "auto" and self._exe is not None:
                    self._start_sapi_locked(text, lang, rate)

    # ------------------------------------------------------------------ SAPI5
    def _start_sapi_locked(self, spoken: str, hint: str, rate: float) -> bool:
        if self._exe is None:
            return False
        env = {**os.environ, LANG_ENV_VAR: hint, RATE_ENV_VAR: str(sapi_rate(rate))}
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

    def _stop_locked(self) -> None:
        self._generation += 1                    # a synthesis still running is now stale
        self._synthesizing = False
        self._playing_until = 0.0
        if self._winrt is not None and self._stop_wav is not None:
            try:
                self._stop_wav()
            except Exception:  # noqa: BLE001 - stop() must never raise
                log.debug("could not stop WAV playback", exc_info=True)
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


def apply_tts_settings(speech: object, config: object) -> None:
    """Push the ``tts_*`` settings into ``speech``; a speaker without ``configure`` is left alone."""
    configure = getattr(speech, "configure", None)
    if not callable(configure):
        return
    try:
        configure(backend=config.get("tts_backend"), rate=config.get("tts_rate"), voice=config.get("tts_voice"))
    except KeyError:
        log.debug("TTS settings are missing from the configuration")
