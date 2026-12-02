"""Create the source release zip.

Usage::

    python scripts/make_release_zip.py [--out dist/contextual-ui-translator-v2.2.0.zip]

Why a script: zips made by Windows "Send to > Compressed folder" or PowerShell's
``Compress-Archive`` (Windows PowerShell 5.1) store paths with backslashes, which
Linux/macOS ``unzip`` extracts as files literally named ``core\\telemetry.py``. This
script always writes forward slashes, a single top-level folder, and leaves out
everything that must never ship (user data, logs, caches, build output, secrets).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path
from typing import Iterator, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".venv", "venv", "env",
                "dist", "build", ".idea", ".vscode", "vendor"}
EXCLUDE_NAMES = {"config.json", "history.json", "glossary.json", "session.lock", ".DS_Store", "Thumbs.db", "capture.png"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".tmp", ".bak1", ".bak2", ".bak3"}
EXCLUDE_PREFIXES = ("app.log", ".env")


def iter_files(root: Path = ROOT) -> Iterator[Path]:
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if not path.is_file() or any(part in EXCLUDE_DIRS for part in rel.parts[:-1]):
            continue
        name = path.name
        if name in EXCLUDE_NAMES or path.suffix in EXCLUDE_SUFFIXES or name.startswith(EXCLUDE_PREFIXES):
            continue
        yield path


def build_zip(out: Path, root: Path = ROOT, top: str = "contextual-ui-translator") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in iter_files(root):
            arcname = f"{top}/{path.relative_to(root).as_posix()}"      # forward slashes, always
            zf.write(path, arcname)
    return out


def verify_zip(path: Path) -> List[str]:
    """Return a list of problems (empty = the archive is clean)."""
    problems = []
    with zipfile.ZipFile(path) as zf:
        for info in zf.infolist():
            raw_name = info.orig_filename
            if "\\" in raw_name:
                problems.append(f"backslash in path: {raw_name}")
            norm_name = raw_name.replace("\\", "/")
            if norm_name.startswith("/") or ".." in norm_name.split("/"):
                problems.append(f"unsafe path: {raw_name}")
            base = norm_name.rsplit("/", 1)[-1]
            if base in EXCLUDE_NAMES or base.endswith(tuple(EXCLUDE_SUFFIXES)) or "__pycache__" in norm_name:
                problems.append(f"must not ship: {raw_name}")
    return problems


def main() -> int:
    from config import APP_VERSION

    parser = argparse.ArgumentParser(description="Build the clean source release zip")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / f"contextual-ui-translator-v{APP_VERSION}.zip")
    args = parser.parse_args()
    out = build_zip(args.out)
    problems = verify_zip(out)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    Path(str(out) + ".sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    print(f"Wrote {out}\nSHA-256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
