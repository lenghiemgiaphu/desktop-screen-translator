"""Real-screenshot OCR set (RQ3 / X3): schema, consistency checker, dev/test split, frozen test hash.

    python scripts/annotate_screens.py add shot.png --category dark_mode --lang en --app "VS Code" --annotator me
    python scripts/screens_tools.py check            # consistency checker (exit 1 on any problem)
    python scripts/screens_tools.py stats
    python scripts/screens_tools.py split            # which image is dev / test (deterministic, from the id only)
    python scripts/screens_tools.py freeze           # AFTER annotating everything: records the test split hash
    python -m experiments.run_all                    # evaluation on dev; for the test split see data/screens/README.md

Layout (``data/screens/``):
  images/<id>.png         the screenshot, git-ignored by default (it may show private content: the owner decides)
  annotations.jsonl       one JSON object per image (schema below), committed
  split_config.json       the frozen split RULE (seed + test fraction)
  FROZEN_TEST_SPLIT.json  written by ``freeze``: the test ids and a SHA-256 over their content; committed

Why the split is a function of the id: ``test`` iff sha256(f"{seed}:{id}") falls in the lowest ``test_fraction`` of
[0, 1). An image keeps its side whatever else is added later, so tuning on ``dev`` can never leak the test set.
After ``freeze`` any change to a test image's annotation, or a NEW image that falls on the test side, is a problem
reported by ``check`` (re-freeze deliberately with ``freeze --refreeze``; the previous hash is kept in the file).

Record: id ("scr-" + first 12 hex of the image SHA-256), image, sha256, width, height, category, lang, app,
lines (expected text per line, reading order), annotator (short id), status ("annotated" | "checked"),
contains_personal_data (must be false), added (YYYY-MM-DD); small_font images also need
cap_height_px (height of a capital letter in the PNG, at most 9). Optional: theme ("light" | "dark"), scale_percent (display
scale of Windows) and checker (short id of the second person, required once status is "checked"). Stdlib + Pillow; no Qt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "screens"

CATEGORIES = ("light_ui", "dark_mode", "small_font", "menu", "dialog", "code", "web_page", "game_hud", "cjk")
LANGS = ("en", "vi", "zh-CN", "ja", "ko", "mixed")
STATUSES = ("annotated", "checked")
THEMES = ("light", "dark")
MIN_SCALE_PERCENT, MAX_SCALE_PERCENT = 100, 500      # what Windows offers
DEFAULT_CONFIG = {"seed": "screens-v1", "test_fraction": 0.5}
# The two categories hypothesis H3 is about (docs/research/QUESTIONS.md, RQ3); the others are descriptive.
PRIMARY_CATEGORIES = ("dark_mode", "small_font")
MAX_IMAGES_PER_APP = 3                 # per primary category: one application must not dominate the answer
MAX_SMALL_CAP_HEIGHT_PX = 9            # small_font: height of a capital letter in the PNG, in image pixels
# Planned set (docs/research/QUESTIONS.md, RQ3): 10 applications x 2 screens in each primary category, 60 images in all.
TARGET_IMAGES = {"dark_mode": 20, "small_font": 20, "light_ui": 4, "menu": 4, "dialog": 4, "code": 4, "web_page": 4}
TARGET_APPS = 10                       # per primary category
MAX_LINES = 200
MAX_LINE_CHARS = 300
REQUIRED = ("id", "image", "sha256", "width", "height", "category", "lang", "app", "lines", "annotator", "status",
            "contains_personal_data", "added")


class ScreensError(ValueError):
    pass


# ------------------------------------------------------------------------------------------------ paths
def paths(root: Path = DATA) -> Dict[str, Path]:
    return {"root": root, "images": root / "images", "annotations": root / "annotations.jsonl",
            "config": root / "split_config.json", "frozen": root / "FROZEN_TEST_SPLIT.json"}


# --------------------------------------------------------------------------------------------------- io
def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_annotations(root: Path = DATA) -> List[dict]:
    path = paths(root)["annotations"]
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ScreensError(f"annotations.jsonl:{n}: invalid JSON ({exc})") from exc
            if not isinstance(row, dict):
                raise ScreensError(f"annotations.jsonl:{n}: every line must be a JSON object")
            rows.append(row)
    return rows


def write_annotations(rows: Sequence[dict], root: Path = DATA) -> None:
    ordered = sorted(rows, key=lambda r: str(r.get("id")))
    _atomic_write(paths(root)["annotations"], "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in ordered))


def read_config(root: Path = DATA) -> Dict[str, object]:
    path = paths(root)["config"]
    if not path.exists():
        return dict(DEFAULT_CONFIG)
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ScreensError(f"split_config.json is not valid JSON ({exc})") from exc
    frac = cfg.get("test_fraction") if isinstance(cfg, dict) else None
    if not (isinstance(cfg, dict) and isinstance(cfg.get("seed"), str) and cfg["seed"]
            and isinstance(frac, (int, float)) and 0 < frac < 1):
        raise ScreensError("split_config.json needs a non-empty string seed and 0 < test_fraction < 1")
    return {"seed": cfg["seed"], "test_fraction": float(frac)}


# ------------------------------------------------------------------------------------------------ split
def split_of(image_id: str, config: Optional[Dict[str, object]] = None) -> str:
    cfg = config or DEFAULT_CONFIG
    digest = hashlib.sha256(f"{cfg['seed']}:{image_id}".encode("utf-8")).hexdigest()
    return "test" if int(digest[:8], 16) / float(1 << 32) < float(cfg["test_fraction"]) else "dev"


def split_ids(rows: Sequence[dict], config: Optional[Dict[str, object]] = None) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"dev": [], "test": []}
    for r in sorted(rows, key=lambda r: str(r["id"])):
        out[split_of(str(r["id"]), config)].append(str(r["id"]))
    return out


def test_content_sha256(rows: Sequence[dict], config: Optional[Dict[str, object]] = None) -> str:
    """SHA-256 over everything that defines the test split: id, image hash, category, language and expected lines."""
    ids = set(split_ids(rows, config)["test"])
    canon = [{"id": r["id"], "sha256": r["sha256"], "category": r["category"], "lang": r["lang"], "lines": r["lines"]}
             for r in sorted(rows, key=lambda r: str(r["id"])) if r["id"] in ids]
    return hashlib.sha256(json.dumps(canon, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def read_frozen(root: Path = DATA) -> Optional[dict]:
    path = paths(root)["frozen"]
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ScreensError(f"FROZEN_TEST_SPLIT.json is not valid JSON ({exc})") from exc
    return doc if isinstance(doc, dict) else None


def freeze(root: Path = DATA, refreeze: bool = False, today: Optional[str] = None) -> dict:
    rows = read_annotations(root)
    problems = check_rows(rows, root, verify_files=True)
    if problems:
        raise ScreensError("cannot freeze an inconsistent set: " + "; ".join(problems[:3]))
    cfg = read_config(root)
    ids = split_ids(rows, cfg)
    if not ids["test"]:
        raise ScreensError("the test split is empty: annotate more screenshots before freezing")
    previous = read_frozen(root)
    if previous is not None and not refreeze:
        raise ScreensError("the test split is already frozen; pass --refreeze to replace it (the old hash is kept)")
    doc = {"frozen_on": today or date.today().isoformat(), "split_config": cfg, "test_ids": ids["test"],
           "n_test": len(ids["test"]), "n_dev": len(ids["dev"]), "test_content_sha256": test_content_sha256(rows, cfg)}
    if previous is not None:
        doc["refrozen_from_sha256"] = previous.get("test_content_sha256")
    _atomic_write(paths(root)["frozen"], json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return doc


def frozen_problems(rows: Sequence[dict], root: Path = DATA) -> List[str]:
    """Empty when there is no freeze yet, or when the test split is exactly what was frozen."""
    frozen = read_frozen(root)
    if frozen is None:
        return []
    cfg = read_config(root)
    probs: List[str] = []
    if frozen.get("split_config") != cfg:
        probs.append("split_config.json changed after the test split was frozen")
    now_ids = set(split_ids(rows, cfg)["test"])
    was = set(frozen.get("test_ids") or [])
    for i in sorted(now_ids - was):
        probs.append(f"{i}: a new image falls on the TEST side after the freeze (annotate it only with a deliberate --refreeze)")
    for i in sorted(was - now_ids):
        probs.append(f"{i}: a frozen test image was removed or re-assigned")
    if not probs and frozen.get("test_content_sha256") != test_content_sha256(rows, cfg):
        probs.append("a frozen test image's annotation or file changed (test_content_sha256 differs)")
    return probs


# --------------------------------------------------------------------------------------------- checker
def app_key(app: object) -> str:
    """One application = one cluster in the analysis, so "VS Code" and "vs  code" must not count as two."""
    return " ".join(str(app).split()).casefold()


def is_second_person(checker: object, annotator: object) -> bool:
    """``checker`` is a short id and not the annotator again."""
    return (isinstance(checker, str) and bool(checker.strip()) and "@" not in checker and " " not in checker.strip()
            and checker.strip().casefold() != str(annotator).strip().casefold())


def progress(rows: Sequence[dict]) -> List[Dict[str, object]]:
    """Images and applications so far against the planned set, one row per planned category."""
    out: List[Dict[str, object]] = []
    for category, target in TARGET_IMAGES.items():
        mine = [r for r in rows if r.get("category") == category]
        out.append({"category": category, "images": len(mine), "target_images": target,
                    "apps": len({app_key(r.get("app")) for r in mine}),
                    "target_apps": TARGET_APPS if category in PRIMARY_CATEGORIES else None,
                    "checked": sum(1 for r in mine if r.get("status") == "checked")})
    return out


def app_limit_problems(rows: Sequence[dict]) -> List[str]:
    """Primary categories only: more than ``MAX_IMAGES_PER_APP`` screenshots of the same application."""
    counts: Dict[Tuple[str, str], int] = {}
    for r in rows:
        if r.get("category") in PRIMARY_CATEGORIES:
            key = (str(r["category"]), app_key(r.get("app")))
            counts[key] = counts.get(key, 0) + 1
    return [f"{category}: {n} images of application {app!r} (at most {MAX_IMAGES_PER_APP} per application)"
            for (category, app), n in sorted(counts.items()) if n > MAX_IMAGES_PER_APP]


def check_rows(rows: Sequence[dict], root: Path = DATA, verify_files: bool = True, check_frozen: bool = True) -> List[str]:
    """Consistency checker. Returns problems (strings); empty list = consistent. ``check_frozen=False`` validates records
    on their own (the freeze comparison needs the WHOLE set)."""
    problems: List[str] = []
    seen_ids: Dict[str, int] = {}
    seen_hash: Dict[str, str] = {}
    seen_lines: Dict[Tuple[str, ...], str] = {}
    complete = True                       # every row has every required field (needed before the freeze comparison)
    for n, r in enumerate(rows, 1):
        where = str(r.get("id", f"row {n}"))
        for key in REQUIRED:
            if key not in r:
                problems.append(f"{where}: missing {key}")
        if any(k not in r for k in REQUIRED):
            complete = False
            continue
        sha = r["sha256"]
        if not (isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)):
            problems.append(f"{where}: sha256 must be 64 lowercase hex characters")
        elif r["id"] != "scr-" + sha[:12]:
            problems.append(f"{where}: id must be 'scr-' + the first 12 hex of the image sha256")
        if r["id"] in seen_ids:
            problems.append(f"{where}: duplicate id")
        seen_ids[r["id"]] = n
        if isinstance(sha, str):
            if sha in seen_hash and seen_hash[sha] != r["id"]:
                problems.append(f"{where}: same image as {seen_hash[sha]}")
            seen_hash[sha] = r["id"]
        if r["category"] not in CATEGORIES:
            problems.append(f"{where}: category {r['category']!r} not in {CATEGORIES}")
        if r["lang"] not in LANGS:
            problems.append(f"{where}: lang {r['lang']!r} not in {LANGS}")
        if r["status"] not in STATUSES:
            problems.append(f"{where}: status {r['status']!r} not in {STATUSES}")
        if r["contains_personal_data"] is not False:
            problems.append(f"{where}: contains_personal_data must be false (remove or blur private content first)")
        if not (isinstance(r["annotator"], str) and r["annotator"].strip() and "@" not in r["annotator"]
                and " " not in r["annotator"].strip()):
            problems.append(f"{where}: annotator must be a short id, not a name or an e-mail address")
        if r["status"] == "checked" and not is_second_person(r.get("checker"), r["annotator"]):
            problems.append(f"{where}: a checked image needs a checker, a short id other than the annotator's")
        if "theme" in r and r["theme"] not in THEMES:
            problems.append(f"{where}: theme {r['theme']!r} not in {THEMES}")
        if "scale_percent" in r and not (isinstance(r["scale_percent"], int) and not isinstance(r["scale_percent"], bool)
                                         and MIN_SCALE_PERCENT <= r["scale_percent"] <= MAX_SCALE_PERCENT):
            problems.append(f"{where}: scale_percent must be a whole number from {MIN_SCALE_PERCENT} to {MAX_SCALE_PERCENT}")
        if not (isinstance(r["app"], str) and r["app"].strip()):
            problems.append(f"{where}: app must be a non-empty label")
        if r["category"] == "small_font":
            cap = r.get("cap_height_px")
            if not (isinstance(cap, int) and not isinstance(cap, bool) and 0 < cap <= MAX_SMALL_CAP_HEIGHT_PX):
                problems.append(f"{where}: small_font needs cap_height_px, a whole number from 1 to {MAX_SMALL_CAP_HEIGHT_PX}")
        if not all(isinstance(r[k], int) and not isinstance(r[k], bool) and r[k] > 0 for k in ("width", "height")):
            problems.append(f"{where}: width and height must be positive integers")
        lines = r["lines"]
        if not (isinstance(lines, list) and lines and all(isinstance(x, str) for x in lines)):
            problems.append(f"{where}: lines must be a non-empty list of strings")
        else:
            if len(lines) > MAX_LINES:
                problems.append(f"{where}: more than {MAX_LINES} lines")
            for i, text in enumerate(lines, 1):
                if not text.strip():
                    problems.append(f"{where}: line {i} is empty")
                elif text != text.strip():
                    problems.append(f"{where}: line {i} has leading or trailing spaces")
                elif any(ord(c) < 32 for c in text):
                    problems.append(f"{where}: line {i} contains a control character (tab / newline)")
                elif len(text) > MAX_LINE_CHARS:
                    problems.append(f"{where}: line {i} is longer than {MAX_LINE_CHARS} characters")
                elif not any(c.isalnum() for c in text):
                    problems.append(f"{where}: line {i} has no letter or digit (annotate icons / rules out)")
            key = tuple(lines)
            if key in seen_lines and seen_lines[key] != r["id"] and len(lines) >= 3:
                problems.append(f"{where}: identical expected text as {seen_lines[key]} (duplicate screenshot?)")
            seen_lines[key] = r["id"]
        if verify_files:
            img = paths(root)["root"] / str(r["image"])
            if not img.is_file():
                problems.append(f"{where}: image file {r['image']} not found")
            else:
                if isinstance(sha, str) and sha256_file(img) != sha:
                    problems.append(f"{where}: image file does not match its sha256 (was it edited?)")
                try:
                    from PIL import Image
                    with Image.open(img) as im:
                        if im.size != (r["width"], r["height"]):
                            problems.append(f"{where}: size {im.size} differs from the recorded {r['width']}x{r['height']}")
                        if min(im.size) < 32:
                            problems.append(f"{where}: image is only {im.size[0]}x{im.size[1]} px")
                except Exception as exc:  # noqa: BLE001
                    problems.append(f"{where}: not a readable image ({exc.__class__.__name__})")
    problems.extend(app_limit_problems(rows))
    if complete and check_frozen:
        problems.extend(frozen_problems(rows, root))
    return problems


def stats(rows: Sequence[dict], root: Path = DATA) -> Dict[str, object]:
    cfg = read_config(root)
    ids = split_ids(rows, cfg) if rows else {"dev": [], "test": []}
    by_cat: Dict[str, Dict[str, int]] = {}
    for r in rows:
        side = split_of(str(r["id"]), cfg)
        cell = by_cat.setdefault(str(r["category"]), {"dev": 0, "test": 0})
        cell[side] += 1
    frozen = read_frozen(root)
    return {"n_images": len(rows), "n_dev": len(ids["dev"]), "n_test": len(ids["test"]), "by_category": dict(sorted(by_cat.items())),
            "progress": progress(rows),
            "by_status": {s: sum(1 for r in rows if r.get("status") == s) for s in STATUSES},
            "n_lines": sum(len(r.get("lines") or []) for r in rows), "split_config": cfg,
            "test_split_frozen": frozen is not None,
            "frozen_hash": None if frozen is None else frozen.get("test_content_sha256")}


# ------------------------------------------------------------------------------------------------ cli
def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("check", "stats", "split", "freeze"))
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--refreeze", action="store_true")
    ap.add_argument("--allow-unchecked", action="store_true", help="freeze although a second person has not checked every image")
    args = ap.parse_args(argv)
    try:
        rows = read_annotations(args.data)
        if args.command == "freeze":
            unchecked = sum(1 for r in rows if r.get("status") != "checked")
            if unchecked and not args.allow_unchecked:
                raise ScreensError(f"{unchecked} images have not been checked by a second person; after the freeze their text cannot be "
                                   "corrected any more (--allow-unchecked freezes anyway, the result is then NOT FOR REPORTING)")
            doc = freeze(args.data, refreeze=args.refreeze)
            print(f"frozen: {doc['n_test']} test / {doc['n_dev']} dev images, test_content_sha256 = {doc['test_content_sha256']}")
            print("commit data/screens/FROZEN_TEST_SPLIT.json now; never tune on the test split")
            return 0
        if args.command == "stats":
            print(json.dumps(stats(rows, args.data), ensure_ascii=False, indent=2))
            return 0
        if args.command == "split":
            print(json.dumps(split_ids(rows, read_config(args.data)), indent=2))
            return 0
        problems = check_rows(rows, args.data)
        for p in problems:
            print("PROBLEM:", p)
        print(f"{len(rows)} images, {len(problems)} problems" + ("" if rows else "  (no screenshots yet: X3 is NOT RUN)"))
        return 1 if problems else 0
    except ScreensError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
