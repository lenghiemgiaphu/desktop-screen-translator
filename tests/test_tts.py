"""Text-to-speech engine (``ui/tts.py``): injection safety, cancellation and lifecycle.

No speech is produced and PowerShell is never needed: the child process is injected. A final group
runs a *real* child process (a Python sleeper) to prove ``stop()`` leaves nothing running.
"""
import base64
import subprocess
import sys
import time
import unittest

from ui import tts
from ui.tts import SpeechEngine, build_command, clean_text, normalize_lang

ADVERSARIAL = [
    '"; calc.exe; "', "'; Start-Process calc; '", "$(whoami)", "`whoami`", "${env:USERNAME}",
    "a | b & c && d || e", "line1\nline2\r\n$(Remove-Item -Recurse C:\\)", "<#comment#> ; exit",
    "x\"y'z`$(calc)", "%COMSPEC% /c calc", "$env:CUT_TTS_LANG", "' -EncodedCommand AAAA", "ls; # \u0000 \u202e",
    "你好 \"quoted\" 'single' `tick` $(sub) ; | & < >",
]


class FakeStdin:
    def __init__(self, broken=False):
        self.data, self.closed, self.broken = b"", False, broken

    def write(self, data):
        if self.broken:
            raise BrokenPipeError("child exited")
        self.data += data

    def close(self):
        self.closed = True


class FakeProc:
    def __init__(self, ignore_terminate=False, broken_stdin=False):
        self.stdin = FakeStdin(broken_stdin)
        self.returncode = None
        self.terminated = self.killed = False
        self.ignore_terminate = ignore_terminate

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if not self.ignore_terminate:
            self.returncode = 1

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout=None):
        if self.returncode is None:
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.returncode


class Recorder:
    """A ``Popen`` stand-in that records every call and hands out FakeProc objects."""

    def __init__(self, **proc_kw):
        self.calls, self.procs, self.proc_kw = [], [], proc_kw

    def __call__(self, args, **kwargs):
        self.calls.append((list(args), kwargs))
        proc = FakeProc(**self.proc_kw)
        self.procs.append(proc)
        return proc


def engine(recorder=None, platform="win32", exe=r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"):
    recorder = recorder or Recorder()
    return SpeechEngine(popen=recorder, platform=platform, find_exe=lambda: exe), recorder


class InjectionSafetyTests(unittest.TestCase):
    def test_spoken_text_is_only_ever_sent_through_stdin(self):
        for text in ADVERSARIAL:
            eng, rec = engine()
            self.assertTrue(eng.speak(text, "en"), text)
            args, kwargs = rec.calls[0]
            expected = clean_text(text).encode("utf-8")
            self.assertEqual(rec.procs[0].stdin.data, expected, text)          # exact UTF-8 on stdin
            self.assertTrue(rec.procs[0].stdin.closed)
            argv_text = " ".join(args)
            for fragment in ("calc", "whoami", "Remove-Item", "quoted", "$(", "`"):
                if fragment in text:
                    self.assertNotIn(fragment, argv_text, f"{fragment!r} leaked into argv for {text!r}")

    def test_argv_is_constant_and_shell_is_never_used(self):
        eng_a, rec_a = engine()
        eng_b, rec_b = engine()
        eng_a.speak("hello", "en")
        eng_b.speak('"; calc.exe; "', "zh-CN")
        self.assertEqual(rec_a.calls[0][0], rec_b.calls[0][0])                 # no user data in the command line
        for _, kwargs in (rec_a.calls[0], rec_b.calls[0]):
            self.assertIs(kwargs["shell"], False)
            self.assertEqual(kwargs["creationflags"], tts.CREATE_NO_WINDOW)    # no console flash
            self.assertEqual(kwargs["stdin"], subprocess.PIPE)
            self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)

    def test_program_is_passed_encoded_never_as_dash_command(self):
        args = build_command("powershell.exe")
        self.assertNotIn("-Command", args)
        self.assertIn("-EncodedCommand", args)
        script = base64.b64decode(args[args.index("-EncodedCommand") + 1]).decode("utf-16-le")
        self.assertIn("[Console]::In.ReadToEnd()", script)                     # reads the text from stdin
        self.assertIn("UTF8Encoding]::new($false)", script)                    # UTF-8, no BOM
        self.assertIn("Culture.Name -like", script)                            # voice by language, with fallback
        self.assertIn("$synth.Speak($text)", script)

    def test_script_cannot_contain_user_data_or_format_placeholders(self):
        script = base64.b64decode(build_command("p")[-1]).decode("utf-16-le")
        own_tokens = {"$env:CUT_TTS_LANG"}                  # legitimately part of the constant script
        for adversarial in ADVERSARIAL:
            if adversarial not in own_tokens:
                self.assertNotIn(adversarial, script)
        self.assertEqual(script, tts._PS_SCRIPT.strip())                       # byte-for-byte the constant

    def test_language_hint_is_allow_listed(self):
        valid = {"en": "en", "EN": "en", "zh-CN": "zh-CN", "zh_cn": "zh-CN", "ja": "ja", "ko": "ko", "vi": "vi",
                 "fr": "fr", "de": "de", "es": "es", " vi ": "vi", "en-US": "en-US"}
        for given, expected in valid.items():
            self.assertEqual(normalize_lang(given), expected, given)
        hostile = ["", None, 5, "xx", "english", "en; calc", 'en"', "en'", "en`", "$(whoami)", "en|zh", "en\nzh",
                   "zh-CN\r\n$(x)", "..", "zh-", "-CN", "en-USA", "e", "en" * 20]
        for bad in hostile:
            self.assertEqual(normalize_lang(bad), "", repr(bad))

    def test_hostile_language_hint_reaches_neither_argv_nor_env(self):
        for bad in ('en"; calc; "', "zh-CN\n$(whoami)", "$env:USERNAME", "en`whoami`"):
            eng, rec = engine()
            eng.speak("hello", bad)
            args, kwargs = rec.calls[0]
            self.assertEqual(kwargs["env"][tts.LANG_ENV_VAR], "")              # default voice
            self.assertNotIn(bad, " ".join(args))

    def test_valid_language_hint_travels_only_in_the_environment(self):
        eng, rec = engine()
        eng.speak("你好", "zh-CN")
        args, kwargs = rec.calls[0]
        self.assertEqual(kwargs["env"][tts.LANG_ENV_VAR], "zh-CN")
        self.assertNotIn("zh-CN", " ".join(args[:-1]))

    def test_control_characters_are_removed_and_length_is_bounded(self):
        self.assertEqual(clean_text("a\x00b\x07c\x1bd"), "a b c d")
        self.assertEqual(clean_text("tab\tand\nnewline"), "tab\tand\nnewline")
        self.assertEqual(len(clean_text("x" * 10000)), tts.MAX_SPOKEN_CHARS)
        eng, rec = engine()
        eng.speak("y" * 10000)
        self.assertEqual(len(rec.procs[0].stdin.data), tts.MAX_SPOKEN_CHARS)

    def test_unicode_survives_utf8_round_trip(self):
        eng, rec = engine()
        eng.speak("你好 — Xin chào — こんにちは — 🔊", "en")
        self.assertEqual(rec.procs[0].stdin.data.decode("utf-8"), "你好 — Xin chào — こんにちは — 🔊")
        self.assertFalse(rec.procs[0].stdin.data.startswith(b"\xef\xbb\xbf"))   # no BOM


class LifecycleTests(unittest.TestCase):
    def test_empty_or_blank_text_is_a_noop(self):
        eng, rec = engine()
        for text in ("", "   ", "\n\t", "\x00\x01", None, 5):
            self.assertFalse(eng.speak(text), repr(text))
        self.assertEqual(rec.calls, [])

    def test_speaking_again_terminates_the_previous_process(self):
        eng, rec = engine()
        self.assertTrue(eng.speak("first"))
        self.assertTrue(eng.is_speaking())
        self.assertTrue(eng.speak("second"))
        self.assertTrue(rec.procs[0].terminated)                                # no overlapping voices
        self.assertFalse(rec.procs[1].terminated)
        self.assertEqual(len(rec.procs), 2)

    def test_stop_terminates_and_is_idempotent(self):
        eng, rec = engine()
        eng.speak("hello")
        eng.stop()
        eng.stop()
        eng.stop()
        self.assertTrue(rec.procs[0].terminated)
        self.assertFalse(eng.is_speaking())
        SpeechEngine(popen=Recorder(), platform="win32", find_exe=lambda: "ps").stop()   # nothing started yet

    def test_stop_is_bounded_even_when_the_process_ignores_terminate(self):
        rec = Recorder(ignore_terminate=True)
        eng, _ = engine(rec)
        eng.speak("hello")
        started = time.monotonic()
        eng.stop()
        self.assertLessEqual(time.monotonic() - started, 0.5)
        self.assertTrue(rec.procs[0].killed)                                    # escalated to kill

    def test_finished_process_is_not_terminated(self):
        eng, rec = engine()
        eng.speak("hello")
        rec.procs[0].returncode = 0                                             # finished by itself
        self.assertFalse(eng.is_speaking())
        eng.stop()
        self.assertFalse(rec.procs[0].terminated)

    def test_popen_failure_returns_false_and_does_not_raise(self):
        def broken(*a, **k):
            raise FileNotFoundError("powershell.exe")
        eng = SpeechEngine(popen=broken, platform="win32", find_exe=lambda: "ps")
        self.assertFalse(eng.speak("hello"))
        self.assertFalse(eng.is_speaking())

    def test_child_that_dies_before_reading_is_cleaned_up(self):
        rec = Recorder(broken_stdin=True)
        eng, _ = engine(rec)
        self.assertFalse(eng.speak("hello"))
        self.assertTrue(rec.procs[0].terminated)
        self.assertFalse(eng.is_speaking())

    def test_non_windows_is_a_graceful_noop(self):
        for platform in ("linux", "darwin"):
            rec = Recorder()
            eng = SpeechEngine(popen=rec, platform=platform)
            self.assertFalse(eng.available)
            self.assertFalse(eng.speak("hello", "en"))
            eng.stop()
            self.assertEqual(rec.calls, [])

    def test_windows_without_powershell_is_unavailable(self):
        rec = Recorder()
        eng = SpeechEngine(popen=rec, platform="win32", find_exe=lambda: None)
        self.assertFalse(eng.available)
        self.assertFalse(eng.speak("hello"))
        self.assertEqual(rec.calls, [])

    def test_default_engine_on_this_machine_never_raises(self):
        eng = SpeechEngine()                                                    # real platform, real lookup
        eng.speak("hello")
        eng.stop()


class RealProcessTests(unittest.TestCase):
    """Run an actual child process through the engine's own start/stop code."""

    SLEEPER = "import sys, time; sys.stdin.buffer.read(); time.sleep(60)"

    def real_engine(self):
        def popen(args, **kwargs):
            return subprocess.Popen([sys.executable, "-c", self.SLEEPER], stdin=kwargs["stdin"],
                                    stdout=kwargs["stdout"], stderr=kwargs["stderr"], env=kwargs["env"])
        return SpeechEngine(popen=popen, platform="win32", find_exe=lambda: "ps")

    def test_stop_leaves_no_running_or_zombie_process(self):
        eng = self.real_engine()
        self.assertTrue(eng.speak("hello"))
        proc = eng._proc
        self.assertIsNone(proc.poll())                                          # really running
        started = time.monotonic()
        eng.stop()
        self.assertLessEqual(time.monotonic() - started, 0.5)
        self.assertIsNotNone(proc.poll())                                       # reaped, not a zombie

    def test_replacing_speech_kills_the_old_process(self):
        eng = self.real_engine()
        eng.speak("one")
        first = eng._proc
        eng.speak("two")
        second = eng._proc
        self.assertIsNotNone(first.poll())
        self.assertIsNone(second.poll())
        eng.stop()
        self.assertIsNotNone(second.poll())


if __name__ == "__main__":
    unittest.main()
