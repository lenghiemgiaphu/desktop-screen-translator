#!/usr/bin/env python3
"""Render the SYNTHETIC UI images used by ``python main.py --demo`` into assets/demo/ and write assets/demo/demo.json.

These are generated drawings (a title bar and lines of text), not screenshots of real applications and not test data: they
exist so the offline demo has something to read. Every image carries the caption "SYNTHETIC DEMO IMAGE".

    python scripts/make_demo_images.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "demo"
FONTS = ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf", "segoeui.ttf", "Arial.ttf")

SCENES: List[Dict[str, object]] = [
    {"id": "vscode_git", "process": "Code.exe", "window_title": "main.py - project - Visual Studio Code", "host": "",
     "theme": "dark", "lines": ["Branch", "Merge", "Stage Changes"],
     "note": "'Branch' and 'Merge' in a code editor mean the version-control sense."},
    {"id": "excel_sheet", "process": "EXCEL.EXE", "window_title": "Book1 - Excel", "host": "",
     "theme": "light", "lines": ["Branch", "Merge Cells", "Freeze Panes", "Pivot Table"],
     "note": "The same word 'Branch' in a spreadsheet is a company branch."},
    {"id": "chrome_settings", "process": "chrome.exe", "window_title": "Settings - Google Chrome", "host": "",
     "theme": "light", "lines": ["Clear Browsing Data", "Cookies and Site Data", "Site Settings", "On Startup"],
     "note": "Browser settings terms from the shipped glossary."},
    {"id": "terminal_memory", "process": "Code.exe", "window_title": "Terminal - project - Visual Studio Code", "host": "",
     "theme": "dark", "lines": ["9 files changed", "Quokka sync"],
     "note": "'9 files changed' is answered by the translation memory (the demo seeds it with '3 files changed'); "
             "'Quokka sync' is in no offline source, so the demo says so instead of calling an online engine."},
]
MEMORY_SEED = {"source": "3 files changed", "target": "Đã thay đổi 3 tệp", "lang": "vi", "domain": "ide"}


def load_font(size: int):
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render(scene: Dict[str, object]) -> Image.Image:
    dark = scene["theme"] == "dark"
    bg, fg, bar, bar_fg = ((30, 30, 32), (230, 230, 230), (50, 50, 54), (200, 200, 200)) if dark else \
        ((250, 250, 250), (20, 20, 20), (225, 228, 235), (30, 30, 30))
    lines = scene["lines"]
    font, small = load_font(26), load_font(15)
    width, row = 640, 52
    height = 44 + 30 + row * len(lines) + 40
    img = Image.new("RGB", (width, height), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 38], fill=bar)
    d.text((14, 9), str(scene["window_title"]), font=small, fill=bar_fg)
    y = 38 + 30
    for text in lines:
        d.text((28, y), str(text), font=font, fill=fg)
        y += row
    d.text((14, height - 26), "SYNTHETIC DEMO IMAGE", font=small, fill=(150, 150, 150))
    return img


def main(out: Optional[Path] = None) -> int:
    out = Path(out or OUT)
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for scene in SCENES:
        name = f"{scene['id']}.png"
        render(scene).save(out / name)
        entries.append({"image": name, **{k: v for k, v in scene.items() if k != "theme"}})
    doc = {"synthetic": True, "caption": "SYNTHETIC DEMO IMAGES: drawings made by scripts/make_demo_images.py, "
                                         "not screenshots of real applications and not evaluation data",
           "memory_seed": MEMORY_SEED, "scenes": entries}
    (out / "demo.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(entries)} synthetic demo images to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
