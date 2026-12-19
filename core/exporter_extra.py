"""Extra export formats: full JSON backup (round-trips the app's own data) and an Anki package (.apkg).

``genanki`` is an optional dependency (MIT) imported lazily; without it :func:`export_apkg` raises a clear
``RuntimeError`` and everything else keeps working. Qt-free.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import tempfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from . import jsonsafe
from .glossary import entry_pair, entry_pinyin, entry_tag_list, parse_contexts
from .sync import merge_snapshots

BACKUP_FORMAT = "contextual-ui-translator/glossary"
BACKUP_VERSION = 1
Snapshot = Dict[str, dict]


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def export_full_json(snapshot: Snapshot, path, app_version: str = "") -> int:
    """Every entry with every field (languages, pinyin, context, tags, notes, study state ...)."""
    payload = {"format": BACKUP_FORMAT, "version": BACKUP_VERSION, "app_version": app_version,
               "entries": snapshot}
    _atomic_write(Path(path), json.dumps(payload, ensure_ascii=False, indent=2))
    return len(snapshot)


def load_full_json(path) -> Snapshot:
    """The entries of a full backup, or of a plain ``{id: entry}`` file. Raises ``ValueError`` on anything else."""
    try:
        data = jsonsafe.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read the backup: {type(exc).__name__}")
    if isinstance(data, dict) and data.get("format") == BACKUP_FORMAT:
        if not isinstance(data.get("version"), int) or data["version"] > BACKUP_VERSION:
            raise ValueError("this backup was made by a newer version of the app")
        data = data.get("entries")
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise ValueError("not a glossary backup")
    return data


def restore_full_json(glossary, path, mode: str = "merge") -> Tuple[int, int]:
    """``mode="merge"`` keeps what you have and adds / updates by id + updated time; ``"replace"`` swaps the
    whole glossary. Returns ``(entries added, entries updated)``. One atomic write; undoable by the caller."""
    incoming = load_full_json(path)
    current = glossary.snapshot()
    if mode == "replace":
        glossary.restore(incoming)
        return len(incoming), 0
    result = merge_snapshots(current, incoming, None)
    glossary.restore(result.merged)
    return result.added_from_remote, result.updated_from_remote


# ------------------------------------------------------------------------------------------ Anki .apkg
def _stable_id(text: str) -> int:
    return int(hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:8], 16)


def apkg_notes(entries: Iterable[Tuple[str, dict]], target: Optional[str] = None) -> List[dict]:
    """``[{id, front, back, pinyin, tags}]`` for every entry with two languages (pure; used by the exporter)."""
    notes = []
    for eid, entry in entries:
        src, src_text, tgt, tgt_text = entry_pair(entry, prefer_target=target)
        if not (src and tgt and src_text and tgt_text):
            continue
        tags = [str(t).replace(" ", "_") for t in entry_tag_list(entry)]
        tags += [c for c in sorted(parse_contexts(entry.get("context")))]
        notes.append({"id": eid, "front": src_text, "back": tgt_text, "pinyin": entry_pinyin(entry), "tags": tags})
    return notes


def export_apkg(entries: Iterable[Tuple[str, dict]], path, deck_name: str = "Contextual UI Translator",
                target: Optional[str] = None, genanki_module=None) -> int:
    """Write an Anki package (cards without audio). Returns the number of notes."""
    gk = genanki_module
    if gk is None:
        try:
            gk = importlib.import_module("genanki")
        except ImportError:
            raise RuntimeError("Anki package export needs the optional 'genanki' package (pip install genanki)")
    model = gk.Model(_stable_id("cut-model-v1"), "Contextual UI Translator",
                     fields=[{"name": "Front"}, {"name": "Back"}, {"name": "Pinyin"}],
                     templates=[{"name": "Card 1", "qfmt": "{{Front}}",
                                 "afmt": "{{FrontSide}}<hr id=answer>{{Back}}<br><small>{{Pinyin}}</small>"}])
    deck = gk.Deck(_stable_id("cut-deck:" + deck_name), deck_name)
    count = 0
    for note in apkg_notes(entries, target):
        deck.add_note(gk.Note(model=model, fields=[note["front"], note["back"], note["pinyin"]], tags=note["tags"],
                              guid=gk.guid_for(note["id"], note["front"]) if hasattr(gk, "guid_for") else None))
        count += 1
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    gk.Package(deck).write_to_file(str(path))
    return count
