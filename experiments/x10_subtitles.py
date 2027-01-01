"""X10 - reading subtitles on a moving background, SYNTHETIC streams (RQ9).

    python -m experiments.x10_subtitles --dev         development seeds, for choosing the constants of core/subtitles.py
    python -m experiments.x10_subtitles               the test seeds (run once, after the constants were fixed); needs Tesseract
    python -m experiments.x10_subtitles --second      new seeds, after one fault was repaired (results/x10_subtitles_second*)

Two policies replay the same grabs: ``gate`` is the Watch mode of 4.3.1 (``core.watch.WatchSession`` and the normal text recognition),
``subtitles`` is ``core.subtitles.SubtitleSession``, the code the application runs. A reading blocks the next ``BUSY`` grabs for both.
Hypothesis, seeds and verdict rule: docs/research/QUESTIONS.md, RQ9.

LIMITS (written into the result file): the author of the method also wrote the streams; nothing here is a real film.
"""
from __future__ import annotations

import argparse
import io
import os
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core import subtitles, watch

from . import stats
from .common import provenance, write_result

KINDS = ("still", "pan", "action", "bright", "noise")
POLICIES = ("gate", "subtitles")
DEV_SEEDS = (1, 2, 3, 4)
TEST_SEEDS = tuple(range(201, 213))
SECOND_SEEDS = tuple(range(301, 313))          # RQ9, second run: after the fault that the first one showed was repaired
SECONDS = 30
SIZE = (900, 130)
TICK = watch.POLL_S
BUSY = 2                                       # grabs that are missed while a picture is read and translated
MIN_READ, MIN_GAIN, MAX_TEXTS = 0.80, 0.20, 1.5
DEV_FONTS = ("DejaVuSans.ttf", "LiberationSans-Regular.ttf")
TEST_FONTS = DEV_FONTS + ("NotoSans-Regular.ttf",)
BANNER = "SYNTHETIC STREAMS - mechanism check, not evidence about real films - NOT FOR REPORTING"
LIMITS = ("Streams written by the author of the method: invented scenes and motion, still-picture compression, light text with a dark edge. "
          "English only. Translation is not tested. Nothing here was measured on a real film or desktop.")
DEV_SENTENCES = (
    "The bridge is closed until morning.", "I can't do it before they arrive.", "Bring the lantern and follow me!", "Where did you find this map?",
    "She left the city twelve years ago.", "Nobody has seen the captain today.", "We need three more days.", "This door is locked from the other side.",
    "Tell him the plan has changed.", "There is no time to explain.", "The storm will reach us tonight.", "You never told me her name.",
)
TEST_SENTENCES = (
    "Did anyone follow you here?", "My father built this house himself.", "Put the gun down and turn around.", "It's not what you think.",
    "We have to leave before sunrise.", "How long have you known about this?", "The train to Vienna leaves at nine.", "I thought you were dead!",
    "Just give me five minutes alone.", "Your brother is waiting outside.", "They will never believe us.", "Keep your voice down, please.",
    "What happened to the other ship?", "I promised her I would come back.", "That was the last time I saw him.", "Open the window, quickly!",
)


@dataclass(frozen=True)
class Stream:
    kind: str
    seed: int
    frames: Tuple[Image.Image, ...]
    visible: Tuple[int, ...]                   # per frame: number of the caption on it, -1 = none
    captions: Tuple[str, ...]


# --------------------------------------------------------------------------------------------- streams
def _scene(noise: np.random.Generator, size: Tuple[int, int], bright: bool) -> np.ndarray:
    """Coloured 1/f noise with light spots."""
    w, h = size
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
    falloff = 1 / np.maximum(np.hypot(fx, fy), 1 / max(w, h))

    def layer() -> np.ndarray:
        field = np.fft.irfft2(np.fft.rfft2(noise.normal(size=(h, w))) * falloff, s=(h, w))
        return (field - field.mean()) / field.std()
    shared = layer()
    level, contrast = (175, 40) if bright else (95, 45)
    picture = np.stack([level + contrast * (0.85 * shared + 0.5 * layer()) for _ in range(3)], axis=2)
    yy, xx = np.mgrid[0:h, 0:w]
    for _ in range(w * h // 25000):                                                 # lamps, reflections
        x, y, r = noise.integers(0, w), noise.integers(0, h), noise.uniform(3, 14)
        picture += (160 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / r ** 2))[:, :, None]
    return np.clip(picture, 0, 255).astype(np.uint8)


class _Film:
    """The picture behind the captions, one call for each grab."""

    def __init__(self, kind: str, rng: random.Random, noise: np.random.Generator):
        self.kind, self.rng, self.noise, self.tick = kind, rng, noise, 0
        self._cut()

    def _cut(self) -> None:
        w, h = SIZE
        self.scene = _scene(self.noise, (w * 2, h * 3), self.kind == "bright")
        self.x, self.y = float(self.rng.randint(0, w)), float(self.rng.randint(0, h * 2))
        speed = {"still": 0.0, "pan": 6.0, "bright": 6.0, "action": 45.0, "noise": 0.0}[self.kind]
        self.dx, self.dy = self.rng.choice((-1, 1)) * speed * self.rng.uniform(0.6, 1.4), speed * self.rng.uniform(-0.3, 0.3)
        self.next_cut = self.tick + self.rng.randint(6, 16)

    def grab(self) -> Image.Image:
        w, h = SIZE
        if self.kind == "noise":
            x, y = np.meshgrid(np.arange(w), np.arange(h))
            phase = self.tick * 0.9
            level = 90 + 50 * np.sin(x / 70 + phase) + 20 * np.cos(y / 25 - phase) + self.noise.normal(0, 12, (h, w))
            picture = np.repeat(np.clip(level, 0, 255).astype(np.uint8)[:, :, None], 3, axis=2)
        else:
            if self.kind == "action" and self.tick >= self.next_cut:
                self._cut()
            rows, cols = (np.arange(h) + int(self.y)) % self.scene.shape[0], (np.arange(w) + int(self.x)) % self.scene.shape[1]
            grain = self.noise.normal(0, 3, (h, w, 1))
            picture = np.clip(self.scene[np.ix_(rows, cols)] + grain, 0, 255).astype(np.uint8)
            self.x, self.y = self.x + self.dx, self.y + self.dy
        self.tick += 1
        return Image.fromarray(picture)


def _font(name: str, size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


def _write(image: Image.Image, text: str, font, colour: Tuple[int, int, int], edge: str) -> Image.Image:
    draw = ImageDraw.Draw(image, "RGBA")
    centre = (SIZE[0] // 2, SIZE[1] // 2)
    place = {"font": font, "anchor": "mm", "align": "center", "spacing": 6}
    if edge == "box":
        left, top, right, bottom = draw.multiline_textbbox(centre, text, **place)
        draw.rectangle((left - 10, top - 6, right + 10, bottom + 6), fill=(0, 0, 0, 150))
        draw.multiline_text(centre, text, fill=colour, **place)
    elif edge == "shadow":
        draw.multiline_text((centre[0] + 2, centre[1] + 2), text, fill=(0, 0, 0, 220), stroke_width=1, stroke_fill=(0, 0, 0, 220), **place)
        draw.multiline_text(centre, text, fill=colour, stroke_width=1, stroke_fill=(0, 0, 0), **place)
    else:
        draw.multiline_text(centre, text, fill=colour, stroke_width=2, stroke_fill=(0, 0, 0), **place)
    return image


def make_stream(kind: str, seed: int, seconds: int = SECONDS) -> Stream:
    if kind not in KINDS:
        raise ValueError(kind)
    rng = random.Random(f"x10:{kind}:{seed}")
    noise = np.random.default_rng(seed * 10 + KINDS.index(kind))
    development = seed < min(TEST_SEEDS)
    sentences = DEV_SENTENCES if development else TEST_SENTENCES
    font = _font(rng.choice(DEV_FONTS if development else TEST_FONTS), rng.randint(24, 40))
    colour = rng.choice(((245, 245, 245), (245, 245, 245), (250, 230, 70)))
    edge = rng.choice(("outline", "outline", "shadow", "box"))
    film = _Film(kind, rng, noise)
    ticks = int(seconds / TICK)
    frames: List[Image.Image] = []
    visible: List[int] = []
    captions: List[str] = []

    def add(text: str, number: int) -> None:
        image = film.grab()
        if text:
            image = _write(image, text, font, colour, edge)
        packed = io.BytesIO()
        image.save(packed, "JPEG", quality=70)
        frames.append(Image.open(packed).convert("RGB"))
        visible.append(number)

    last: List[str] = []
    while len(frames) < ticks:
        last = rng.sample([s for s in sentences if s not in last], 2 if rng.random() < 0.3 else 1)
        captions.append("\n".join(last))
        for _ in range(rng.randint(5, 20)):
            add(captions[-1], len(captions) - 1)
        for _ in range(rng.randint(0, 4)):
            add("", -1)
    frames, visible = frames[:ticks], visible[:ticks]
    while visible.count(max(visible)) < 5:                                          # the last caption was cut off by the end
        end = visible.index(max(visible))
        frames, visible = frames[:end], visible[:end]
    return Stream(kind, seed, tuple(frames), tuple(visible), tuple(captions[:max(visible) + 1]))


# ---------------------------------------------------------------------------------------------- replay
Ocr = Callable[[Image.Image], List[str]]


def replay(stream: Stream, policy: str, ocr: Ocr) -> Dict[str, object]:
    gate, reader = watch.WatchSession(), subtitles.SubtitleSession()
    right: Dict[int, int] = {}                                                      # caption -> grab at which it was read rightly
    readings = sent = sent_on_nothing = errors = 0
    free_at = 0
    for i, image in enumerate(stream.frames):
        if i < free_at:
            continue
        now = i * TICK
        picture: Optional[Image.Image]
        if policy == "gate":
            picture = image if gate.should_read(watch.signature(image), now) else None
        else:
            picture = reader.feed(image, now)
        if picture is None:
            continue
        readings += 1
        free_at = i + 1 + BUSY
        try:
            texts = ocr(picture) if policy == "gate" else subtitles.spoken(ocr(picture))
        except Exception:  # noqa: BLE001 - tesseract itself can crash on a noisy picture
            errors += 1
            (gate if policy == "gate" else reader).failed(now)
            continue
        verdict = (gate if policy == "gate" else reader).text_read(texts)
        number = stream.visible[i]
        if verdict == watch.NEW:
            sent += 1
            sent_on_nothing += number < 0
        if number >= 0 and watch.text_key(texts) == watch.text_key([stream.captions[number]]):
            right.setdefault(number, i)
    n = len(stream.captions)
    delays = [(i - stream.visible.index(number)) * TICK for number, i in right.items()]
    return {"kind": stream.kind, "seed": stream.seed, "policy": policy, "captions": n, "read": len(right) / n, "texts_per_caption": sent / n,
            "readings": readings, "ocr_errors": errors, "sent_without_caption": sent_on_nothing,
            "median_delay_s": statistics.median(delays) if delays else None}


def _one(job: Tuple[str, int, int]) -> List[Dict[str, object]]:
    from core.ocr_engine import OcrEngine
    engine = OcrEngine(lang="eng", parallel=False)
    stream = make_stream(*job)
    return [replay(stream, policy, lambda image: list(engine.recognize(image).texts)) for policy in POLICIES]


# --------------------------------------------------------------------------------------------- summary
def _number(row: Dict[str, object], name: str) -> float:
    return float(str(row[name]))


def summarise(rows: Sequence[Dict[str, object]], reps: int, seed: int = 1234) -> List[Dict[str, object]]:
    """One row per kind; the CI resamples streams."""
    cell = {(r["kind"], r["seed"], r["policy"]): r for r in rows}
    out: List[Dict[str, object]] = []
    for kind in KINDS:
        seeds = sorted({int(str(r["seed"])) for r in rows if r["kind"] == kind})
        old, new = ([cell[(kind, s, p)] for s in seeds] for p in POLICIES)
        read = stats.bootstrap_mean_ci([_number(r, "read") for r in new], seed, reps)
        gain = stats.bootstrap_mean_ci([_number(b, "read") - _number(a, "read") for a, b in zip(old, new)], seed, reps)
        delays = [_number(r, "median_delay_s") for r in new if r["median_delay_s"] is not None]
        row: Dict[str, object] = {"kind": kind, "n_streams": len(seeds), "captions": int(sum(_number(r, "captions") for r in new))}
        for name, value in (("read_gate", statistics.mean(_number(r, "read") for r in old)),
                            ("read", read[0]), ("read_ci95_lo", read[1]), ("read_ci95_hi", read[2]),
                            ("gain", gain[0]), ("gain_ci95_lo", gain[1]), ("gain_ci95_hi", gain[2]),
                            ("texts_per_caption_gate", statistics.mean(_number(r, "texts_per_caption") for r in old)),
                            ("texts_per_caption", statistics.mean(_number(r, "texts_per_caption") for r in new)),
                            ("readings_gate", statistics.mean(_number(r, "readings") for r in old)),
                            ("readings", statistics.mean(_number(r, "readings") for r in new)),
                            ("sent_without_caption", statistics.mean(_number(r, "sent_without_caption") for r in new)),
                            ("median_delay_s", statistics.median(delays) if delays else None)):
            row[name] = None if value is None else round(value, 4)
        out.append(row)
    return out


def h9_verdict(summary: Sequence[Dict[str, object]]) -> Tuple[str, List[str]]:
    """The rule fixed in docs/research/QUESTIONS.md (RQ9) before the first run: every kind must pass all three limits."""
    by_kind = {str(r["kind"]): r for r in summary}
    failed = []
    for kind in KINDS:
        row = by_kind.get(kind)
        if row is None:
            failed.append(f"{kind}: missing")
            continue
        if _number(row, "read_ci95_lo") < MIN_READ:
            failed.append(f"{kind}: read")
        if _number(row, "gain_ci95_lo") < MIN_GAIN:
            failed.append(f"{kind}: gain")
        if _number(row, "texts_per_caption") > MAX_TEXTS:
            failed.append(f"{kind}: texts per caption")
    return ("not supported" if failed else "supported"), failed


def execute(dev: bool = False, out_dir: Optional[Path] = None, workers: int = 1, second: bool = False) -> Path:
    seeds: Sequence[int] = DEV_SEEDS if dev else SECOND_SEEDS if second else TEST_SEEDS
    name_out = "x10_subtitles" + ("_dev" if dev else "_second" if second else "")
    for name in DEV_FONTS if dev else TEST_FONTS:
        ImageFont.truetype(name, 24)                                                # a silent stand-in would change the experiment
    jobs = [(kind, seed, SECONDS) for kind in KINDS for seed in seeds]
    os.environ["OMP_THREAD_LIMIT"] = "1"
    with ProcessPoolExecutor(max(1, workers)) as pool:
        rows = [row for part in pool.map(_one, jobs) for row in part]
    summary = summarise(rows, 5000)
    verdict, failed = ("not evaluated on this run", []) if dev else h9_verdict(summary)
    meta = provenance()
    import pytesseract
    meta["tesseract"] = str(pytesseract.get_tesseract_version())
    payload = {"limits": LIMITS, "h9_verdict": verdict, "h9_failed": failed, "seeds": list(seeds),
               "constants": {k: getattr(subtitles, k) for k in subtitles.CONSTANTS}}
    return write_result(name_out, meta, payload, {"summary": summary, "streams": rows}, BANNER, out_dir)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--second", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = ap.parse_args(argv)
    path = execute(args.dev, args.out, args.workers, args.second)
    print(path.with_name(path.stem + "_summary.csv").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
