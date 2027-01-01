"""Offline translation: downloaded OPUS-MT models (:mod:`core.offline_models`) first, Argos Translate packs second.

``argostranslate`` is imported lazily and is NOT required: it serves people who already have packs of other languages.
Without a model and without a pack the engine reports itself unavailable and the chain skips it. Nothing is downloaded
automatically. All pack functions accept an injected module so they are testable without the heavy dependency.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from .. import offline_models
from ..offline_models import ModelStore, OfflineModel
from . import codes, local_model
from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine
from .mymemory import source_code

TEST_WORDS = {"en": "Settings", "zh": "\u8bbe\u7f6e"}


def load_argos(module_name: str = "argostranslate"):
    """Return ``(package, translate)`` modules or ``None`` when Argos is not installed."""
    try:
        pkg = importlib.import_module(module_name + ".package")
        trn = importlib.import_module(module_name + ".translate")
        return pkg, trn
    except Exception:  # noqa: BLE001
        return None


@dataclass(frozen=True)
class PackInfo:
    from_code: str
    to_code: str
    size_mb: float
    installed: bool
    ref: Any = None                      # the argostranslate package object (it has .download())


def _size_mb(pkg) -> float:
    for attr in ("package_size", "size"):
        value = getattr(pkg, attr, None)
        if isinstance(value, (int, float)) and value > 0:
            return round(float(value) / (1024 * 1024) if value > 4096 else float(value), 1)
    return 0.0


def installed_packs(argos=None) -> List[PackInfo]:
    mods = argos or load_argos()
    if not mods:
        return []
    pkg, _trn = mods
    return [PackInfo(p.from_code, p.to_code, _size_mb(p), True, p) for p in pkg.get_installed_packages()]


def available_packs(argos=None) -> List[PackInfo]:
    """The downloadable index (needs network; call from a worker thread)."""
    mods = argos or load_argos()
    if not mods:
        return []
    pkg, _trn = mods
    pkg.update_package_index()
    have = {(p.from_code, p.to_code) for p in pkg.get_installed_packages()}
    return [PackInfo(p.from_code, p.to_code, _size_mb(p), (p.from_code, p.to_code) in have, p)
            for p in pkg.get_available_packages()]


def install_pack(info: PackInfo, argos=None) -> None:
    mods = argos or load_argos()
    if not mods:
        raise EngineError("argostranslate is not installed", ErrorKind.AUTH)
    pkg, _trn = mods
    pkg.install_from_path(info.ref.download())


def delete_pack(info: PackInfo, argos=None) -> None:
    mods = argos or load_argos()
    if not mods:
        return
    pkg, _trn = mods
    pkg.uninstall(info.ref)


class OfflineEngine(TranslationEngine):
    id = "offline"
    label = "Offline"
    capabilities = Capabilities(batch=True, detect_language=False, needs_key=False, offline=True,
                                sends_text_off_device=False)
    rate = 0.0
    timeout = 20.0
    pause_after_errors = False           # three lines in a language without a model must not stop the others
    privacy_note = "Runs on this computer with a downloaded model; nothing is sent anywhere."

    def __init__(self, argos=None, store: Optional[ModelStore] = None):
        self._argos = argos if argos is not None else load_argos()
        self._store = store

    def is_configured(self) -> bool:
        return bool(self._models()) or (self._argos is not None and bool(installed_packs(self._argos)))

    def _models(self) -> List[OfflineModel]:
        return self._store.installed() if self._store is not None and local_model.runtime_available() else []

    def _model(self, source: str, target: str) -> Optional[OfflineModel]:
        model = offline_models.find(source, target)
        return model if model is not None and model in self._models() else None

    def has_pair(self, source: str, target: str) -> bool:
        s, t = codes.argos(source), codes.argos(target)
        return any(p.from_code == s and p.to_code == t for p in installed_packs(self._argos))

    def warm_up(self) -> None:
        """The libraries only: a model takes memory, and another engine may answer first."""
        if self._models():
            local_model.preload()

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        """Lines may be in several languages. A line without a model comes back empty, so the next engine gets only that line."""
        out: List[str] = [""] * len(texts)
        groups: Dict[str, List[int]] = {}
        for i, text in enumerate(texts):
            groups.setdefault(source_code(text) if source == "auto" else source, []).append(i)
        missing = []
        for spoken, where in groups.items():
            lines = [texts[i] for i in where]
            model = self._model(spoken, target)
            if spoken == target:
                answers = lines                              # already in the target language
            elif model is not None and self._store is not None:
                answers = self._with_model(self._store.path(model), model.prefix, lines)
            elif self._argos and self.has_pair(spoken, target):
                answers = self._with_argos(lines, spoken, target)
            else:
                missing.append(spoken)
                continue
            for i, answer in zip(where, answers):
                out[i] = answer
        if len(missing) == len(groups) and missing:
            raise EngineError(f"no offline model for {missing[0]}->{target}", ErrorKind.BAD_RESPONSE)
        return list(out)

    @staticmethod
    def _with_model(folder: Path, prefix: str, lines: Sequence[str]) -> List[str]:
        try:
            return local_model.load(folder, prefix).translate(lines)
        except Exception as exc:  # noqa: BLE001 - a library or a model that does not load must not stop the chain
            raise EngineError(f"offline translation failed ({type(exc).__name__})", ErrorKind.BAD_RESPONSE) from exc

    def _with_argos(self, lines: Sequence[str], source: str, target: str) -> List[str]:
        _pkg, trn = self._argos
        try:
            return [(trn.translate(text, codes.argos(source), codes.argos(target)) or "").strip() for text in lines]
        except Exception as exc:  # noqa: BLE001
            raise EngineError(f"offline translation failed ({type(exc).__name__})", ErrorKind.BAD_RESPONSE) from exc

    def test_connection(self) -> str:
        """Translate one word with the first model or pack."""
        models = self._models()
        pair = (models[0].source, models[0].target) if models else next(
            ((p.from_code, p.to_code) for p in installed_packs(self._argos)), ("en", "vi"))
        return str(self.translate_batch([TEST_WORDS.get(pair[0], "Settings")], *pair)[0])
