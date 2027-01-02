#!/usr/bin/env python3
"""Annotate real screenshots for the OCR evaluation (X3): add an image with its expected text, one line per row.

    python scripts/annotate_screens.py add shot.png --category dark_mode --lang en --app "VS Code" --annotator me
    python scripts/annotate_screens.py add shot.png ... --lines-file expected.txt        # non-interactive
    python scripts/annotate_screens.py list
    python scripts/annotate_screens.py remove scr-0123456789ab

Type the text you SEE, top to bottom, left to right, one UI string per line, exactly as written (case, punctuation,
numbers). Skip icons and decorative lines. Interactive mode reads lines until an empty line.

Deliberately NOT offered: pre-filling the annotation with an OCR backend's output. Correcting a machine's answer anchors the
annotator on it and biases the evaluation towards that backend; type the reference from the screen.

Before adding, make sure the screenshot shows no private content (accounts, mail, names, tokens): the tool asks you to
confirm, and records ``contains_personal_data: false``. Images are copied into data/screens/images/ (git-ignored by default).
``scripts/annotate_page.py`` does the same in the browser, with the picture beside the text, and is easier for many images.
The split is decided by the id alone (scripts/screens_tools.py), so adding images later never moves an existing one.
A Qt annotator was not built: this tool must not be broken by a change of the application's windows.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path
from typing import List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import screens_tools as st  # noqa: E402


def read_lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def add(image: Path, category: str, lang: str, app: str, annotator: str, lines: Sequence[str], root: Path = st.DATA,
        confirm_no_personal_data: bool = False, today: Optional[str] = None,
        cap_height_px: Optional[int] = None, theme: Optional[str] = None, scale_percent: Optional[int] = None) -> dict:
    if not confirm_no_personal_data:
        raise st.ScreensError("confirm that the screenshot shows no private content (--confirm-no-personal-data)")
    image = Path(image)
    if not image.is_file():
        raise st.ScreensError(f"{image} is not a file")
    sha = st.sha256_file(image)
    image_id = "scr-" + sha[:12]
    try:
        from PIL import Image
        with Image.open(image) as im:
            width, height = im.size
            fmt = (im.format or "").upper()
    except Exception as exc:  # noqa: BLE001
        raise st.ScreensError(f"{image} is not a readable image ({exc.__class__.__name__})") from exc
    if fmt != "PNG":
        raise st.ScreensError("use PNG screenshots (lossless): JPEG artefacts would change what the OCR sees")
    rows = st.read_annotations(root)
    if any(r.get("id") == image_id for r in rows):
        raise st.ScreensError(f"{image_id} is already annotated")
    record = {"id": image_id, "image": f"images/{image_id}.png", "sha256": sha, "width": width, "height": height,
              "category": category, "lang": lang, "app": app.strip(), "lines": [x.strip() for x in lines],
              "annotator": annotator, "status": "annotated", "contains_personal_data": False,
              "added": today or date.today().isoformat()}
    for key, value in (("cap_height_px", cap_height_px), ("theme", theme), ("scale_percent", scale_percent)):
        if value is not None:
            record[key] = value
    problems = [p for p in st.check_rows([record], root, verify_files=False, check_frozen=False)]
    problems += st.app_limit_problems(rows + [record])
    if problems:
        raise st.ScreensError("; ".join(problems))
    frozen = st.read_frozen(root)
    if frozen is not None and st.split_of(image_id, st.read_config(root)) == "test":
        raise st.ScreensError(f"{image_id} would join the FROZEN test split; use `screens_tools.py freeze --refreeze` "
                              "deliberately after adding it, or leave this image out")
    dest = st.paths(root)["images"] / f"{image_id}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(image, dest)
    st.write_annotations(rows + [record], root)
    return record


def mark_checked(image_id: str, lines: Sequence[str], checker: str, root: Path = st.DATA) -> dict:
    """A second person compared the text with the picture; ``lines`` is the text after that, corrected or not."""
    rows = st.read_annotations(root)
    row = next((r for r in rows if r.get("id") == image_id), None)
    if row is None:
        raise st.ScreensError(f"{image_id} is not annotated")
    if not st.is_second_person(checker, row["annotator"]):
        raise st.ScreensError("the checker must be a second person: a short id other than the annotator's")
    cleaned = [x.strip() for x in lines]
    frozen = st.read_frozen(root)
    if cleaned != row["lines"] and frozen is not None and image_id in (frozen.get("test_ids") or []):
        raise st.ScreensError(f"{image_id} is in the frozen test split: its text cannot change without a deliberate --refreeze")
    row.update(lines=cleaned, status="checked", checker=checker.strip())
    problems = st.check_rows([row], root, verify_files=False, check_frozen=False)
    if problems:
        raise st.ScreensError("; ".join(problems))
    st.write_annotations(rows, root)
    return row


def remove(image_id: str, root: Path = st.DATA) -> bool:
    rows = st.read_annotations(root)
    keep = [r for r in rows if r.get("id") != image_id]
    if len(keep) == len(rows):
        return False
    frozen = st.read_frozen(root)
    if frozen is not None and image_id in (frozen.get("test_ids") or []):
        raise st.ScreensError(f"{image_id} is in the frozen test split: removing it needs a deliberate --refreeze")
    st.write_annotations(keep, root)
    try:
        (st.paths(root)["images"] / f"{image_id}.png").unlink()
    except FileNotFoundError:
        pass
    return True


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    a = sub.add_parser("add")
    a.add_argument("image", type=Path)
    a.add_argument("--category", required=True, choices=st.CATEGORIES)
    a.add_argument("--lang", required=True, choices=st.LANGS)
    a.add_argument("--app", required=True, help="short label of the application, no personal data")
    a.add_argument("--annotator", required=True, help="a short id, not your name or e-mail")
    a.add_argument("--lines-file", type=Path, help="UTF-8 text file, one expected line per row (else type them)")
    a.add_argument("--cap-height", type=int, help="small_font only: height of a capital letter in the PNG, in pixels "
                                                  f"(at most {st.MAX_SMALL_CAP_HEIGHT_PX})")
    a.add_argument("--theme", choices=st.THEMES)
    a.add_argument("--scale", type=int, metavar="PERCENT", help="display scale of Windows, e.g. 150")
    a.add_argument("--confirm-no-personal-data", action="store_true")
    sub.add_parser("list")
    r = sub.add_parser("remove")
    r.add_argument("id")
    ap.add_argument("--data", type=Path, default=st.DATA)
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            rows = st.read_annotations(args.data)
            cfg = st.read_config(args.data)
            for row in rows:
                print(f"{row['id']}  {st.split_of(row['id'], cfg):4s}  {row['category']:10s} {row['lang']:6s} "
                      f"{len(row['lines']):3d} lines  {row['app']}")
            print(f"{len(rows)} images")
            return 0
        if args.command == "remove":
            print("removed" if remove(args.id, args.data) else "no such id")
            return 0
        if args.lines_file:
            lines = read_lines(args.lines_file.read_text(encoding="utf-8"))
        else:
            print("Type the expected text, one line per row; finish with an empty line:")
            lines = []
            while True:
                ln = sys.stdin.readline()
                if not ln or not ln.strip():
                    break
                lines.append(ln.strip())
        rec = add(args.image, args.category, args.lang, args.app, args.annotator, lines, args.data,
                  confirm_no_personal_data=args.confirm_no_personal_data, cap_height_px=args.cap_height,
                  theme=args.theme, scale_percent=args.scale)
        print(f"added {rec['id']} ({len(rec['lines'])} lines, {st.split_of(rec['id'], st.read_config(args.data))} split)")
        return 0
    except st.ScreensError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
