"""Fill docs/research/REPORT.template.md from results/ and study/results/ -> docs/research/REPORT.md.

Every ``{{name}}`` in the template must be produced by a registered function below from a result file. The build FAILS
(exit 1, no output written) when:
  * a result file is missing                       -> "X not run";
  * a result is marked NOT FOR REPORTING / synthetic / carries a banner;
  * a result is stale: the sha256 of an input file recorded in the result differs from the file now;
  * the template uses a placeholder that has no registered function, or a registered value is missing.
No number is ever typed into the template by hand.   Optional: ``--pdf`` runs pandoc if it is installed.
``--final`` also refuses a draft: passages the author still has to write, and results whose code was not committed when they ran.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent


class ReportError(RuntimeError):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def load_result(path: Path, input_roots: Optional[Dict[str, Path]] = None) -> dict:
    if not path.exists():
        raise ReportError(f"{path.name}: result missing (the experiment has not been run)")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("banner") or doc.get("not_for_reporting") or doc.get("synthetic"):
        raise ReportError(f"{path.name}: marked {doc.get('banner') or 'synthetic / not for reporting'} - cannot be reported")
    meta = doc.get("meta", {})
    for name, recorded in (meta.get("input_sha256") or {}).items():
        current = (input_roots or {}).get(name)
        if current is None:
            continue
        if not current.exists() or _sha(current) != recorded:
            raise ReportError(f"{path.name}: stale - input {name} changed since the result was produced; re-run the experiment")
    return doc


def _pick(rows: Sequence[dict], **where: str) -> dict:
    hit = [r for r in rows if all(str(r.get(k)) == v for k, v in where.items())]
    if len(hit) != 1:
        raise ReportError(f"expected exactly one row for {where}, found {len(hit)}")
    return hit[0]


def pct(x) -> str:
    if x in (None, ""):
        raise ReportError("value missing")
    return f"{float(x) * 100:.1f} %"


def points(x) -> str:
    """A difference of two rates in percentage points; ``-0.0`` is written as ``0.0``."""
    if x in (None, ""):
        raise ReportError("value missing")
    return f"{round(float(x) * 100, 1) + 0.0:.1f}"


def effect(row: dict) -> str:
    return f"{points(row['gain'])} [{points(row['ci95_lo'])}, {points(row['ci95_hi'])}]"


def p_value(x) -> str:
    if x in (None, ""):
        raise ReportError("value missing")
    return "< 0.001" if float(x) < 0.001 else f"= {float(x):.{3 if float(x) < 0.1 else 2}f}"


REPORTED = ("x1_natural", "x1_soft", "x1_senses", "x7_guide", "x8_shortlist", "x9_verify")     # experiments on human translations; everything else is not quoted
SHORTLIST_LANGS = ("ja", "ko", "fr", "de", "es", "ru")
Registry = Dict[str, Callable[[], str]]


def build_registry(results: Path, study_results: Path, input_roots: Dict[str, Dict[str, Path]]) -> Registry:
    """Placeholder -> function. ``input_roots``: result name -> the input files whose hashes the result recorded."""
    def doc(name: str) -> dict:
        return load_result(results / f"{name}.json", input_roots.get(name))

    def row(name: str, table: str = "comparisons", **where: str) -> dict:
        return _pick([{k: str(v) if k in where else v for k, v in r.items()} for r in doc(name)[table]], **where)

    def limited(found: dict, key: str, fmt: Callable = pct) -> str:
        """A value that exists only where a refusal limit was found."""
        return "no limit" if found["limit"] is None else fmt(found[key])

    def seeds(name: str, table: str, key: str, fmt: Callable = pct, **where: str) -> Callable[[], str]:
        """The value of every training seed, because the criteria apply to each of them."""
        return lambda: " / ".join(limited(row(name, table, arm=f"tuned_{s}", **where), key, fmt) for s in (1, 2, 3))

    def study() -> dict:
        return load_result(study_results / "study_analysis.json")

    reg: Registry = {
        "study.n_participants": lambda: str(study()["n_participants"]),
        "study.sus_mean": lambda: f"{study()['sus']['mean']:.1f}",
        "soft.weight": lambda: str(doc("x1_soft")["meta"]["weight"]),
        "soft.verdict": lambda: str(doc("x1_soft")["verdict"]),
        "soft.shuffle_p": lambda: p_value(doc("x1_soft")["shuffle_check"]["p"]),
    }

    def add(prefix: str, name: str, **where: str) -> None:
        """The numbers of one comparison ``b`` minus ``a``: rates, effect with CI, p-values and sizes."""
        def field(key: str, fmt: Callable = str) -> Callable[[], str]:
            return lambda: fmt(row(name, **where)[key])
        reg.update({f"{prefix}.rate_a": field("rate_a", pct), f"{prefix}.rate_b": field("rate_b", pct),
                    f"{prefix}.effect": lambda: effect(row(name, **where)),
                    f"{prefix}.p": field("permutation_p", p_value), f"{prefix}.p_holm": field("permutation_p_holm", p_value),
                    f"{prefix}.n_terms": field("n_terms"), f"{prefix}.n_cases": field("n_cases"),
                    f"{prefix}.n_programs": field("n_programs"),
                    f"{prefix}.programs": lambda: "[{}, {}]".format(*(points(row(name, **where)[f"program_ci95_{e}"]) for e in ("lo", "hi"))),
                    f"{prefix}.terms": lambda: "{} / {}".format(*(row(name, **where)[f"terms_{arm}_better"] for arm in "ba"))})

    for lang in ("vi", "zh_CN"):
        add(f"natural.{lang}", "x1_natural", lang=lang, set="contested", a="frequent", b="context")
        add(f"natural.{lang}.wrong", "x1_natural", lang=lang, set="contested", a="wrong", b="context")
        reg[f"natural.{lang}.verdict"] = lambda lang=lang: str(doc("x1_natural")["verdicts"][lang])
    add("soft", "x1_soft", lang="pooled", a="frequent", b="soft")
    add("soft.hard", "x1_soft", lang="pooled", a="frequent", b="context")
    for terms in ("marked", "divergent"):
        add(f"senses.{terms}", "x1_senses", set=terms, lang="pooled", a="frequent", b="context")
        add(f"senses.{terms}.wrong", "x1_senses", set=terms, lang="pooled", a="wrong", b="context")
        reg[f"senses.{terms}.ceiling"] = lambda terms=terms: pct(doc("x1_senses")["summary"][terms]["ceiling"])
        reg[f"senses.{terms}.verdict"] = lambda terms=terms: str(doc("x1_senses")["summary"][terms]["verdict"])
    for lang in ("vi", "zh_CN", *SHORTLIST_LANGS):
        guide = lang in ("vi", "zh_CN")
        prefix, name, where = (f"guide.{lang}", "x7_guide", {"terms": "unseen"}) if guide else (f"shortlist.{lang}", "x8_shortlist", {})
        where = {"table": "finding", "lang": lang, "primary": "True", **where}
        add(prefix, name, **where)
        reg[f"{prefix}.baseline"] = lambda name=name, where=where: str(row(name, **where)["a"])
        for h in "ab":
            key = f"H{6 if guide else 7}{h} {lang}"
            reg[f"{prefix}.verdict_{h}"] = lambda name=name, key=key: str(doc(name)["verdicts"][key])
        if guide:
            for key, short in (("wrong_share", "wrong"), ("present_right", "right")):
                reg[f"{prefix}.{key}"] = seeds(name, "refusing", key, lang=lang, terms="unseen")
                reg[f"{prefix}.baseline_{short}"] = lambda lang=lang, key=key, where=where: limited(
                    row("x7_guide", "refusing", lang=lang, terms="unseen", arm=str(row("x7_guide", **where)["a"])), key)
            reg[f"{prefix}.untrained"] = lambda lang=lang: pct(row("x7_guide", "finding", lang=lang, terms="unseen", a="embed")["rate_a"])
        else:
            for key, fmt in (("shown", pct), ("places", lambda v: f"{v:.2f}"), ("empty", pct)):
                reg[f"{prefix}.{key}"] = seeds(name, "marking", key, fmt, lang=lang)
        prefix = f"refusing.{lang}"
        add(prefix, "x9_verify", table="gain", lang=lang)
        for h in "ab":
            reg[f"{prefix}.verdict_{h}"] = lambda key=f"H8{h} {lang}": str(doc("x9_verify")["verdicts"][key])
        for key in ("wrong_share", "present_right"):
            def per_seed(key: str = key, lang: str = lang) -> str:
                rows = [row("x9_verify", "refusing", lang=lang, arm="verified", seed=s) for s in ("1", "2", "3")]
                return " / ".join(limited(r, key) for r in rows)
            reg[f"{prefix}.{key}"] = per_seed

        def reach(lang: str = lang) -> str:
            """Mean of the three seeds, without and with the second model."""
            return " / ".join(pct(sum(row("x9_verify", "refusing", lang=lang, arm=arm, seed=s)["reach"] for s in ("1", "2", "3")) / 3)
                              for arm in ("similarity", "verified"))
        reg[f"{prefix}.reach"] = reach
    return reg


def default_input_roots() -> Dict[str, Dict[str, Path]]:
    """The same input name means different files in different experiments, so the map is per result."""
    natural = ROOT / "data" / "uict_natural"
    config = ROOT / "experiments" / "configs" / "x1_soft.json"
    encoder = ROOT / "experiments" / "configs" / "x7_guide.json"
    return {"x1_natural": {"sources": natural / "sources.json"},
            "x1_soft": {"sources": natural / "sources_heldout.json", "config": config},
            "x1_senses": {"sources": natural / "sources.json", "sources_heldout": natural / "sources_heldout.json", "config": config},
            "x7_guide": {"sources": natural / "sources.json", "sources_heldout": natural / "sources_heldout.json", "config": encoder},
            "x8_shortlist": {"sources_heldout": natural / "sources_heldout.json", "config": encoder},
            "x9_verify": {"sources": natural / "sources.json", "sources_heldout": natural / "sources_heldout.json", "encoder": encoder,
                          "config": ROOT / "experiments" / "configs" / "x9_verify.json", "sources_refusal": natural / "sources_refusal.json"}}


AUTHOR_NOTE = re.compile(r"\*\(author: (.+?)\)\*", re.DOTALL)


def open_items(text: str, results: Path) -> List[str]:
    """What still separates a draft that builds from a final paper."""
    items = [f"author: {' '.join(note.split())}" for note in AUTHOR_NOTE.findall(text)]
    for name in REPORTED:
        commit = str(load_result(results / f"{name}.json").get("meta", {}).get("commit", ""))
        if not commit or "+dirty" in commit:
            items.append(f"{name}: run again from a clean commit (recorded: {commit or 'no commit'})")
    return items


def render(template: str, registry: Dict[str, Callable[[], str]]) -> str:
    names = sorted(set(re.findall(r"\{\{\s*([\w.]+)\s*\}\}", template)))
    values: Dict[str, str] = {}
    problems: List[str] = []
    for name in names:
        fn = registry.get(name)
        if fn is None:
            problems.append(f"{name}: no registered source")
            continue
        try:
            values[name] = str(fn())
        except (ReportError, KeyError, TypeError, ValueError) as exc:
            problems.append(f"{name}: {exc}")
    if problems:
        raise ReportError("cannot build the report:\n  - " + "\n  - ".join(problems))
    return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: values[m.group(1)], template)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", type=Path, default=ROOT / "docs" / "research" / "REPORT.template.md")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "research" / "REPORT.md")
    ap.add_argument("--results", type=Path, default=ROOT / "results")
    ap.add_argument("--study-results", type=Path, default=ROOT / "study" / "results")
    ap.add_argument("--pdf", action="store_true")
    ap.add_argument("--final", action="store_true", help="fail while anything is still open for a final paper")
    args = ap.parse_args(argv)
    try:
        text = render(args.template.read_text(encoding="utf-8"),
                      build_registry(args.results, args.study_results, default_input_roots()))
        todo = open_items(text, args.results)
    except ReportError as exc:
        print(f"REPORT BUILD FAILED: {exc}", file=sys.stderr)
        return 1
    if todo:
        print(f"{'NOT FINAL' if args.final else 'draft'}: {len(todo)} open items\n  - " + "\n  - ".join(todo), file=sys.stderr)
        if args.final:
            return 1
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")
    if args.pdf:
        if shutil.which("pandoc") is None:
            print("pandoc not installed: PDF not built (install pandoc, then: pandoc REPORT.md -o REPORT.pdf)", file=sys.stderr)
            return 0
        subprocess.run(["pandoc", str(args.out), "-o", str(args.out.with_suffix(".pdf"))], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
