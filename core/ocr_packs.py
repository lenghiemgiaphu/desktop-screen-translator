"""Find Tesseract language packs that cannot be loaded.

Tesseract lists every ``*.traineddata`` file as an installed language and skips a damaged one with a message that nobody
sees: the text of that language is then misread without a word of explanation.
"""
from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import List, Optional, Sequence

MAX_PARTS = 64                     # Tesseract 5 packs have 24 parts


def pack_folder(command: str) -> Optional[Path]:
    """Where this Tesseract program looks for its packs, or ``None`` when that is unknown (system packages)."""
    for folder in (os.environ.get("TESSDATA_PREFIX"), Path(command).parent / "tessdata" if command else None):
        if folder and Path(folder).is_dir():
            return Path(folder)
    return None


def is_damaged(path: Path) -> bool:
    """True only when the file cannot be a language pack. It starts with the number of its parts and, for each part, the
    position in the file (-1 = the part does not exist). A pack that was cut off or saved as text breaks these rules."""
    try:
        size = path.stat().st_size
        with path.open("rb") as file:
            head = file.read(4 + 8 * MAX_PARTS)
    except OSError:
        return False                                      # missing or locked: not for us to judge
    if len(head) < 4:
        return True
    count = struct.unpack_from("<i", head)[0]
    if not 0 < count <= MAX_PARTS or len(head) < 4 + 8 * count:
        return True
    positions = [p for p in struct.unpack_from(f"<{count}q", head, 4) if p != -1]
    return not positions or positions != sorted(positions) or positions[0] < 4 + 8 * count or positions[-1] > size


def damaged_packs(command: str, languages: Sequence[str]) -> List[str]:
    folder = pack_folder(command)
    return [lang for lang in languages if is_damaged(folder / f"{lang}.traineddata")] if folder else []
