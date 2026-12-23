"""Used by .github/workflows/release.yml: check the tag and write the short notes of the GitHub release.

The notes are the summary of the CHANGELOG.md section (the text before its first "###") and a link to the full list.

    python scripts/release_notes.py v4.1.0 --out release_notes.md     # exit 1 when the tag is not "v" + config.APP_VERSION
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import APP_VERSION  # noqa: E402
from core.updates import DEFAULT_REPO, notes_for_version  # noqa: E402

FOOTER = """
---
**Download:** `ContextualUITranslator.exe` for Windows 10 / 11. Install Tesseract OCR separately. The file is **not signed**, so Windows may warn; check it against `SHA256SUMS.txt`.

Source: MIT. The `.exe` bundles PyQt5 and is GPL-3.0-or-later; its source is this tag. [Full changelog]({url})
"""


def release_notes(tag: str, changelog: str, version: str = APP_VERSION) -> str:
    """Notes for ``tag``; raises ``ValueError`` when the tag and the code disagree or the changelog has no such section."""
    if tag != f"v{version}":
        raise ValueError(f"tag {tag} does not match the app version {version}")
    section = notes_for_version(changelog, version)
    if not section:
        raise ValueError(f"CHANGELOG.md has no section for {version}")
    body = section.partition("\n")[2].strip()                            # the page title already shows the version
    summary = body.partition("### ")[0].strip() or body
    return summary + "\n" + FOOTER.format(url=f"https://github.com/{DEFAULT_REPO}/blob/{tag}/CHANGELOG.md")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check a release tag and write its notes")
    parser.add_argument("tag")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        notes = release_notes(args.tag, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    args.out.write_text(notes, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
