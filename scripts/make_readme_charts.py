#!/usr/bin/env python3
"""Draw the result charts of the README and of docs/research from the files in results/ into assets/charts/ (SVG, no plotting library).

    python scripts/make_readme_charts.py            # write the charts
    python scripts/make_readme_charts.py --check    # exit code 1 when a chart does not match results/

No number is typed here: rates, intervals and verdicts are read from ``results/``. Only the limits that a hypothesis fixed before its run
(5 points, 60 %, 5 % wrong) are constants. ``tests/test_make_readme_charts.py`` runs the check, so a chart cannot drift from the data.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
OUT = ROOT / "assets" / "charts"
WIDTH = 860
LEFT, RIGHT = 268, 660                       # the plot; row names are left of it, values right of it
ROW = 34
TOP = 92
INK, DIM, GRID, SURFACE, FRAME = "#191919", "#5f6368", "#e4e6ea", "#ffffff", "#d5d9e0"
MAIN, OTHER = "#257de0", "#8a919c"           # the studied method and what it is compared with
NAMES = {"vi": "Vietnamese", "zh_CN": "Chinese (simplified)", "ja": "Japanese", "ko": "Korean", "fr": "French", "de": "German",
         "es": "Spanish", "ru": "Russian"}
MIN_GAIN = 5.0                               # H1b, H1d: a smaller gain does not count
MIN_RIGHT, MAX_WRONG = 60.0, 5.0             # H8b


def rows(name: str, **match: str) -> List[Dict[str, str]]:
    with open(RESULTS / name, encoding="utf-8", newline="") as fh:
        lines = [line for line in fh if not line.startswith("#")]
    return [r for r in csv.DictReader(lines) if all(r[k] == v for k, v in match.items())]


def one(name: str, **match: str) -> Dict[str, str]:
    found = rows(name, **match)
    if len(found) != 1:
        raise ValueError(f"{name}: {len(found)} rows match {match}, expected 1")
    return found[0]


def verdicts(name: str) -> Dict[str, str]:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))["verdicts"]


def pct(value: str) -> float:
    return 100 * float(value)


class Svg:
    """A white card with a title, one horizontal scale and rows of marks."""

    def __init__(self, title: str, subtitle: str, lo: float, hi: float, description: str):
        self.title, self.subtitle, self.lo, self.hi, self.description = title, subtitle, lo, hi, description
        self.parts: List[str] = []
        self.y = TOP

    def x(self, value: float) -> float:
        return round(LEFT + (value - self.lo) / (self.hi - self.lo) * (RIGHT - LEFT), 1)

    def text(self, x: float, y: float, text: str, size: int = 13, colour: str = INK, anchor: str = "start", bold: bool = False) -> None:
        weight = ' font-weight="600"' if bold else ""
        self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{colour}" text-anchor="{anchor}"{weight}>{escape(text)}</text>')

    def line(self, x1: float, y1: float, x2: float, y2: float, colour: str, width: float = 2, dash: str = "") -> None:
        dashes = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colour}" stroke-width="{width}" stroke-linecap="round"{dashes}/>')

    def dot(self, value: float, colour: str, hover: str) -> None:
        self.parts.append(f'<circle cx="{self.x(value)}" cy="{self.y}" r="6" fill="{colour}" stroke="{SURFACE}" stroke-width="2">'
                          f'<title>{escape(hover)}</title></circle>')

    def row(self, name: str, value: str) -> None:
        self.text(24, self.y + 4, name)
        self.text(RIGHT + 22, self.y + 4, value)

    def group(self, name: str) -> None:
        self.y += 8
        self.text(24, self.y + 4, name, 12, DIM, bold=True)
        self.y += ROW - 6

    def finish(self, ticks: Sequence[float], unit: str, value_head: str, limit: Optional[Tuple[float, str]],
               legend: Sequence[Tuple[str, str]] = ()) -> str:
        bottom = self.y - ROW + 22
        back: List[str] = []
        marks, self.parts = self.parts, back                                     # the grid lies under the marks
        for tick in ticks:
            self.line(self.x(tick), TOP - 12, self.x(tick), bottom, GRID, 1)
            self.text(self.x(tick), bottom + 18, f"{tick:g}{unit}", 11, DIM, "middle")
        if limit is not None:
            self.line(self.x(limit[0]), TOP - 12, self.x(limit[0]), bottom, INK, 1.5, "2 5")
            self.text(self.x(limit[0]), TOP - 20, limit[1], 11, DIM, "middle")
        self.text(24, 32, self.title, 17, bold=True)
        self.text(24, 52, self.subtitle, 12, DIM)
        self.text(RIGHT + 22, TOP - 20, value_head, 11, DIM)
        height, at = bottom + 36, 24
        if legend:
            height += 24
            for colour, name in legend:
                self.parts.append(f'<circle cx="{at + 5}" cy="{height - 20}" r="5" fill="{colour}"/>')
                self.text(at + 16, height - 16, name, 12, DIM)
                at += 40 + 7 * len(name)
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" role="img" '
                f'font-family="Segoe UI, Inter, Helvetica, Arial, sans-serif">\n<title>{escape(self.title)}</title>\n'
                f'<desc>{escape(self.description)}</desc>\n'
                f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="10" fill="{SURFACE}" stroke="{FRAME}"/>\n')
        return head + "\n".join(back + marks) + "\n</svg>\n"


def context_chart() -> str:
    """RQ1b to RQ1d: gain of a rule that knows the domain over the most common translation."""
    svg = Svg("Does knowing the application's domain pick a better word? No gain shown.",
              "Change in matches with a held-out program's human translation, in points; line: 95 % interval", -6, 6,
              "No interval lies above zero, and none reaches the 5 points that were required for the two hard-rule questions.")
    groups = (("Hard rule: the most common word of the same domain", (
                  ("Vietnamese, contested terms", "x1_natural_comparisons.csv", dict(lang="vi", set="contested", a="frequent", b="context")),
                  ("Chinese, contested terms", "x1_natural_comparisons.csv", dict(lang="zh_CN", set="contested", a="frequent", b="context")),
                  ("Six other languages", "x1_soft_comparisons.csv", dict(lang="pooled", a="frequent", b="context")),
                  ("Several meanings: marked", "x1_senses_comparisons.csv", dict(lang="pooled", set="marked", a="frequent", b="context")),
                  ("Several meanings: divergent", "x1_senses_comparisons.csv", dict(lang="pooled", set="divergent", a="frequent", b="context")))),
              ("Soft rule: the domain adds a small weight (needed: 1)", (
                  ("Six other languages", "x1_soft_comparisons.csv", dict(lang="pooled", a="frequent", b="soft")),)))
    for title, entries in groups:
        svg.group(title)
        for name, file, match in entries:
            r = one(file, **match)
            gain, lo, hi = pct(r["gain"]), pct(r["ci95_lo"]), pct(r["ci95_hi"])
            value = f"{gain:+.1f}  [{lo:.1f}, {hi:.1f}]"
            svg.line(svg.x(lo), svg.y, svg.x(hi), svg.y, MAIN)
            svg.dot(gain, MAIN, f"{name}: {value}, {r['n_terms']} terms")
            svg.row(name, value)
            svg.y += ROW
    svg.line(svg.x(0), TOP - 12, svg.x(0), svg.y - ROW + 22, DIM, 1)
    return svg.finish((-6, -4, -2, 0, 2, 4, 6), "", "points [95 % interval]", (MIN_GAIN, "hard rule needs 5"))


def finding_chart() -> str:
    """RQ6 and RQ7: the trained encoder against the best baseline of each language."""
    svg = Svg("Finding a named button in another language: a small trained model helps",
              "Share of screens (lists of 30 labels, not real desktops) where the right label is found", 60, 100,
              "In all eight languages the trained encoder finds the label more often than the best baseline.")
    # X7 also marks its secondary sets (all terms, 60 labels) with the primary pair of arms: only the headline set is drawn.
    for title, file, scope in (("Right label is the first choice (RQ6)", "x7_guide_finding.csv", {"terms": "unseen"}),
                               ("Right label is among the first three (RQ7)", "x8_shortlist_finding.csv", {})):
        svg.group(title)
        for r in rows(file, primary="True", **scope):
            before, after = pct(r["rate_a"]), pct(r["rate_b"])
            name = NAMES[r["lang"]]
            svg.line(svg.x(before), svg.y, svg.x(after), svg.y, GRID, 4)
            svg.dot(before, OTHER, f"{name}: best baseline ({r['a']}) {before:.1f} %")
            svg.dot(after, MAIN, f"{name}: trained encoder {after:.1f} %")
            svg.row(name, f"{before:.1f} → {after:.1f} %  ({pct(r['gain']):+.1f})")
            svg.y += ROW
    return svg.finish((60, 70, 80, 90, 100), " %", "baseline → trained (points)", None,
                      ((OTHER, "best baseline of that language"), (MAIN, "trained encoder, mean of three seeds")))


def refusing_chart() -> str:
    """RQ8: right answers of the encoder with the verifier, per seed, and whether the wrong ones stayed rare."""
    svg = Svg("Staying silent when the button is missing: not good enough, so not in the app",
              "Right answers when the button is there, in %; one dot per training seed", 0, 80,
              "Every language misses at least one of the two limits that were fixed before the run.")
    outcome = verdicts("x9_verify.json")
    for lang, name in NAMES.items():
        seeds = rows("x9_verify_refusing.csv", lang=lang, arm="verified")
        right = [pct(r["present_right"]) for r in seeds]
        wrong = [pct(r["wrong_share"]) for r in seeds if r["wrong_share"]]
        svg.line(svg.x(min(right)), svg.y, svg.x(max(right)), svg.y, GRID, 4)
        for r, value in zip(seeds, right):
            svg.dot(value, MAIN, f"{name}, seed {r['seed']}: {value:.1f} % right, "
                                 + (f"{pct(r['wrong_share']):.1f} % of its answers wrong" if r["wrong_share"] else "no usable limit found, so no answers"))
        note = " (over 5 %)" if max(wrong) > MAX_WRONG else " (one seed: no limit)" if len(wrong) < len(seeds) else ""
        svg.row(name, f"{max(wrong):.1f} %{note}")
        if not outcome[f"H8b {lang}"].startswith("refuted"):
            raise ValueError(f"H8b {lang} is no longer refuted: the title of this chart is wrong")
        svg.y += ROW
    return svg.finish((0, 20, 40, 60, 80), " %", "wrong answers, worst seed", (MIN_RIGHT, "needed: 60 %"))


def unsure_chart() -> str:
    """X11, exploratory: wrong answers against the share of cases answered, one small panel per language."""
    curves = json.loads((RESULTS / "x11_unsure.json").read_text(encoding="utf-8"))["curves"]
    wide, high, gap, top, peak = 176, 104, 26, 112, 60.0
    parts: List[str] = []

    def text(x: float, y: float, words: str, size: int = 11, colour: str = DIM, anchor: str = "start", bold: bool = False) -> None:
        weight = ' font-weight="600"' if bold else ""
        parts.append(f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{colour}" text-anchor="{anchor}"{weight}>{escape(words)}</text>')
    text(24, 32, "When the button is there, the model is rarely wrong. When it may be missing, it often is.", 17, INK, bold=True)
    text(24, 52, "Up: wrong answers, %. Across: share of the cases answered, the most confident first, %. EXPLORATORY, on the programs of RQ8.", 12)
    for i, (colour, name) in enumerate(((MAIN, "on half of the screens the button is missing"), (OTHER, "the button is always there"))):
        parts.append(f'<circle cx="{30 + 300 * i}" cy="74" r="5" fill="{colour}"/>')
        text(42 + 300 * i, 78, name, 12)
    for i, (lang, name) in enumerate(NAMES.items()):
        left, base = 46 + (i % 4) * (wide + gap), top + high + (i // 4) * (high + 62)
        text(left, base - high - 6, name, 12, INK, bold=True)
        for tick in (0, 20, 40, 60):
            y = base - tick / peak * high
            parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + wide}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
            if i % 4 == 0:
                text(left - 7, y + 4, str(tick), anchor="end")
        for tick in (0, 50, 100):
            text(left + tick / 100 * wide, base + 16, str(tick), anchor="middle")
        own = [r for r in curves if r["lang"] == lang and r["arm"] == "verified"]
        for key, colour in (("wrong_present_only", OTHER), ("wrong", MAIN)):
            points = " ".join(f"{left + r['answered'] / 100 * wide:.1f},{base - 100 * r[key] / peak * high:.1f}" for r in own)
            parts.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">'
                         f'<title>{escape(name)}: {100 * own[9][key]:.1f} % wrong at half of the cases, {100 * own[-1][key]:.1f} % at all</title></polyline>')
    height = top + 2 * high + 62 + 34
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif"><title>Wrong answers and answered cases</title><desc>Mean of three training seeds, model with verifier. '
            f'The values are in results/x11_unsure_curves.csv.</desc><rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="8" fill="{SURFACE}" stroke="{FRAME}"/>'
            + "".join(parts) + "</svg>\n")


CHARTS: Dict[str, Callable[[], str]] = {"rq1-context.svg": context_chart, "rq6-rq7-finding.svg": finding_chart, "rq8-refusing.svg": refusing_chart,
                                          "x11-risk-coverage.svg": unsure_chart}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="compare the charts on disk with results/ and write nothing")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    stale = 0
    for name, draw in CHARTS.items():
        target, svg = args.out / name, draw()
        if not args.check:
            target.write_text(svg, encoding="utf-8", newline="\n")
        elif not target.is_file() or target.read_text(encoding="utf-8") != svg:
            stale += 1
            print(f"{name} does not match results/: run python scripts/make_readme_charts.py", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
