"""X13 - do the application name and a saved term help a language model to translate labels with several meanings? (RQ11)

    python -m experiments.x13_engine_context count --po-dir <po>                                        # cases per part, no engine
    python -m experiments.x13_engine_context dev --po-dir <po> --model-file <gguf> --cache <file>       # German, checks the set-up, prints no score
    python -m experiments.x13_engine_context test --po-dir <po> --model-file <gguf> --models <models> --cache <file>     # once, from a clean commit

The language model runs on this computer behind an OpenAI-compatible server, started by hand with the file pinned in ``configs/x13_engine_context.json``:

    python -m llama_cpp.server --model <gguf> --n_ctx 4096 --port 8080

The requests are built by the engine of the application (``core/engines/llm.py``), so its prompt is what is tested. Hypotheses, arms and refutation
criteria: docs/research/QUESTIONS.md (RQ11), written before this file. Answers stay in ``--cache``, outside the repository: they and the
translation files contain the work of others. ``<models>`` is the folder of :mod:`experiments.x7_model` with its two Opus-MT models.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, FrozenSet, List, NamedTuple, Optional, Sequence, Tuple

from rapidfuzz import fuzz

from core.engines.base import EngineContext, EngineError, ErrorKind
from core.engines.llm import SYSTEM_PROMPT, LLMEngine
from experiments import stats
from experiments import x1_natural as x1
from experiments import x1_senses as senses
from experiments import x1_soft as soft
from experiments.common import git_commit, provenance, sha256_file, write_result

pilot = x1.pilot
CONFIG = x1.ROOT / "experiments" / "configs" / "x13_engine_context.json"
LANGS = ("vi", "zh_CN")
DEV_LANG = "de"
DEV_ITEMS = 40
APP_CODES = {"vi": "vi", "zh_CN": "zh-CN", "de": "de"}
APP_DOMAINS = frozenset(("ide", "office", "design", "browser"))          # the application calls "media" and "system" general
PROGRAMS_PER_TERM = {"label": 3, "saved": 2}
TEXTS_PER_TERM = 2                                                       # longer labels of one program that contain the term
WORDS = (2, 5)
MAX_CHARS = 60
MIN_GAIN = 0.05
MIN_TERMS = 30
# Words that the prompt itself explains would be answered by the prompt, not by the context.
EXPLAINED = frozenset(w.casefold() for w in re.findall(r"'([A-Z]\w+)'", SYSTEM_PROMPT))
# part -> (primary comparison, its control); every gain is the second arm minus the first
PRIMARY = {"label": (("plain", "app"), ("wrong", "app")), "saved": (("app", "saved"), ("other", "saved"))}
SECONDARY = {"label": (("plain", "domain"), ("plain", "wrong"), ("mt", "app")), "saved": (("app", "other"), ("mt", "saved"))}

Ask = Callable[[str, str, EngineContext], Optional[str]]                 # text, language -> translation, None if the answer cannot be used


class Shown(NamedTuple):
    """One entry of a translation file, as a user sees it."""
    term: str
    text: str
    target: str


class Item(NamedTuple):
    part: str                                                            # "label": the term alone; "saved": a longer label that contains it
    lang: str
    program: str
    term: str
    text: str
    gold: FrozenSet[str]                                                 # normalised answers of the program's own translators
    wrong: str = ""                                                      # a program of another domain
    entry: Tuple[str, str] = ("", "")                                    # the term as this program translates it
    other: Tuple[str, str] = ("", "")                                    # the term as a program of another domain translates it


def read_program(text: str, lang: str) -> List[Shown]:
    """Translated labels of letters, spaces and hyphens, at most ``WORDS[1]`` words."""
    out = []
    for entry in pilot.parse_po(text):
        shown, target = pilot.strip_marks(entry.source), pilot.strip_marks(entry.target)
        term, answer = shown.casefold(), pilot.normalise_answer(entry.target, lang)
        if len(term) <= MAX_CHARS and len(term.split()) <= WORDS[1] and pilot._TERM.fullmatch(term) and answer \
                and answer != pilot.normalise_answer(shown, lang):
            out.append(Shown(term, shown, target))
    return out


def contains(text: str, term: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", text) is not None


def contested(answers: pilot.Answers, terms: FrozenSet[str]) -> List[str]:
    """Terms that the programs of this language translate in at least two ways (RQ1b), without those the prompt explains."""
    return [t for t in sorted(terms - EXPLAINED) if len(set().union(*answers.get(t, {}).values())) > 1]


def make_items(shown: Dict[str, List[Shown]], terms: Sequence[str], domain: Dict[str, str], lang: str, seed: int) -> List[Item]:
    """``shown``: program -> its labels in ``lang``. Every draw depends only on the seed and the names, not on the order of the work."""
    by_term: Dict[str, Dict[str, List[Shown]]] = defaultdict(lambda: defaultdict(list))
    for program, labels in shown.items():
        for label in labels:
            by_term[label.term][program].append(label)

    def answers(labels: Sequence[Shown]) -> FrozenSet[str]:
        return frozenset(pilot.normalise_answer(label.target, lang) for label in labels)
    out = []
    for term in terms:
        given = by_term[term]
        order = sorted(given)
        random.Random(f"{seed}/{lang}/{term}").shuffle(order)
        taken: Counter = Counter()
        for program in order:
            rng = random.Random(f"{seed}/{lang}/{term}/{program}")
            away = [p for p in sorted(shown) if domain[p] != domain[program]]
            if away and taken["label"] < PROGRAMS_PER_TERM["label"]:
                taken["label"] += 1
                out.append(Item("label", lang, program, term, rng.choice(given[program]).text, answers(given[program]), wrong=rng.choice(away)))
            rivals = [p for p in away if p in given and not answers(given[p]) & answers(given[program])]
            longer = sorted({label.term for label in shown[program]
                             if label.term != term and len(label.term.split()) >= WORDS[0] and contains(label.term, term)})
            if not rivals or not longer or taken["saved"] >= PROGRAMS_PER_TERM["saved"]:
                continue
            taken["saved"] += 1
            own, rival = rng.choice(given[program]), rng.choice(given[rng.choice(rivals)])
            for text in rng.sample(longer, min(TEXTS_PER_TERM, len(longer))):
                labels = by_term[text][program]
                out.append(Item("saved", lang, program, term, labels[0].text, answers(labels),
                                entry=(own.text, own.target), other=(own.text, rival.target)))
    return out


def contexts(item: Item, domain: Dict[str, str], names: Dict[str, str]) -> Dict[str, EngineContext]:
    """What the application would send in every arm."""
    def about(program: str, terms: Tuple[Tuple[str, str], ...] = ()) -> EngineContext:
        return EngineContext(app_label=names[program], domain=app_domain(program), block_kind="ui", glossary_terms=terms)

    def app_domain(program: str) -> str:
        return domain[program] if domain[program] in APP_DOMAINS else ""
    if item.part == "saved":
        return {"app": about(item.program), "saved": about(item.program, (item.entry,)), "other": about(item.program, (item.other,))}
    return {"plain": EngineContext(block_kind="ui"), "domain": EngineContext(domain=app_domain(item.program), block_kind="ui"),
            "app": about(item.program), "wrong": about(item.wrong)}


def score(answer: Optional[str], gold: FrozenSet[str], lang: str) -> Tuple[float, float]:
    """``(exact, similar)``. Exact as in RQ1d: 1 / (number of answers of the program), because a user looks at one of its meanings."""
    if answer is None:
        return 0.0, 0.0
    made = pilot.normalise_answer(answer, lang)
    return (made in gold) / len(gold), max(fuzz.ratio(made, g) for g in gold) / 100


def answer_all(items: Sequence[Item], ask: Ask, domain: Dict[str, str], names: Dict[str, str], mt: Dict[str, Dict[str, str]]) -> List[Dict[str, Optional[str]]]:
    """Arm -> translation for every item. ``mt``: language -> text -> machine translation."""
    out = []
    for i, item in enumerate(items, 1):
        made = {arm: ask(item.text, item.lang, context) for arm, context in contexts(item, domain, names).items()}
        if item.lang in mt:
            made["mt"] = mt[item.lang][item.text]
        out.append(made)
        if i % 50 == 0:
            sys.stderr.write(f"{i} of {len(items)} items\n")
    return out


def verdict(primary: dict, control: dict, by_lang: Sequence[dict]) -> str:
    """The rule of H11a and H11b. ``by_lang``: the primary comparison in each language."""
    if primary["n_terms"] < MIN_TERMS:
        return "too few terms"
    if primary["permutation_p_holm"] >= 0.05 or primary["ci95_lo"] <= 0:
        return "refuted: no gain shown"
    if primary["gain"] < MIN_GAIN:
        return "refuted: real but too small to matter"
    if control["ci95_lo"] <= 0:
        return "refuted: not better than the control"
    if len(by_lang) < len(LANGS) or min(r["gain"] for r in by_lang) <= 0:
        return "refuted: not in both languages"
    return "supported" if primary["program_ci95_lo"] > 0 else "supported for these programs only"


def evaluate(items: Sequence[Item], answers: Sequence[Dict[str, Optional[str]]], seed: int, reps: int) -> dict:
    rows: List[dict] = []
    primary: Dict[str, dict] = {}
    control: Dict[str, dict] = {}
    scored: Dict[str, List[Tuple[Item, SimpleNamespace]]] = {"exact": [], "similar": []}
    for item, made in zip(items, answers):
        both = {arm: score(a, item.gold, item.lang) for arm, a in made.items()}
        for i, measure in enumerate(scored):
            scored[measure].append((item, SimpleNamespace(program=item.program, term=item.term, **{arm: s[i] for arm, s in both.items()})))

    def add(part: str, group: str, measure: str, pair: Tuple[str, str], keep: Callable[[Item], bool]) -> Optional[dict]:
        cases = [case for item, case in scored[measure] if item.part == part and keep(item)]
        if not cases or not all(hasattr(cases[0], arm) for arm in pair):
            return None
        row = {"part": part, "group": group, "measure": measure, **x1.compare(cases, *pair, seed, reps), "permutation_p_holm": None}      # type: ignore[arg-type]
        rows.append(row)
        return row

    for part, (main_pair, control_pair) in PRIMARY.items():
        first = add(part, "both languages", "exact", main_pair, lambda item: True)
        second = add(part, "both languages", "exact", control_pair, lambda item: True)
        if first is None or second is None:
            continue
        primary[part], control[part] = first, second
        for pair in SECONDARY[part]:
            add(part, "both languages", "exact", pair, lambda item: True)
        add(part, "both languages", "similar", main_pair, lambda item: True)
        for lang in LANGS:
            add(part, lang, "exact", main_pair, lambda item, lang=lang: item.lang == lang)      # type: ignore[misc]
    for used in (True, False):                                           # did the translators use the saved word in the longer label?
        add("saved", f"entry {'used' if used else 'not used'} by the translators", "exact", PRIMARY["saved"][0],
            lambda item, used=used: used == any(pilot.normalise_answer(item.entry[1], item.lang) in g for g in item.gold))      # type: ignore[misc]
    for part, p in zip(primary, stats.holm([r["permutation_p"] for r in primary.values()])):
        primary[part]["permutation_p_holm"] = p
    verdicts = {}
    for name, part in (("H11a", "label"), ("H11b", "saved")):
        by_lang = [r for r in rows if r["part"] == part and r["group"] in LANGS]
        verdicts[name] = verdict(primary[part], control[part], by_lang) if part in primary else "too few terms"
    for row in rows:
        row.update({k: round(v, 6) for k, v in row.items() if isinstance(v, float)})
    unusable = Counter(f"{item.part}/{arm}" for item, made in zip(items, answers) for arm, a in made.items() if a is None)
    return {"verdicts": verdicts, "comparisons": rows, "unusable_answers": dict(sorted(unusable.items()))}


def count(items: Sequence[Item]) -> List[dict]:
    return [{"part": part, "lang": lang, "n_cases": len(own), "n_terms": len({i.term for i in own}), "n_programs": len({i.program for i in own})}
            for part in PRIMARY for lang in (*LANGS, "both") if (own := [i for i in items if i.part == part and lang in (i.lang, "both")])]


class Cached:
    """The engine, with every answer kept in a file, so that a run that was cut off goes on. An outage ends the run; it never counts as a wrong answer."""

    def __init__(self, engine: LLMEngine, path: Path):
        self.engine, self.path = engine, path
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
        self.known: Dict[str, Optional[str]] = {r["key"]: r["answer"] for r in map(json.loads, lines)}

    def __call__(self, text: str, lang: str, context: EngineContext) -> Optional[str]:
        key = json.dumps([self.engine.model, lang, text, context.app_label, context.domain, list(context.glossary_terms)], ensure_ascii=False)
        if key not in self.known:
            try:
                answer: Optional[str] = str(self.engine.translate_batch([text], "en", APP_CODES[lang], context)[0])
            except EngineError as exc:
                if exc.kind is not ErrorKind.BAD_RESPONSE:
                    raise
                answer = None
            self.known[key] = answer
            with self.path.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"key": key, "answer": answer}, ensure_ascii=False) + "\n")
        return self.known[key]


def load_items(po_dir: Path, sources: Sequence[Sequence[dict]], langs: Sequence[str], seed: int) -> Tuple[List[Item], Dict[str, str]]:
    """Items on the two term sets of RQ1d, which are chosen without the target language. Also returns the domain of each program."""
    answers, by_msgctxt = senses.load(po_dir, sources)
    in_program, between = senses.context_differences(by_msgctxt), senses.program_differences(answers)
    domain = {p["name"]: p["domain"] for programs in sources for p in programs}
    items = []
    for lang in langs:
        programs = next(ps for ps in sources if any(lang in p["files"] for p in ps))
        shown = {p["name"]: read_program((po_dir / p["name"] / f"{lang}.po").read_text(encoding="utf-8", errors="replace"), lang)
                 for p in programs if lang in p["files"]}
        terms = contested(answers[lang], senses.marked_terms(in_program, lang) | senses.divergent_terms(between, lang))
        items += make_items(shown, terms, domain, lang, seed)
    return items, domain


def translate_offline(folder: Path, items: Sequence[Item]) -> Tuple[Dict[str, Dict[str, str]], dict]:
    """Opus-MT, the model family of the offline engine, as in RQ6."""
    from experiments import x7_model
    config = json.loads((x1.ROOT / "experiments" / "configs" / "x7_guide.json").read_text(encoding="utf-8"))
    config["downloads"] = {name: info for name, info in config["downloads"].items() if name.startswith("opus-mt-")}
    models = x7_model.Models(folder, config)
    return {lang: models.translate([i.text for i in items if i.lang == lang], lang, "opus") for lang in LANGS}, models.versions()


def _fail(*problems: str) -> int:
    sys.stderr.write("\n".join(problems) + "\n")
    return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("count", "dev", "test"))
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--model-file", type=Path)
    ap.add_argument("--endpoint", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--models", type=Path)
    ap.add_argument("--cache", type=Path, help="a file outside the repository")
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--reps", type=int, default=5000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.command != "count" and None in (args.model_file, args.cache):
        ap.error("dev and test need --model-file and --cache")
    if args.command == "test" and args.models is None:
        ap.error("test needs --models")
    if args.command == "test" and git_commit().endswith("+dirty"):
        return _fail("The test runs only from a clean commit, so that the history shows what was fixed first.")
    sources = [json.loads(p.read_text(encoding="utf-8"))["programs"] for p in (pilot.SOURCES, soft.HELDOUT)]
    problems = [problem for programs in sources for problem in pilot.check_files(args.po_dir, programs)]
    if problems:
        return _fail(*problems)
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    items, domain = load_items(args.po_dir, sources, (DEV_LANG,) if args.command == "dev" else LANGS, args.seed)
    if args.command == "count":
        print(json.dumps(count(items), indent=1))
        return 0
    if sha256_file(args.model_file) != config["model"]["sha256"]:
        return _fail(f"{args.model_file.name} differs from the pinned SHA-256")
    engine = LLMEngine("openai", args.endpoint, config["model"]["file"], timeout=300)
    started = time.perf_counter()
    if args.command == "dev":
        chosen = random.Random(args.seed).sample(items, min(DEV_ITEMS, len(items)))
        made = answer_all(chosen, Cached(engine, args.cache), domain, config["programs"], {})
        answers = [a for m in made for a in m.values()]
        print(f"{len(answers)} answers, {answers.count(None)} unusable, {time.perf_counter() - started:.0f} s")
        return 0
    mt, versions = translate_offline(args.models, items)
    found = evaluate(items, answer_all(items, Cached(engine, args.cache), domain, config["programs"], mt), args.seed, args.reps)
    meta = provenance({"sources": pilot.SOURCES, "sources_heldout": soft.HELDOUT, "config": CONFIG})
    meta.update({"seed": args.seed, "reps": args.reps, "model": config["model"], "server": config["server"], "mt": versions,
                 "tokens": engine.meter.as_dict()})
    path = write_result("x13_engine_context", meta, {**found, "counts": count(items)}, {"comparisons": found["comparisons"]}, "", args.out)
    print(json.dumps(found["verdicts"], indent=1))
    print(path.name, f"{time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
