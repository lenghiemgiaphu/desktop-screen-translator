#!/usr/bin/env python3
"""Where the time goes between releasing the mouse and seeing the translation. Needs PyQt5 and Tesseract.

    python scripts/measure_latency.py                                  # about a minute; prints Markdown
    python scripts/measure_latency.py --json after.json                # also keep every single measurement
    python scripts/measure_latency.py --compare before.json after.json # ratio per case, interval, same output?
    python scripts/measure_latency.py --cold --json before.json        # as if the hotkey did not start Tesseract early
    python scripts/measure_latency.py --two                            # two scans at the same time
    python scripts/measure_latency.py --google                         # real Google, sends only the synthetic text below
    python scripts/measure_latency.py --offline                        # the downloaded OPUS-MT model (Settings) translates
    python scripts/measure_latency.py --screens --offline              # the annotated real screenshots of data/screens/, once each

It runs the real crop, popup, worker thread, OCR, translator and cards on seeded SYNTHETIC screens, or on real ones (RQ3c). No window appears
(Qt's offscreen platform) and no user file is read or written. By default the translation engine answers at once, so
the total is the time this computer needs; the network comes on top. The rules for accepting an optimisation are in
docs/PERFORMANCE.md.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import json
import math
import os
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw  # noqa: E402

SCREEN = (1920, 1080)
TIMEOUT_S = 60
GAP_MS = 4000
DRAG_MS = 300                  # assumed time between the hotkey and the release of the mouse; short on purpose
# (name in the report, indentation = "part of the stage above")
STAGES = (("crop", "Cut the area out of the screenshot"), ("popup", "Build and show the popup"),
          ("ocr", "OCR"), ("ocr.check", "- look for usable OCR engines"), ("ocr.prepare", "- prepare the image"),
          ("ocr.tesseract", "- Tesseract passes (sum)"), ("ocr.layout", "- words to lines and blocks"),
          ("translate", "Translate (stores, memory, engine)"),
          ("translate.engine", "- translation engine"), ("render", "Build the cards"))


# ---------------------------------------------------------------- synthetic screens
def _panel(size: Tuple[int, int], theme, rows: List[str], font_px: int, pitch: int, columns: int = 1) -> Image.Image:
    import benchmark as bench
    image = Image.new("RGB", size, theme[0])
    draw, font = ImageDraw.Draw(image), bench.find_font(bench.SANS, font_px)
    per_column = max(1, (size[1] - 20) // pitch)
    for i, row in enumerate(rows[:per_column * columns]):
        x = 16 + (i // per_column) * (size[0] // columns)
        draw.text((x, 10 + (i % per_column) * pitch), row, font=font, fill=theme[1])
    return image


def build_cases(seed: int) -> Dict[str, Image.Image]:
    import benchmark as bench
    rng = random.Random(seed)
    labels = [label for label, _ in bench.MENU] + bench.IDE_LINES
    text = [line for s in bench.SENTENCES for line in bench._wrap(bench.find_font(bench.SANS, 15), s, 820)]
    return {
        "button (90x30)": _panel((90, 30), bench.LIGHT[1], ["Settings"], 13, 30),
        "menu, light": bench.case_light_menu(rng).image,
        "menu, dark": bench.case_dark_menu(rng).image,
        "IDE, dark": bench.case_dark_ide(rng).image,
        "code, dark": bench.case_dark_code(rng).image,
        "paragraph": bench.case_paragraph(rng).image,
        "small font": bench.case_small_font(rng).image,
        "article (900x420)": _panel((900, 420), bench.LIGHT[0], text * 2, 15, 24),
        "settings page (1200x700)": _panel((1200, 700), bench.DARK[2], rng.sample(labels, 24), 15, 48, columns=2),
    }


def real_screens() -> Tuple[Dict[str, Image.Image], Dict[str, str]]:
    """The annotated screenshots, and the category of each. Accuracy is not looked at, so both splits are used."""
    import screens_tools as st
    rows = st.read_annotations()
    if not rows:
        raise SystemExit("NOT RUN: data/screens/ contains no annotated screenshots")
    problems = st.check_rows(rows)
    if problems:
        raise SystemExit(f"NOT RUN: {len(problems)} problems, see scripts/screens_tools.py check: {problems[0]}")
    images = {}
    for r in rows:
        with Image.open(st.DATA / r["image"]) as im:
            images[r["id"]] = im.convert("RGB")
    return images, {r["id"]: r["category"] for r in rows}


# ---------------------------------------------------------------- timers
class Clock:
    """Adds up the time spent in wrapped functions, for the scan that is running."""

    def __init__(self) -> None:
        self.ms: Dict[str, float] = {}
        self.calls: Dict[str, int] = {}

    def reset(self) -> None:
        self.ms, self.calls = {}, {}

    def add(self, stage: str, started: float) -> None:
        self.ms[stage] = self.ms.get(stage, 0.0) + (time.perf_counter() - started) * 1000.0
        self.calls[stage] = self.calls.get(stage, 0) + 1

    def wrap(self, owner, name: str, stage: str) -> None:
        setattr(owner, name, self.timed(getattr(owner, name), stage))

    def timed(self, inner: Callable, stage: str) -> Callable:
        @functools.wraps(inner)
        def run(*args, **kwargs):
            started = time.perf_counter()
            try:
                return inner(*args, **kwargs)
            finally:
                self.add(stage, started)
        return run


def cpu_seconds() -> float:
    """This process and its finished children. Windows does not report the children: there the value is not used."""
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


# ---------------------------------------------------------------- one run
def make_services(folder: Path, engine: Callable, language: str):
    from PyQt5.QtCore import QThreadPool

    import config as cfg_mod
    from core.glossary import KIND_DATABASE, KIND_GLOSSARY, Glossary
    from core.history import HistoryStore
    from core.languages import PREFERRED_OCR_LANGS
    from core.ocr_engine import OcrEngine, available_languages
    from core.translator import HybridTranslator
    from ui.app_extras import build_ocr
    from ui.services import AppServices

    config = cfg_mod.Config(folder / "config.json")
    config.update(last_target_lang="Vietnamese")
    tesseract = cfg_mod.find_tesseract("")
    if not tesseract:
        raise SystemExit("Tesseract was not found: nothing to measure")
    OcrEngine.set_tesseract(tesseract)
    cfg_mod.configure_tessdata(tesseract)
    ocr = build_ocr(config)
    ocr.lang = available_languages(PREFERRED_OCR_LANGS) if language == "installed" else language
    shutil.copy(ROOT / "database.json", folder / "database.json")
    database = Glossary(folder / "database.json", kind=KIND_DATABASE)
    glossary = Glossary(folder / "glossary.json", kind=KIND_GLOSSARY)
    translator = HybridTranslator([glossary, database], backend=engine)
    return AppServices(config, glossary, translator, ocr, HistoryStore(folder / "history.json", 100),
                       QThreadPool.globalInstance(), database=database)


def scan(app, services, clock: Clock, image: Image.Image, drag_ms: int, cold: bool) -> dict:
    """One capture, as ``SnippingWidget.mouseReleaseEvent`` and ``AppController.on_captured`` do it."""
    from PyQt5.QtCore import QRect
    from PyQt5.QtGui import QImage, QPixmap

    from core.context_detector import AppContext
    from ui.jobs import FuncJob, JobSignals
    from ui.overlay import MultiLineOverlay
    from ui.snipper import SnippingWidget

    class Screen:                                   # the crop only asks a screen where it is
        @staticmethod
        def geometry() -> QRect:
            return QRect(0, 0, width, height)

    width, height = max(SCREEN[0], image.width + 200), max(SCREEN[1], image.height + 150)
    desktop = Image.new("RGB", (width, height), "#7a8a99")
    desktop.paste(image, (200, 150))
    raw = desktop.tobytes()
    pixmap = QPixmap.fromImage(QImage(raw, width, height, width * 3, QImage.Format_RGB888))
    snipper = SnippingWidget(services.config)
    app.processEvents()
    cpu = cpu_seconds()
    warm_up = getattr(services.ocr, "warm_up", None)
    if warm_up is not None and not cold:            # what the hotkey starts; 4.2.0 and older have no such step
        services.pool.start(FuncJob("prepare", warm_up, JobSignals()))
    time.sleep(drag_ms / 1000.0)
    snipper._shots = [(Screen(), pixmap)]
    area = QRect(200, 150, image.width, image.height)
    services.translator.cache.clear()               # every scan is a first scan of this text

    clock.reset()
    started = time.perf_counter()
    crop = snipper._crop(area)
    clock.add("crop", started)
    mark = time.perf_counter()
    overlay = MultiLineOverlay(services, rect=area, image=crop, context=AppContext())
    done: List[bool] = []
    overlay.results_ready.connect(lambda: done.append(True))
    overlay.signals.failed.connect(lambda _job, _kind, message: done.append(False))
    overlay.show()
    clock.add("popup", mark)
    while not done:
        app.processEvents()
        time.sleep(0.0005)
        if time.perf_counter() - started > TIMEOUT_S:
            raise SystemExit("a scan did not finish")
    overlay.repaint()
    total = (time.perf_counter() - started) * 1000.0
    if not done[0]:
        raise SystemExit("a scan failed; see the log")
    services.pool.waitForDone()                     # work that goes on after the result still costs CPU time
    cpu = (cpu_seconds() - cpu) * 1000.0
    seen = [[b.text, b.bbox] for b in overlay.last_ocr.blocks] + [[r.source_text, r.translated] for r in overlay.results]
    if getattr(services.translator.backend, "__wrapped__", None) is not instant_engine:
        seen = seen[:len(overlay.last_ocr.blocks)]  # a real service may word its answer differently each time
    overlay.close()
    overlay.deleteLater()
    snipper.deleteLater()
    app.processEvents()
    return {"total": total, "cpu": cpu, "stages": dict(clock.ms), "passes": clock.calls.get("ocr.tesseract", 0),
            "lines": len(overlay.texts), "output": hashlib.sha256(json.dumps(seen).encode()).hexdigest()[:16]}


def instant_engine(text: str, _source: str, _target: str) -> str:
    return "\n".join("VI:" + line for line in text.split("\n"))


def offline_engine() -> Callable:
    """The OPUS-MT model that the application downloaded, loaded before the first scan as in the running application."""
    import config as cfg_mod
    from core import offline_models
    from core.engines import local_model
    model = offline_models.find("en", "vi")
    store = offline_models.ModelStore(cfg_mod.data_dir() / offline_models.FOLDER)
    if model is None or not store.is_installed(model) or not local_model.runtime_available():
        raise SystemExit("NOT RUN: download the English to Vietnamese model first (Settings > Translation engines > Offline)")
    loaded = local_model.load(store.path(model), model.prefix)
    loaded.translate(["Open"])

    def translate(text: str, _source: str, _target: str) -> str:
        return loaded.translate([text])[0]
    return translate


def measure(rounds: int, seed: int, engine: str, language: str, drag_ms: int = DRAG_MS,
            cold: bool = False, gap_ms: int = GAP_MS, screens: bool = False) -> dict:
    from PyQt5.QtCore import qInstallMessageHandler
    from PyQt5.QtWidgets import QApplication

    import core.ocr.selector as selector
    import core.ocr_engine as ocr_engine
    from core.engines.google import default_backend
    from core.translator import HybridTranslator
    from ui.overlay import MultiLineOverlay

    qInstallMessageHandler(lambda *_: None)         # the offscreen platform complains about every raise()
    app = QApplication.instance() or QApplication([])
    clock = Clock()
    clock.wrap(selector.AutoOcr, "recognize", "ocr")
    clock.wrap(selector, "plan_backends", "ocr.check")
    clock.wrap(ocr_engine, "preprocess", "ocr.prepare")
    clock.wrap(ocr_engine, "layout_blocks", "ocr.layout")
    clock.wrap(ocr_engine.OcrEngine, "_run_pass", "ocr.tesseract")
    clock.wrap(HybridTranslator, "translate_texts", "translate")
    clock.wrap(MultiLineOverlay, "render_results", "render")
    cases, categories = real_screens() if screens else (build_cases(seed), {})
    answer = {"google": lambda: default_backend, "offline": offline_engine, "instant": lambda: instant_engine}[engine]()
    order, rng = list(cases), random.Random(seed)
    scans: Dict[str, List[dict]] = {name: [] for name in cases}
    with contextlib.ExitStack() as stack:
        folder = Path(tempfile.mkdtemp(prefix="latency-"))
        stack.callback(shutil.rmtree, folder, True)
        services = make_services(folder, clock.timed(answer, "translate.engine"), language)
        if not cold and hasattr(services.ocr, "keep_ready"):     # like the application after its start
            services.ocr.keep_ready = True
            services.ocr.warm_up()
        else:
            gap_ms = 0
        time.sleep(gap_ms / 1000.0)
        stack.callback(getattr(services.ocr, "cool_down", int))
        first = scan(app, services, clock, cases[order[min(1, len(order) - 1)]], drag_ms, cold)
        for _ in range(rounds):
            rng.shuffle(order)
            for name in order:
                time.sleep(gap_ms / 1000.0)              # the user reads; the next process loads
                scans[name].append(scan(app, services, clock, cases[name], drag_ms, cold))
    return {"meta": {"system": f"{platform.system()} {platform.release()}", "python": platform.python_version(),
                     "cores": os.cpu_count(), "ocr_languages": services.ocr.lang, "engine": engine,
                     "rounds": rounds, "seed": seed, "drag_ms": drag_ms, "cold": cold, "gap_ms": 0 if cold else gap_ms, "first_scan_ms": first["total"], "data": "REAL screenshots" if screens else "SYNTHETIC screens",
                     "categories": categories},
            "scans": scans}


def measure_two(rounds: int, seed: int, language: str) -> str:
    """Two scans at the same time, as when watch mode reads during a capture; plus one scan of a full screen."""
    from concurrent.futures import ThreadPoolExecutor

    import benchmark as bench
    cases = build_cases(seed)
    rows = [line for s in bench.SENTENCES for line in bench._wrap(bench.find_font(bench.SANS, 15), s, 820)] * 6
    cases["full screen"] = _panel(SCREEN, bench.LIGHT[0], rows, 15, 24, columns=2)
    out = ["| Case | One scan ms | Two at once ms | Failed scans | Text |", "| :-- | --: | --: | --: | :-- |"]
    folder = Path(tempfile.mkdtemp(prefix="latency-"))
    try:
        ocr = make_services(folder, instant_engine, language).ocr
        with ThreadPoolExecutor(2) as pool:
            for name, image in cases.items():
                times: Dict[int, List[float]] = {1: [], 2: []}
                texts, failed = set(), 0
                for _ in range(rounds):
                    for count in (1, 2):
                        started = time.perf_counter()
                        for job in [pool.submit(ocr.recognize, image) for _ in range(count)]:
                            try:
                                texts.add(job.result().full_text)
                            except RuntimeError:            # Tesseract's time-out
                                failed += 1
                        times[count].append((time.perf_counter() - started) * 1000.0)
                mark = hashlib.sha256("|".join(sorted(texts)).encode()).hexdigest()[:8]
                out.append(f"| {name} | {statistics.median(times[1]):.0f} | {statistics.median(times[2]):.0f} | {failed} | {mark} |")
    finally:
        shutil.rmtree(folder, True)
    return "\n".join(out)


# ---------------------------------------------------------------- reports
def p95(values: List[float]) -> float:
    """Nearest rank: always a time that was measured."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def report(result: dict) -> str:
    meta, scans = result["meta"], result["scans"]
    med = statistics.median
    if meta.get("categories"):                      # one row per category: single screenshots say little
        groups: Dict[str, List[dict]] = {}
        for name, rows in scans.items():
            groups.setdefault(f"{meta['categories'][name]} ({list(meta['categories'].values()).count(meta['categories'][name])} images)", []).extend(rows)
        scans = dict(sorted(groups.items()))
    every = [s for rows in scans.values() for s in rows]
    out = [f"{meta['system']}, Python {meta['python']}, {meta['cores']} cores, OCR languages {meta['ocr_languages']}, "
           f"engine: {meta['engine']}, {meta['rounds']} scans per case, "
           f"{meta['drag_ms']} ms from the hotkey to the release, {meta.get('gap_ms', 0)} ms between captures. {meta.get('data', 'SYNTHETIC screens')}.", "",
           "| Case | Lines | Passes | Median ms | p95 ms | Slowest ms |", "| :-- | --: | --: | --: | --: | --: |"]
    for name, rows in scans.items():
        out.append(f"| {name} | {med(r['lines'] for r in rows):g} | {med(r['passes'] for r in rows):g} | {med(r['total'] for r in rows):.0f} "
                   f"| {p95([r['total'] for r in rows]):.0f} | {max(r['total'] for r in rows):.0f} |")
    whole = sum(r["total"] for r in every)
    out += ["", "| Stage | Median ms | p95 ms | Share of all time |", "| :-- | --: | --: | --: |"]
    for key, label in STAGES:
        values = [r["stages"].get(key, 0.0) for r in every]
        out.append(f"| {label} | {med(values):.1f} | {p95(values):.1f} | {100 * sum(values) / whole:.0f} % |")
    out.append(f"| **Total** | **{med(r['total'] for r in every):.0f}** | **{p95([r['total'] for r in every]):.0f}** | 100 % |")
    return "\n".join(out + ["", f"First scan after the start: {meta['first_scan_ms']:.0f} ms."])


def _ratio(before: Dict[str, List[float]], after: Dict[str, List[float]]) -> float:
    logs = [math.log(statistics.median(after[n]) / statistics.median(before[n])) for n in before]
    return math.exp(statistics.fmean(logs))


def compare(before: dict, after: dict, reps: int = 2000, seed: int = 1234) -> dict:
    """The decision rule of docs/PERFORMANCE.md, except the parts a program cannot see (privacy)."""
    names = [n for n in before["scans"] if n in after["scans"]]
    old, new = ({n: [s["total"] for s in r["scans"][n]] for n in names} for r in (before, after))
    rng = random.Random(seed)

    def draw(data: Dict[str, List[float]]) -> Dict[str, List[float]]:
        return {n: rng.choices(v, k=len(v)) for n, v in data.items()}
    boot = sorted(_ratio(draw(old), draw(new)) for _ in range(reps))
    med = statistics.median
    cases = [{"case": n, "before": med(old[n]), "after": med(new[n]),
              "same_output": len({s["output"] for r in (before, after) for s in r["scans"][n]}) == 1} for n in names]
    cpu = [sum(med(s["cpu"] for s in r["scans"][n]) for n in names) for r in (before, after)]
    ratio, high = _ratio(old, new), boot[int(0.975 * reps) - 1]
    saved = med(c["before"] - c["after"] for c in cases)
    return {"cases": cases, "ratio": ratio, "low": boot[int(0.025 * reps)], "high": high, "saved_ms": saved,
            "cpu_ratio": cpu[1] / cpu[0] if cpu[0] and not before["meta"].get("system", "").startswith("Windows") else None,
            "same_output": all(c["same_output"] for c in cases),
            "gain": (ratio <= 0.95 or saved >= 10) and high < 1,
            "victims": [c["case"] for c in cases if c["after"] > 1.05 * c["before"] and c["after"] > c["before"] + 10]}


def comparison_text(c: dict) -> str:
    out = ["| Case | Before ms | After ms | Ratio | Same output |", "| :-- | --: | --: | --: | :-- |"]
    out += [f"| {r['case']} | {r['before']:.0f} | {r['after']:.0f} | {r['after'] / r['before']:.2f} | "
            f"{'yes' if r['same_output'] else '**NO**'} |" for r in c["cases"]]
    return "\n".join(out + ["", f"Ratio {c['ratio']:.3f} [{c['low']:.3f}, {c['high']:.3f}], {c['saved_ms']:.0f} ms saved on the "
                            f"median case, CPU {'x%.2f' % c['cpu_ratio'] if c['cpu_ratio'] else 'not reported by Windows'}, slower cases: {', '.join(c['victims']) or 'none'}, "
                            f"same output: {'yes' if c['same_output'] else 'NO'}, enough gain: {'yes' if c['gain'] else 'NO'}."])


def merge(paths: List[str]) -> dict:
    """Several runs of the same code as one (alternating processes)."""
    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    meta = {**runs[0]["meta"], "rounds": sum(r["meta"]["rounds"] for r in runs)}
    return {"meta": meta, "scans": {n: [s for r in runs for s in r["scans"][n]] for n in runs[0]["scans"]}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rounds", type=int, help="scans per case (default 8; with --screens 1)")
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--lang", default="installed", help="Tesseract languages, e.g. eng; default: like the application")
    parser.add_argument("--drag", type=int, default=DRAG_MS, metavar="MS", help="time from the hotkey to the release of the mouse")
    parser.add_argument("--gap", type=int, default=GAP_MS, metavar="MS", help="time between two captures, when nothing is measured")
    parser.add_argument("--cold", action="store_true", help="do not start Tesseract early")
    parser.add_argument("--screens", action="store_true", help="the annotated real screenshots instead of the drawn ones")
    engines = parser.add_mutually_exclusive_group()
    engines.add_argument("--google", action="store_true", help="use the real Google service (network)")
    engines.add_argument("--offline", action="store_true", help="use the downloaded offline model")
    parser.add_argument("--two", action="store_true", help="instead: two scans at the same time")
    parser.add_argument("--json", metavar="FILE", help="write every measurement to FILE")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="files of --json, several joined by a comma")
    args = parser.parse_args()
    if args.screens and (args.google or args.two):
        parser.error("--screens works without --google (the text of a screenshot is not sent anywhere) and without --two")
    args.rounds = args.rounds or (1 if args.screens else 8)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.compare:
        print(comparison_text(compare(*(merge(p.split(",")) for p in args.compare))))
        return 0
    if args.two:
        print(measure_two(args.rounds, args.seed, args.lang))
        return 0
    result = measure(args.rounds, args.seed, "google" if args.google else "offline" if args.offline else "instant", args.lang,
                     args.drag, args.cold, args.gap, args.screens)
    print(report(result))
    if args.json:
        Path(args.json).write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
