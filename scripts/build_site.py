#!/usr/bin/env python3
"""Build the project website from site/ into a folder that any static host can serve (standard library only).

    python scripts/build_site.py                    # writes build/site/, then open build/site/index.html
    python scripts/build_site.py --models release   # also fetches the models of finder.html (100 MB); or the path of a finder.zip

``site/index.html`` and ``site/finder.html`` are templates: ``{{name}}`` is filled in here. The charts come from ``results/``, the terms of the demo from
``database.json`` and the version from ``config.py``, so the page cannot drift from the repository. The built page is not committed;
``.github/workflows/pages.yml`` builds and publishes it. ``tests/test_build_site.py`` checks what the page must never contain.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from html import escape
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import make_readme_charts as charts  # noqa: E402
from config import APP_VERSION  # noqa: E402

SITE = ROOT / "site"
PAGES = ("index.html", "finder.html")
# Made by scripts/export_finder.py and published by hand in a release of its own, so that the repository stays small.
MODELS_URL = "https://github.com/lenghiemgiaphu/desktop-screen-translator/releases/download/finder-1/finder.zip"
MODELS_SHA256 = "9084f2af2ae317e9e090c8689f2cfd7da87421233bc369d1a7d3f6e831697d44"
MODELS_MB = 105                                      # what a visitor loads for a language in Latin script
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


def offers_table() -> str:
    """RQ10: up to three marked labels. Also checks what the page says in words about the verdicts."""
    lo, hi = 0.0, 100.0
    verdicts = charts.verdicts("x12_offers.json")
    body = []
    for lang, name in charts.NAMES.items():
        seeds = charts.rows("x12_offers_marking.csv", lang=lang, arm="verified")
        shown, empty = ([charts.pct(r[k]) for r in seeds] for k in ("shown", "empty"))
        supported = verdicts[f"H10b {lang}"] == "supported"
        if supported != (lang in finder_screens()["languages"]):
            raise ValueError(f"{name}: the demo offers the languages in which H10b is supported, and no other")
        marks = "".join(f'<s class="dot other" style="left:{at(v, lo, hi)}"></s>' for v in empty) + "".join(
            f'<s class="dot" style="left:{at(v, lo, hi)}"></s>' for v in shown)
        body.append(f'<tr><th scope="row">{name}</th><td><div>{marks}</div></td><td>{min(shown):.1f} %</td><td>{min(empty):.1f} %</td>'
                    f'<td>{"reached" if supported else "missed"}</td></tr>')
    return table("Solid: the right button was marked when it was there (at least 85 % required). Hollow: nothing was marked when it was missing (at least 40 % required). "
                 "One dot per training run; the numbers are the worst run.",
                 ("Language", "Share of lists", "Marked", "Left empty", "Limits"), body, [(at(t, lo, hi), f"{t} %") for t in (0, 25, 50, 75, 100)], 3)


def finder_screens() -> dict:
    return json.loads((SITE / "finder-screens.json").read_text(encoding="utf-8"))


def finder_values(models: bool) -> Dict[str, str]:
    screens = finder_screens()
    wrong = [100 - charts.pct(r["empty"]) for lang in screens["languages"] for r in charts.rows("x12_offers_marking.csv", lang=lang, arm="verified")]
    return {"finder_languages": "\n".join(f'<option value="{k}">{escape(v["name"])}</option>' for k, v in screens["languages"].items()),
            "finder_wanted": "\n".join(f'<option value="{i}"{" selected" * (label == "Show Sidebar")}>{escape(label)}</option>' for i, label in enumerate(screens["english"])),
            "finder_models": "yes" if models else "no", "finder_size": str(MODELS_MB),
            "false_min": f"{min(wrong):.0f}", "false_max": f"{max(wrong):.0f}", "offers_table": offers_table()}


def add_models(source: str, out: Path) -> bool:
    """Unpacks the models into ``out/finder``. ``False`` if the release does not exist yet: the page then works with its stored answers only."""
    if source == "release":
        try:
            with urllib.request.urlopen(MODELS_URL, timeout=90) as reply:  # nosec B310 - a fixed https address, and the content is checked below
                content = reply.read()
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            print("The release with the models does not exist yet: finder.html shows its stored answers only.", file=sys.stderr)
            return False
    else:
        content = Path(source).read_bytes()
    if hashlib.sha256(content).hexdigest() != MODELS_SHA256:
        raise ValueError("finder.zip differs from the pinned SHA-256")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        archive.extractall(out / "finder")
    return True


def values() -> Dict[str, str]:
    finding = [charts.pct(r["gain"]) for file, scope in (("x7_guide_finding.csv", {"terms": "unseen"}), ("x8_shortlist_finding.csv", {}))
               for r in charts.rows(file, primary="True", **scope)]
    return {"version": APP_VERSION, "context_table": context_table(), "finding_table": finding_table(), "refusing_table": refusing_table(),
            **{k: v for k, v in finder_values(False).items() if not k.startswith("finder_")},
            "gain_min": f"{min(finding):.1f}", "gain_max": f"{max(finding):.1f}",
            **{f"{part}_{domain}": draw(domain) for domain in DEMO for part, draw in (("labels", demo_labels), ("rows", demo_rows))}}


def render(template: str, fill: Dict[str, str]) -> str:
    names = set(re.findall(r"\{\{(\w+)\}\}", template))
    if names != set(fill):
        raise ValueError(f"The template and build_site.py disagree about: {', '.join(sorted(names ^ set(fill)))}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: fill[m.group(1)], template)


def build(out: Path, models: str = "") -> Path:
    shutil.copytree(SITE, out, dirs_exist_ok=True)
    found = add_models(models, out) if models else False
    for name, fill in zip(PAGES, (values(), finder_values(found))):
        (out / name).write_text(render((SITE / name).read_text(encoding="utf-8"), fill), encoding="utf-8", newline="\n")
    (out / "img").mkdir(exist_ok=True)
    for name in PICTURES:
        shutil.copyfile(ROOT / "assets" / "generated" / name, out / "img" / name)
    return out / "index.html"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "site")
    ap.add_argument("--models", default="", help="release, or the path of finder.zip")
    args = ap.parse_args(argv)
    print(build(args.out, args.models))
    return 0


if __name__ == "__main__":
    sys.exit(main())
