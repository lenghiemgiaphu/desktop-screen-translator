"""X1 - context ablation on UICT (RQ1).

What is measured (read this before quoting a number)
----------------------------------------------------
For each UICT item we ask the lookup layer of the app (core.translator.HybridTranslator._lookup over real
core.glossary.Glossary stores, with the real core.web_context.resolve for the context) for the translation of the item's
term, with the foreground application of the item, and compare with the gold translation (normalised exact match).

Knowledge bases (KB)
* ``shipped_db``       the bundled database.json only;
* ``shipped_db_packs`` database.json + the three starter packs (as a user who enabled them);
* ``oracle``           a glossary BUILT FROM THE GOLD of the same items, one domain-tagged entry per (term, domain).
  This is a *mechanism test*: coverage is perfect by construction, so it measures only whether context selects the
  right sense of an ambiguous term. It says nothing about how often a real glossary contains the term. Never report
  oracle numbers without this sentence.

Context modes
* ``none``            domain = general (what the app does when it knows nothing);
* ``process``         foreground executable only (the process map);
* ``process_title``   + the window title (title hints and title-based site rules);
* ``full``            + the address-bar host (built-in web rules).

MT-only baseline: needs a network engine. It is run only if ``--mt-answers FILE`` (id -> {lang: text}, recorded by the
owner) is given; otherwise it is reported as NOT RUN. Nothing is simulated.
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402
from core import context_detector as cd  # noqa: E402
from core import web_context  # noqa: E402
from core.glossary import KIND_DATABASE, KIND_PACK, Glossary  # noqa: E402
from core.packs import parse_pack  # noqa: E402
from core.translator import HybridTranslator  # noqa: E402

from . import stats  # noqa: E402
from .common import provenance, sha256_file, write_result  # noqa: E402

DB_CODE = {"vi": "vi", "zh-CN": "zh"}           # UICT language key -> glossary language code
CONTEXT_MODES = ("none", "process", "process_title", "full")
KBS = ("shipped_db", "shipped_db_packs", "oracle")


def norm(text: str) -> str:
    import uict_tools
    return uict_tools.norm(text)


def build_kb(name: str, items: Sequence[dict]) -> HybridTranslator:
    stores: List[Glossary] = []
    if name in ("shipped_db", "shipped_db_packs"):
        import json
        stores.append(Glossary(data=json.loads((ROOT / "database.json").read_text(encoding="utf-8")), kind=KIND_DATABASE))
    if name == "shipped_db_packs":
        for f in sorted((ROOT / "starter_packs").glob("*.cutpack.json")):
            pack = parse_pack(f.read_bytes(), app_version=config.APP_VERSION, path=f)
            stores.append(Glossary(data=pack.entries, kind=KIND_PACK))
    if name == "oracle":
        data: Dict[str, dict] = {}
        for it in items:
            key = (it["term"], it["domain"])
            entry_id = "OR_" + "_".join(str(k) for k in key)
            data[entry_id] = {"en": it["term"], "vi": it["gold"]["vi"][0], "zh": it["gold"]["zh-CN"][0],
                              "context": it["domain"]}
        stores.append(Glossary(data=data, kind=KIND_DATABASE))
    return HybridTranslator(stores, backend=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network in X1")))


def domain_for(item: dict, mode: str) -> str:
    if mode == "none":
        return cd.GENERAL
    if mode == "process":
        return web_context.resolve(item["process"], "", "", use_builtin=False).context.domain
    if mode == "process_title":
        return web_context.resolve(item["process"], item["window_title"], "", use_builtin=True).context.domain
    if mode == "full":
        return web_context.resolve(item["process"], item["window_title"], item["host"], use_builtin=True).context.domain
    raise ValueError(mode)


def run_condition(tr: HybridTranslator, items: Sequence[dict], mode: str) -> List[Dict[str, object]]:
    rows = []
    memo: Dict[Tuple[str, str, str], object] = {}          # the lookup depends only on (term, language, domain)
    for it in items:
        domain = domain_for(it, mode)
        for lang in it["gold"]:
            key = (it["term"], lang, domain)
            if key not in memo:
                memo[key] = tr._lookup(it["term"], DB_CODE[lang], domain)
            found = memo[key]
            pred = found[0].translated if found else ""
            gold = {norm(g) for g in it["gold"][lang]}
            rows.append({"id": it["id"], "lang": lang, "domain_used": domain, "answered": bool(found),
                         "prediction": pred, "correct": bool(found) and norm(pred) in gold})
    return rows


SUBSETS = ("all", "ambiguous", "web_hosted", "seen", "unseen", "ambiguous_unseen")
LANGS = ("vi", "zh-CN")


def _subset(items_by_id: Dict[str, dict], row: Dict[str, object], which: str) -> bool:
    it = items_by_id[row["id"]]
    if which == "all":
        return True
    if which == "ambiguous":        # senses whose gold differs for THIS language
        if row["lang"] == "vi":
            return it["ambiguity_type"] == "polysemy"
        return it["ambiguity_type"] in ("polysemy", "zh_variant")
    if which == "web_hosted":
        return it.get("variant") == "web"
    if which == "seen":             # the term is also in database.json / a starter pack (contaminated, see threats)
        return bool(it["kb_overlap"]["any"])
    if which == "unseen":
        return not it["kb_overlap"]["any"]
    if which == "ambiguous_unseen":
        return _subset(items_by_id, row, "ambiguous") and not it["kb_overlap"]["any"]
    raise ValueError(which)


def _r(x: Optional[float], digits: int = 4) -> Optional[float]:
    return None if x is None else round(x, digits)


def _p(x: float) -> float:
    """p-values keep 4 significant digits: round(p, 6) would turn an exact 2/2**30 into 0.0."""
    return float(f"{x:.4g}")


def run(items: Sequence[dict], seed: int, quick: bool = False, banner: str = "", mt_answers: Optional[dict] = None,
        reps: Optional[int] = None) -> Tuple[Dict[str, object], Dict[str, list]]:
    import uict_tools
    if any("kb_overlap" not in i for i in items):
        items = uict_tools.annotate_kb_overlap(items)               # computed, never typed
    by_id = {i["id"]: i for i in items}
    cluster_of = {i["id"]: uict_tools.term_key(i["term"]) for i in items}      # UICT items of one term are NOT independent
    reps = reps if reps is not None else (500 if quick else 5000)
    perm_reps = 2000 if quick else 20000
    results: Dict[Tuple[str, str], List[Dict[str, object]]] = {}
    for kb in KBS:
        tr = build_kb(kb, items)
        for mode in CONTEXT_MODES:
            results[(kb, mode)] = run_condition(tr, items, mode)

    cond_rows, item_rows = [], []
    for (kb, mode), rows in results.items():
        for lang in LANGS:
            for which in SUBSETS:
                sel = [r for r in rows if r["lang"] == lang and _subset(by_id, r, which)]
                n = len(sel)
                right = sum(1 for r in sel if r["correct"])
                ans = sum(1 for r in sel if r["answered"])
                wlo, whi = stats.wilson(right, n)
                _acc, clo, chi = stats.cluster_bootstrap_ci([bool(r["correct"]) for r in sel],
                                                            [cluster_of[r["id"]] for r in sel], seed=seed, reps=reps)
                cond_rows.append({"kb": kb, "context": mode, "lang": lang, "subset": which, "n_items": n,
                                  "n_terms": len({cluster_of[r["id"]] for r in sel}), "answered": ans,
                                  "coverage": round(ans / n, 4) if n else None,
                                  "accuracy_unanswered_wrong": round(right / n, 4) if n else None,
                                  "accuracy_cluster_ci95_lo": _r(clo), "accuracy_cluster_ci95_hi": _r(chi),
                                  "accuracy_item_wilson_ci95_lo_SECONDARY": _r(wlo),
                                  "accuracy_item_wilson_ci95_hi_SECONDARY": _r(whi),
                                  "accuracy_among_answered": round(right / ans, 4) if ans else None})
        for r in rows:
            item_rows.append({"kb": kb, "context": mode, "term": cluster_of[r["id"]],
                              "kb_overlap": by_id[r["id"]]["kb_overlap"]["any"],
                              **{k: r[k] for k in ("id", "lang", "domain_used", "answered", "prediction", "correct")}})

    pairs = [("none", "process"), ("process", "process_title"), ("process_title", "full"), ("none", "full")]
    comp_rows = []
    for kb in KBS:
        for lang in LANGS:
            for which in SUBSETS:
                for a_mode, b_mode in pairs:
                    ra = {r["id"]: r["correct"] for r in results[(kb, a_mode)] if r["lang"] == lang and _subset(by_id, r, which)}
                    rb = {r["id"]: r["correct"] for r in results[(kb, b_mode)] if r["lang"] == lang and _subset(by_id, r, which)}
                    ids = sorted(ra)
                    va, vb = [ra[i] for i in ids], [rb[i] for i in ids]
                    cl = [cluster_of[i] for i in ids]
                    both, only_a, only_b, neither = stats.paired_counts(va, vb)
                    mean, clo, chi = stats.cluster_bootstrap_diff_ci(va, vb, cl, seed=seed, reps=reps)
                    _m, ilo, ihi = stats.bootstrap_diff_ci(va, vb, seed=seed, reps=reps)
                    diffs = stats.term_diffs(va, vb, cl)
                    t_b, t_a, t_tie, sign_p = stats.term_sign_test(diffs)
                    perm_p = stats.sign_flip_permutation_test(diffs, seed=seed, reps=perm_reps)
                    pa = sum(va) / len(va) if va else None
                    pb = sum(vb) / len(vb) if vb else None
                    comp_rows.append({
                        "kb": kb, "lang": lang, "subset": which, "A": a_mode, "B": b_mode,
                        "n_items": len(ids), "n_terms": len(set(cl)),
                        "acc_A": _r(pa), "acc_B": _r(pb), "diff_B_minus_A": _r(mean),
                        "diff_cluster_ci95_lo": _r(clo), "diff_cluster_ci95_hi": _r(chi),
                        "terms_B_better": t_b, "terms_A_better": t_a, "terms_tied": t_tie,
                        "term_sign_p": _p(sign_p), "cluster_permutation_p": _p(perm_p),
                        "cohens_h": None if pa is None else round(stats.cohens_h(pa, pb), 4),
                        "item_level_diff_ci95_lo_SECONDARY": _r(ilo), "item_level_diff_ci95_hi_SECONDARY": _r(ihi),
                        "item_level_mcnemar_p_SECONDARY": _p(stats.mcnemar_exact(only_a, only_b)),
                        "only_A_right": only_a, "only_B_right": only_b, "both_right": both, "both_wrong": neither,
                        "discordant_odds_ratio": round(stats.discordant_odds_ratio(only_a, only_b), 3)})
    # Primary inference: Holm over the EXACT term-level sign-test p-values of ALL comparisons listed. (The permutation
    # p is Monte-Carlo above 16 informative terms, so it has a floor of 1/(reps+1) that Holm over 144 comparisons would
    # turn into a false "not significant" in quick runs; it is reported, not used for the decision.)
    for r, p in zip(comp_rows, stats.holm([r["term_sign_p"] for r in comp_rows])):
        r["holm_p"] = _p(p)
        r["significant_holm_0.05"] = bool(p < 0.05)
    for r, p in zip(comp_rows, stats.holm([r["item_level_mcnemar_p_SECONDARY"] for r in comp_rows])):
        r["item_level_holm_p_SECONDARY"] = _p(p)

    shipped_cov = {}
    for kb in ("shipped_db", "shipped_db_packs"):
        rows = [r for r in results[(kb, "full")] if r["lang"] == "vi"]
        shipped_cov[kb] = round(sum(1 for r in rows if r["answered"]) / max(1, len(rows)), 4)

    # X6 (partial): why do answers fail under full context?  no_coverage | wrong_domain_detected | wrong_sense | other_mismatch
    other_gold: Dict[Tuple[str, str], set] = defaultdict(set)
    for it in items:
        for lang in it["gold"]:
            for g in it["gold"][lang]:
                other_gold[(it["term"], lang)].add((it["domain"], norm(g)))
    taxonomy: Dict[str, Dict[str, int]] = {}
    for kb in KBS:
        counts: Dict[str, int] = defaultdict(int)
        for r in results[(kb, "full")]:
            if r["correct"]:
                continue
            it = by_id[r["id"]]
            if not r["answered"]:
                counts["no_coverage"] += 1
            elif r["domain_used"] != it["domain"]:
                counts["wrong_domain_detected"] += 1
            elif any(d != it["domain"] and g == norm(r["prediction"]) for d, g in other_gold[(it["term"], r["lang"])]):
                counts["wrong_sense"] += 1
            else:
                counts["other_mismatch"] += 1
        taxonomy[kb] = dict(sorted(counts.items()))

    mt = {"status": "NOT RUN", "reason": "needs a translation engine (network); supply --mt-answers recorded by the owner"}
    if mt_answers is not None:
        mt = {"status": "RUN", **_score_mt(items, mt_answers)}

    overlap = uict_tools.overlap_summary(items) if len(items) else {}
    payload = {
        "design": {"knowledge_bases": KBS, "context_modes": CONTEXT_MODES, "subsets": SUBSETS,
                   "match": "normalised exact match (NFKC, casefold)",
                   "oracle_caveat": "oracle KB is built from the gold of the same items: it tests sense selection, NOT glossary coverage",
                   "unit_of_analysis": "the TERM: items of one term are not independent (n_items counts items, n_terms counts terms)",
                   "primary_inference": "cluster bootstrap CI (resampling terms) + exact term-level sign test (ties dropped), Holm over all comparisons listed; the sign-flip permutation p is reported too (Monte-Carlo above 16 informative terms: resolution 1/(reps+1))",
                   "secondary_inference": "item-level McNemar / bootstrap / Wilson (columns marked SECONDARY): they assume independent items and overstate certainty",
                   "contamination": "items and shipped KBs were drafted by the same assistant: results on 'seen' terms are coverage-dependent and contaminated",
                   "comparisons_run": len(comp_rows), "multiple_comparison_correction": "Holm over all comparisons listed",
                   "bootstrap_reps": reps, "permutation_reps": perm_reps, "seed": seed},
        "n_items": len(items), "n_terms": uict_tools.n_terms(items), "kb_overlap": overlap,
        "shipped_kb_coverage_vi_full_context": shipped_cov, "mt_only": mt,
        "error_taxonomy_full_context": taxonomy,
        "headline": _headline(cond_rows, comp_rows),
    }
    return payload, {"conditions": cond_rows, "comparisons": comp_rows, "items": item_rows}


def _row(rows: Sequence[dict], **where: object) -> Optional[dict]:
    hit = [r for r in rows if all(r.get(k) == v for k, v in where.items())]
    return hit[0] if len(hit) == 1 else None


def _compact(comp: Optional[dict]) -> Optional[dict]:
    if comp is None:
        return None
    keys = ("n_items", "n_terms", "acc_A", "acc_B", "diff_B_minus_A", "diff_cluster_ci95_lo", "diff_cluster_ci95_hi",
            "terms_B_better", "terms_A_better", "terms_tied", "term_sign_p", "cluster_permutation_p", "holm_p",
            "item_level_mcnemar_p_SECONDARY")
    return {k: comp[k] for k in keys}


def _headline(cond_rows: Sequence[dict], comp_rows: Sequence[dict]) -> Dict[str, object]:
    """The context effect (none -> full) on AMBIGUOUS terms, in three labelled flavours. Nothing here is a free-standing
    'accuracy of the app': read the label of each block."""
    def comp(kb: str, lang: str, subset: str) -> Optional[dict]:
        return _compact(_row(comp_rows, kb=kb, lang=lang, subset=subset, A="none", B="full"))

    def cover(kb: str, lang: str, subset: str) -> Optional[dict]:
        c = _row(cond_rows, kb=kb, lang=lang, subset=subset, context="full")
        return None if c is None else {"n_items": c["n_items"], "n_terms": c["n_terms"], "answered": c["answered"],
                                       "coverage": c["coverage"]}
    return {
        "primary__mechanism_test_oracle_on_unseen_terms": {
            "label": "MECHANISM TEST: perfect coverage by construction (oracle KB built from the gold of the same items), restricted "
                     "to terms that are NOT in the shipped database / starter packs. It says whether context selects the right "
                     "sense; it says nothing about how often a real glossary has the term.",
            **{lang: comp("oracle", lang, "ambiguous_unseen") for lang in LANGS}},
        "oracle_free__shipped_kb_on_unseen_terms": {
            "label": "ORACLE-FREE: the shipped glossary on terms it does not contain. Coverage shows how much of the effect is "
                     "reachable without an oracle; a coverage near 0 means no context effect can be measured here.",
            **{lang: {"coverage": cover("shipped_db_packs", lang, "ambiguous_unseen"),
                      "context_effect": comp("shipped_db_packs", lang, "ambiguous_unseen")} for lang in LANGS}},
        "coverage_dependent__shipped_kb_on_seen_terms": {
            "label": "COVERAGE-DEPENDENT AND CONTAMINATED: terms that are in the shipped KBs, which the same assistant that drafted "
                     "the items also drafted. Do not report as a generalisable accuracy.",
            **{lang: comp("shipped_db_packs", lang, "seen") for lang in LANGS}},
    }


def _score_mt(items: Sequence[dict], answers: dict) -> Dict[str, object]:
    out = {}
    for lang in ("vi", "zh-CN"):
        right = n = 0
        for it in items:
            pred = (answers.get(it["id"]) or {}).get(lang)
            if pred is None:
                continue
            n += 1
            right += int(norm(pred) in {norm(g) for g in it["gold"][lang]})
        out[lang] = {"n": n, "accuracy": round(right / n, 4) if n else None}
    return out


def execute(items_path: Path, seed: int, quick: bool, allow_draft: bool, out_dir: Optional[Path] = None,
            mt_answers_path: Optional[Path] = None) -> Path:
    import json
    import uict_tools
    items = uict_tools.load_items(items_path)
    items, banner = uict_tools.reviewed_only(items, allow_draft)
    mt = json.loads(Path(mt_answers_path).read_text(encoding="utf-8")) if mt_answers_path else None
    payload, tables = run(items, seed, quick, banner, mt)
    inputs = {"uict_items": items_path, "database.json": ROOT / "database.json"}
    for f in sorted((ROOT / "starter_packs").glob("*.cutpack.json")):
        inputs[f.name] = f
    meta = provenance(inputs)
    meta["quick"] = quick
    try:
        from core import glossary as g
        meta["fuzzy_backend"] = "rapidfuzz" if "rapidfuzz" in getattr(g.ratio, "__module__", "") or meta["libraries"]["rapidfuzz"] != "not installed" else "pure-python fallback"
    except Exception:  # noqa: BLE001
        pass
    return write_result("x1_context", meta, payload, tables, banner, out_dir)
