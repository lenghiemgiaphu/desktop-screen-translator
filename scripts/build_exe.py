"""Build the standalone Windows ``.exe`` with PyInstaller.

Usage::

    python scripts/build_exe.py

A thin wrapper around ``pyinstaller build.spec --clean --noconfirm`` so the exact
flags live in one place. The binary is written to ``dist/ContextualUITranslator.exe``
together with ``dist/SHA256SUMS.txt`` (publish both on the GitHub Release so users
can verify the download).

Prerequisites
-------------
* ``pip install -r requirements-dev.txt`` (includes PyInstaller)
* Tesseract OCR: installed on the target machine, or copied into ``vendor/tesseract/``
  before building to bundle it (see ``build.spec``).
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "build.spec"
EXE_NAME = "ContextualUITranslator.exe"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(exe: Path) -> Path:
    sums = exe.parent / "SHA256SUMS.txt"
    sums.write_text(f"{sha256_of(exe)}  {exe.name}\n", encoding="utf-8")
    return sums


def main() -> int:
    if not SPEC.is_file():
        print(f"error: spec not found at {SPEC}", file=sys.stderr)
        return 1
    cmd = [sys.executable, "-m", "PyInstaller", str(SPEC), "--clean", "--noconfirm"]
    print("running:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=str(ROOT))
    exe = ROOT / "dist" / EXE_NAME
    if result.returncode == 0 and exe.is_file():
        print(f"\nBuilt: {exe}\nChecksums: {write_checksums(exe)}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
