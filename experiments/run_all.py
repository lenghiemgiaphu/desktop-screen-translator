"""One command for every experiment that can run without Windows / a network / owner-supplied data.

    python -m experiments.run_all --seed 1234            # full
    python -m experiments.run_all --seed 1234 --quick    # minutes, smaller bootstrap / streams
    python -m experiments.run_all --allow-draft          # debugging only: results are stamped NOT FOR REPORTING

Results go to results/ (CSV + JSON). Anything that cannot run is listed in results/status.json with the reason - a
missing result is reported as missing, never filled in.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from experiments import x1_context, x2_tm, x3_ocr  # noqa: E402
from experiments.common import RESULTS, provenance  # noqa: E402


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--allow-draft", action="store_true", help="use draft_ai items; every output says NOT FOR REPORTING")
    ap.add_argument("--config", type=Path, default=ROOT / "experiments" / "configs" / "run_all.json")
    ap.add_argument("--out", type=Path, default=RESULTS)
    ap.add_argument("--mt-answers", type=Path, help="owner-recorded engine answers for the X1 MT-only baseline")
    args = ap.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    status = {}
    items_path = ROOT / cfg["uict_items"]
    import uict_tools
    all_items = uict_tools.load_items(items_path)
    overlap = uict_tools.overlap_summary(all_items)
    dataset = {"file": cfg["uict_items"], "n_items": len(all_items), "n_terms": uict_tools.n_terms(all_items),
               "by_status": uict_tools.stats(all_items)["by_status"], "by_domain": uict_tools.stats(all_items)["by_domain"],
               "kb_overlap_seen": overlap["seen"], "kb_overlap_unseen": overlap["unseen"]}

    try:
        path = x1_context.execute(items_path, args.seed, args.quick, args.allow_draft, args.out, args.mt_answers)
        x1_doc = json.loads(path.read_text(encoding="utf-8"))
        status["x1_context"] = {"status": "ran", "file": path.name, "not_for_reporting": bool(args.allow_draft),
                                "n_items": x1_doc["n_items"], "n_terms": x1_doc["n_terms"]}
    except Exception as exc:  # noqa: BLE001 - report, do not hide
        status["x1_context"] = {"status": "NOT RUN", "reason": str(exc)}
    path = x2_tm.execute(args.seed, args.quick, args.out)
    status["x2_translation_memory"] = {"status": "ran", "file": path.name, "synthetic_stream_and_fake_engine": True}
    x3_path, x3_reason = x3_ocr.execute("dev", args.seed, args.quick, args.out)
    if x3_path is None:
        status["x3_ocr_real_screens"] = {"status": "NOT RUN", "reason": x3_reason}
    else:
        status["x3_ocr_real_screens"] = {"status": "ran", "file": x3_path.name, "split": "dev", "not_for_reporting": True}
    for key, how in cfg["run_separately"].items():
        done = (RESULTS / f"{key}.json").is_file()
        status[key] = {"status": "ran separately", "file": f"{key}.json", "how": how} if done else {"status": "NOT RUN", "reason": how}
    for key, reason in cfg["not_run_reasons"].items():
        status[key] = {"status": "NOT RUN", "reason": reason}

    meta = provenance()
    meta.update({"seed": args.seed, "quick": args.quick})
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "status.json").write_text(json.dumps({"meta": meta, "dataset": dataset, "experiments": status}, indent=2, ensure_ascii=False,
                                                    sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    for name, st in status.items():
        print(f"{name:28s} {st['status']}" + (f"  - {st['reason']}" if st.get("reason") else ""))
    # X1 refusing to run on draft data is a legitimate "NOT RUN", not an error; only a failed X2 is.
    return 0 if status["x2_translation_memory"]["status"] == "ran" else 1


if __name__ == "__main__":
    sys.exit(main())
