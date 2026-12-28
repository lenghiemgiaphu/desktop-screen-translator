#!/usr/bin/env python3
"""Draw the diagrams of the README, the paper and the poster into assets/diagrams/ (SVG, no drawing library).

    python scripts/make_diagrams.py            # write the diagrams
    python scripts/make_diagrams.py --check    # exit code 1 when a diagram on disk is out of date

``how-it-works``      the way of a captured text through the application (``core/translator.py``)
``research-map``      the research questions and, as dots, what each test said
``research-process``  the order of work of every experiment on human translations

The dots of ``research-map`` are read from ``results/``. What was NOT RUN is typed here: when RQ3 or RQ5 has been run, change ``research_map`` and
``research_process`` by hand. ``status.json`` stops the script when RQ3 has a result; the data of RQ5 are never in the repository, so nothing can remind you.
The look follows the result charts (``make_readme_charts.py``): a white card, one blue, and never colour alone, so it also works in black and white print.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_readme_charts import DIM, FRAME, INK, MAIN, RESULTS, ROOT, SURFACE, WIDTH, verdicts  # noqa: E402

OUT = ROOT / "assets" / "diagrams"
LINE, PANEL, TINT = "#8a919c", "#f6f7f9", "#eaf2fc"
EDGE = 24                                    # free space at the left and right edge
SMALL, BODY, NAME = 13, 13, 15               # font sizes; smaller text is unreadable when the paper prints the picture 15 cm wide


class Canvas:
    """A white card. Lines are drawn first and boxes over them, whatever the order of the calls."""

    def __init__(self, title: str, subtitle: str, height: int, description: str):
        self.title, self.subtitle, self.height, self.description = title, subtitle, height, description
        self.lines: List[str] = []
        self.shapes: List[str] = []

    def text(self, x: float, y: float, text: str, size: int = BODY, colour: str = INK, anchor: str = "start", bold: bool = False) -> None:
        weight = ' font-weight="600"' if bold else ""
        self.shapes.append(f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{colour}" text-anchor="{anchor}"{weight}>{escape(text)}</text>')

    def paragraph(self, x: float, y: float, lines: Sequence[str], colour: str = DIM, anchor: str = "start") -> None:
        for i, line in enumerate(lines):
            self.text(x, y + 18 * i, line, BODY, colour, anchor)

    def box(self, x: float, y: float, w: float, h: float, fill: str = SURFACE, stroke: str = LINE, dashed: bool = False) -> None:
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        self.shapes.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.2"{dash}/>')

    def arrow(self, path: str, colour: str = DIM, dashed: bool = False) -> None:
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        head = "blue" if colour == MAIN else "grey"
        self.lines.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="1.5"{dash} marker-end="url(#{head})"/>')

    def number(self, x: float, y: float, number: int) -> None:
        self.shapes.append(f'<circle cx="{x:g}" cy="{y:g}" r="12" fill="{INK}"/>')
        self.text(x, y + 5, str(number), 13, SURFACE, "middle", bold=True)

    def dot(self, x: float, y: float, supported: bool) -> None:
        fill, stroke = (MAIN, MAIN) if supported else (SURFACE, DIM)
        self.shapes.append(f'<circle cx="{x:g}" cy="{y:g}" r="5" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')

    def finish(self) -> str:
        self.text(EDGE, 34, self.title, 18, bold=True)
        self.text(EDGE, 56, self.subtitle, BODY, DIM)
        heads = "".join(f'<marker id="{name}" markerWidth="9" markerHeight="8" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse">'
                        f'<path d="M0 0 L9 4 L0 8 Z" fill="{colour}"/></marker>' for name, colour in (("grey", DIM), ("blue", MAIN)))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {self.height}" width="{WIDTH}" height="{self.height}" role="img" '
                f'font-family="Segoe UI, Inter, Helvetica, Arial, sans-serif">\n<title>{escape(self.title)}</title>\n'
                f'<desc>{escape(self.description)}</desc>\n<defs>{heads}</defs>\n'
                f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{self.height - 1}" rx="10" fill="{SURFACE}" stroke="{FRAME}"/>\n'
                + "\n".join(self.lines + self.shapes) + "\n</svg>\n")


def how_it_works() -> str:
    c = Canvas("From a screen region to a translation", "Each line of text stops at the first step that knows it. Only the last step can use the internet.", 566,
               "The program and the recognised text go to your terms, then to the translation memory, the cache and the engines; the answer is shown "
               "in a result window, a Watch card, the Lens or the guide.")
    left, width, right = 364, 280, 644                                             # the four steps
    shown = 700
    # Input
    c.box(EDGE, 163, 92, 54)
    c.text(70, 186, "F8,", NAME, anchor="middle", bold=True)
    c.text(70, 205, "then drag", BODY, anchor="middle")
    c.arrow("M116 182 H126 Q134 182 134 174 V163 Q134 155 142 155 H152")
    c.arrow("M116 198 H126 Q134 198 134 206 V217 Q134 225 142 225 H152")
    c.box(152, 126, 172, 58, TINT, MAIN)
    c.text(164, 150, "Which program?", NAME, bold=True)
    c.text(164, 170, "process, title, website", BODY, DIM)
    c.box(152, 196, 172, 76)
    c.text(164, 220, "Which text?", NAME, bold=True)
    c.paragraph(164, 240, ("Tesseract, Windows", "OCR or RapidOCR"))
    c.arrow(f"M324 155 H{left}", MAIN)
    c.arrow(f"M324 234 H{left}")
    # The steps
    steps: Tuple[Tuple[int, int, str, Tuple[str, ...]], ...] = (
        (126, 146, "Your terms, best match", ("Glossary, domain packs, database.", "A term of the same domain gets +10,", "a term of another domain −10.",
                                                 "If two are equal, this order decides.")),
        (304, 58, "Memory", ("a known sentence, other numbers",)),
        (394, 58, "Cache", ("same line as before",)),
        (484, 58, "Engines, in your order", ("only Google is on by default",)))
    for i, (y, height, name, lines) in enumerate(steps):
        c.box(left, y, width, height)
        c.number(left + 24, y + 24, i + 1)
        c.text(left + 46, y + 29, name, NAME, bold=True)
        c.paragraph(left + 46 if i else left + 14, y + 47 if i else y + 60, lines)
        c.arrow(f"M{right} {y + height / 2:g} H{shown}")
        if i:
            c.arrow(f"M{left + width / 2:g} {y - 32} V{y}")
            c.text(left + width / 2 + 10, y - 12, "no answer" if i < 3 else "", SMALL, DIM)
    # The edge of the computer
    c.lines.append(f'<path d="M{EDGE} 468 H{right + 34}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="2 5" stroke-linecap="round"/>')
    c.text(EDGE, 458, "On your computer", SMALL, bold=True)
    c.text(EDGE, 489, "May use the internet", SMALL, bold=True)
    c.paragraph(EDGE, 508, ("Text may leave, pictures never do.", "For password managers: no online", "engine, no history, no memory."))
    # What comes back
    c.arrow(f"M{left} 504 H352 Q344 504 344 496 V431 Q344 423 352 423 H{left}", dashed=True)
    c.arrow(f"M{left} 520 H338 Q330 520 330 512 V341 Q330 333 338 333 H{left}", dashed=True)
    c.text(318, 346, "answers are", SMALL, DIM, "end")
    c.text(318, 364, "remembered", SMALL, DIM, "end")
    c.box(shown, 126, 136, 416, PANEL)
    c.text(shown + 14, 155, "Shown as", NAME, bold=True)
    c.paragraph(shown + 14, 180, ("result window", "Watch card", "Lens", "guide frame"), INK)
    c.arrow(f"M{shown + 68} 126 V106 Q{shown + 68} 98 {shown + 60} 98 H512 Q504 98 504 106 V126", dashed=True)
    c.text(shown - 20, 90, "Save: the term goes into your glossary", SMALL, DIM, "end")
    return c.finish()


def outcomes(name: str, prefix: str = "") -> List[bool]:
    """One entry per verdict of a result file: True for supported, False for refuted."""
    found = [text for key, text in sorted(verdicts(name).items()) if key.startswith(prefix)]
    if not found or not all(text.startswith(("supported", "refuted")) for text in found):
        raise ValueError(f"{name}: no clear verdicts for {prefix!r}: {found}")
    return sorted((text.startswith("supported") for text in found), reverse=True)


def refuted(text: str) -> List[bool]:
    if not text.startswith("refuted"):
        raise ValueError(f"expected a refuted hypothesis: {text}")
    return [False]


def research_map() -> str:
    def read(name: str) -> dict:
        return json.loads((RESULTS / name).read_text(encoding="utf-8"))

    if read("status.json")["experiments"]["x3_ocr_real_screens"]["status"] != "NOT RUN":
        raise ValueError("RQ3 has a result now: change this diagram")
    senses = [refuted(s["verdict"])[0] for s in read("x1_senses.json")["summary"].values()]
    Rows = Sequence[Tuple[str, List[bool], str]]
    lanes: Tuple[Tuple[str, Sequence[str], Sequence[Tuple[str, Sequence[str], Rows]]], ...] = (
        ("Study A", ("Does a program's", "domain predict the", "word its translators", "chose?"), (
            ("RQ1b", ("Follow programs of", "the same domain"), (("Useful gain", outcomes("x1_natural.json"), "languages"),)),
            ("RQ1c", ("Give the domain only", "a small weight"), (("Useful gain", refuted(read("x1_soft.json")["verdict"]), "pooled test"),)),
            ("RQ1d", ("Only terms with", "several meanings"), (("Useful gain", senses, "sets of terms"),)))),
        ("Study B", ("Can a small model", "find the button that", "an English tutorial", "names, or say that it", "is not there?"), (
            ("RQ6", ("Point at one button,", "or stay silent"), (("Finds it", outcomes("x7_guide.json", "H6a"), "languages"),
                                                                 ("Refuses reliably", outcomes("x7_guide.json", "H6b"), "languages"))),
            ("RQ7", ("Mark up to three", "places"), (("Finds it", outcomes("x8_shortlist.json", "H7a"), "languages"),
                                                      ("Meets all limits", outcomes("x8_shortlist.json", "H7b"), "languages"))),
            ("RQ8", ("Let a second model", "check the answer"), (("Gain, few errors", outcomes("x9_verify.json", "H8a"), "languages"),
                                                                 ("Refuses reliably", outcomes("x9_verify.json", "H8b"), "languages"))))))
    c = Canvas("What was asked, and what the tests said", "One dot per test. An arrow means: the next question was written after this result.", 628,
               "Study A: no useful gain in any test. Study B: finding a button is supported, refusing is not good enough. Study C with users has not been run.")
    first, cell, gap = 206, 194, 24
    y = 80
    for (study, question, cells), height in zip(lanes, (126, 180)):
        c.text(EDGE, y + 24, study, NAME, bold=True)
        c.paragraph(EDGE, y + 46, question)
        for i, (code, idea, rows) in enumerate(cells):
            x = first + i * (cell + gap)
            c.box(x, y, cell, height, PANEL, FRAME)
            c.text(x + 14, y + 24, code, NAME, bold=True)
            c.paragraph(x + 14, y + 44, idea, INK)
            for j, (label, dots, unit) in enumerate(rows):
                at = y + 90 + 50 * j
                c.text(x + 14, at, label, SMALL, bold=True)
                for k, supported in enumerate(dots):
                    c.dot(x + 19 + 15 * k, at + 16, supported)
                c.text(x + 14 + 15 * len(dots) + 6, at + 21, f"{sum(dots)} of {len(dots)}" + (f" {unit}" if len(dots) < 6 else ""), SMALL, DIM)
            if i:
                c.arrow(f"M{x - gap} {y + 24} H{x}")
        y += height + 18
    full = 3 * cell + 2 * gap
    c.text(EDGE, y + 24, "Study C", NAME, bold=True)
    c.paragraph(EDGE, y + 46, ("Does the app help", "people?"))
    c.box(first, y, full, 76, SURFACE, INK, dashed=True)
    c.text(first + 14, y + 24, "RQ5", NAME, bold=True)
    c.text(first + full - 14, y + 24, "NOT RUN", NAME, anchor="end", bold=True)
    c.paragraph(first + 14, y + 46, ("Planned: 24 people. Each explains 12 labels, 6 with the app and 6 in their usual", "way. The criteria are already written."), INK)
    y += 94
    c.text(EDGE, y + 24, "The app's parts", NAME, bold=True)
    for i, (code, idea, state, dashed) in enumerate((("RQ2", "Learned memory", "synthetic data only", False), ("RQ4", "Watch mode", "synthetic data only", False),
                                                    ("RQ3", "Text recognition", "NOT RUN", True))):
        x = first + i * (cell + gap)
        c.box(x, y, cell, 58, SURFACE, INK if dashed else LINE, dashed)
        c.text(x + 14, y + 24, code, NAME, bold=True)
        c.text(x + 56, y + 24, idea)
        c.text(x + 14, y + 44, state, SMALL, INK if dashed else DIM, bold=dashed)
    c.dot(EDGE + 6, 600, True)
    c.text(EDGE + 18, 605, "supported", SMALL, DIM)
    c.dot(EDGE + 104, 600, False)
    c.text(EDGE + 116, 605, "refuted", SMALL, DIM)
    c.text(first, 605, "Synthetic data only test the mechanism. RQ1 has no result: its data set is not reviewed.", SMALL, DIM)
    return c.finish()


def research_process() -> str:
    c = Canvas("How a question is tested", "The order of work in the experiments on human translations (RQ1b to RQ1d, RQ6 to RQ8)", 356,
               "Write the criteria, tune on development data, freeze, run the test, let code apply the criteria. A result may raise a new question.")
    steps: Tuple[Tuple[str, Sequence[str]], ...] = (
        ("Write down", ("the hypothesis and", "what would", "refute it")),
        ("Tune", ("if there is anything", "to tune, on", "development data")),
        ("Freeze", ("the settings and", "the trained", "models")),
        ("Run the test", ("once, on programs", "or languages that", "were kept apart")),
        ("Report", ("code applies the", "criteria; negative", "results stay in")))
    width, gap, y = 150, 15.5, 84
    for i, (name, lines) in enumerate(steps):
        x = EDGE + i * (width + gap)
        c.box(x, y, width, 118, TINT if i == 0 else SURFACE, MAIN if i == 0 else LINE)
        c.number(x + 24, y + 24, i + 1)
        c.text(x + 43, y + 29, name, NAME, bold=True)
        c.paragraph(x + 12, y + 62, lines)
        if i:
            c.arrow(f"M{x - gap:g} {y + 59} H{x:g}")
    start, end = EDGE + width / 2, EDGE + 4 * (width + gap) + width / 2
    c.arrow(f"M{end:g} {y + 118} V222 Q{end:g} 230 {end - 8:g} 230 H{start + 8:g} Q{start:g} 230 {start:g} 222 V{y + 118}", dashed=True)
    c.text((start + end) / 2, 250, "A result may raise a new question. It needs data that did not suggest it.", SMALL, DIM, "middle")
    at = EDGE + 116
    c.text(EDGE, 286, "Exceptions", SMALL, bold=True)
    c.text(at, 286, "RQ1b followed a pilot on the same files, and was corrected and run again.", SMALL, DIM)
    c.text(at, 304, "RQ1d used data that had been seen before.", SMALL, DIM)
    c.text(EDGE, 330, "Not run yet", SMALL, bold=True)
    c.text(at, 330, "The study with users (RQ5). Its criteria and report texts are written.", SMALL, DIM)
    return c.finish()


DIAGRAMS: Dict[str, Callable[[], str]] = {"how-it-works.svg": how_it_works, "research-map.svg": research_map, "research-process.svg": research_process}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="compare the diagrams on disk with this script and results/, and write nothing")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    stale = 0
    for name, draw in DIAGRAMS.items():
        target, svg = args.out / name, draw()
        if not args.check:
            target.write_text(svg, encoding="utf-8", newline="\n")
        elif not target.is_file() or target.read_text(encoding="utf-8") != svg:
            stale += 1
            print(f"{name} is out of date: run python scripts/make_diagrams.py", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
