"""X4 - watch mode gates on SYNTHETIC streams (RQ4).

    python -m experiments.x4_watch --dev         development seeds, for choosing the constants of core/watch.py
    python -m experiments.x4_watch               the test seeds (run once, after the constants were fixed); needs Tesseract

Every stream is a list of drawn frames, one per grab, with the caption that is fully visible in each. Three policies replay it: ``naive``
reads every grab, ``frame_only`` reads when the picture changed, ``gate`` is ``core.watch.WatchSession``, the code the application runs.
Hypothesis, seeds and verdict rule: docs/research/QUESTIONS.md, RQ4.

LIMITS (written into the result file): the author of the gate also wrote the streams. One font family, invented motion, no video
compression, and the time OCR takes is ignored, although the application skips grabs while it is reading.
"""
from __future__ import annotations

import argparse
import os
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core import watch

from . import stats
from .common import provenance, write_result

KINDS = ("idle", "plain", "typed", "fade", "video")
POLICIES = ("naive", "frame_only", "gate")
DEV_SEEDS = (1, 2, 3)
TEST_SEEDS = tuple(range(101, 113))
SECONDS = 60
SIZE = (640, 96)
TICK = watch.POLL_S
MIN_SAVED, MAX_RECALL_LOSS = 0.70, 0.02
BANNER = "SYNTHETIC STREAMS - mechanism check, not evidence about real screens - NOT FOR REPORTING"
LIMITS = ("Streams written by the author of the gate: one font family, invented motion, no video compression. The time OCR takes is "
          "ignored. Nothing here was measured on a real film, game or desktop.")
SENTENCES = (
    "The bridge is closed until morning", "I can do it before they arrive", "I can't do it before they arrive",
    "HP 99 of 120", "HP 98 of 120", "Bring the lantern and follow me", "Your progress has been saved", "Where did you find this map?",
    "She left the city years ago", "Press the button to open the gate", "Wait for the signal, then run", "Nobody has seen the captain today",
    "We need three more days", "We need four more days", "The shop opens at sunrise", "This door is locked from the other side",
    "You received an old letter", "Tell him the plan has changed", "There is no time to explain", "The storm will reach us tonight",
)

Reader = Callable[[int], Optional[List[str]]]  # number of the frame -> recognised lines, None = OCR failed


@dataclass(frozen=True)
class Stream:
    kind: str
    seed: int
    frames: Tuple[Image.Image, ...]
    visible: Tuple[int, ...]                   # per frame: number of the caption that is fully visible, -1 = none
    captions: Tuple[str, ...]


# --------------------------------------------------------------------------------------------- streams
def _draw(text: str, background: Image.Image, ink: float, outline: bool, caret: bool) -> Image.Image:
    """``ink`` = opacity of the text, 0..1."""
    image = background.copy()
    font = ImageFont.load_default(26)
    if text and ink > 0:
        layer = image.copy()
        ImageDraw.Draw(layer).text((20, 32), text, font=font, fill=(245, 245, 245), stroke_width=2 if outline else 0, stroke_fill=(0, 0, 0))
        image = Image.blend(image, layer, ink)
    if caret:
        ImageDraw.Draw(image).rectangle((604, 34, 606, 62), fill=(230, 230, 230))
    return image


def _video_background(rng: random.Random, noise: np.random.Generator, tick: int) -> Image.Image:
    """Moving bands with noise: no two frames are equal."""
    phase = tick * 0.9 + rng.random() * 0.2
    x, y = np.meshgrid(np.arange(SIZE[0]), np.arange(SIZE[1]))
    level = 90 + 50 * np.sin(x / 70 + phase) + 20 * np.cos(y / 25 - phase) + noise.normal(0, 12, (SIZE[1], SIZE[0]))
    return Image.fromarray(np.clip(level, 0, 255).astype(np.uint8)).convert("RGB")


def make_stream(kind: str, seed: int, seconds: int = SECONDS) -> Stream:
    if kind not in KINDS:
        raise ValueError(kind)
    rng = random.Random(f"{kind}:{seed}")
    noise = np.random.default_rng(seed * 10 + KINDS.index(kind))
    ticks = int(seconds / TICK)
    still = Image.new("RGB", SIZE, (32, 34, 40))
    frames: List[Image.Image] = []
    visible: List[int] = []
    captions: List[str] = []

    def add(text: str, number: int, ink: float = 1.0) -> None:
        tick = len(frames)
        background = _video_background(rng, noise, tick) if kind == "video" else still
        caret = kind in ("idle", "plain") and tick % 4 < 2                          # blinks twice per second
        frames.append(_draw(text, background, ink, kind == "video", caret))
        visible.append(number)

    while len(frames) < ticks:
        previous = captions[-1] if captions else ""
        text = rng.choice([s for s in SENTENCES if s != previous])
        number = len(captions)
        captions.append(text)
        hold = ticks if kind == "idle" else rng.randint(int(1 / TICK), int(5 / TICK))
        if kind == "typed":
            for end in range(rng.randint(4, 7), len(text), 6):
                add(text[:end], -1)
        if kind == "fade":
            for ink in (0.33, 0.67):
                add(text, -1, ink)
        for _ in range(hold):
            add(text, number)
        if kind == "fade":
            for ink in (0.67, 0.33):
                add(text, -1, ink)
        for _ in range(rng.randint(0, 4)):                                          # up to one second without a caption
            add("", -1)
    frames, visible = frames[:ticks], visible[:ticks]
    shown = max(visible) + 1                                                        # a caption cut off by the end does not count
    return Stream(kind, seed, tuple(frames), tuple(visible), tuple(captions[:shown]))


# --------------------------------------------------------------------------------------------- readers
def oracle(stream: Stream) -> Reader:
    """Perfect OCR; an unfinished caption is read as such. For tests and quick runs."""
    return lambda i: [stream.captions[stream.visible[i]]] if stream.visible[i] >= 0 else [f"partial {i}"]


def tesseract(stream: Stream) -> Reader:
    from core.ocr_engine import OcrEngine
    engine = OcrEngine(lang="eng", parallel=False)
    seen: Dict[bytes, Optional[List[str]]] = {}

    def read(i: int) -> Optional[List[str]]:
        key = stream.frames[i].tobytes()
        if key not in seen:
            try:
                seen[key] = list(engine.recognize(stream.frames[i]).texts)
            except Exception:  # noqa: BLE001 - tesseract itself can crash on a noisy picture; counted in ocr_errors
                seen[key] = None
        return seen[key]
    return read


# ---------------------------------------------------------------------------------------------- replay
def replay(stream: Stream, policy: str, read: Reader) -> Dict[str, object]:
    session = watch.WatchSession()
    last_read: Optional[np.ndarray] = None
    calls = errors = 0
    sent: set = set()                                                               # the application's cache answers repeats
    first_read: Dict[int, int] = {}
    correct: set = set()
    gate_s = 0.0
    for i, image in enumerate(stream.frames):
        if policy == "gate":
            started = time.perf_counter()
            due = session.should_read(watch.signature(image), i * TICK)
            gate_s += time.perf_counter() - started
        elif policy == "frame_only":
            frame = watch.signature(image)
            due = last_read is None or watch.differs(frame, last_read)
            if due:
                last_read = frame
        else:
            due = True
        if not due:
            continue
        calls += 1
        texts = read(i)
        number = stream.visible[i]
        if number >= 0:
            first_read.setdefault(number, i)
        if texts is None:
            errors += 1
            if policy == "gate":
                session.failed(i * TICK)
            continue
        verdict = session.text_read(texts) if policy == "gate" else None
        if texts and verdict in (None, watch.NEW):
            sent.add("\n".join(texts))
        if number >= 0 and watch.text_key(texts) == watch.text_key([stream.captions[number]]):
            correct.add(number)
    n = len(stream.captions)
    delays = [(i - stream.visible.index(number)) * TICK for number, i in first_read.items()]
    return {"kind": stream.kind, "seed": stream.seed, "policy": policy, "grabs": len(stream.frames), "captions": n, "ocr_calls": calls,
            "ocr_errors": errors,
            "recall": len(first_read) / n, "read_correctly": len(correct) / n, "texts_sent": len(sent),
            "median_delay_s": statistics.median(delays) if delays else None,
            "gate_ms_per_grab": round(gate_s * 1000 / len(stream.frames), 3) if policy == "gate" else None}


def _one(job: Tuple[str, int, int, bool]) -> List[Dict[str, object]]:
    kind, seed, seconds, real_ocr = job
    stream = make_stream(kind, seed, seconds)
    read = tesseract(stream) if real_ocr else oracle(stream)
    return [replay(stream, policy, read) for policy in POLICIES]


# --------------------------------------------------------------------------------------------- summary
def summarise(rows: Sequence[Dict[str, object]], reps: int, seed: int = 1234) -> List[Dict[str, object]]:
    """One row per kind and gated policy, compared with ``naive`` on the same streams; the CI resamples streams."""
    cell = {(r["kind"], r["seed"], r["policy"]): r for r in rows}
    out: List[Dict[str, object]] = []
    for kind in KINDS:
        seeds = sorted({int(str(r["seed"])) for r in rows if r["kind"] == kind})
        for policy in POLICIES[1:]:
            pairs = [(cell[(kind, s, "naive")], cell[(kind, s, policy)]) for s in seeds]

            def column(name: str, which: int, pairs=pairs) -> List[float]:
                return [float(str(p[which][name])) for p in pairs]
            saved = [1 - g / n for n, g in zip(column("ocr_calls", 0), column("ocr_calls", 1))]
            recall = [g - n for n, g in zip(column("recall", 0), column("recall", 1))]
            s_mean, s_lo, s_hi = stats.bootstrap_mean_ci(saved, seed, reps)
            r_mean, r_lo, r_hi = stats.bootstrap_mean_ci(recall, seed, reps)
            row: Dict[str, object] = {"kind": kind, "policy": policy, "n_streams": len(pairs), "captions": int(sum(column("captions", 0)))}
            for name, value in (("saved", s_mean), ("saved_ci95_lo", s_lo), ("saved_ci95_hi", s_hi), ("recall_diff", r_mean),
                                ("recall_diff_ci95_lo", r_lo), ("recall_diff_ci95_hi", r_hi),
                                ("read_correctly_naive", statistics.mean(column("read_correctly", 0))),
                                ("read_correctly", statistics.mean(column("read_correctly", 1))),
                                ("texts_sent_naive", statistics.mean(column("texts_sent", 0))),
                                ("texts_sent", statistics.mean(column("texts_sent", 1))),
                                ("median_delay_s", statistics.median(column("median_delay_s", 1)))):
                row[name] = None if value is None else round(value, 4)
            out.append(row)
    return out


def h4_verdict(gate_rows: Sequence[Dict[str, object]]) -> Tuple[str, List[str]]:
    """The rule fixed in docs/research/QUESTIONS.md (RQ4) before the first run: every kind must pass both limits."""
    by_kind = {str(r["kind"]): r for r in gate_rows}
    failed = [k for k in KINDS if k not in by_kind or float(str(by_kind[k]["saved_ci95_lo"])) < MIN_SAVED
              or float(str(by_kind[k]["recall_diff_ci95_lo"])) < -MAX_RECALL_LOSS]
    return ("not supported" if failed else "supported"), failed


def execute(quick: bool = False, dev: bool = False, out_dir: Optional[Path] = None, workers: int = 1) -> Path:
    """``quick``: short development streams with perfect OCR (checks that the code runs). Otherwise 60 s streams with Tesseract."""
    seeds: Sequence[int] = DEV_SEEDS[:2] if quick else DEV_SEEDS if dev else TEST_SEEDS
    jobs = [(kind, seed, 15 if quick else SECONDS, not quick) for kind in reversed(KINDS) for seed in seeds]      # the slowest first
    if workers > 1:
        os.environ["OMP_THREAD_LIMIT"] = "1"                                        # one Tesseract thread per worker process
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(_one, jobs))
    else:
        parts = [_one(job) for job in jobs]
    rows = [row for part in parts for row in part]
    summary = summarise(rows, 500 if quick else 5000)
    final = not quick and not dev
    verdict, failed = h4_verdict([r for r in summary if r["policy"] == "gate"]) if final else ("not evaluated on this run", [])
    meta = provenance()
    meta["quick"] = quick
    if not quick:
        import pytesseract
        meta["tesseract"] = str(pytesseract.get_tesseract_version())
    payload = {"limits": LIMITS, "h4_verdict": verdict, "h4_failed_kinds": failed, "seeds": list(seeds),
               "ocr": "perfect (invented)" if quick else "tesseract",
               "constants": {k: getattr(watch, k) for k in ("POLL_S", "SETTLE_S", "MAX_WAIT_S", "CELL_PX", "CELL_CHANGED", "MAX_KNOWN")}}
    return write_result("x4_watch_dev" if dev else "x4_watch", meta, payload, {"summary": summary, "streams": rows}, BANNER, out_dir)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = ap.parse_args(argv)
    path = execute(args.quick, args.dev, args.out, args.workers)
    print(path.with_name(path.stem + "_summary.csv").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
