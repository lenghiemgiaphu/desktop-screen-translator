"""UICT-Natural pilot: how often do human translators of open-source programs disagree on the same short UI term?

    python scripts/uict_natural_pilot.py fetch --po-dir <dir>       # download the pinned PO files (network)
    python scripts/uict_natural_pilot.py count --po-dir <dir>       # counts as JSON
    python scripts/uict_natural_pilot.py sample --po-dir <dir>      # random divergent terms, for screening by hand

Definitions, the style baseline and the go / stop gate: docs/research/UICT_NATURAL_PILOT.md. The PO files are GPL-family works: keep ``--po-dir``
outside the repository. Files are read as data only and checked against the SHA-256 in data/uict_natural/sources.json. Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import unicodedata
import urllib.request
from itertools import combinations
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterator, List, NamedTuple, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "uict_natural" / "sources.json"
LANGS = ("vi", "zh_CN")
SEED = 1234
MAX_BYTES = 40_000_000

_ESCAPE = re.compile(r"\\(.)")
_TERM = re.compile(r"[^\W\d_]+(?:[ \-][^\W\d_]+)*")
_TONES = "\u0300\u0301\u0303\u0309\u0323"            # grave, acute, tilde, hook above, dot below


class Entry(NamedTuple):
    context: str
    source: str
    target: str


# language -> term -> program -> answers
Answers = Dict[str, Dict[str, FrozenSet[str]]]


def parse_po(text: str) -> Iterator[Entry]:
    """Translated, non-fuzzy, non-obsolete, non-plural entries of a PO file."""
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        fields: Dict[str, str] = {}
        current = ""
        fuzzy = False
        for line in block.split("\n"):
            if line.startswith("#,") and "fuzzy" in line:
                fuzzy = True
            if line.startswith("#") or not line.strip():
                continue
            m = re.match(r'(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)?\s*"(.*)"\s*$', line)
            if not m:
                continue
            if m.group(1):
                current = m.group(1)
                fields[current] = ""
            if current:
                fields[current] += _ESCAPE.sub(lambda e: {"n": "\n", "t": "\t"}.get(e.group(1), e.group(1)), m.group(2))
        if not fuzzy and fields.get("msgid") and fields.get("msgstr") and "msgid_plural" not in fields:
            yield Entry(fields.get("msgctxt", ""), fields["msgid"], fields["msgstr"])


def strip_marks(text: str) -> str:
    """The label as the user reads it: without mnemonic marks and trailing punctuation."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s*\([_&]?[A-Za-z0-9]\)", "", text)                        # "文件(_F)"
    text = re.sub(r"[_&](?=\w)", "", text)
    return re.sub(r"(?:\.{2,}|[:.。])\s*$", "", text.strip()).strip()


def _clean(text: str) -> str:
    return strip_marks(text).casefold()


def normalise_term(msgid: str) -> Optional[str]:
    """The comparable form of a ``msgid``, or ``None`` when it is not a short UI term."""
    term = _clean(msgid)
    if len(term) > 40 or not _TERM.fullmatch(term) or len(term.split()) > 3:
        return None
    return term


def normalise_answer(msgstr: str, lang: str) -> str:
    answer = re.sub(r"\s+", " ", _clean(msgstr))
    if lang != "vi":
        return answer.replace(" ", "")
    words = []
    for word in unicodedata.normalize("NFD", answer).split(" "):
        tones = "".join(c for c in word if c in _TONES)                         # "hoà" and "hòa" become the same string
        words.append("".join(c for c in word if c not in _TONES) + tones)
    return unicodedata.normalize("NFC", " ".join(words))


def load_answers(po_dir: Path, programs: Sequence[dict], lang: str) -> Tuple[Answers, set, Dict[str, str]]:
    """``(answers, declared terms, normalised answer -> an original spelling)``."""
    sets: Dict[str, Dict[str, set]] = {}
    declared, spelling = set(), {}
    for program in programs:
        path = po_dir / program["name"] / f"{lang}.po"
        if lang not in program["files"]:
            continue
        by_context: Dict[str, Dict[str, str]] = {}
        for entry in parse_po(path.read_text(encoding="utf-8", errors="replace")):
            term = normalise_term(entry.source)
            answer = normalise_answer(entry.target, lang)
            if term is None or not answer or answer == normalise_answer(term, lang):
                continue
            spelling.setdefault(answer, entry.target)
            sets.setdefault(term, {}).setdefault(program["name"], set()).add(answer)
            by_context.setdefault(term, {}).setdefault(entry.context, answer)
        declared |= {t for t, c in by_context.items() if len(c) > 1 and len(set(c.values())) > 1}
    return {t: {p: frozenset(a) for p, a in d.items()} for t, d in sets.items()}, declared, spelling


def disagreeing_pairs(answers: Dict[str, FrozenSet[str]], domain: Dict[str, str]) -> List[Tuple[str, str]]:
    """Pairs of programs of different domains with no answer in common."""
    return [(a, b) for a, b in combinations(sorted(answers), 2) if domain[a] != domain[b] and not answers[a] & answers[b]]


def is_supported(answers: Dict[str, FrozenSet[str]], domain: Dict[str, str]) -> bool:
    agreed: Dict[str, set] = {}
    everything: Dict[str, set] = {}
    for a, b in combinations(sorted(answers), 2):
        if domain[a] == domain[b]:
            agreed.setdefault(domain[a], set()).update(answers[a] & answers[b])
    for program, given in answers.items():
        everything.setdefault(domain[program], set()).update(given)
    good = [d for d, shared in agreed.items() if shared]
    return any(not everything[x] & everything[y] for x, y in combinations(good, 2))


def style_baseline(answers: Answers, domain: Dict[str, str], use_pair: Callable[[str, str], bool] = lambda a, b: True,
                   reps: int = 2000) -> dict:
    """Disagreement within a domain versus across domains, on terms that have both kinds of pairs (unit: the term).

    ``use_pair`` limits which pairs count, e.g. to programs that share a translation team."""
    rows = []
    for given in answers.values():
        rates: Dict[bool, List[int]] = {True: [], False: []}
        for a, b in combinations(sorted(given), 2):
            if use_pair(a, b):
                rates[domain[a] == domain[b]].append(int(not given[a] & given[b]))
        if rates[True] and rates[False]:
            rows.append((sum(rates[True]) / len(rates[True]), sum(rates[False]) / len(rates[False])))
    if not rows:
        return {"terms": 0}
    rng = random.Random(SEED)
    diffs = [across - within for within, across in rows]
    boots = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(reps))
    return {"terms": len(rows), "within": round(sum(w for w, _ in rows) / len(rows), 4),
            "across": round(sum(a for _, a in rows) / len(rows), 4), "difference": round(sum(diffs) / len(diffs), 4),
            "ci95": [round(boots[int(0.025 * reps)], 4), round(boots[int(0.975 * reps) - 1], 4)]}


def analyse(po_dir: Path, programs: Sequence[dict]) -> Tuple[dict, dict]:
    """``(counts, details)``; details hold the divergent pairs per language for ``sample``."""
    domain = {p["name"]: p["domain"] for p in programs}
    gnome = {p["name"] for p in programs if "/GNOME/" in p.get("repository", "")}      # one translation team per language
    counts: dict = {}
    details: dict = {}
    for lang in LANGS:
        answers, declared, spelling = load_answers(po_dir, programs, lang)
        pairs = {t: found for t, given in answers.items() if (found := disagreeing_pairs(given, domain))}
        details[lang] = {"answers": answers, "pairs": pairs, "declared": declared, "spelling": spelling}
        counts[lang] = {"programs": sum(lang in p["files"] for p in programs), "terms": len(answers),
                        "shared": sum(len(g) > 1 for g in answers.values()), "divergent": len(pairs),
                        "supported": sum(is_supported(g, domain) for g in answers.values()), "declared": len(declared),
                        "style_baseline": style_baseline(answers, domain),
                        "style_baseline_same_team": style_baseline(answers, domain, lambda a, b: {a, b} <= gnome),
                        "style_baseline_other_pairs": style_baseline(answers, domain, lambda a, b: not {a, b} <= gnome)}
    vi, zh = details[LANGS[0]]["pairs"], details[LANGS[1]]["pairs"]
    double = {t for t in vi if set(vi[t]) & set(zh.get(t, []))}
    counts["doubly_divergent"] = len(double)
    counts["declared_or_doubly_divergent"] = len(double | details["vi"]["declared"] | details["zh_CN"]["declared"])
    return counts, details


def sample(details: dict, lang: str, size: int = 60) -> List[dict]:
    data = details[lang]
    terms = random.Random(SEED).sample(sorted(data["pairs"]), min(size, len(data["pairs"])))
    return [{"term": t, "answers": {p: sorted(data["spelling"][a] for a in given) for p, given in sorted(data["answers"][t].items())}}
            for t in terms]


def check_files(po_dir: Path, programs: Sequence[dict]) -> List[str]:
    problems = []
    for p in programs:
        for lang, info in p["files"].items():
            path = po_dir / p["name"] / f"{lang}.po"
            if not path.is_file():
                problems.append(f"{p['name']}/{lang}.po is missing")
            elif hashlib.sha256(path.read_bytes()).hexdigest() != info["sha256"]:
                problems.append(f"{p['name']}/{lang}.po differs from the pinned SHA-256")
    return problems


def fetch(po_dir: Path, programs: Sequence[dict]) -> None:
    for p in programs:
        for lang, info in p["files"].items():
            if not info["url"].startswith("https://"):
                raise ValueError("only https sources are allowed")
            # https is checked above and the content is checked against a pinned SHA-256 below.
            with urllib.request.urlopen(info["url"], timeout=90) as reply:  # noqa: S310 # nosec B310
                data = reply.read(MAX_BYTES + 1)
            if hashlib.sha256(data).hexdigest() != info["sha256"]:
                raise ValueError(f"{p['name']}/{lang}: the download does not match the pinned SHA-256")
            path = po_dir / p["name"] / f"{lang}.po"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("command", choices=("fetch", "count", "sample"))
    parser.add_argument("--po-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    programs = json.loads(SOURCES.read_text(encoding="utf-8"))["programs"]
    if args.command == "fetch":
        fetch(args.po_dir, programs)
        return 0
    problems = check_files(args.po_dir, programs)
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    counts, details = analyse(args.po_dir, programs)
    result = counts if args.command == "count" else {lang: sample(details, lang) for lang in LANGS}
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
