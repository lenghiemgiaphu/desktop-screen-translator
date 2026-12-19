"""Shareable domain packs (``*.cutpack.json``), the third store kind next to Database and Glossary (Qt-free).

A pack is plain data: a manifest plus entries in the usual glossary format. Nothing in a pack is ever executed, and
a pack is validated *strictly* before it is used: size, entry count, known keys only, string lengths, a SHA-256
over the entries, and a minimum app version. Lookup order is ``Glossary -> enabled Packs (user order) -> Database``;
pack entries are read-only in the UI and carry the pack id (``entry["pack"]``).

Importing a pack never touches ``glossary.json`` or ``database.json``: the file is validated, previewed (counts,
conflicts with the user's Glossary, the licence text) and only then copied into the packs folder.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import jsonsafe
from .context_detector import BUILTIN_DOMAIN_NAMES, CUSTOM_DOMAINS
from .glossary import KIND_PACK, Glossary, entry_languages, normalize_for_match

PACK_SUFFIX = ".cutpack.json"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ENTRIES = 50_000
MAX_TEXT = 300
PACK_ENTRY_KEYS = {"pinyin", "context", "src_lang", "note", "tags"}          # besides the language codes
PERSONAL_KEYS = {"app", "uses", "created", "updated", "origin", "starred", "example", "due", "interval", "ease",
                 "reps", "lapses", "note", "pack"}                           # stripped by "Export my Glossary as a pack"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.\-]{1,47}$")
_VERSION_RE = re.compile(r"^\d+(?:\.\d+){0,3}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class PackError(ValueError):
    """The pack is unusable; the message is shown to the user as it is (never contains file contents)."""


@dataclass
class Manifest:
    id: str
    name: str
    version: str = "1"
    domain: str = "general"
    source_lang: str = ""
    target_langs: List[str] = field(default_factory=list)
    author: str = ""
    license: str = ""
    description: str = ""
    entries_sha256: str = ""
    min_app_version: str = "3.1.0"
    reviewed: bool = False

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "name", "version", "domain", "source_lang", "target_langs", "author",
                                               "license", "description", "entries_sha256", "min_app_version", "reviewed")}


@dataclass
class Pack:
    manifest: Manifest
    entries: Dict[str, dict]
    path: Optional[Path] = None


def entries_checksum(entries: Dict[str, dict]) -> str:
    canonical = json.dumps(entries, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _version_tuple(text: str) -> Tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text or "0")[:4]) or (0,)


def _clean(value, limit: int = MAX_TEXT) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value)).strip()[:limit]


def _check_entry(entry_id: str, entry) -> Optional[dict]:
    if not isinstance(entry, dict):
        return None
    out: dict = {}
    languages = entry_languages(entry)
    for lang, text in languages.items():
        out[lang] = _clean(text)
    if len([v for v in out.values() if v]) < 2:
        return None                                   # an entry needs at least a source and a translation
    for key in PACK_ENTRY_KEYS:
        if key not in entry:
            continue
        value = entry[key]
        if key == "context":
            if isinstance(value, str):
                out[key] = _clean(value, 24)
            elif isinstance(value, list):
                out[key] = [_clean(v, 24) for v in value[:8] if isinstance(v, str)]
        elif key == "tags":
            if isinstance(value, list):
                out[key] = [_clean(v, 24) for v in value[:12] if isinstance(v, str)]
        elif isinstance(value, str):
            out[key] = _clean(value)
    return out


def parse_pack(raw: bytes, *, app_version: str = "3.1.0", path: Optional[Path] = None) -> Pack:
    """Validate ``raw`` (the bytes of a ``.cutpack.json``) and return the cleaned :class:`Pack`."""
    if len(raw) > MAX_FILE_BYTES:
        raise PackError("The pack is larger than 5 MB.")
    try:
        data = jsonsafe.loads(raw.decode("utf-8-sig"))
    except ValueError:                       # UnicodeDecodeError, JSONDecodeError, jsonsafe's "nested too deeply"
        raise PackError("The file is not valid JSON.") from None
    if not isinstance(data, dict) or not isinstance(data.get("manifest"), dict) or not isinstance(data.get("entries"), dict):
        raise PackError("A pack needs a 'manifest' and an 'entries' object.")
    m, entries_raw = data["manifest"], data["entries"]
    if len(entries_raw) > MAX_ENTRIES:
        raise PackError(f"The pack has more than {MAX_ENTRIES} entries.")
    pack_id = str(m.get("id", ""))
    if not _ID_RE.match(pack_id):
        raise PackError("The pack id must be 2-48 characters: lower-case letters, digits, '.', '_' or '-'.")
    domain = str(m.get("domain", "general")).strip().lower()
    if domain not in BUILTIN_DOMAIN_NAMES and domain not in CUSTOM_DOMAINS:
        raise PackError(f"Unknown domain '{_clean(domain, 24)}'.")
    version = str(m.get("version", "1"))
    if not _VERSION_RE.match(version):
        raise PackError("The pack version must look like 1 or 1.2.3.")
    min_version = str(m.get("min_app_version", "3.1.0"))
    if not _VERSION_RE.match(min_version):
        raise PackError("min_app_version is not a version number.")
    if _version_tuple(min_version) > _version_tuple(app_version):
        raise PackError(f"This pack needs app version {min_version} or newer.")
    targets = [str(t) for t in m.get("target_langs", []) if isinstance(t, str)][:12] if isinstance(m.get("target_langs", []), list) else []
    manifest = Manifest(
        id=pack_id, name=_clean(m.get("name", pack_id), 60) or pack_id, version=version, domain=domain,
        source_lang=_clean(m.get("source_lang", ""), 8), target_langs=[_clean(t, 8) for t in targets],
        author=_clean(m.get("author", ""), 60), license=_clean(m.get("license", ""), 200),
        description=_clean(m.get("description", ""), 300), entries_sha256=str(m.get("entries_sha256", "")).lower(),
        min_app_version=min_version, reviewed=bool(m.get("reviewed", False)) is True)
    if not _SHA_RE.match(manifest.entries_sha256):
        raise PackError("The manifest has no valid entries_sha256.")
    if entries_checksum(entries_raw) != manifest.entries_sha256:
        raise PackError("The checksum does not match: the pack was changed or is damaged.")
    seen_ids = set()
    entries: Dict[str, dict] = {}
    for entry_id, entry in entries_raw.items():
        key = _clean(entry_id, 40)
        if not key or key in seen_ids:
            raise PackError("The pack has an empty or duplicate entry id.")
        seen_ids.add(key)
        cleaned = _check_entry(key, entry)
        if cleaned is None:
            raise PackError(f"Entry {key} is malformed.")
        cleaned["pack"] = manifest.id
        entries[key] = cleaned
    return Pack(manifest, entries, path)


def build_pack(manifest: Manifest, entries: Dict[str, dict]) -> bytes:
    """Serialise ``entries`` with a correct checksum (used by "Export my Glossary as a pack" and by tests)."""
    manifest.entries_sha256 = entries_checksum(entries)
    doc = {"manifest": manifest.to_dict(), "entries": entries}
    return json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=False).encode("utf-8")


def export_glossary_as_pack(glossary: Glossary, manifest: Manifest, *, domain: Optional[str] = None,
                            tag: Optional[str] = None, keep_notes: bool = False) -> bytes:
    """Entries of the user's Glossary as a pack. Personal fields are STRIPPED (application, usage counter, study
    state, examples, dates, stars) and notes only travel when ``keep_notes`` is ticked."""
    entries: Dict[str, dict] = {}
    for n, (_eid, entry) in enumerate(glossary.list_entries(), start=1):
        if domain and domain not in _contexts(entry):
            continue
        if tag and tag not in (entry.get("tags") or []):
            continue
        slim = {k: v for k, v in entry.items() if k not in PERSONAL_KEYS or (k == "note" and keep_notes)}
        slim = {k: v for k, v in slim.items() if k in PACK_ENTRY_KEYS or k in entry_languages(entry)}
        if keep_notes and entry.get("note"):
            slim["note"] = entry["note"]
        cleaned = _check_entry(f"P_{n:04d}", slim)
        if cleaned is not None:
            entries[f"P_{n:04d}"] = cleaned
    return build_pack(manifest, entries)


def _contexts(entry: dict) -> List[str]:
    ctx = entry.get("context")
    return [ctx] if isinstance(ctx, str) else [c for c in (ctx or []) if isinstance(c, str)]


# ------------------------------------------------------------------------------------- preview
@dataclass
class ImportPreview:
    manifest: Manifest
    entries: int
    conflicts: List[Tuple[str, str, str]]      # (source term, your translation, the pack's translation)
    replaces_version: Optional[str]            # version already installed under this id, if any
    license: str
    reviewed: bool


def preview_import(pack: Pack, user_glossary: Optional[Glossary], installed: Optional[Pack], target_lang: str = "vi",
                   limit: int = 50) -> ImportPreview:
    """Counts and conflicts with the user's Glossary: same source text, different translation."""
    conflicts: List[Tuple[str, str, str]] = []
    if user_glossary is not None:
        mine: Dict[Tuple[str, str], str] = {}
        for _eid, entry in user_glossary.list_entries():
            langs = entry_languages(entry)
            for lang, text in langs.items():
                if target_lang in langs and lang != target_lang:
                    mine[(normalize_for_match(text), target_lang)] = langs[target_lang]
        for entry in pack.entries.values():
            langs = entry_languages(entry)
            if target_lang not in langs:
                continue
            for lang, text in langs.items():
                if lang == target_lang:
                    continue
                theirs = langs[target_lang]
                ours = mine.get((normalize_for_match(text), target_lang))
                if ours is not None and ours.strip().casefold() != theirs.strip().casefold():
                    conflicts.append((text, ours, theirs))
        conflicts = conflicts[:limit]
    return ImportPreview(pack.manifest, len(pack.entries), conflicts,
                         installed.manifest.version if installed else None, pack.manifest.license, pack.manifest.reviewed)


# --------------------------------------------------------------------------------------- store
class PackStore:
    """The packs folder: validated packs on disk, enabled / ordered by the ``pack_order`` setting."""

    def __init__(self, directory: Path, app_version: str = "3.1.0"):
        self.dir = Path(directory)
        self.app_version = app_version

    def _path(self, pack_id: str) -> Path:
        return self.dir / f"{pack_id}{PACK_SUFFIX}"

    def installed(self) -> Dict[str, Pack]:
        out: Dict[str, Pack] = {}
        if not self.dir.is_dir():
            return out
        for file in sorted(self.dir.glob("*" + PACK_SUFFIX)):
            try:
                pack = parse_pack(file.read_bytes(), app_version=self.app_version, path=file)
            except (OSError, PackError):
                continue                                  # a damaged / foreign file is ignored, never deleted
            out[pack.manifest.id] = pack
        return out

    def commit(self, raw: bytes) -> Pack:
        """Re-validate ``raw`` and install it atomically (an update replaces the older version of the same id)."""
        pack = parse_pack(raw, app_version=self.app_version)
        self.dir.mkdir(parents=True, exist_ok=True)
        target = self._path(pack.manifest.id)
        fd, tmp = tempfile.mkstemp(prefix=".pack-", suffix=".tmp", dir=str(self.dir))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        pack.path = target
        return pack

    def remove(self, pack_id: str) -> bool:
        path = self._path(pack_id) if _ID_RE.match(pack_id or "") else None
        if path is None or not path.exists():
            return False
        path.unlink()
        return True

    def stores(self, order: Sequence[str]) -> List[Glossary]:
        """Read-only :class:`Glossary` objects of the ENABLED packs, in the user's order (lookup order)."""
        packs = self.installed()
        stores: List[Glossary] = []
        for pack_id in order:
            pack = packs.get(pack_id)
            if pack is not None:
                store = Glossary(data=pack.entries, kind=KIND_PACK)
                store.pack_id, store.pack_name = pack.manifest.id, pack.manifest.name
                stores.append(store)
        return stores
