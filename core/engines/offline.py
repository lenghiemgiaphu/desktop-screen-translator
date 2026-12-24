"""Offline translation with Argos Translate (CTranslate2 + Opus-MT models; MIT licence).

``argostranslate`` is imported lazily and is NOT required: without it the engine reports itself
unavailable and the chain skips it. Language packs are downloaded by the user from Settings (size shown,
delete button) - nothing is downloaded automatically. All pack functions accept an injected module so they
are testable without the heavy dependency.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Union

from . import codes
from .base import Capabilities, EngineContext, EngineError, ErrorKind, EngineResult, TranslationEngine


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
    label = "Offline (Argos)"
    capabilities = Capabilities(batch=True, detect_language=False, needs_key=False, offline=True,
                                sends_text_off_device=False)
    rate = 0.0
    timeout = 20.0
    privacy_note = "Runs on this computer with a downloaded language pack; nothing is sent anywhere."

    def __init__(self, argos=None):
        self._argos = argos if argos is not None else load_argos()

    def is_configured(self) -> bool:
        return self._argos is not None and bool(installed_packs(self._argos))

    def has_pair(self, source: str, target: str) -> bool:
        s, t = codes.argos(source), codes.argos(target)
        return any(p.from_code == s and p.to_code == t for p in installed_packs(self._argos))

    def translate_batch(self, texts: Sequence[str], source: str, target: str,
                        context: Optional[EngineContext] = None) -> List[Union[str, EngineResult]]:
        if not self._argos:
            raise EngineError("argostranslate is not installed", ErrorKind.AUTH)
        _pkg, trn = self._argos
        s, t = codes.argos(source if source != "auto" else "en"), codes.argos(target)
        if source == "auto":
            # no detector inside Argos: assume a pack exists for the first installed source of that target
            for p in installed_packs(self._argos):
                if p.to_code == t:
                    s = p.from_code
                    break
        if not self.has_pair(s, t):
            raise EngineError(f"no offline pack for {s}->{t}", ErrorKind.BAD_RESPONSE)
        out: List[Union[str, EngineResult]] = []
        for text in texts:
            try:
                value = (trn.translate(text, s, t) or "").strip()
            except Exception as exc:  # noqa: BLE001
                raise EngineError(f"offline translation failed ({type(exc).__name__})", ErrorKind.BAD_RESPONSE)
            if not value:
                raise EngineError("empty translation", ErrorKind.BAD_RESPONSE)
            out.append(value)
        return out
