"""Run one downloaded OPUS-MT model with CTranslate2 and SentencePiece (both optional, both loaded on first use).

Argos Translate runs the same kind of model but needs PyTorch through its sentence splitter. These models are small enough
to be called directly, which keeps the installed size near 30 MB and lets the .exe contain the engine.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from .. import cpp_runtime

END = "</s>"
BEAM_SIZE = 2
MAX_THREADS = 4                          # more threads help little with short lines and slow the other programs down
MAX_SENTENCE_TOKENS = 400                # the models were trained with at most 512 positions
# A sentence ends at . ! ? followed by a space and no lower-case letter, or at a Chinese full stop.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?![a-z])|(?<=[\u3002\uff01\uff1f])\s*")

_NAME = re.compile(r"[\w-]*[./\\@_:][\w./\\@:-]*\w")         # main.py, src/app, user@host, max_size: not words
_VOWEL = re.compile("[AEIOUY]")


def runtime_available() -> bool:
    """True when both libraries are installed and can be used. They are not loaded for this answer."""
    if cpp_runtime.too_old():
        return False
    try:
        return all(importlib.util.find_spec(name) is not None for name in ("ctranslate2", "sentencepiece"))
    except (ImportError, ValueError):
        return False


def preload() -> None:
    """Import the libraries now, so that the first line does not wait for them."""
    for name in ("ctranslate2", "sentencepiece"):
        importlib.import_module(name)


def split_sentences(text: str) -> List[str]:
    """The models were trained on single sentences and drop the rest of a paragraph."""
    return [part for part in (p.strip() for p in _SENTENCE_END.split(text)) if part]


def readable(text: str) -> str:
    """Labels in capitals as normal words: the models know "Save" but not "SAVE". Abbreviations stay."""
    shouted = text.isupper() and any(len(w) > 3 and _VOWEL.search(w) for w in text.split())
    return text.capitalize() if shouted else text


def tidy(source: str, translated: str) -> str:
    """Undo what the models add to labels: a full stop or a dialogue dash, both learned from film subtitles."""
    if translated.startswith("- ") and not source.startswith("-"):
        translated = translated[2:]
    if translated.endswith(".") and not translated.endswith("..") and source[-1:].isalnum():
        translated = translated[:-1]
    return translated.upper() if readable(source) != source else translated


class LocalModel:
    def __init__(self, folder: Path, prefix: str = ""):
        if cpp_runtime.too_old():                # an exception here, or the end of the whole program a few lines below
            raise RuntimeError("the Microsoft C++ runtime is too old")
        ctranslate2: Any = importlib.import_module("ctranslate2")
        sentencepiece: Any = importlib.import_module("sentencepiece")
        self._prefix = [prefix] if prefix else []
        threads = max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2))
        self._translator = ctranslate2.Translator(str(folder), device="cpu", compute_type="int8", intra_threads=threads)
        self._source = sentencepiece.SentencePieceProcessor(model_file=str(folder / "source.spm"))
        self._target = sentencepiece.SentencePieceProcessor(model_file=str(folder / "target.spm"))

    def translate(self, texts: Sequence[str]) -> List[str]:
        """One translation per text; line breaks inside a text are kept."""
        sentences: List[str] = []                            # of every text
        plan: List[List[Tuple[int, int]]] = []               # for each text, for each of its lines: first and last sentence
        for text in texts:
            lines = []
            for line in text.split("\n"):
                first = len(sentences)
                sentences += split_sentences(line)
                lines.append((first, len(sentences)))
            plan.append(lines)
        done = list(sentences)
        words = [i for i, s in enumerate(sentences) if not _NAME.fullmatch(s)]
        for i, answer in zip(words, self._run([self._tokens(sentences[i]) for i in words])):
            done[i] = tidy(sentences[i], answer)
        return ["\n".join(" ".join(done[a:b]) for a, b in lines) for lines in plan]

    def _tokens(self, sentence: str) -> List[str]:
        return self._prefix + self._source.encode(readable(sentence), out_type=str)[:MAX_SENTENCE_TOKENS] + [END]

    def _run(self, sentences: List[List[str]]) -> List[str]:
        if not sentences:
            return []
        longest = max(len(s) for s in sentences)
        results = self._translator.translate_batch(sentences, beam_size=BEAM_SIZE, max_batch_size=32,
                                                   max_decoding_length=3 * longest + 16)
        return [self._target.decode(r.hypotheses[0]).strip() for r in results]


_loaded: Dict[str, LocalModel] = {}
_lock = threading.Lock()


def load(folder: Path, prefix: str = "") -> LocalModel:
    """The model in ``folder``. Saving the settings builds new engines, which must not load the model again."""
    with _lock:
        key = str(folder)
        if key not in _loaded:
            _loaded[key] = LocalModel(folder, prefix)
        return _loaded[key]


def unload(folder: Path) -> None:
    with _lock:
        _loaded.pop(str(folder), None)
