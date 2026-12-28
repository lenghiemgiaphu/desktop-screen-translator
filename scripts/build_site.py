#!/usr/bin/env python3
"""Build the project website from site/ into a folder that any static host can serve (standard library only).

    python scripts/build_site.py                    # writes build/site/, then open build/site/index.html

``site/index.html`` is a template: ``{{name}}`` is filled in here. The charts come from ``results/``, the terms of the demo from
``database.json`` and the version from ``config.py``, so the page cannot drift from the repository. The built page is not committed;
``.github/workflows/pages.yml`` builds and publishes it. ``tests/test_build_site.py`` checks what the page must never contain.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from html import escape
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import make_readme_charts as charts  # noqa: E402
from config import APP_VERSION  # noqa: E402

SITE = ROOT / "site"
# Pictures are chosen by hand: a picture must not show a label of the user study (study/task_cards.md) next to its translation.
PICTURES = ("mode-bar.png", "guide.png", "study-mode.png")
# The labels of the two drawn programs, with an English gloss for readers who do not know Vietnamese. The translations are looked up.
DEMO = {
    "ide": (("Branch", "a branch of source code"), ("Merge", "join two branches"), ("Commit", "record the changes")),
    "office": (("Branch", "an office of a company"), ("Merge", "join cells into one"), ("Print", "put on paper")),
}


def demo_rows(domain: str) -> str:
    """The result rows of one drawn program: the entry of its domain, or the entry that holds everywhere."""
    entries = json.loads((ROOT / "database.json").read_text(encoding="utf-8")).values()
    rows = []
    for term, gloss in DEMO[domain]:
        found = [e["vi"] for wanted in (domain, "global") for e in entries if e["en"] == term and e["context"] == wanted]
        if not found:
            raise ValueError(f"database.json has no entry {term!r} for {domain}")
        rows.append(f'<li data-term="{escape(term)}"><b lang="vi">{escape(found[0])}</b><span>{escape(term)}</span><i>{escape(gloss)}</i></li>')
    return "\n".join(rows)


def demo_labels(domain: str) -> str:
    return "\n".join(f'<li data-term="{escape(term)}">{escape(term)}</li>' for term, _ in DEMO[domain])


def at(value: float, lo: float, hi: float) -> str:
    return f"{100 * (value - lo) / (hi - lo):.2f}%"


def table(caption: str, heads: Sequence[str], body: Sequence[str], ticks: Sequence[Tuple[str, str]], after: int) -> str:
    """A chart is a real table with one cell per row that holds marks, so it can be read without seeing it."""
    head = "".join(f'<th scope="col"{" class=plot" if i == 1 else ""}>{escape(h)}</th>' for i, h in enumerate(heads))
    axis = "".join(f'<span style="left:{x}">{escape(t)}</span>' for x, t in ticks)
    foot = f'<tr aria-hidden="true" class="axis"><td></td><td><div>{axis}</div></td>' + "<td></td>" * after + "</tr>"
    return f'<table class="chart"><caption>{escape(caption)}</caption>\n<thead><tr>{head}</tr></thead>\n<tbody>\n' + "\n".join(body) + f"\n{foot}\n</tbody></table>"


def group(name: str, columns: int) -> str:
    return f'<tr class="group"><th scope="rowgroup" colspan="{columns}">{escape(name)}</th></tr>'


def context_table() -> str:
    lo, hi = -6.0, 6.0
    hard, wide = dict(a="frequent", b="context"), dict(lang="pooled")
    groups = (("Follow only programs of the same domain", (
                  ("Vietnamese", "x1_natural_comparisons.csv", dict(lang="vi", set="contested", **hard)),
                  ("Chinese (simplified)", "x1_natural_comparisons.csv", dict(lang="zh_CN", set="contested", **hard)),
                  ("Six other languages", "x1_soft_comparisons.csv", {**wide, **hard}),
                  ("Words marked as having several meanings", "x1_senses_comparisons.csv", dict(set="marked", **wide, **hard)),
                  ("Words translated differently in several languages", "x1_senses_comparisons.csv", dict(set="divergent", **wide, **hard)))),
              ("Give the same domain a little more weight", (
                  ("Six other languages", "x1_soft_comparisons.csv", dict(a="frequent", b="soft", **wide)),)))
    body = []
    for title, entries in groups:
        body.append(group(title, 3))
        for name, file, match in entries:
            r = charts.one(file, **match)
            gain, low, high = (charts.pct(r[k]) for k in ("gain", "ci95_lo", "ci95_hi"))
            marks = (f'<s class="zero" style="left:{at(0, lo, hi)}"></s><s class="range" style="left:{at(low, lo, hi)};right:{at(-high, lo, hi)}"></s>'
                     f'<s class="dot" style="left:{at(gain, lo, hi)}"></s>')
            body.append(f'<tr><th scope="row">{escape(name)}</th><td><div>{marks}</div></td><td>{gain:+.1f} <small>[{low:.1f}, {high:.1f}]</small></td></tr>')
    return table("Change in matches with the human translation, in points, against the most common word. The line is the 95 % interval.",
                 ("Words compared", "Change", "Points"), body, [(at(t, lo, hi), f"{t:+d}" if t else "0") for t in (-6, -3, 0, 3, 6)], 1)


def finding_table() -> str:
    lo, hi = 60.0, 100.0
    body = []
    for title, file, scope in (("The right label is the first choice", "x7_guide_finding.csv", {"terms": "unseen"}),
                               ("The right label is among the first three", "x8_shortlist_finding.csv", {})):
        body.append(group(title, 4))
        for r in charts.rows(file, primary="True", **scope):
            before, after = charts.pct(r["rate_a"]), charts.pct(r["rate_b"])
            marks = (f'<s class="gain" style="left:{at(before, lo, hi)};right:{at(lo + hi - after, lo, hi)}"></s>'
                     f'<s class="dot other" style="left:{at(before, lo, hi)}"></s><s class="dot" style="left:{at(after, lo, hi)}"></s>')
            body.append(f'<tr><th scope="row">{charts.NAMES[r["lang"]]}</th><td><div>{marks}</div></td><td>{before:.1f} %</td><td><b>{after:.1f} %</b></td></tr>')
    return table("Share of label lists in which the right label was found. Hollow: best baseline of that language. Solid: trained model, mean of three runs.",
                 ("Language", "Found", "Baseline", "Trained"), body, [(at(t, lo, hi), f"{t} %") for t in (60, 70, 80, 90, 100)], 2)


def refusing_table() -> str:
    lo, hi = 0.0, 80.0
    verdicts = charts.verdicts("x9_verify.json")
    body = []
    for lang, name in charts.NAMES.items():
        seeds = charts.rows("x9_verify_refusing.csv", lang=lang, arm="verified")
        right = [charts.pct(r["present_right"]) for r in seeds]
        wrong = [charts.pct(r["wrong_share"]) for r in seeds if r["wrong_share"]]
        few, many = min(right) < charts.MIN_RIGHT, max(wrong) > charts.MAX_WRONG
        if not (few or many) or not verdicts[f"H8b {lang}"].startswith("refuted"):
            raise ValueError(f"{name} reaches both limits now: the text of the page is wrong")
        marks = f'<s class="limit" style="left:{at(charts.MIN_RIGHT, lo, hi)}"></s>' + "".join(
            f'<s class="dot" style="left:{at(v, lo, hi)}"></s>' for v in right)
        why = " and ".join(["too few right"] * few + ["too many wrong"] * many)
        body.append(f'<tr><th scope="row">{name}</th><td><div>{marks}</div></td><td>{min(right):.1f} %</td><td>{max(wrong):.1f} %</td><td>{why}</td></tr>')
    return table("Right answers when the button is on the screen, one dot per training run. The dashed line is the 60 % that was required.",
                 ("Language", "Right answers", "Right, worst run", "Wrong, worst run", "Missed because"), body,
                 [(at(t, lo, hi), f"{t} %") for t in (0, 20, 40, 60, 80)], 3)


def values() -> Dict[str, str]:
    finding = [charts.pct(r["gain"]) for file, scope in (("x7_guide_finding.csv", {"terms": "unseen"}), ("x8_shortlist_finding.csv", {}))
               for r in charts.rows(file, primary="True", **scope)]
    return {"version": APP_VERSION, "context_table": context_table(), "finding_table": finding_table(), "refusing_table": refusing_table(),
            "gain_min": f"{min(finding):.1f}", "gain_max": f"{max(finding):.1f}",
            **{f"{part}_{domain}": draw(domain) for domain in DEMO for part, draw in (("labels", demo_labels), ("rows", demo_rows))}}


def render(template: str, fill: Dict[str, str]) -> str:
    names = set(re.findall(r"\{\{(\w+)\}\}", template))
    if names != set(fill):
        raise ValueError(f"site/index.html and build_site.py disagree about: {', '.join(sorted(names ^ set(fill)))}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: fill[m.group(1)], template)


def build(out: Path) -> Path:
    page = render((SITE / "index.html").read_text(encoding="utf-8"), values())
    shutil.copytree(SITE, out, dirs_exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
    (out / "img").mkdir(exist_ok=True)
    for name in PICTURES:
        shutil.copyfile(ROOT / "assets" / "generated" / name, out / "img" / name)
    return out / "index.html"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "site")
    print(build(ap.parse_args(argv).out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
