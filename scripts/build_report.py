"""Fill docs/research/REPORT.template.md from results/ and study/results/ -> docs/research/REPORT.md.

Every ``{{name}}`` in the template must be produced by a registered function below from a result file. The build FAILS
(exit 1, no output written) when:
  * a result file is missing                       -> "X not run";
  * a result is marked NOT FOR REPORTING / synthetic / carries a banner;
  * a result is stale: the sha256 of an input file recorded in the result differs from the file now;
  * the template uses a placeholder, a passage or a citation that has no registered source.
No number is ever typed into the template by hand.

The template knows four marks, and each stands for one decision:
  ``{{natural.vi.effect}}``                      a number from a result file;
  ``{{author.motivation}}``                      a passage of docs/research/author_passages.md, which only the author writes;
  ``[@koneru2023]``                              a source in docs/research/references.json; only cited sources are listed;
  ``<!-- if study.H5 = refuted -->`` ... ``<!-- end -->``   text for one outcome. The sentences for every outcome of the user study
                                                 were written before the study, so that the result cannot colour them.

``--final`` also refuses a draft: passages the author still has to write, results whose code was not committed when they ran, and the
user study (RQ5) while it has not been run. The real-screen test of text recognition (RQ3) is NOT required; the paper states it as a limit.
``--rehearsal`` fills the study section from synthetic data to test the way from the data files to the paper. The output is stamped.
``--pdf`` also makes a PDF with pandoc and an installed Edge or Chrome.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "docs" / "research"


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
        **study_registry(study_results, study_data, rehearsal),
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
                return join_seeds([limited(r, key) for r in rows])
            reg[f"{prefix}.{key}"] = per_seed

        def reach(lang: str = lang) -> str:
            """Mean of the three seeds, without and with the second model."""
            return join_seeds([pct(sum(row("x9_verify", "refusing", lang=lang, arm=arm, seed=s)["reach"] for s in ("1", "2", "3")) / 3)
                               for arm in ("similarity", "verified")])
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


# ------------------------------------------------------------------------------------------ text
AUTHOR_NOTE = re.compile(r"\*\(author: (.+?)\)\*", re.DOTALL)
PLACEHOLDER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
MAINTAINER_NOTE = re.compile(r"<!--# .*?-->\n?", re.DOTALL)            # for whoever edits the template; never in the output
CONDITION = re.compile(r"<!-- if ([\w.]+) (=|!=) (.+?) -->")
END = "<!-- end -->"
CITATION = re.compile(r"\[(@\w+(?:; @\w+)*)\]")
MEASURED = re.compile(r"(?<![\w.])\d+\.\d+(?![\w.])|(?<![\w.])\d+(?:\.\d+)?(?= ?(?:%|percent\b|points?\b))")


def load_passages(path: Path) -> Dict[str, str]:
    """The passages of the author: one ``## name`` heading each."""
    parts = re.split(r"^## (\w+)[ \t]*$", MAINTAINER_NOTE.sub("", path.read_text(encoding="utf-8")), flags=re.MULTILINE)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2])}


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


def cite(text: str, references: Dict[str, dict]) -> str:
    """Write the citations out and put the list of the cited sources in place of ``{{references}}``."""
    keys = {key[1:] for group in CITATION.findall(text) for key in group.split("; ")}
    unknown = sorted(keys - set(references))
    if unknown:
        raise ReportError("sources that are not in references.json: " + ", ".join(unknown))
    listed = sorted((references[key]["entry"] for key in keys), key=str.casefold)
    text = CITATION.sub(lambda m: "(" + "; ".join(references[key[1:]]["short"] for key in m.group(1).split("; ")) + ")", text)
    return re.sub(r"\{\{\s*references\s*\}\}", lambda _: "\n".join(f"* {entry}" for entry in listed), text)


def stray_numbers(passages: Dict[str, str], report: str) -> List[str]:
    """Measured values that the author typed and that no result file produced: a typing error, or a number without a source."""
    known = set(MEASURED.findall(report))
    return [f"{name}: the number {number} appears nowhere else in the report (check it, or use a placeholder)"
            for name, passage in passages.items() for number in sorted(set(MEASURED.findall(AUTHOR_NOTE.sub("", passage))) - known)]


def open_items(text: str, results: Path) -> List[str]:
    """What still separates a draft that builds from a final paper."""
    items = [f"author: {' '.join(note.split())}" for note in AUTHOR_NOTE.findall(text)]
    for name in REPORTED:
        commit = str(load_result(results / f"{name}.json").get("meta", {}).get("commit", ""))
        if not commit or "+dirty" in commit:
            items.append(f"{name}: run again from a clean commit (recorded: {commit or 'no commit'})")
    return items


def render(template: str, registry: Registry) -> str:
    names = sorted(set(PLACEHOLDER.findall(template)) - {"references"})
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
    return PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def compose(template: str, passages: Dict[str, str], registry: Registry, references: Dict[str, dict]) -> Tuple[str, List[str]]:
    """The finished text, and the numbers in the author's passages that the rest of the report does not support."""
    def fill(text: str) -> str:
        return render(choose_outcome(MAINTAINER_NOTE.sub("", text), registry), registry)

    filled = {name: fill(passage) for name, passage in passages.items()}
    slots: Registry = {f"author.{name}": lambda name=name: f"{{{{author.{name}}}}}" for name in filled}    # leaves the slot in place
    body = render(choose_outcome(MAINTAINER_NOTE.sub("", template), registry), {**registry, **slots})
    used = {name: passage for name, passage in filled.items() if f"{{{{author.{name}}}}}" in body}
    text = render(body, {f"author.{name}": lambda name=name: filled[name] for name in used})
    return re.sub(r"\n{3,}", "\n\n", cite(text, references)), stray_numbers(used, body)


# ------------------------------------------------------------------------------------------- pdf
def find_browser() -> Optional[str]:
    """Edge is part of Windows; the other names are for Linux and macOS."""
    for name in ("msedge", "google-chrome", "chromium", "chrome"):
        if shutil.which(name):
            return shutil.which(name)
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        for program in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            path = Path(os.environ.get(variable, "")) / program
            if os.environ.get(variable) and path.exists():
                return str(path)
    return None


def make_pdf(report: Path, browser: Optional[str]) -> Optional[str]:
    """Markdown -> one HTML file (pandoc) -> PDF (browser). No LaTeX needed. Returns what is missing, or None."""
    if shutil.which("pandoc") is None:
        return "pandoc is not installed (Windows: winget install JohnMacFarlane.Pandoc)"
    if browser is None:
        return "neither Edge nor Chrome was found"
    html, pdf = report.with_suffix(".html"), report.with_suffix(".pdf")
    text = report.read_text(encoding="utf-8")
    title = next(line[2:] for line in text.splitlines() if line.startswith("# "))
    subprocess.run(["pandoc", "--from", "gfm", "--standalone", "--embed-resources", "--resource-path", str(RESEARCH),
                    "--css", str(RESEARCH / "report.css"), "--metadata", f"pagetitle={title}", "--output", str(html)],
                   input=re.sub(r"(?<=\d) %", "\u00a0%", text).encode("utf-8"), check=True)      # no line break between number and unit
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:       # a browser that is already open would ignore the command
        sandbox = ["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []
        subprocess.run([browser, "--headless", "--disable-gpu", *sandbox, f"--user-data-dir={profile}", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf.resolve()}", html.resolve().as_uri()], check=True, capture_output=True, timeout=120)
    return None if pdf.exists() else "the browser wrote no PDF"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", type=Path, default=RESEARCH / "REPORT.template.md")
    ap.add_argument("--passages", type=Path, default=RESEARCH / "author_passages.md")
    ap.add_argument("--out", type=Path, help="default: docs/research/REPORT.md, or REPORT.rehearsal.md")
    ap.add_argument("--results", type=Path, default=ROOT / "results")
    ap.add_argument("--study-results", type=Path, default=ROOT / "study" / "results")
    ap.add_argument("--study-data", type=Path, default=ROOT / "study" / "data", help="only to see whether the analysis is stale")
    ap.add_argument("--pdf", action="store_true", help="also write an HTML and a PDF file next to the report")
    ap.add_argument("--browser", help="Edge or Chrome, if it is not found by itself")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--final", action="store_true", help="fail while anything is still open for a final paper")
    mode.add_argument("--rehearsal", action="store_true", help="fill the study section from synthetic data; the output is stamped")
    args = ap.parse_args(argv)
    out = args.out or RESEARCH / ("REPORT.rehearsal.md" if args.rehearsal else "REPORT.md")
    registry = build_registry(args.results, args.study_results, default_input_roots(), args.study_data, args.rehearsal)
    registry["build"] = lambda: "rehearsal" if args.rehearsal else "final" if args.final else "draft"
    try:
        text, stray = compose(args.template.read_text(encoding="utf-8"), load_passages(args.passages), registry,
                              json.loads((RESEARCH / "references.json").read_text(encoding="utf-8")))
        todo = open_items(text, args.results) + stray
        if registry["study"]() == "not run":
            todo.append("RQ5: the user study has not been run")
    except ReportError as exc:
        print(f"REPORT BUILD FAILED: {exc}", file=sys.stderr)
        return 1
    if todo:
        print(f"{'NOT FINAL' if args.final else 'draft'}: {len(todo)} open items\n  - " + "\n  - ".join(todo), file=sys.stderr)
        if args.final:
            return 1
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    if args.pdf:
        missing = make_pdf(out, args.browser or find_browser())
        print(f"PDF not made: {missing}" if missing else f"wrote {out.with_suffix('.pdf')}", file=sys.stderr if missing else sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
