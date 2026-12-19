"""UICT dataset tools: validate | stats | agreement | promote | export.

    python scripts/uict_tools.py validate
    python scripts/uict_tools.py stats
    python scripts/uict_tools.py overlap
    python scripts/uict_tools.py agreement --reviews data/uict/reviews.jsonl
    python scripts/uict_tools.py promote --reviews data/uict/reviews.jsonl
    python scripts/uict_tools.py export --out results/uict_reviewed.jsonl [--allow-draft]

Integrity rules (docs/research/QUESTIONS.md, section "Integrity"):
* an item is "draft_ai" until a human reviewer's verdict promotes it to "reviewed";
* `export` and every experiment use reviewed items only. `--allow-draft` writes a file whose every row is
  stamped "NOT FOR REPORTING";
* ``kb_overlap`` (does the term also appear in the shipped database.json / starter packs?) is COMPUTED on every load,
  never stored in the data file and never typed by hand: a stored ``kb_overlap`` is a validation error. Both the
  KBs and the items were drafted by the same assistant, so seen terms are contaminated (QUESTIONS.md, threats);
* review files whose name starts with ``example_`` are synthetic fixtures: they are accepted only for testing the
  tools, the output carries the banner "SYNTHETIC - NEVER CITE", and `promote` refuses them.

Stdlib only. Exit code 1 on any validation problem.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
import unicodedata
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "uict"
DEFAULT_ITEMS = DATA / "uict_draft.jsonl"
REVIEWED_ITEMS = DATA / "uict_reviewed.jsonl"
DEFAULT_REVIEWS = DATA / "reviews.jsonl"

DOMAINS = ("ide", "office", "design", "gaming", "browser", "academic")
STATUSES = ("draft_ai", "reviewed")
LANGS = ("vi", "zh-CN")
VERDICTS = ("accept", "edit", "reject")
AMBIGUITY = ("polysemy", "zh_variant", "control_same", "unambiguous")
STARTER_PACKS = ROOT / "starter_packs"
SHIPPED_DATABASE = ROOT / "database.json"
BANNER_SYNTH = "SYNTHETIC - NEVER CITE"
BANNER_DRAFT = "NOT FOR REPORTING"


class DatasetError(ValueError):
    pass


def norm(text: str) -> str:
    """Normalisation used for exact-match scoring: NFKC, casefold, collapsed spaces, punctuation edge trimmed."""
    t = unicodedata.normalize("NFKC", text or "").casefold()
    t = " ".join(t.split())
    return t.strip(" .,:;!?\u2026\u3002\uff0c\uff1a\uff1b\uff01\uff1f")


def read_jsonl(path: Path) -> List[dict]:
    rows = []
    with Path(path).open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise DatasetError(f"{path.name}:{n}: invalid JSON ({exc})") from exc
            if not isinstance(row, dict):
                raise DatasetError(f"{path.name}:{n}: every line must be a JSON object")
            rows.append(row)
    return rows


def load_items(path: Path = DEFAULT_ITEMS) -> List[dict]:
    items = read_jsonl(path)
    problems = validate_items(items)
    if problems:
        raise DatasetError("; ".join(problems[:5]) + (f" (+{len(problems) - 5} more)" if len(problems) > 5 else ""))
    return items


def validate_items(items: Sequence[dict]) -> List[str]:
    problems: List[str] = []
    seen = set()
    for i, it in enumerate(items):
        where = it.get("id", f"row {i + 1}")
        for key in ("id", "term", "domain", "process", "gold", "status", "annotators", "ambiguity_type", "cue"):
            if key not in it:
                problems.append(f"{where}: missing {key}")
        if "kb_overlap" in it:
            problems.append(f"{where}: kb_overlap is computed (annotate_kb_overlap), never stored in the data file")
        if it.get("id") in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(it.get("id"))
        if it.get("domain") not in DOMAINS:
            problems.append(f"{where}: domain {it.get('domain')!r} not in {DOMAINS}")
        if it.get("status") not in STATUSES:
            problems.append(f"{where}: status {it.get('status')!r} not in {STATUSES}")
        if it.get("ambiguity_type") not in AMBIGUITY:
            problems.append(f"{where}: ambiguity_type {it.get('ambiguity_type')!r}")
        gold = it.get("gold")
        if not isinstance(gold, dict) or not gold:
            problems.append(f"{where}: gold must be a non-empty object")
        else:
            for lang, values in gold.items():
                if lang not in LANGS:
                    problems.append(f"{where}: unknown language {lang!r}")
                if not (isinstance(values, list) and values and all(isinstance(v, str) and v.strip() for v in values)):
                    problems.append(f"{where}: gold[{lang}] must be a non-empty list of non-empty strings")
        if not (isinstance(it.get("annotators"), list) and it["annotators"]):
            problems.append(f"{where}: annotators must be a non-empty list of ids")
        if it.get("status") == "reviewed" and not it.get("reviewers"):
            problems.append(f"{where}: a reviewed item needs reviewers (ids)")
        for key in ("annotators", "reviewers"):
            for a in it.get(key) or []:
                if not isinstance(a, str) or "@" in a or " " in a.strip():
                    problems.append(f"{where}: {key} must be short ids, not names or e-mail addresses")
    return problems


# ------------------------------------------------------------------------------------------- kb overlap
def term_key(term: str) -> str:
    """The identity of a term for clustering and for the overlap test (NFKC, casefold, collapsed spaces)."""
    return norm(term)


def n_terms(items: Sequence[dict]) -> int:
    return len({term_key(i["term"]) for i in items})


def _english_terms(entries: object) -> frozenset:
    if not isinstance(entries, dict):
        return frozenset()
    return frozenset(term_key(v["en"]) for v in entries.values() if isinstance(v, dict) and isinstance(v.get("en"), str))


def shipped_kb_terms(root: Path = ROOT) -> Dict[str, frozenset]:
    """English terms of the shipped KBs: ``{"database": {...}, "packs": {...}}`` (read with the stdlib only)."""
    db_path = root / "database.json"
    database = _english_terms(json.loads(db_path.read_text(encoding="utf-8"))) if db_path.exists() else frozenset()
    packs: set = set()
    for f in sorted((root / "starter_packs").glob("*.cutpack.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        packs |= _english_terms(doc.get("entries") if isinstance(doc, dict) else None)
    return {"database": database, "packs": frozenset(packs)}


def annotate_kb_overlap(items: Sequence[dict], root: Path = ROOT) -> List[dict]:
    """Copies of ``items`` with the computed field ``kb_overlap = {"database": bool, "packs": bool, "any": bool}``."""
    kb = shipped_kb_terms(root)
    out = []
    for it in items:
        key = term_key(it["term"])
        in_db, in_packs = key in kb["database"], key in kb["packs"]
        out.append(dict(it, kb_overlap={"database": in_db, "packs": in_packs, "any": in_db or in_packs}))
    return out


def overlap_summary(items: Sequence[dict], root: Path = ROOT) -> Dict[str, object]:
    ann = annotate_kb_overlap(items, root)
    seen = [i for i in ann if i["kb_overlap"]["any"]]
    unseen = [i for i in ann if not i["kb_overlap"]["any"]]
    return {"n_items": len(ann), "n_terms": n_terms(ann),
            "seen": {"n_items": len(seen), "n_terms": n_terms(seen)},
            "unseen": {"n_items": len(unseen), "n_terms": n_terms(unseen)},
            "seen_in_database_items": sum(1 for i in ann if i["kb_overlap"]["database"]),
            "seen_in_packs_items": sum(1 for i in ann if i["kb_overlap"]["packs"]),
            "definition": "term (NFKC, casefold) equals the 'en' text of an entry of database.json or of a starter pack, "
                          "in any context; computed, never stored"}


# ------------------------------------------------------------------------------------------------ stats
def stats(items: Sequence[dict]) -> Dict[str, object]:
    by = lambda key: dict(sorted(collections.Counter(i.get(key) for i in items).items(), key=lambda kv: str(kv[0])))  # noqa: E731
    terms = collections.defaultdict(set)
    for it in items:
        terms[it["term"]].add(it["domain"])
    return {
        "n_items": len(items), "n_terms": n_terms(items),
        "items": len(items), "distinct_terms": len(terms),
        "terms_with_2plus_domains": sum(1 for d in terms.values() if len(d) > 1),
        "by_status": by("status"), "by_domain": by("domain"), "by_ambiguity_type": by("ambiguity_type"),
        "by_variant": by("variant"),
        "reviewed_fraction": round(sum(1 for i in items if i["status"] == "reviewed") / max(1, len(items)), 4),
        "kb_overlap": overlap_summary(items),
    }


# --------------------------------------------------------------------------------------------- agreement
def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> Optional[float]:
    """Cohen's kappa for two raters over the same items (categorical labels). None when undefined."""
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    labels = sorted(set(a) | set(b))
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pe = sum((a.count(l) / n) * (b.count(l) / n) for l in labels)
    if pe >= 1.0:
        return None                       # no variation in either rater: kappa is undefined, not 1
    return (po - pe) / (1 - pe)


def agreement(reviews: Sequence[dict], n_items: int) -> Dict[str, object]:
    """Per-language Cohen's kappa between the first two distinct reviewers of every double-reviewed item."""
    out: Dict[str, object] = {"double_reviewed_items": 0, "double_review_fraction": 0.0, "languages": {}}
    per_item_lang: Dict[Tuple[str, str], Dict[str, str]] = collections.defaultdict(dict)
    for r in reviews:
        if r.get("verdict") not in VERDICTS or r.get("lang") not in LANGS:
            raise DatasetError(f"bad review row: {r.get('id')!r}")
        per_item_lang[(r["id"], r["lang"])].setdefault(r["reviewer"], r["verdict"])
    ids_double = set()
    for lang in LANGS:
        pairs = []
        for (item_id, l), by_reviewer in per_item_lang.items():
            if l != lang or len(by_reviewer) < 2:
                continue
            first_two = sorted(by_reviewer)[:2]
            pairs.append((by_reviewer[first_two[0]], by_reviewer[first_two[1]]))
            ids_double.add(item_id)
        k = cohen_kappa([p[0] for p in pairs], [p[1] for p in pairs])
        raw = sum(1 for p in pairs if p[0] == p[1]) / len(pairs) if pairs else None
        out["languages"][lang] = {"pairs": len(pairs), "kappa": None if k is None else round(k, 4),
                                   "raw_agreement": None if raw is None else round(raw, 4)}
    out["double_reviewed_items"] = len(ids_double)
    out["double_review_fraction"] = round(len(ids_double) / max(1, n_items), 4)
    return out


# ------------------------------------------------------------------------------------------------ promote
def promote(items: List[dict], reviews: Sequence[dict]) -> Tuple[List[dict], int]:
    """Items whose every gold language has >= 1 accept/edit verdict and no reject become ``reviewed``.

    An ``edit`` verdict replaces the gold of that language by the reviewer's ``replacement``.
    """
    verdicts: Dict[Tuple[str, str], List[dict]] = collections.defaultdict(list)
    for r in reviews:
        verdicts[(r["id"], r["lang"])].append(r)
    promoted = 0
    for it in items:
        if it["status"] == "reviewed":
            continue
        reviewers: List[str] = []
        new_gold = {}
        ok = True
        for lang in it["gold"]:
            rs = verdicts.get((it["id"], lang), [])
            if not rs or any(r["verdict"] == "reject" for r in rs):
                ok = False
                break
            edit = next((r for r in rs if r["verdict"] == "edit"), None)
            if edit is not None:
                repl = edit.get("replacement")
                if not (isinstance(repl, str) and repl.strip()):
                    raise DatasetError(f"{it['id']}: an edit verdict needs a replacement")
                new_gold[lang] = [repl.strip()]
            reviewers.extend(r["reviewer"] for r in rs)
        if not ok:
            continue
        it["gold"].update(new_gold)
        it["status"] = "reviewed"
        it["reviewers"] = sorted(set(reviewers))
        promoted += 1
    return items, promoted


def write_jsonl(path: Path, rows: Iterable[dict], banner: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            if banner:
                r = dict(r, _banner=banner)
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def reviewed_only(items: Sequence[dict], allow_draft: bool = False) -> Tuple[List[dict], str]:
    """The guard every experiment calls. Returns (items, banner)."""
    reviewed = [i for i in items if i["status"] == "reviewed"]
    if allow_draft:
        return list(items), BANNER_DRAFT if len(reviewed) != len(items) else ""
    if not reviewed:
        raise DatasetError("no reviewed items: draft_ai items cannot be used for headline results "
                           "(pass --allow-draft to run for debugging; the output will say NOT FOR REPORTING)")
    return reviewed, ""


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("validate", "stats", "overlap", "agreement", "promote", "export"))
    ap.add_argument("--items", type=Path, default=DEFAULT_ITEMS)
    ap.add_argument("--reviews", type=Path, default=DEFAULT_REVIEWS)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--allow-draft", action="store_true")
    args = ap.parse_args(argv)
    try:
        items = read_jsonl(args.items)
        problems = validate_items(items)
        if args.command == "validate":
            for p in problems:
                print("PROBLEM:", p)
            print(f"{len(items)} items, {len(problems)} problems")
            return 1 if problems else 0
        if problems:
            print(f"dataset invalid ({len(problems)} problems); run `validate`", file=sys.stderr)
            return 1
        if args.command == "stats":
            print(json.dumps(stats(items), ensure_ascii=False, indent=2))
            return 0
        if args.command == "overlap":
            print(json.dumps(overlap_summary(items), ensure_ascii=False, indent=2))
            return 0
        synthetic = args.reviews.name.startswith("example_")
        reviews = read_jsonl(args.reviews) if args.reviews.exists() else []
        if args.command == "agreement":
            if synthetic:
                print(BANNER_SYNTH)
            if not reviews:
                print("no review file yet: agreement cannot be computed (the double-annotation work has not been done)")
                return 0
            print(json.dumps(agreement(reviews, len(items)), indent=2))
            return 0
        if args.command == "promote":
            if synthetic:
                print(f"refusing: {args.reviews.name} is a synthetic fixture ({BANNER_SYNTH})", file=sys.stderr)
                return 1
            items, n = promote(items, reviews)
            write_jsonl(args.items, items)
            print(f"promoted {n} items to reviewed")
            return 0
        if args.command == "export":
            subset, banner = reviewed_only(items, args.allow_draft)
            out = args.out or (ROOT / "results" / "uict_export.jsonl")
            write_jsonl(out, annotate_kb_overlap(subset), banner)
            print(f"wrote {len(subset)} items to {out}" + (f"  [{banner}]" if banner else ""))
            return 0
    except DatasetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
