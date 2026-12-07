#!/usr/bin/env python3
"""CER / WER / latency of every *available* OCR backend on the synthetic cases of scripts/benchmark.py.

    python scripts/benchmark_backends.py --samples 10 --seed 7 --output docs/benchmark_backends.md

Backends that are not installed are listed as "not available" - nothing is estimated or copied from elsewhere.
Add a small CJK set by installing the ``chi_sim`` pack and a CJK font (the ``cjk_menu`` case then runs).
"""
from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import benchmark as bm  # noqa: E402
import config  # noqa: E402
from core.languages import PREFERRED_OCR_LANGS  # noqa: E402
from core.metrics import cer, wer  # noqa: E402
from core.ocr.onnx_ocr import OnnxBackend  # noqa: E402
from core.ocr.selector import AutoOcr  # noqa: E402
from core.ocr.tesseract import TesseractBackend  # noqa: E402
from core.ocr.windows_ocr import WindowsOcrBackend  # noqa: E402
from core.ocr_engine import OcrEngine, available_languages  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", type=int, default=8)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--output")
    args = ap.parse_args()

    tess = config.find_tesseract()
    if tess:
        OcrEngine.set_tesseract(tess)
    lang = available_languages(PREFERRED_OCR_LANGS) if tess else "eng"
    engine = OcrEngine(lang=lang)
    backends = {"tesseract": TesseractBackend(engine), "windows": WindowsOcrBackend(), "onnx": OnnxBackend()}
    cases = list(bm.CASES)
    try:
        import pytesseract
        if "chi_sim" in set(pytesseract.get_languages(config="")) and bm.find_font(bm.CJK, 14, required=False):
            cases.append(("cjk_menu", "Chinese menu + shortcuts (14 px)", bm.case_cjk, False))
    except Exception:  # noqa: BLE001
        pass

    rows = []
    auto = AutoOcr(backends, "auto", lang.split("+"))
    runners = {i: b for i, b in backends.items() if b.is_available()}
    runners["auto"] = auto if len(runners) > 0 else None
    for key, desc, gen, _dark in cases:
        for name, runner in runners.items():
            if runner is None:
                continue
            rng = random.Random(f"{args.seed}:{key}")
            cers, wers, mss = [], [], []
            for _ in range(args.samples):
                s = gen(rng)
                out, ms = bm.timed(lambda: runner.recognize(s.image).texts)
                ref, hyp = " ".join(s.expected_lines), " ".join(out)
                cers.append(cer(ref, hyp))
                wers.append(wer(ref, hyp))
                mss.append(ms)
            rows.append((desc, name, statistics.mean(cers), statistics.mean(wers), statistics.median(mss)))

    lines = ["# OCR backend benchmark", "",
             f"- Date: {date.today().isoformat()}",
             f"- Platform: {platform.system()} {platform.release()}, Python {platform.python_version()}",
             f"- Samples per case: {args.samples}, seed {args.seed}; images are synthetic renders, not real screenshots",
             "- Backend availability: " + ", ".join(f"{i}: {'available' if b.is_available() else 'not available'}"
                                                    for i, b in backends.items()), "",
             "| Case | Backend | CER | WER | Latency (ms, median) |", "| :-- | :-- | --: | --: | --: |"]
    for desc, name, c, w, ms in rows:
        lines.append(f"| {desc} | {name} | {c:.1%} | {w:.1%} | {ms:.0f} |")
    report = "\n".join(lines)
    print(report)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(report + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
