"""X3 - OCR on REAL annotated screenshots (RQ3): CER / WER / latency of every available backend, per category.

What is measured: for each screenshot of ``data/screens/`` (see scripts/screens_tools.py) every backend that is available on
THIS machine reads the image; the output lines are joined and compared with the annotated expected lines (whitespace
normalised): character error rate (edit distance / reference characters) and word error rate, **micro-averaged** per
category (sum of edits / sum of reference length), plus the mean per-image CER and the median latency.
Backends: ``tesseract_raw`` (``pytesseract.image_to_string`` defaults, the RQ3 baseline), ``tesseract`` (the app's adaptive
pipeline), ``windows``, ``onnx``, ``auto`` - only those that are installed; a missing backend is listed as "not available",
never estimated. The paired difference raw - adaptive has a bootstrap CI that resamples whole applications, because
screenshots of one application look alike. ``h3_verdict`` applies the rule fixed in docs/research/QUESTIONS.md (RQ3),
``backend_verdicts`` the one of RQ3b (Windows OCR and the ONNX engine against the adaptive pipeline).
The latencies here are those of one engine that starts from nothing. What a user waits for is measured by
``scripts/measure_latency.py --screens`` on the same pictures.

    python -m experiments.x3_ocr                     # dev split
    python -m experiments.x3_ocr --split test        # once, at the end, after the freeze

Splits. ``dev`` is for tuning and is always stamped NOT FOR REPORTING. ``test`` is allowed only if the test split has been
frozen (``screens_tools.py freeze``) and still matches its recorded hash; it is stamped NOT FOR REPORTING while any annotation
is still ``annotated`` (single annotator) instead of ``checked``.

NOT RUN (reported as such, nothing is filled in) when: there are no annotated screenshots, the chosen split is empty, no
backend is available, or the test split is not validly frozen.
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
for extra in (ROOT, ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import screens_tools as st  # noqa: E402

from core.metrics import edit_distance, normalize_ws  # noqa: E402

from . import stats  # noqa: E402
from .common import provenance, write_result  # noqa: E402

Runner = Callable[[object], List[str]]            # PIL image -> recognised lines, reading order
BANNER_DEV = "DEV SPLIT - tuning only - NOT FOR REPORTING"
BANNER_UNCHECKED = "NOT FOR REPORTING - annotations not yet checked by a second person"


MIN_APPS_FOR_VERDICT = 5                          # fewer applications in a primary category: no verdict on H3
RIVALS = ("windows", "onnx")                      # RQ3b: each against "tesseract"; two comparisons share the 5 % error
NO_WORD_SPACES = ("zh-CN", "ja")                  # written without spaces: a word error rate would be meaningless


class NotRun(Exception):
    """The experiment cannot run; the message is the reason that goes into results/status.json."""


def build_runners() -> Tuple[Dict[str, Runner], Dict[str, bool]]:
    """Every backend this machine can run, and the availability of all of them (False = listed as not available)."""
    import config
    from core.languages import PREFERRED_OCR_LANGS
    from core.ocr.onnx_ocr import OnnxBackend
    from core.ocr.selector import AutoOcr
    from core.ocr.tesseract import TesseractBackend
    from core.ocr.windows_ocr import WindowsOcrBackend
    from core.ocr_engine import OcrEngine, available_languages

    tess = config.find_tesseract()
    if tess:
        OcrEngine.set_tesseract(tess)
    lang = available_languages(PREFERRED_OCR_LANGS) if tess else "eng"
    backends = {"tesseract": TesseractBackend(OcrEngine(lang=lang)), "windows": WindowsOcrBackend(), "onnx": OnnxBackend()}
    availability = {"tesseract_raw": bool(tess), **{i: b.is_available() for i, b in backends.items()}}
    runners: Dict[str, Runner] = {}
    if tess:
        import pytesseract

        def raw(image, _lang=lang):
            text = pytesseract.image_to_string(image.convert("RGB"), lang=_lang)
            return [ln for ln in (x.strip() for x in text.splitlines()) if ln]
        runners["tesseract_raw"] = raw
    for ident, backend in backends.items():
        if backend.is_available():
            runners[ident] = (lambda image, b=backend: list(b.recognize(image).texts))
    if runners:
        auto = AutoOcr(backends, "auto", lang.split("+"))
        runners["auto"] = lambda image: list(auto.recognize(image).texts)
        availability["auto"] = True
    else:
        availability["auto"] = False
    return runners, availability


def score(reference_lines: Sequence[str], hypothesis_lines: Sequence[str]) -> Dict[str, int]:
    ref, hyp = normalize_ws(" ".join(reference_lines)), normalize_ws(" ".join(hypothesis_lines))
    return {"char_edits": edit_distance(ref, hyp), "ref_chars": len(ref),
            "word_edits": edit_distance(ref.split(), hyp.split()), "ref_words": len(ref.split())}


def _rate(num: int, den: int) -> Optional[float]:
    return round(num / den, 4) if den else None


def paired_rows(per_image: Sequence[Dict[str, object]], seed: int, reps: int) -> List[Dict[str, object]]:
    """raw - adaptive error per image, for CER and WER, overall and per category; the CI resamples whole applications."""
    by_backend = {name: {p["id"]: p for p in per_image if p["backend"] == name} for name in ("tesseract_raw", "tesseract")}
    raw, adaptive = by_backend["tesseract_raw"], by_backend["tesseract"]
    out: List[Dict[str, object]] = []
    for metric in ("cer", "wer"):
        for category in ["all"] + sorted({str(p["category"]) for p in raw.values()}):
            ids = [i for i in sorted(raw, key=str) if category in ("all", raw[i]["category"])
                   and raw[i][metric] is not None and adaptive[i][metric] is not None]
            diffs = [float(str(raw[i][metric])) - float(str(adaptive[i][metric])) for i in ids]
            apps = [st.app_key(raw[i]["app"]) for i in ids]
            mean, lo, hi = stats.cluster_bootstrap_mean_ci(diffs, apps, seed, reps)
            out.append({"metric": metric, "category": category, "n_images": len(ids), "n_apps": len(set(apps)),
                        "mean_raw_minus_adaptive": None if mean is None else round(mean, 4),
                        "ci95_lo": None if lo is None else round(lo, 4), "ci95_hi": None if hi is None else round(hi, 4),
                        "ci_excludes_0": None if lo is None or hi is None else bool(lo > 0 or hi < 0),
                        "note": "positive = the adaptive pipeline has the lower error; bootstrap over applications"})
    return out


def percentile(values: Sequence[float], share: float) -> Optional[float]:
    """Nearest rank: always a value that was measured."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)] if ordered else None


def backend_verdicts(per_image: Sequence[Dict[str, object]], seed: int, reps: int, decide: bool) -> List[Dict[str, object]]:
    """RQ3b: CER of "tesseract" minus CER of each rival on the same images; 97.5 % CI that resamples applications."""
    cer = {(p["backend"], p["id"]): float(str(p["cer"])) for p in per_image if p["cer"] is not None}
    app_of = {p["id"]: st.app_key(p["app"]) for p in per_image}
    out: List[Dict[str, object]] = []
    for rival in RIVALS:
        ids = [i for i in sorted(app_of, key=str) if ("tesseract", i) in cer and (rival, i) in cer]
        if not ids:
            continue
        apps = [app_of[i] for i in ids]
        mean, lo, hi = stats.cluster_bootstrap_mean_ci([cer["tesseract", i] - cer[rival, i] for i in ids], apps, seed, reps, alpha=0.05 / len(RIVALS))
        if not decide:
            verdict = "not evaluated on dev"
        elif lo is None or hi is None or len(set(apps)) < MIN_APPS_FOR_VERDICT:
            verdict = "insufficient data"
        else:
            verdict = "lower error" if lo > 0 else "higher error" if hi < 0 else "no difference shown"
        out.append({"backend": rival, "against": "tesseract", "n_images": len(ids), "n_apps": len(set(apps)),
                    "mean_cer_difference": None if mean is None else round(mean, 4), "ci975_lo": None if lo is None else round(lo, 4),
                    "ci975_hi": None if hi is None else round(hi, 4), "verdict": verdict, "note": "positive = the rival has the lower error"})
    return out


def by_condition(rows: Sequence[dict], per_image: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    """Descriptive: CER per theme and per display scale, for the images where they were noted."""
    out: List[Dict[str, object]] = []
    for key in ("theme", "scale_percent"):
        value_of = {r["id"]: r[key] for r in rows if key in r}
        for backend in sorted({str(p["backend"]) for p in per_image}):
            for value in sorted(set(value_of.values())):
                sel = [p for p in per_image if p["backend"] == backend and value_of.get(p["id"]) == value]
                out.append({"condition": key, "value": value, "backend": backend, "n_images": len(sel),
                            "cer_micro": _rate(sum(int(str(p["char_edits"])) for p in sel), sum(int(str(p["ref_chars"])) for p in sel))})
    return out


def h3_verdict(paired: Sequence[Dict[str, object]]) -> str:
    """The rule fixed in docs/research/QUESTIONS.md (RQ3) before any screenshot existed. CER only; WER is secondary."""
    cer = {r["category"]: r for r in paired if r["metric"] == "cer"}
    primary = [cer.get(c) for c in st.PRIMARY_CATEGORIES]
    bounds: List[Tuple[float, float]] = []
    for row in primary:
        if row is None or int(str(row["n_apps"])) < MIN_APPS_FOR_VERDICT or row["ci95_lo"] is None:
            return "insufficient data"
        bounds.append((float(str(row["ci95_lo"])), float(str(row["ci95_hi"]))))
    if all(lo > 0 for lo, _ in bounds):
        return "supported"
    if any(hi < 0 for _, hi in bounds):
        return "refuted"
    return "not shown"


def evaluate(rows: Sequence[dict], images_root: Path, runners: Dict[str, Runner], seed: int, reps: int
             ) -> Tuple[Dict[str, object], Dict[str, list]]:
    from PIL import Image
    per_image: List[Dict[str, object]] = []
    for r in rows:
        with Image.open(images_root / r["image"]) as im:
            image = im.convert("RGB")
        for name, run in runners.items():
            started = time.perf_counter()
            try:
                out, error = run(image), ""
            except Exception as exc:  # noqa: BLE001 - a failing backend is a result, not a crash
                out, error = [], exc.__class__.__name__
            ms = (time.perf_counter() - started) * 1000.0
            sc = score(r["lines"], out)
            if r["lang"] in NO_WORD_SPACES:
                sc["word_edits"] = sc["ref_words"] = 0            # leaves WER empty and out of the micro-average
            per_image.append({"id": r["id"], "backend": name, "category": r["category"], "lang": r["lang"], "app": r["app"],
                              "latency_ms": round(ms, 1), "error": error, **sc,
                              "cer": _rate(sc["char_edits"], sc["ref_chars"]), "wer": _rate(sc["word_edits"], sc["ref_words"])})
    summary: List[Dict[str, object]] = []
    for name in runners:
        for category in ["all"] + sorted({str(r["category"]) for r in rows}):
            sel = [p for p in per_image if p["backend"] == name and (category == "all" or p["category"] == category)]
            cers = [float(p["cer"]) for p in sel if p["cer"] is not None]
            summary.append({"backend": name, "category": category, "n_images": len(sel),
                            "cer_micro": _rate(sum(int(p["char_edits"]) for p in sel), sum(int(p["ref_chars"]) for p in sel)),
                            "wer_micro": _rate(sum(int(p["word_edits"]) for p in sel), sum(int(p["ref_words"]) for p in sel)),
                            "cer_mean_per_image": round(statistics.mean(cers), 4) if cers else None,
                            "latency_ms_median": round(statistics.median(float(p["latency_ms"]) for p in sel), 1) if sel else None,
                            "latency_ms_p95": percentile([float(p["latency_ms"]) for p in sel], 0.95),
                            "n_errors": sum(1 for p in sel if p["error"])})
    paired = paired_rows(per_image, seed, reps) if {"tesseract_raw", "tesseract"} <= set(runners) else []
    payload = {"design": {"metric": "CER / WER on whitespace-normalised text, micro-averaged per category",
                          "paired_comparison": "tesseract_raw vs tesseract (adaptive)", "bootstrap_unit": "application",
                          "primary": {"metric": "cer", "categories": list(st.PRIMARY_CATEGORIES)}, "bootstrap_reps": reps, "seed": seed},
               "n_images": len(rows), "n_lines": sum(len(r["lines"]) for r in rows), "backends_run": sorted(runners)}
    return payload, {"summary": summary, "paired_raw_vs_adaptive": paired, "per_image": per_image,
                     "by_condition": by_condition(rows, per_image)}


def execute(split: str = "dev", seed: int = 1234, quick: bool = False, out_dir: Optional[Path] = None,
            data_root: Path = st.DATA, runners: Optional[Dict[str, Runner]] = None) -> Tuple[Optional[Path], str]:
    """(path of the result, "") or (None, reason it was NOT RUN)."""
    if split not in ("dev", "test"):
        raise ValueError("split must be 'dev' or 'test'")
    try:
        rows = st.read_annotations(data_root)
    except st.ScreensError as exc:
        return None, f"annotations unreadable: {exc}"
    if not rows:
        return None, "data/screens/ contains no annotated screenshots (annotate some with scripts/annotate_screens.py)"
    problems = st.check_rows(rows, data_root)
    if problems:
        return None, f"the screenshot set is inconsistent ({len(problems)} problems; run scripts/screens_tools.py check): {problems[0]}"
    cfg = st.read_config(data_root)
    if split == "test" and st.read_frozen(data_root) is None:
        return None, "the test split is not frozen: run scripts/screens_tools.py freeze first (never tune on the test split)"
    ids = set(st.split_ids(rows, cfg)[split])
    chosen = [r for r in rows if r["id"] in ids]
    if not chosen:
        return None, f"the {split} split has no images yet"
    availability: Dict[str, bool] = {}
    if runners is None:
        runners, availability = build_runners()
    if not runners:
        return None, "no OCR backend is available on this machine (install Tesseract, or run on Windows / install rapidocr)"
    banner = BANNER_DEV if split == "dev" else (BANNER_UNCHECKED if any(r["status"] != "checked" for r in chosen) else "")
    reps = 500 if quick else 5000
    payload, tables = evaluate(chosen, st.paths(data_root)["root"], runners, seed, reps)
    tables["backends_vs_adaptive"] = backend_verdicts(tables["per_image"], seed, reps, decide=split == "test")
    # The verdict belongs to the frozen test split; on dev it would invite tuning until it says "supported".
    payload["h3_verdict"] = h3_verdict(tables["paired_raw_vs_adaptive"]) if split == "test" else "not evaluated on dev"
    payload.update({"split": split, "backend_availability": availability or {k: True for k in runners},
                    "frozen_test_sha256": (st.read_frozen(data_root) or {}).get("test_content_sha256")})
    meta = provenance({"annotations": st.paths(data_root)["annotations"]})
    meta["quick"] = quick
    return write_result("x3_ocr", meta, payload, tables, banner, out_dir), ""


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=("dev", "test"), default="dev")
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--quick", action="store_true", help="fewer bootstrap samples")
    ap.add_argument("--out", type=Path, help="default: results/")
    args = ap.parse_args(argv)
    path, reason = execute(args.split, args.seed, args.quick, args.out)
    print(f"written: {path.name}" if path else f"NOT RUN: {reason}")
    return 0 if path else 1


if __name__ == "__main__":
    sys.exit(main())
