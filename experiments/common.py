"""Shared plumbing for the experiments: provenance stamp, result writing, hashing. No personal data is recorded
(no host name, user name or absolute paths)."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=str(ROOT), capture_output=True,
                             text=True, timeout=10)
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT), capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return out.stdout.strip() + ("+dirty" if dirty.stdout.strip() else "")
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def _module_version(name: str) -> str:
    try:
        mod = __import__(name)
        return str(getattr(mod, "__version__", "installed"))
    except Exception:  # noqa: BLE001
        return "not installed"


def provenance(extra_inputs: Optional[Dict[str, Path]] = None) -> Dict[str, object]:
    sys.path.insert(0, str(ROOT))
    import config
    inputs = {name: sha256_file(p) for name, p in (extra_inputs or {}).items() if Path(p).exists()}
    return {
        "app_version": config.APP_VERSION, "commit": git_commit(),
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python": platform.python_version(), "platform": platform.platform(terse=True),
        "machine": platform.machine(), "cpu_count": os.cpu_count(),
        "libraries": {m: _module_version(m) for m in ("rapidfuzz", "numpy", "PIL", "pytesseract")},
        "input_sha256": inputs,
    }


def write_result(name: str, meta: Dict[str, object], payload: Dict[str, object],
                 tables: Optional[Dict[str, Sequence[Dict[str, object]]]] = None,
                 banner: str = "", out_dir: Optional[Path] = None) -> Path:
    """results/<name>.json (+ results/<name>_<table>.csv). ``banner`` (e.g. NOT FOR REPORTING) is written into
    the JSON and as the first line of every CSV so a draft result can never be mistaken for a final one."""
    out = Path(out_dir or RESULTS)
    out.mkdir(parents=True, exist_ok=True)
    doc = {"experiment": name, "banner": banner, "not_for_reporting": bool(banner), "meta": meta, **payload}
    path = out / f"{name}.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    for table_name, rows in (tables or {}).items():
        rows = list(rows)
        if not rows:
            continue
        fields: List[str] = list(rows[0].keys())
        with (out / f"{name}_{table_name}.csv").open("w", encoding="utf-8", newline="") as fh:
            if banner:
                fh.write(f"# {banner}\n")
            w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return path
