"""Fill docs/research/REPORT.template.md from results/ and study/results/ -> docs/research/REPORT.md.

Every ``{{name}}`` in the template must be produced by a registered function below from a result file. The build FAILS
(exit 1, no output written) when:
  * a result file is missing                       -> "X not run";
  * a result is marked NOT FOR REPORTING / synthetic / carries a banner;
  * a result is stale: the sha256 of an input file recorded in the result differs from the file now;
  * the template uses a placeholder that has no registered function, or a registered value is missing.
No number is ever typed into the template by hand.   Optional: ``--pdf`` runs pandoc if it is installed.
"""
from __future__ import annotations

import argparse
import csv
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


def read_csv(path: Path) -> List[dict]:
    if not path.exists():
        raise ReportError(f"{path.name}: missing")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(ln for ln in fh if not ln.startswith("#")))


def _pick(rows: Sequence[dict], **where: str) -> dict:
    hit = [r for r in rows if all(str(r.get(k)) == v for k, v in where.items())]
    if len(hit) != 1:
        raise ReportError(f"expected exactly one row for {where}, found {len(hit)}")
    return hit[0]


def pct(x) -> str:
    if x in (None, ""):
        raise ReportError("value missing")
    return f"{float(x) * 100:.1f}%"


def build_registry(results: Path, study_results: Path, input_roots: Dict[str, Path]) -> Dict[str, Callable[[], str]]:
    def x1() -> dict:
        return load_result(results / "x1_context.json", input_roots)

    def x2() -> dict:
        return load_result(results / "x2_translation_memory.json", input_roots)

    def study() -> dict:
        return load_result(study_results / "study_analysis.json")

    def x1_cond(**w: str) -> dict:
        x1()
        return _pick(read_csv(results / "x1_context_conditions.csv"), **w)

    def x1_comp(**w: str) -> dict:
        x1()
        return _pick(read_csv(results / "x1_context_comparisons.csv"), **w)

    def x2_row(**w: str) -> dict:
        x2()
        return _pick(read_csv(results / "x2_translation_memory_replay.csv"), **w)

    reg: Dict[str, Callable[[], str]] = {
        "x1.n_items": lambda: str(x1()["n_items"]),
        "x1.coverage_shipped_db_vi": lambda: pct(x1()["shipped_kb_coverage_vi_full_context"]["shipped_db"]),
        "x1.coverage_shipped_db_packs_vi": lambda: pct(x1()["shipped_kb_coverage_vi_full_context"]["shipped_db_packs"]),
        "x1.n_terms": lambda: str(x1()["n_terms"]),
        "x1.n_unseen_items": lambda: str(x1()["kb_overlap"]["unseen"]["n_items"]),
        "x1.n_unseen_terms": lambda: str(x1()["kb_overlap"]["unseen"]["n_terms"]),
        # primary: mechanism test (oracle KB) on terms that are NOT in the shipped KBs, cluster-aware statistics
        "x1.oracle_ambiguous_unseen_n_terms_vi": lambda: str(x1_cond(kb="oracle", context="full", lang="vi", subset="ambiguous_unseen")["n_terms"]),
        "x1.oracle_ambiguous_unseen_acc_none_vi": lambda: pct(x1_cond(kb="oracle", context="none", lang="vi", subset="ambiguous_unseen")["accuracy_unanswered_wrong"]),
        "x1.oracle_ambiguous_unseen_acc_full_vi": lambda: pct(x1_cond(kb="oracle", context="full", lang="vi", subset="ambiguous_unseen")["accuracy_unanswered_wrong"]),
        "x1.oracle_ambiguous_unseen_holm_p_vi": lambda: x1_comp(kb="oracle", lang="vi", subset="ambiguous_unseen", A="none", B="full")["holm_p"],
        # oracle-free: what the shipped glossary can do on terms it does not contain
        "x1.shipped_packs_unseen_coverage_vi": lambda: pct(x1_cond(kb="shipped_db_packs", context="full", lang="vi", subset="unseen")["coverage"]),
        # coverage-dependent and contaminated: terms that ARE in the shipped glossary
        "x1.shipped_packs_seen_diff_vi": lambda: pct(x1_comp(kb="shipped_db_packs", lang="vi", subset="seen", A="none", B="full")["diff_B_minus_A"]),
        "x2.templated_reduction_vs_cache_vi": lambda: pct(x2_row(stream="templated", lang="vi")["reduction_vs_cache_only"]),
        "x2.templated_agreement_vi": lambda: pct(x2_row(stream="templated", lang="vi")["agreement_cache_plus_tm"]),
        "x2.templated_wrong_reuse_rate_vi": lambda: pct(x2_row(stream="templated", lang="vi")["wrong_reuse_rate"]),
        "study.n_participants": lambda: str(study()["n_participants"]),
        "study.sus_mean": lambda: f"{study()['sus']['mean']:.1f}",
    }
    return reg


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
    args = ap.parse_args(argv)
    roots = {"uict_items": ROOT / "data" / "uict" / "uict_draft.jsonl", "database.json": ROOT / "database.json"}
    for f in (ROOT / "starter_packs").glob("*.cutpack.json"):
        roots[f.name] = f
    try:
        text = render(args.template.read_text(encoding="utf-8"), build_registry(args.results, args.study_results, roots))
    except ReportError as exc:
        print(f"REPORT BUILD FAILED: {exc}", file=sys.stderr)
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
