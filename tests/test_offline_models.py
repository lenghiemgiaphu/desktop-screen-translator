"""Downloadable offline models and the engine that runs them. No network and no real model: both are replaced."""
import hashlib
import io
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from core import offline_models
from core.engines import local_model
from core.engines.base import EngineError
from core.engines.chain import EngineChain
from core.engines.google import GoogleEngine
from core.engines.offline import OfflineEngine
from core.offline_models import DownloadCancelled, ModelError, ModelFile, ModelStore, OfflineModel

CONTENT = {"model.bin": b"weights" * 1000, "source.spm": b"pieces"}


def model(source="en", target="vi"):
    files = tuple(ModelFile(name, len(data), hashlib.sha256(data).hexdigest()) for name, data in CONTENT.items())
    return OfflineModel(source, target, "someone/model", "a" * 40, files, "Helsinki-NLP/opus-mt-en-vi")


def server(**changed):
    """An opener that answers with the files of ``model()``, or with the changed ones."""
    asked = []

    def opener(url):
        asked.append(url)
        name = url.rsplit("/", 1)[1]
        return io.BytesIO(changed.get(name.replace(".", "_"), CONTENT[name]))
    opener.asked = asked
    return opener


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "offline_models"
        self.store = ModelStore(self.root)

    def assert_nothing_left(self):
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse(self.store.is_installed(model()))

    def test_download_checks_and_installs(self):
        seen, opener = [], server()
        self.store.download(model(), lambda done, total: seen.append((done, total)), opener=opener)
        self.assertTrue(self.store.is_installed(model()))
        self.assertEqual(seen[-1], (model().size, model().size))
        self.assertTrue(all(u.startswith("https://huggingface.co/someone/model/resolve/" + "a" * 40) for u in opener.asked))
        self.assertEqual([p.name for p in self.root.iterdir()], ["en-vi"])

    def test_a_changed_file_is_refused(self):
        for wrong in (b"WEIGHTS" * 1000, b"short", b"weights" * 2000):
            with self.assertRaises(ModelError) as ctx:
                self.store.download(model(), opener=server(model_bin=wrong))
            self.assertEqual(ctx.exception.reason, "damaged")
            self.assert_nothing_left()

    def test_network_fault_and_stop_leave_nothing(self):
        def no_network(_url):
            raise urllib.error.URLError("down")
        with self.assertRaises(ModelError) as ctx:
            self.store.download(model(), opener=no_network)
        self.assertEqual(ctx.exception.reason, "network")
        with self.assertRaises(DownloadCancelled):
            self.store.download(model(), cancelled=lambda: True, opener=server())
        self.assert_nothing_left()

    def test_a_failed_second_download_keeps_the_installed_model(self):
        self.store.download(model(), opener=server())
        with self.assertRaises(ModelError):
            self.store.download(model(), opener=server(source_spm=b"PIECES"))
        self.assertTrue(self.store.is_installed(model()))

    def test_leftovers_of_a_killed_download_are_removed(self):
        (self.root / "en-vi.12345678.part").mkdir(parents=True)
        self.store.download(model(), opener=server())
        self.assertEqual([p.name for p in self.root.iterdir()], ["en-vi"])

    def test_delete(self):
        self.store.download(model(), opener=server())
        self.store.delete(model())
        self.assertFalse(self.store.is_installed(model()))


class CatalogueTests(unittest.TestCase):
    def test_every_entry_is_pinned(self):
        self.assertIn("en-vi", [m.id for m in offline_models.CATALOGUE])
        for entry in offline_models.CATALOGUE:
            self.assertRegex(entry.revision, r"^[0-9a-f]{40}$")
            self.assertLessEqual({"model.bin", "source.spm", "target.spm", "config.json", "shared_vocabulary.json"},
                                 {f.name for f in entry.files})
            for file in entry.files:
                self.assertRegex(file.sha256, r"^[0-9a-f]{64}$")
                self.assertGreater(file.size, 0)

    def test_both_chinese_scripts_use_the_chinese_model(self):
        with mock.patch.object(offline_models, "CATALOGUE", (model("zh"),)):
            self.assertEqual(offline_models.find("zh-TW", "vi"), model("zh"))
            self.assertIsNone(offline_models.find("ja", "vi"))
            self.assertIsNone(offline_models.find("zh-CN", "en"))


class FakeModel:
    def translate(self, texts):
        return ["offline:" + t for t in texts]


class EngineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = ModelStore(Path(folder.name))
        for patch in (mock.patch.object(offline_models, "CATALOGUE", (model(),)),
                      mock.patch.object(local_model, "runtime_available", lambda: True),
                      mock.patch.object(local_model, "load", lambda _folder, _prefix: FakeModel()),
                      mock.patch("core.engines.offline.load_argos", lambda: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def engine(self, installed=True):
        if installed:
            self.store.download(model(), opener=server())
        return OfflineEngine(store=self.store)

    def test_needs_a_model_and_the_libraries(self):
        self.assertFalse(self.engine(installed=False).is_configured())
        self.assertTrue(self.engine().is_configured())
        with mock.patch.object(local_model, "runtime_available", lambda: False):
            self.assertFalse(self.engine().is_configured())

    def test_auto_reads_latin_text_as_english_and_keeps_vietnamese(self):
        self.assertEqual(self.engine().translate_batch(["Open file", "Đã lưu"], "auto", "vi"), ["offline:Open file", "Đã lưu"])
        self.assertEqual(self.engine().test_connection(), "offline:Settings")

    def test_a_language_without_a_model_is_left_to_the_next_engine(self):
        asked = []

        def google(text, _source, _target):
            asked.append(text)
            return "google:" + text
        chain = EngineChain([self.engine(), GoogleEngine(google)], use_timeout_thread=False)
        out = chain.translate_batch(["Open file", "\u30d5\u30a1\u30a4\u30eb"], "auto", "vi")
        self.assertEqual([o.engine_id for o in out], ["offline", "google"])
        self.assertEqual(asked, ["\u30d5\u30a1\u30a4\u30eb"])
        with self.assertRaises(EngineError):
            self.engine().translate_batch(["Open"], "en", "fr")

    def test_lines_without_a_model_do_not_pause_the_engine(self):
        chain = EngineChain([self.engine()], use_timeout_thread=False)
        for _ in range(4):
            self.assertIsInstance(chain.translate_batch(["\u30d5\u30a1\u30a4\u30eb"], "ja", "vi")[0], EngineError)
        self.assertEqual(chain.translate_batch(["Open"], "en", "vi")[0].text, "offline:Open")

    def test_answers_when_google_refuses(self):
        def refused(*_args):
            raise RuntimeError("429 too many requests")
        chain = EngineChain([GoogleEngine(refused), self.engine()], use_timeout_thread=False, sleep=lambda _s: None)
        self.assertEqual(chain.translate_batch(["Open file"], "auto", "vi")[0].text, "offline:Open file")

    def test_a_model_that_does_not_load_is_a_clean_error(self):
        def broken(_folder, _prefix):
            raise OSError("DLL load failed for the text Open file")
        with mock.patch.object(local_model, "load", broken), self.assertRaises(EngineError) as ctx:
            self.engine().translate_batch(["Open file"], "en", "vi")
        self.assertNotIn("Open file", str(ctx.exception))


class LocalModelTests(unittest.TestCase):
    """The text handling around the model, with stand-ins for both libraries."""

    def local(self):
        instance = local_model.LocalModel.__new__(local_model.LocalModel)
        instance._source = mock.Mock(encode=lambda text, out_type: text.split(" "))
        instance._target = mock.Mock(decode=lambda pieces: " ".join(pieces))
        instance._prefix = [">>vie<<"]
        self.batches = []

        def translate_batch(batch, **options):
            self.batches.append((batch, options))
            return [mock.Mock(hypotheses=[[p + "'" for p in line[1:-1]]]) for line in batch]
        instance._translator = mock.Mock(translate_batch=translate_batch)
        return instance

    def test_sentences_are_translated_one_by_one_and_lines_are_kept(self):
        out = self.local().translate(["One here. Two here.\nthree", "four"])
        self.assertEqual(out, ["One' here.' Two' here.'\nthree'", "four'"])
        self.assertEqual([" ".join(s) for s in self.batches[0][0]],
                         [">>vie<< One here. </s>", ">>vie<< Two here. </s>", ">>vie<< three </s>", ">>vie<< four </s>"])

    def test_empty_text_needs_no_model(self):
        self.assertEqual(self.local().translate(["", "  "]), ["", ""])
        self.assertEqual(self.batches, [])

    def test_names_of_files_are_not_translated_and_capitals_are_read_as_words(self):
        self.assertEqual(self.local().translate(["main.py", "SAVE ALL", "USB"]), ["main.py", "SAVE' ALL'", "USB'"])
        self.assertEqual([" ".join(s) for s in self.batches[0][0]], [">>vie<< Save all </s>", ">>vie<< USB </s>"])

    def test_tidy(self):
        for source, answer, wanted in (("\u53d6\u6d88", "H\u1ee7y.", "H\u1ee7y"), ("Done.", "Xong.", "Xong."), ("Login", "- V\u00e0o", "V\u00e0o"),
                                       ("- Yes", "- C\u00f3", "- C\u00f3"), ("Wait", "Ch\u1edd...", "Ch\u1edd...")):
            self.assertEqual(local_model.tidy(source, answer), wanted)

    def test_split_sentences(self):
        self.assertEqual(local_model.split_sentences("Save as... then close. Version 4.3 is out! Ok"),
                         ["Save as... then close.", "Version 4.3 is out!", "Ok"])
        self.assertEqual(local_model.split_sentences("\u4fdd\u5b58\u3002\u5173\u95ed"), ["\u4fdd\u5b58\u3002", "\u5173\u95ed"])


if __name__ == "__main__":
    unittest.main()
