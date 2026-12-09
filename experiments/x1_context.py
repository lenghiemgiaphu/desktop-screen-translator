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
    for it in items:
        domain = domain_for(it, mode)
        for lang in it["gold"]:
            found = tr._lookup(it["term"], DB_CODE[lang], domain)
            pred = found[0].translated if found else ""
            gold = {norm(g) for g in it["gold"][lang]}
            rows.append({"id": it["id"], "lang": lang, "domain_used": domain, "answered": bool(found),
                         "prediction": pred, "correct": bool(found) and norm(pred) in gold})
    return rows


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
    raise ValueError(which)


def run(items: Sequence[dict], seed: int, quick: bool = False, banner: str = "", mt_answers: Optional[dict] = None,
        reps: Optional[int] = None) -> Tuple[Dict[str, object], Dict[str, list]]:
    by_id = {i["id"]: i for i in items}
    reps = reps if reps is not None else (500 if quick else 5000)
    results: Dict[Tuple[str, str], List[Dict[str, object]]] = {}
    for kb in KBS:
        tr = build_kb(kb, items)
        for mode in CONTEXT_MODES:
            results[(kb, mode)] = run_condition(tr, items, mode)

    cond_rows, item_rows = [], []
    for (kb, mode), rows in results.items():
        for lang in ("vi", "zh-CN"):
            for which in ("all", "ambiguous", "web_hosted"):
                sel = [r for r in rows if r["lang"] == lang and _subset(by_id, r, which)]
                n = len(sel)
                right = sum(1 for r in sel if r["correct"])
                ans = sum(1 for r in sel if r["answered"])
                lo, hi = stats.wilson(right, n)
                cond_rows.append({"kb": kb, "context": mode, "lang": lang, "subset": which, "n": n, "answered": ans,
                                  "coverage": round(ans / n, 4) if n else None,
                                  "accuracy_unanswered_wrong": round(right / n, 4) if n else None,
                                  "accuracy_ci95_lo": None if lo is None else round(lo, 4),
                                  "accuracy_ci95_hi": None if hi is None else round(hi, 4),
                                  "accuracy_among_answered": round(right / ans, 4) if ans else None})
        for r in rows:
            item_rows.append({"kb": kb, "context": mode, **{k: r[k] for k in ("id", "lang", "domain_used", "answered", "prediction", "correct")}})

    pairs = [("none", "process"), ("process", "process_title"), ("process_title", "full"), ("none", "full")]
    comp_rows = []
    for kb in KBS:
        for lang in ("vi", "zh-CN"):
            for which in ("all", "ambiguous", "web_hosted"):
                for a_mode, b_mode in pairs:
                    ra = {r["id"]: r["correct"] for r in results[(kb, a_mode)] if r["lang"] == lang and _subset(by_id, r, which)}
                    rb = {r["id"]: r["correct"] for r in results[(kb, b_mode)] if r["lang"] == lang and _subset(by_id, r, which)}
                    ids = sorted(ra)
                    va, vb = [ra[i] for i in ids], [rb[i] for i in ids]
                    both, only_a, only_b, neither = stats.paired_counts(va, vb)
                    mean, lo, hi = stats.bootstrap_diff_ci(va, vb, seed=seed, reps=reps)
                    pa = sum(va) / len(va) if va else None
                    pb = sum(vb) / len(vb) if vb else None
                    comp_rows.append({
                        "kb": kb, "lang": lang, "subset": which, "A": a_mode, "B": b_mode, "n": len(ids),
                        "acc_A": None if pa is None else round(pa, 4), "acc_B": None if pb is None else round(pb, 4),
                        "diff_B_minus_A": None if mean is None else round(mean, 4),
                        "diff_ci95_lo": None if lo is None else round(lo, 4), "diff_ci95_hi": None if hi is None else round(hi, 4),
                        "only_A_right": only_a, "only_B_right": only_b, "both_right": both, "both_wrong": neither,
                        "mcnemar_p": round(stats.mcnemar_exact(only_a, only_b), 6),
                        "cohens_h": None if pa is None else round(stats.cohens_h(pa, pb), 4),
                        "discordant_odds_ratio": round(stats.discordant_odds_ratio(only_a, only_b), 3)})
    adj = stats.holm([r["mcnemar_p"] for r in comp_rows])
    for r, p in zip(comp_rows, adj):
        r["holm_p"] = round(p, 6)
        r["significant_holm_0.05"] = bool(p < 0.05)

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

    payload = {
        "design": {"knowledge_bases": KBS, "context_modes": CONTEXT_MODES, "match": "normalised exact match (NFKC, casefold)",
                   "oracle_caveat": "oracle KB is built from the gold of the same items: it tests sense selection, NOT glossary coverage",
                   "comparisons_run": len(comp_rows), "multiple_comparison_correction": "Holm over all comparisons listed",
                   "bootstrap_reps": reps, "seed": seed},
        "n_items": len(items), "shipped_kb_coverage_vi_full_context": shipped_cov, "mt_only": mt,
        "error_taxonomy_full_context": taxonomy,
    }
    return payload, {"conditions": cond_rows, "comparisons": comp_rows, "items": item_rows}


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
