#!/usr/bin/env python3
"""Report the on-disk size of installed packages (and their dependencies' metadata) to justify every dependency.

    python scripts/dependency_sizes.py                     # the app's required + optional packages
    python scripts/dependency_sizes.py keyring genanki     # selected distributions

Sizes are the installed files of each distribution (wheel contents), not the compressed exe growth: build the exe
with and without the package (``build.spec`` excludes) and compare ``dist/`` to get the real installer impact.
"""
from __future__ import annotations

import sys
from importlib import metadata

DEFAULT = ["PyQt5", "PyQt5-Qt5", "pytesseract", "Pillow", "numpy", "deep-translator", "keyboard", "rapidfuzz",
           "thefuzz", "pypinyin", "keyring", "argostranslate", "ctranslate2", "rapidocr-onnxruntime", "onnxruntime",
           "winrt-runtime", "genanki", "openpyxl", "uiautomation"]


def dist_size(name: str):
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return None
    total = 0
    for f in dist.files or []:
        try:
            total += f.locate().stat().st_size
        except OSError:
            pass
    return total


def main(argv) -> int:
    names = argv or DEFAULT
    print(f"{'package':<26}{'version':<12}{'size':>12}")
    for name in names:
        size = dist_size(name)
        if size is None:
            print(f"{name:<26}{'-':<12}{'not installed':>12}")
        else:
            print(f"{name:<26}{metadata.version(name):<12}{size / 1024 / 1024:>9.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
