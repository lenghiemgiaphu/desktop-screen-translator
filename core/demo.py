"""Offline demo: the whole flow on bundled SYNTHETIC UI images, with no keys, no network and no Qt.

``python main.py --demo`` calls :func:`run_demo`. Each scene of ``assets/demo/demo.json`` is a generated image plus the
foreground window it pretends to come from (process name, title). The demo

1. reads the image with an OCR backend if one is installed on this machine (Tesseract, Windows OCR, rapidocr); if none is,
   it says so and uses the KNOWN text of the synthetic image - clearly labelled, it is not OCR;
2. resolves the context (the same rules as the app) and translates with the shipped glossaries (database + starter packs)
   and an in-memory translation memory only. The online backend is replaced by one that refuses: nothing leaves the machine.

Returns text (the caller prints it): core/ never prints.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import config
from core import context_detector as cd
from core import web_context
from core.glossary import KIND_DATABASE, KIND_PACK, Glossary
from core.packs import parse_pack
from core.tm import TranslationMemory
from core.translator import HybridTranslator, Source

DEMO_DIR = config.BASE_DIR / "assets" / "demo"
OCR_UNAVAILABLE = "no OCR backend is installed on this machine"


class OfflineOnly(RuntimeError):
    """Raised by the demo's online backend: the demo never leaves the machine."""


def _refuse(*_args, **_kwargs):
    raise OfflineOnly("the demo uses the glossary and memory only")


@dataclass
class Scene:
    id: str
    image: Path
    process: str
    window_title: str
    host: str
    lines: List[str]
    note: str = ""


@dataclass
class SceneReport:
    scene: Scene
    domain: str
    domain_label: str
    text_source: str                         # "ocr:<backend>" | "known text (not OCR)"
    read_lines: List[str]
    rows: List[Tuple[str, str, str]] = field(default_factory=list)       # (source line, translation or "", how it was answered)


def load_scenes(directory: Path = DEMO_DIR) -> Tuple[List[Scene], dict]:
    doc = json.loads((directory / "demo.json").read_text(encoding="utf-8"))
    scenes = [Scene(id=s["id"], image=directory / s["image"], process=s["process"], window_title=s["window_title"],
                    host=s.get("host", ""), lines=list(s["lines"]), note=s.get("note", "")) for s in doc["scenes"]]
    return scenes, doc


def build_translator(root: Path = config.BASE_DIR, memory_seed: Optional[dict] = None) -> HybridTranslator:
    """Shipped database + starter packs + an in-memory translation memory; the online backend refuses."""
    stores: List[Glossary] = [Glossary(data=json.loads((root / "database.json").read_text(encoding="utf-8")), kind=KIND_DATABASE)]
    for f in sorted((root / "starter_packs").glob("*.cutpack.json")):
        pack = parse_pack(f.read_bytes(), app_version=config.APP_VERSION, path=f)
        stores.append(Glossary(data=pack.entries, kind=KIND_PACK))
    tm = TranslationMemory(None)
    if memory_seed:
        tm.learn(memory_seed["source"], memory_seed["target"], memory_seed["lang"], memory_seed["domain"], engine="demo-seed")
    return HybridTranslator(stores, backend=_refuse, tm=tm)


def detect_ocr() -> Optional[Tuple[str, Callable]]:
    """First OCR backend that works here as (id, recognise(image) -> lines), or None. Never raises."""
    try:
        from core.languages import PREFERRED_OCR_LANGS
        from core.ocr.onnx_ocr import OnnxBackend
        from core.ocr.tesseract import TesseractBackend
        from core.ocr.windows_ocr import WindowsOcrBackend
        from core.ocr_engine import OcrEngine, available_languages
        from typing import Any, List
        candidates: List[Tuple[str, Any]]= []
        tess = config.find_tesseract()
        if tess:
            OcrEngine.set_tesseract(tess)
            candidates.append(("tesseract", TesseractBackend(OcrEngine(lang=available_languages(PREFERRED_OCR_LANGS)))))
        candidates += [("windows", WindowsOcrBackend()), ("onnx", OnnxBackend())]
        for ident, backend in candidates:
            if backend.is_available():
                return ident, (lambda image, b=backend: [t for t in b.recognize(image).texts if t.strip()])
    except Exception:  # noqa: BLE001 - the demo must run without OCR
        return None
    return None


def _how(result) -> str:
    if result.source is Source.GLOSSARY:
        return "glossary (" + (result.origin or "glossary") + ")"
    if result.source is Source.CACHE and result.engine == "memory":
        return "translation memory"
    if result.source is Source.CACHE:
        return "cache"
    return "no offline answer"


def run_scene(scene: Scene, translator: HybridTranslator, target: str,
              ocr: Optional[Tuple[str, Callable]] = None) -> SceneReport:
    resolution = web_context.resolve(scene.process, scene.window_title, scene.host)
    context = resolution.context
    if ocr is not None:
        from PIL import Image
        with Image.open(scene.image) as im:
            read = ocr[1](im.convert("RGB"))
        text_source = f"ocr:{ocr[0]}"
    else:
        read, text_source = list(scene.lines), "known text (not OCR)"
    report = SceneReport(scene, context.domain, context.domain_label, text_source, list(read))
    for src, res in zip(read, translator.translate_texts(read, target, context) if read else []):
        report.rows.append((src, res.translated if res.source is not Source.ERROR else "", _how(res)))
    return report


def run_demo(target: str = "Vietnamese", directory: Path = DEMO_DIR, use_ocr: bool = True) -> str:
    scenes, doc = load_scenes(directory)
    translator = build_translator(memory_seed=doc.get("memory_seed"))
    ocr = detect_ocr() if use_ocr else None
    out = [f"Contextual UI Screen Translator {config.APP_VERSION} - offline demo",
           "Images are SYNTHETIC drawings (not screenshots). Glossary and translation memory only: no key, no network.",
           f"OCR: {ocr[0] if ocr else OCR_UNAVAILABLE + ' -> the known text of each image is used (this is NOT OCR)'}",
           f"Target language: {target}", ""]
    for scene in scenes:
        rep = run_scene(scene, translator, target, ocr)
        out.append(f"[{scene.id}] {scene.process} - \"{scene.window_title}\"  ->  context: {rep.domain_label}")
        out.append(f"  text from: {rep.text_source}   ({scene.image.name})")
        for src, translated, how in rep.rows:
            out.append(f"    {src:<28} => {translated or '-':<30} [{how}]")
        if scene.note:
            out.append(f"  note: {scene.note}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"
