#!/usr/bin/env python3
"""Build the Inno Setup installer and write SHA-256 checksums.

Needs ``dist/ContextualUITranslator.exe`` (``python scripts/build_exe.py``) and Inno Setup 6 (``ISCC.exe`` on PATH
or in the default install folder). On any other OS it prints what to do and exits 2.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402


def find_iscc() -> str:
    found = shutil.which("ISCC.exe") or shutil.which("iscc")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            for sub in ("Inno Setup 6", r"Programs\Inno Setup 6"):
                candidate = Path(base) / sub / "ISCC.exe"
                if candidate.exists():
                    return str(candidate)
    return ""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    exe = ROOT / "dist" / "ContextualUITranslator.exe"
    if not exe.exists():
        print("dist/ContextualUITranslator.exe is missing: run  python scripts/build_exe.py  first.")
        return 1
    iscc = find_iscc()
    if not iscc:
        print("Inno Setup 6 (ISCC.exe) was not found. Install it from https://jrsoftware.org/isinfo.php and retry.")
        return 2
    subprocess.run([iscc, f"/DAppVersion={config.APP_VERSION}", str(ROOT / "installer" / "ContextualUITranslator.iss")],
                   check=True)
    outputs = [exe] + sorted((ROOT / "dist").glob("ContextualUITranslator-Setup-*.exe"))
    lines = [f"{sha256(p)}  {p.name}" for p in outputs]
    (ROOT / "dist" / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
