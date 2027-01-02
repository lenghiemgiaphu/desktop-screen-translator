"""Compare docs/research/paper/technical-report.tex with results/, and fill the texts that quote results.

    python scripts/build_report.py                  # does the paper still say what results/ says?
    python scripts/build_report.py --final          # and is anything still open for a final paper?
    python scripts/build_report.py --study          # after the user study: write docs/research/paper/study-values.tex
    python scripts/build_report.py --template docs/portfolio/ONE_PAGER_EN.template.md --out <file>

``technical-report.tex`` is the source of the paper and compiles without this script. A table row or a paragraph that quotes results names them in
a comment: ``%= natural.vi.rate_a natural.zh_CN.rate_a`` at the end of the row, or on the line below the paragraph. The check FAILS
(exit 1) when:
  * a named value is not in that line, or not in the order of the names;
  * the paper contains a decimal number that no named result and no fixed criterion explains;
  * a number from synthetic data (``synthetic.*``) stands outside the section "Checks on synthetic data";
  * a result file is missing, marked NOT FOR REPORTING / synthetic, or stale (the sha256 of an input file differs from the recorded one).

``code.ocr_engine.FAST_PATH_CONF`` is a constant of the application, read from its source file, so the paper describes the code as it is.

The sentences for every outcome of the user study stand in the paper as ``\\whenstudy{H5}{refuted}{...}``. They were written before the
study, so that the result cannot colour them; ``--study`` only supplies the values that choose between them.
``--final`` also refuses notes to the author, draft mode, results whose code was not committed when they ran, and a missing or outdated
user study (RQ5). The real-screen test of text recognition (RQ3) is NOT required; the paper states it as a limit.
``--rehearsal`` takes synthetic study data to test the way from the data files to the paper. The output stamps the paper.

In the Markdown templates of docs/portfolio/, ``{{natural.vi.effect}}`` is a number from a result file, and
``<!-- if study.H5 = refuted -->`` ... ``<!-- end -->`` is text for one outcome.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import importlib.util
import json
import re
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
PAPER = ROOT / "docs" / "research" / "paper" / "technical-report.tex"
STUDY_VALUES = "study-values.tex"                       # next to the paper, which reads it after \studyruntrue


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


REPORTED = ("x1_natural", "x1_soft", "x1_senses", "x7_guide", "x8_shortlist", "x9_verify", "x12_offers", "x13_engine_context")     # experiments on human translations; synthetic results have their own names below
SHORTLIST_LANGS = ("ja", "ko", "fr", "de", "es", "ru")
Registry = Dict[str, Callable[[], str]]


# ------------------------------------------------------------------- synthetic checks and constants of the code
SYNTHETIC = "synthetic."                                # names with this prefix may stand in one section of the paper only
CODE = {"ocr_engine": "core/ocr_engine.py", "ocr_base": "core/ocr/base.py", "glossary": "core/glossary.py", "placeholders": "core/placeholders.py",
        "tm": "core/tm.py", "chain": "core/engines/chain.py", "translator": "core/translator.py", "corrections": "core/corrections.py",
        "watch": "core/watch.py", "guide": "core/guide.py"}


def constants(path: Path) -> Dict[str, str]:
    """The module's constants whose value is written out in its source. The module is not imported, so its packages need not be installed."""
    found: Dict[str, str] = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id.isupper():
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                continue
            if type(value) in (int, float):
                found[node.targets[0].id] = f"{value:.10g}"
            elif isinstance(value, tuple) and all(type(v) in (int, float) for v in value):
                found[node.targets[0].id] = ", ".join(f"{v:.10g}" for v in value)
    return found


def load_synthetic(path: Path) -> List[dict]:
    """The rows of a synthetic check. The label in the first line is required, so no other result can come in this way."""
    if not path.exists():
        raise ReportError(f"{path.name}: result missing (the experiment has not been run)")
    label, _, table = path.read_text(encoding="utf-8").partition("\n")
    if not label.startswith("# SYNTHETIC"):
        raise ReportError(f"{path.name}: not marked as synthetic")
    return list(csv.DictReader(table.splitlines()))


def synthetic_registry(results: Path) -> Registry:
    """Checks of a mechanism on synthetic data (X2, X4, X10 and the older benchmark of text recognition). None of them is evidence about real use."""
    @lru_cache(maxsize=None)
    def rows(name: str) -> List[dict]:
        return load_synthetic(results / f"{name}.csv")

    @lru_cache(maxsize=None)
    def images() -> dict:
        return json.loads((ROOT / "docs" / "benchmark_results.json").read_text(encoding="utf-8"))

    def errors(case: str) -> str:
        """Character / word error rate in percent for the three methods."""
        cases = list(images()) if case == "mean" else [case]
        return ", ".join(" / ".join(f"{100 * sum(images()[c][method][key] for c in cases) / len(cases):.1f}" for key in ("cer", "wer"))
                         for method in ("raw", "prototype", "adaptive"))

    reg: Registry = {}
    for case in ("light_menu", "dark_menu", "dark_ide", "dark_code", "stem_expr", "small_font", "paragraph", "mean"):
        reg[f"{SYNTHETIC}ocr.{case}"] = lambda case=case: errors(case)
        if case != "mean":
            reg[f"{SYNTHETIC}ocr.{case}.blocks"] = lambda case=case: ", ".join(f"{100 * images()[case][m]['blocks_ok']:.0f}" for m in ("raw", "prototype", "adaptive"))
    for stream, langs in (("static", ("vi", "ru", "ja")), ("templated", ("vi", "ru", "ja")), ("mixed", ("vi", "ru", "ja")),
                          ("adversarial", ("vi", "fr", "ru", "ja", "ko"))):
        for lang in langs:
            def cell(key: str, stream: str = stream, lang: str = lang) -> str:
                return str(_pick(rows("x2_translation_memory_replay"), stream=stream, lang=lang)[key])
            name = f"{SYNTHETIC}tm.{stream}.{lang}"
            reg[f"{name}.calls"] = lambda cell=cell: f"{cell('calls_cache_only')}, {cell('calls_cache_plus_tm')}"
            reg[f"{name}.saved"] = lambda cell=cell: pct(cell("reduction_vs_cache_only"))
            reg[f"{name}.agreement"] = lambda cell=cell: pct(cell("agreement_cache_plus_tm"))
            reg[f"{name}.wrong"] = lambda cell=cell: "{} of {}: {} [{}, {}]".format(
                cell("wrong_reuse"), cell("tm_answered"), *(points(cell(f"wrong_reuse_{k}")) for k in ("rate", "ci95_lo", "ci95_hi")))
    for kind in ("idle", "plain", "typed", "fade", "video"):
        def look(key: str, kind: str = kind) -> str:
            return str(_pick(rows("x4_watch_summary"), kind=kind, policy="gate")[key])

        def share(key: str, look=look) -> str:
            """In percent. The table holds four digits, so a half is rounded up as in QUESTIONS.md and not by its binary neighbour."""
            return str((Decimal(look(key)) * 100).quantize(Decimal("0.1"), ROUND_HALF_UP) + 0)
        name = f"{SYNTHETIC}watch.{kind}"
        reg[f"{name}.saved"] = lambda share=share: "{} [{}, {}]".format(*(share(k) for k in ("saved", "saved_ci95_lo", "saved_ci95_hi")))
        reg[f"{name}.recall"] = lambda share=share: "{} [{}, {}]".format(*(share(k) for k in ("recall_diff", "recall_diff_ci95_lo", "recall_diff_ci95_hi")))
        reg[f"{name}.read"] = lambda share=share: f"{share('read_correctly_naive')} / {share('read_correctly')}"
    for run, table in (("first", "x10_subtitles_summary"), ("second", "x10_subtitles_second_summary")):
        for name, key in (("read", "read"), ("gate", "read_gate")):
            def ends(table: str = table, key: str = key) -> str:
                """The lowest and the highest share among the five backgrounds, in percent."""
                found = [float(row[key]) for row in rows(table)]
                return f"{pct(min(found))} / {pct(max(found))}"
            reg[f"{SYNTHETIC}subtitles.{run}.{name}"] = ends
    return reg


def code_registry() -> Registry:
    return {f"code.{module}.{name}": lambda value=value: value for module, path in CODE.items() for name, value in constants(ROOT / path).items()}


# --------------------------------------------------------------------------------- user study (RQ5)
RECORD_DATES = ("closing_date", "first_session", "last_session")
RECORD_COUNTS = ("n_pilot", "n_withdrawn", "n_knew_labels", "n_tasks_left_out", "n_double_scored")
STOP_REASONS = ("target reached", "closing date")
TARGET_PARTICIPANTS = 24
RECORD_KEYS = ("app_version", "stopped_because", "scorer_kappa", "answer_key_checked", "ethics", "deviations", *RECORD_DATES, *RECORD_COUNTS)


def study_data_hash(data: Path) -> str:
    """The hash that study/analyze.py records for the data files; its own function is used so that the two cannot differ."""
    spec = importlib.util.spec_from_file_location("study_analyze", ROOT / "study" / "analyze.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(module.sha256_dir([f for f in (data / n for n in ("tasks.csv", "sus.csv", "participants.csv")) if f.exists()]))


def load_study(study_results: Path, study_data: Optional[Path] = None, rehearsal: bool = False) -> Optional[dict]:
    """The analysis of the user study, or None while it has not been run."""
    path = study_results / ("example_study_analysis.json" if rehearsal else "study_analysis.json")
    if rehearsal:
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not doc.get("synthetic"):
            raise ReportError(f"{path.name}: a rehearsal needs a synthetic analysis; name its folder with --study-results")
        return doc
    if not path.exists():
        return None
    doc = load_result(path)
    if study_data is not None and (study_data / "tasks.csv").exists() and study_data_hash(study_data) != doc.get("data_sha256"):
        raise ReportError(f"{path.name}: stale - the files in {study_data.name}/ changed since the analysis; run study/analyze.py again")
    return doc


def load_record(study_results: Path, n_participants: int, rehearsal: bool = False) -> dict:
    """What the paper must say about the sessions and the analysis does not hold: dates, version, exclusions, agreement, ethics."""
    path = study_results / ("example_study_record.json" if rehearsal else "study_record.json")
    if not path.exists():
        raise ReportError(f"{path.name}: missing - the tools in study/ write it after the last session")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if bool(doc.get("synthetic")) != rehearsal:
        raise ReportError(f"{path.name}: " + ("a rehearsal takes only a synthetic record" if rehearsal else "synthetic - cannot be reported"))
    problems = [f"{key} is not filled in" for key in RECORD_KEYS
                if key not in doc or (doc[key] in (None, "") and key != "scorer_kappa")]          # no kappa: a scorer who never varied
    if not problems:
        try:
            closing, first, last = (date.fromisoformat(doc[key]) for key in RECORD_DATES)
            if not first <= last <= closing:
                problems.append("the dates must be in the order first_session, last_session, closing_date")
        except (TypeError, ValueError):
            problems.append("a date is not written as YYYY-MM-DD")
        problems += [f"{key} must be a whole number" for key in RECORD_COUNTS if type(doc[key]) is not int or doc[key] < 0]
        if doc["stopped_because"] not in STOP_REASONS:
            problems.append("stopped_because must be one of: " + ", ".join(STOP_REASONS))
        elif doc["stopped_because"] == STOP_REASONS[0] and n_participants < TARGET_PARTICIPANTS:
            problems.append(f"stopped_because says that the target was reached, but the data hold {n_participants} participants")
        kappa = doc["scorer_kappa"]
        if kappa is not None and (type(kappa) not in (int, float) or not -1 <= kappa <= 1):
            problems.append('scorer_kappa must lie between -1 and 1, or be null when it is undefined')
        if type(doc["answer_key_checked"]) is not bool:
            problems.append("answer_key_checked must be true or false")
        if not isinstance(doc["deviations"], list) or not all(isinstance(x, str) for x in doc["deviations"]):
            problems.append("deviations must be a list of sentences")
    if problems:
        raise ReportError(f"{path.name}: " + "; ".join(problems))
    return doc


def join_seeds(values: Sequence[str]) -> str:
    """``5.3 % / 5.0 %`` -> ``5.3 / 5.0 %``: the unit once, after the last number."""
    return re.sub(r" %(?= / (?:no limit / )*\d)", "", " / ".join(values))


def with_interval(values: Optional[Sequence[float]], fmt: Callable[[float], str]) -> str:
    return "not available" if values is None else "{} [{}, {}]".format(*(fmt(v) for v in values))


def ratio(x: float) -> str:
    return f"{x:.2f}"


def crosses(values: Optional[Sequence[float]], neutral: float) -> str:
    """Whether an interval includes the value that means "no difference"."""
    return "not available" if values is None else "yes" if values[1] <= neutral <= values[2] else "no"


def counts(table: Dict[str, int]) -> str:
    """Counts of people; a group of one or two is not shown exactly, because relatives could recognise the person."""
    return ", ".join(f"{name}: {n if n >= 3 else 'fewer than 3'}" for name, n in sorted(table.items()))


def study_registry(study_results: Path, study_data: Optional[Path], rehearsal: bool) -> Registry:
    """Placeholders ``study.*`` (from study/analyze.py) and ``record.*`` (from the owner's record of the sessions)."""
    def study() -> dict:
        doc = load_study(study_results, study_data, rehearsal)
        if doc is None:
            raise ReportError("study_analysis.json: result missing (the study has not been run)")
        return doc

    def sample() -> dict:
        found = study()["sample"]
        if not found["recorded"]:
            raise ReportError("participants.csv was missing when the study was analysed; the paper must describe the groups")
        return found

    def record() -> dict:
        return load_record(study_results, study()["n_participants"], rehearsal)

    def verdict(key: str) -> Callable[[], str]:
        return lambda: "not run" if load_study(study_results, study_data, rehearsal) is None else str(study()["verdict"][key])

    reg: Registry = {
        "study": lambda: "not run" if load_study(study_results, study_data, rehearsal) is None else "run",
        "study.H5": verdict("H5"), "study.time": verdict("H5a_time"), "study.success": verdict("H5b_success"), "study.sus": verdict("H5c_sus"),
        "study.n_participants": lambda: str(study()["n_participants"]),
        "study.n_included": lambda: str(study()["verdict"]["n_included"]),
        "study.n_excluded": lambda: str(len(study()["verdict"]["excluded_too_few_tasks"])),
        "study.time_ratio": lambda: with_interval(study()["verdict"]["time_ratio"], ratio),
        "study.success_difference": lambda: with_interval(study()["verdict"]["success_difference"], points),
        "study.sus_mean": lambda: with_interval(study()["verdict"]["sus_mean"], lambda x: f"{x:.1f}"),
        "study.sus_n": lambda: str(study()["sus"]["n"]),
        "study.tasks_include_1": lambda: crosses(study()["secondary"]["time_ratio_over_tasks"], 1),
        "study.partly_right": lambda: with_interval(study()["secondary"]["success_difference_partly_right_counts"], points),
        "study.groups": lambda: str(len(sample()["group_sizes"])),
        "study.largest_group": lambda: str(max(sample()["group_sizes"].values())),
        "study.groups_include_1": lambda: crosses(sample()["time_ratio_over_groups"], 1),
        "study.time_ratio_over_groups": lambda: with_interval(sample()["time_ratio_over_groups"], ratio),
        "study.success_over_groups": lambda: with_interval(sample()["success_difference_over_groups"], points),
        "study.age_band": lambda: counts(sample()["age_band"]),
        "study.computer_use": lambda: counts(sample()["computer_use"]),
        "study.order": lambda: "{tool_first} / {manual_first}".format(**study()["order"]),
        "study.wilcoxon_p": lambda: p_value(study()["wilcoxon"]["p"]),
        "study.success_wilcoxon_p": lambda: p_value(study()["success_rate_per_participant"]["wilcoxon"]["p"]),
        "record.scorer_kappa": lambda: "undefined" if record()["scorer_kappa"] is None else ratio(record()["scorer_kappa"]),
        "record.answer_key_checked": lambda: "yes" if record()["answer_key_checked"] else "no",
        "record.deviations": lambda: " ".join(record()["deviations"]) or "None.",
    }
    for key in ("time_ratio_over_tasks", "time_ratio_wrong_answers_not_penalised", "time_ratio_without_known_labels"):
        reg[f"study.{key}"] = lambda key=key: with_interval(study()["secondary"][key], ratio)
    for arm in ("tool", "manual"):
        reg[f"study.median_time_{arm}"] = lambda arm=arm: f"{study()['median_time_s'][arm]:.0f} s"
        reg[f"study.success_{arm}"] = lambda arm=arm: pct(study()["success_rate_per_participant"]["mean_rate"][arm])
    for key in ("app_version", "stopped_because", "ethics", *RECORD_DATES, *RECORD_COUNTS):
        reg[f"record.{key}"] = lambda key=key: str(record()[key])
    return reg


# ------------------------------------------------------------------------------ results of the experiments
def build_registry(results: Path, study_results: Path, input_roots: Dict[str, Dict[str, Path]],
                   study_data: Optional[Path] = None, rehearsal: bool = False) -> Registry:
    """Placeholder -> function. ``input_roots``: result name -> the input files whose hashes the result recorded."""
    @lru_cache(maxsize=None)                    # the paper names about 300 values; each file is read and hashed once
    def doc(name: str) -> dict:
        return load_result(results / f"{name}.json", input_roots.get(name))

    def row(name: str, table: str = "comparisons", **where: str) -> dict:
        return _pick([{k: str(v) if k in where else v for k, v in r.items()} for r in doc(name)[table]], **where)

    def limited(found: dict, key: str, fmt: Callable = pct) -> str:
        """A value that exists only where a refusal limit was found."""
        return "no limit" if found["limit"] is None else fmt(found[key])

    def seeds(name: str, table: str, key: str, fmt: Callable = pct, **where: str) -> Callable[[], str]:
        """The value of every training seed, because the criteria apply to each of them."""
        return lambda: join_seeds([limited(row(name, table, arm=f"tuned_{s}", **where), key, fmt) for s in (1, 2, 3)])

    reg: Registry = {
        **study_registry(study_results, study_data, rehearsal), **synthetic_registry(results), **code_registry(),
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
                    f"{prefix}.gain": field("gain", points), f"{prefix}.p": field("permutation_p", p_value), f"{prefix}.p_holm": field("permutation_p_holm", p_value),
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
    for prefix, part, group, a, b in (("name", "label", "both languages", "plain", "app"), ("name.wrong", "label", "both languages", "wrong", "app"),
                                      ("saved", "saved", "both languages", "app", "saved"), ("saved.other", "saved", "both languages", "other", "saved"),
                                      ("saved.used", "saved", "entry used by the translators", "app", "saved"),
                                      ("saved.unused", "saved", "entry not used by the translators", "app", "saved")):
        add(f"engine.{prefix}", "x13_engine_context", part=part, group=group, measure="exact", a=a, b=b)
    for h in "ab":
        reg[f"engine.verdict_{h}"] = lambda h=h: str(doc("x13_engine_context")["verdicts"][f"H11{h}"])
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
                return join_seeds([limited(r, key) for r in rows])
            reg[f"{prefix}.{key}"] = per_seed

        def reach(lang: str = lang) -> str:
            """Mean of the three seeds, without and with the second model."""
            return join_seeds([pct(sum(row("x9_verify", "refusing", lang=lang, arm=arm, seed=s)["reach"] for s in ("1", "2", "3")) / 3)
                               for arm in ("similarity", "verified")])
        reg[f"{prefix}.reach"] = reach

        def verified(key: str, lang: str = lang) -> List[Optional[float]]:
            return [row("x9_verify", "refusing", lang=lang, arm="verified", seed=s)[key] for s in ("1", "2", "3")]
        # The chart draws a seed without a limit at 0, because such a seed gives no answers.
        reg[f"{prefix}.dots"] = lambda verified=verified: ", ".join(f"{100 * (v or 0):.1f}" for v in verified("present_right"))
        reg[f"{prefix}.worst_wrong"] = lambda verified=verified: pct(max(v for v in verified("wrong_share") if v is not None))
        prefix = f"offers.{lang}"
        add(prefix, "x12_offers", table="gain", lang=lang, measure="empty")
        for h in "ab":
            reg[f"{prefix}.verdict_{h}"] = lambda key=f"H10{h} {lang}": str(doc("x12_offers")["verdicts"][key])
        for key, fmt in (("shown", pct), ("places", lambda v: f"{v:.2f}"), ("empty", pct)):
            reg[f"{prefix}.{key}"] = lambda key=key, fmt=fmt, lang=lang: join_seeds(
                [fmt(row("x12_offers", "marking", lang=lang, arm="verified", seed=s)[key]) for s in ("1", "2", "3")])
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
                          "config": ROOT / "experiments" / "configs" / "x9_verify.json", "sources_refusal": natural / "sources_refusal.json"},
            "x12_offers": {"sources": natural / "sources.json", "sources_heldout": natural / "sources_heldout.json", "encoder": encoder,
                           "config": ROOT / "experiments" / "configs" / "x9_verify.json", "sources_offers": natural / "sources_offers.json"},
            "x13_engine_context": {"sources": natural / "sources.json", "sources_heldout": natural / "sources_heldout.json",
                                   "config": ROOT / "experiments" / "configs" / "x13_engine_context.json"}}


# ------------------------------------------------------------------------------------------ paper
QUOTED = re.compile(r"%= ([\w. ]+)$")
NAMED = re.compile(r"\\(?:studyval|whenstudy|unlessstudy)\{(\w+)\}")
NOTE = re.compile(r"\\todoauthor\{(.+)\}")
DECIMAL = re.compile(r"(?<![\w.])-?\d+\.\d+(?![\w.])")
TOKEN = re.compile(r"-?\d+(?:\.\d+)?|[^\W\d_]+")
# Limits and settings that were fixed before the runs, and one number from a cited source (2.5, Dell et al.).
FIXED = frozenset({"0.05", "0.80", "2.0", "2.5"})


def plain(tex: str) -> str:
    """LaTeX without the marks that split a number or a word: ``$-0.9$`` -> ``-0.9``, ``translate\\_embed`` -> ``translate_embed``."""
    return re.sub(r"\\,|\$|\\(?=[_%])", "", tex).replace("\\", " ")


def says(line: str, value: str, start: int = 0) -> Optional[int]:
    """Position in the tokens of ``line`` after ``value``, or None when its numbers and words do not follow in this order."""
    tokens = TOKEN.findall(plain(line))
    for token in TOKEN.findall(value):
        if token not in tokens[start:]:
            return None
        start = tokens.index(token, start) + 1
    return start


def check_paper(tex: str, registry: Registry) -> List[str]:
    """Every place where the paper and results/ disagree."""
    problems: List[str] = []
    lines = tex.split("\n")
    first, last = lines.index(r"\begin{document}"), next(i for i, line in enumerate(lines) if line.startswith(r"\begin{thebibliography}"))
    in_figure = in_synthetic = False
    for i in range(first, last):
        line, below = lines[i], lines[i + 1]
        in_figure = (in_figure or line.startswith(r"\begin{figure")) and not line.startswith(r"\end{figure")
        if line.startswith(r"\section{"):
            in_synthetic = r"\label{sec:synthetic}" in line
        if line.startswith("%"):
            continue
        quoted = QUOTED.search(line) or (QUOTED.match(below))
        line = QUOTED.sub("", line)
        known = set(FIXED)
        at: Optional[int] = 0
        for name in quoted.group(1).split() if quoted else ():
            if name not in registry:
                problems.append(f"line {i + 1}: {name} has no registered source")
                continue
            if name.startswith(SYNTHETIC) and not in_synthetic:
                problems.append(f"line {i + 1}: {name} comes from synthetic data and may only stand in the section about synthetic checks")
            value = registry[name]()
            known |= set(DECIMAL.findall(value))
            after = says(line, value, at or 0)
            if after is None:
                problems.append(f"line {i + 1}: {name} is {value}, which the line does not say (in this order)")
            else:
                at = after
        if quoted or not (in_figure or r"\begin{tabular" in line):              # the rest of a figure holds positions, not results
            for number in sorted(set(DECIMAL.findall(plain(line))) - known):
                problems.append(f"line {i + 1}: no result explains the number {number}; name its source with '%= name'")
    return problems


def tex_value(value: str) -> str:
    """A value as LaTeX text."""
    value = re.sub(r"([&%$#_{}])", r"\\\1", value.replace("\\", "/"))
    value = re.sub(r"(\d) (?=\\%)", r"\1", value).replace("~", r"\textasciitilde{}").replace("^", r"\textasciicircum{}")
    value = re.sub(r"(?<![\w.-])-(\d+(?:\.\d+)?)(?![\w-])", r"$-\1$", value)
    return re.sub(r"^(<|=) (\S+)$", r"$\1 \2$", value)


def study_values(tex: str, registry: Registry, rehearsal: bool) -> str:
    """The file that the paper reads after the study: one ``\\setstudy`` for every name that the paper uses."""
    lines = ["% Written by `python scripts/build_report.py --study`. Do not edit: run it again."]
    if rehearsal:
        lines += ["% SYNTHETIC - NEVER CITE", r"\synthetictrue"]
    hidden_by = {"time_ratio": "study.H5", "success_difference": "study.H5", "sus_mean": "study.sus"}
    for name in sorted(set(NAMED.findall(tex[tex.index(r"\begin{document}"):]))):
        source = next((f"{group}.{name}" for group in ("study", "record") if f"{group}.{name}" in registry), None)
        if source is None:
            raise ReportError(f"{name}: the paper uses this name, but nothing is registered for it")
        try:
            lines.append(f"\\setstudy{{{name}}}{{{tex_value(registry[source]())}}}")
        except KeyError:
            # With too few participants the analysis gives no intervals, and the paper then hides the text that would show them.
            if name not in hidden_by or registry[hidden_by[name]]() != "insufficient data":
                raise ReportError(f"{source}: not in the result file") from None
    return "\n".join(lines) + "\n"


def open_items(tex: str, results: Path) -> List[str]:
    """What still separates a paper that agrees with its results from a final one."""
    body = tex[tex.index(r"\begin{document}"):]
    items = [f"author: {note}" for note in NOTE.findall(body)]
    if re.search(r"^\\newif\\ifdraft\s+\\drafttrue", tex, re.MULTILINE):
        items.append(r"the paper is in draft mode (\drafttrue)")
    for name in REPORTED:
        commit = str(load_result(results / f"{name}.json").get("meta", {}).get("commit", ""))
        if not commit or "+dirty" in commit:
            items.append(f"{name}: run again from a clean commit (recorded: {commit or 'no commit'})")
    return items


def open_study(tex: str, folder: Path, registry: Registry) -> List[str]:
    """RQ5: run, switched on in the paper, and with the values of the present analysis."""
    if registry["study"]() == "not run":
        return ["RQ5: the user study has not been run"]
    items = [] if re.search(r"^\\newif\\ifstudyrun\s+\\studyruntrue", tex, re.MULTILINE) else [r"RQ5: the paper does not show the study (\studyrunfalse)"]
    written = folder / STUDY_VALUES
    if not written.exists() or written.read_text(encoding="utf-8") != study_values(tex, registry, False):
        items.append(f"RQ5: {STUDY_VALUES} is missing or outdated; run --study again")
    return items


# ------------------------------------------------------------------------------------------ Markdown templates
PLACEHOLDER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
MAINTAINER_NOTE = re.compile(r"<!--# .*?-->\n?", re.DOTALL)            # for whoever edits the template; never in the output
CONDITION = re.compile(r"<!-- if ([\w.]+) (=|!=) (.+?) -->")
END = "<!-- end -->"


def choose_outcome(text: str, registry: Registry) -> str:
    """Keep the blocks whose condition holds. ``a | b`` means either value. Blocks may be nested; a hidden block is not looked into."""
    kept: List[str] = []
    shown = [True]
    for line in text.split("\n"):
        condition = CONDITION.fullmatch(line.strip())
        if condition:
            name, sign, wanted = condition.groups()
            if shown[-1]:
                if name not in registry:
                    raise ReportError(f"{name}: unknown condition")
                matches = registry[name]() in [value.strip() for value in wanted.split("|")]
                shown.append(matches if sign == "=" else not matches)
            else:
                shown.append(False)
        elif line.strip() == END:
            if len(shown) == 1:
                raise ReportError("an <!-- end --> without <!-- if -->")
            shown.pop()
        elif shown[-1]:
            kept.append(line)
    if len(shown) != 1:
        raise ReportError("an <!-- if --> without <!-- end -->")
    return "\n".join(kept)


def render(template: str, registry: Registry) -> str:
    names = sorted(set(PLACEHOLDER.findall(template)))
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
        raise ReportError("cannot fill the template:\n  - " + "\n  - ".join(problems))
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def fill(template: str, registry: Registry) -> str:
    return re.sub(r"\n{3,}", "\n\n", render(choose_outcome(MAINTAINER_NOTE.sub("", template), registry), registry))


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper", type=Path, default=PAPER)
    ap.add_argument("--template", type=Path, help="fill this Markdown template instead of checking the paper; needs --out")
    ap.add_argument("--out", type=Path, help=f"where --template or --study writes; for --study the default is {STUDY_VALUES} next to the paper")
    ap.add_argument("--results", type=Path, default=ROOT / "results")
    ap.add_argument("--study-results", type=Path, default=ROOT / "study" / "results")
    ap.add_argument("--study-data", type=Path, default=ROOT / "study" / "data", help="only to see whether the analysis is stale")
    ap.add_argument("--study", action="store_true", help="write the values of the user study for the paper")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--final", action="store_true", help="fail while anything is still open for a final paper")
    mode.add_argument("--rehearsal", action="store_true", help="take synthetic study data; needs --out, and the output stamps the paper")
    args = ap.parse_args(argv)
    if (args.template or args.rehearsal) and not args.out:
        ap.error("--template and --rehearsal need --out")
    registry = build_registry(args.results, args.study_results, default_input_roots(), args.study_data, args.rehearsal)
    try:
        if args.template:
            written = fill(args.template.read_text(encoding="utf-8"), registry)
        else:
            tex = args.paper.read_text(encoding="utf-8")
            problems = check_paper(tex, registry)
            if problems:
                raise ReportError("the paper and results/ disagree:\n  - " + "\n  - ".join(problems))
            written = study_values(tex, registry, args.rehearsal) if args.study or args.rehearsal else ""
            todo = [] if written else open_items(tex, args.results) + open_study(tex, args.paper.parent, registry)
    except ReportError as exc:
        print(f"REPORT BUILD FAILED: {exc}", file=sys.stderr)
        return 1
    if written:
        out = args.out or args.paper.parent / STUDY_VALUES
        out.write_text(written, encoding="utf-8", newline="\n")
        print(f"wrote {out}")
        return 0
    print(f"{args.paper.name}: every quoted number agrees with results/")
    if todo:
        print(f"{'NOT FINAL' if args.final else 'draft'}: {len(todo)} open items\n  - " + "\n  - ".join(todo), file=sys.stderr)
    return 1 if args.final and todo else 0


if __name__ == "__main__":
    sys.exit(main())
