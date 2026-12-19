"""Glossary power tools (pure functions over snapshots; Qt-free): duplicate finder / merger, conflict
resolver, bulk edit, find & replace, and file import with a preview and a per-row report.

Every mutating tool works on a *snapshot* (``Glossary.snapshot()``) and returns a new one, which the caller
commits with ``Glossary.restore`` - a single atomic write that can be undone with the undo stack.
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

from .context_detector import GLOBAL_CONTEXT
from .glossary import (NON_LANGUAGE_KEYS, Glossary, context_value, entry_languages, entry_pair, entry_tag_list,
                       is_language_key, parse_contexts)
from .text_utils import normalize_for_match

Snapshot = Dict[str, dict]


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ duplicates / conflicts
@dataclass
class DuplicateGroup:
    entry_ids: List[str]
    key: str                                              # normalised source text
    contexts: FrozenSet[str]
    conflicts: Dict[str, List[Tuple[str, str]]] = field(default_factory=dict)   # lang -> [(entry id, text)]

    @property
    def has_conflict(self) -> bool:
        return bool(self.conflicts)


def find_duplicates(snapshot: Snapshot) -> List[DuplicateGroup]:
    """Entries that share a source text AND a context set. Different context = NOT a duplicate (Branch / IDE
    vs Branch / Office). A group has ``conflicts`` when two members translate the same language differently."""
    groups: Dict[Tuple[str, FrozenSet[str]], List[str]] = {}
    for eid, entry in snapshot.items():
        if not isinstance(entry, dict):
            continue
        _s, src_text, _t, _tt = entry_pair(entry)
        key = normalize_for_match(src_text)
        if key:
            groups.setdefault((key, parse_contexts(entry.get("context"))), []).append(eid)
    result = []
    for (key, ctx), ids in groups.items():
        if len(ids) < 2:
            continue
        by_lang: Dict[str, List[Tuple[str, str]]] = {}
        for eid in ids:
            for lang, text in entry_languages(snapshot[eid]).items():
                by_lang.setdefault(lang, []).append((eid, text))
        conflicts = {lang: rows for lang, rows in by_lang.items()
                     if len({normalize_for_match(t) for _e, t in rows}) > 1}
        result.append(DuplicateGroup(ids, key, ctx, conflicts))
    return sorted(result, key=lambda g: (not g.has_conflict, g.key))


def merge_group(snapshot: Snapshot, keep_id: str, merge_ids: Sequence[str],
                choices: Optional[Dict[str, str]] = None) -> Snapshot:
    """Fold ``merge_ids`` into ``keep_id``. ``choices`` = ``{language: entry id whose text wins}`` for
    conflicting languages (default: the kept entry's text, or the first other entry that has the language).
    Tags are united, ``uses`` summed, starred OR-ed, the earliest ``created`` is kept, notes are joined."""
    if keep_id not in snapshot:
        raise KeyError(keep_id)
    out = copy.deepcopy(snapshot)
    keep = out[keep_id]
    others = [out[i] for i in merge_ids if i in out and i != keep_id]
    pool = [keep] + others
    for lang in {l for e in pool for l in entry_languages(e)}:
        winner_id = (choices or {}).get(lang)
        text = None
        if winner_id and winner_id in snapshot:
            text = entry_languages(snapshot[winner_id]).get(lang)
        if text is None:
            for e in pool:
                text = entry_languages(e).get(lang)
                if text:
                    break
        if text:
            keep[lang] = text
    for e in others:
        if not keep.get("pinyin") and e.get("pinyin"):
            keep["pinyin"] = e["pinyin"]
    tags: List[str] = []
    for e in pool:
        for t in entry_tag_list(e):
            if t not in tags:
                tags.append(t)
    if tags:
        keep["tags"] = tags
    notes = []
    for e in pool:
        n = str(e.get("note", "") or "").strip()
        if n and n not in notes:
            notes.append(n)
    if notes:
        keep["note"] = " | ".join(notes)
    if any(isinstance(e.get("starred"), bool) and e["starred"] for e in pool):
        keep["starred"] = True
    uses = sum(e["uses"] for e in pool if isinstance(e.get("uses"), int) and not isinstance(e.get("uses"), bool))
    if uses:
        keep["uses"] = uses
    created = [e["created"] for e in pool if isinstance(e.get("created"), str)]
    if created:
        keep["created"] = min(created)
    if "updated" in keep or any("updated" in e for e in others):
        keep["updated"] = _now()
    for i in merge_ids:
        if i != keep_id:
            out.pop(i, None)
    return out


# ------------------------------------------------------------------------- bulk edit
def apply_bulk(snapshot: Snapshot, ids: Iterable[str], *, context=None, add_tags: Sequence[str] = (),
               remove_tags: Sequence[str] = (), starred: Optional[bool] = None) -> Tuple[Snapshot, int]:
    """Set context / tags / star for the selected entries. Returns ``(new snapshot, entries changed)``."""
    out = copy.deepcopy(snapshot)
    changed = 0
    add = [t.strip() for t in add_tags if t.strip()]
    remove = {t.strip().lower() for t in remove_tags if t.strip()}
    for eid in ids:
        entry = out.get(eid)
        if not isinstance(entry, dict):
            continue
        before = copy.deepcopy(entry)
        if context is not None:
            if parse_contexts(entry.get("context")) != parse_contexts(context) or "context" not in entry:
                entry["context"] = context_value(context)
        if add or remove:
            tags = [t for t in entry_tag_list(entry) if str(t).lower() not in remove]
            for t in add:
                if t.lower() not in {str(x).lower() for x in tags}:
                    tags.append(t)
            if tags:
                entry["tags"] = tags
            else:
                entry.pop("tags", None)
        if starred is not None:
            entry["starred"] = bool(starred)
        if entry != before:
            changed += 1
            if "updated" in before or "created" in before:
                entry["updated"] = _now()
    return out, changed


# --------------------------------------------------------------------- find & replace
@dataclass(frozen=True)
class Change:
    entry_id: str
    lang: str
    old: str
    new: str


def _compile(find: str, case_sensitive: bool, whole_word: bool, use_regex: bool):
    if not find:
        raise ValueError("nothing to find")
    if len(find) > 200:
        raise ValueError("pattern too long")
    pattern = find if use_regex else re.escape(find)
    if whole_word:
        pattern = r"(?<!\w)(?:" + pattern + r")(?!\w)"
    try:
        return re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"invalid pattern: {exc}")


def find_replace(snapshot: Snapshot, find: str, replace: str, *, langs: Optional[Iterable[str]] = None,
                 ids: Optional[Iterable[str]] = None, case_sensitive: bool = False, whole_word: bool = False,
                 use_regex: bool = False) -> List[Change]:
    """The list of changes it WOULD make (preview). Replacements that would empty a field are skipped."""
    rx = _compile(find, case_sensitive, whole_word, use_regex)
    wanted_langs = set(langs) if langs else None
    wanted_ids = set(ids) if ids is not None else None
    out: List[Change] = []
    for eid, entry in snapshot.items():
        if (wanted_ids is not None and eid not in wanted_ids) or not isinstance(entry, dict):
            continue
        for lang, text in entry_languages(entry).items():
            if wanted_langs is not None and lang not in wanted_langs:
                continue
            try:
                new = rx.sub((lambda m: replace) if not use_regex else replace, text)
            except (re.error, IndexError) as exc:
                raise ValueError(f"invalid replacement: {exc}")
            if new != text and new.strip():
                out.append(Change(eid, lang, text, new.strip()))
    return out


def apply_changes(snapshot: Snapshot, changes: Iterable[Change]) -> Snapshot:
    out = copy.deepcopy(snapshot)
    touched: Set[str] = set()
    for c in changes:
        entry = out.get(c.entry_id)
        if isinstance(entry, dict) and entry.get(c.lang) == c.old:
            entry[c.lang] = c.new
            touched.add(c.entry_id)
    for eid in touched:
        if "updated" in out[eid] or "created" in out[eid]:
            out[eid]["updated"] = _now()
    return out


# ------------------------------------------------------------------------- import
MAX_IMPORT_ROWS = 20000
MAX_IMPORT_BYTES = 20 * 1024 * 1024
_FRONT = ("front", "term", "source", "source_text", "original")
_BACK = ("back", "translation", "target", "target_text")


@dataclass
class ImportRow:
    line: int
    source_lang: str
    source: str
    target_lang: str
    target: str
    pinyin: str = ""
    context: str = GLOBAL_CONTEXT
    tags: List[str] = field(default_factory=list)
    note: str = ""
    status: str = "new"                  # new | duplicate | conflict | invalid
    reason: str = ""
    existing_id: str = ""
    existing_translation: str = ""


@dataclass
class ImportReport:
    added: int = 0
    updated: int = 0
    overwritten: int = 0
    skipped: int = 0
    errors: List[str] = field(default_factory=list)


def _cell(obj: dict, keys: Sequence[str]) -> str:
    lowered = {str(k).strip().lower(): v for k, v in obj.items() if k is not None}
    for k in keys:
        v = lowered.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def _row_from_dict(obj: dict, line: int, default_pair: Tuple[str, str]) -> Optional[ImportRow]:
    front, back = _cell(obj, _FRONT), _cell(obj, _BACK)
    if not front and not back:
        return None
    tags_raw = _cell(obj, ("tags", "tag"))
    return ImportRow(line, _cell(obj, ("source_lang", "sourcelang")) or default_pair[0], front,
                     _cell(obj, ("target_lang", "targetlang")) or default_pair[1], back,
                     _cell(obj, ("pinyin",)), (_cell(obj, ("context_tag", "context")) or GLOBAL_CONTEXT).lower(),
                     [t for t in re.split(r"[\s,;]+", tags_raw) if t], _cell(obj, ("note", "notes")))


def _read_text(path: Path) -> str:
    if path.stat().st_size > MAX_IMPORT_BYTES:
        raise ValueError("file is larger than 20 MB")
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    raise ValueError("unknown text encoding")


def parse_csv_text(text: str, default_pair: Tuple[str, str]) -> List[ImportRow]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        rows = [r for r in reader if any(c.strip() for c in r)]
    except csv.Error as exc:                           # a stray CR, a field over the 128 KB limit ...
        raise ValueError(f"invalid CSV: {exc}") from None
    if not rows:
        return []
    header = [c.strip().lower() for c in rows[0]]
    has_header = any(h in _FRONT + _BACK for h in header)
    out: List[ImportRow] = []
    body = rows[1:] if has_header else rows
    for i, cells in enumerate(body, 2 if has_header else 1):
        if has_header:
            obj = {header[j]: cells[j] for j in range(min(len(header), len(cells)))}
        else:
            obj = {"front": cells[0] if cells else "", "back": cells[1] if len(cells) > 1 else "",
                   "tags": cells[2] if len(cells) > 2 else ""}
        row = _row_from_dict(obj, i, default_pair)
        if row is not None:
            out.append(row)
        if len(out) >= MAX_IMPORT_ROWS:
            break
    return out


_HTML = re.compile(r"<[^>]+>")


def parse_anki_text(text: str, default_pair: Tuple[str, str]) -> List[ImportRow]:
    """Anki "Notes in plain text" export: ``#`` directive lines, then separator-delimited fields."""
    sep = "\t"
    tags_col = None
    lines = []
    for raw in text.splitlines():
        if raw.startswith("#"):
            low = raw.lower()
            if low.startswith("#separator:"):
                name = low.split(":", 1)[1].strip()
                sep = {"tab": "\t", "comma": ",", "semicolon": ";", "space": " ", "pipe": "|"}.get(name, sep)
            elif low.startswith("#tags column:"):
                try:
                    tags_col = int(low.split(":", 1)[1].strip()) - 1
                except ValueError:
                    pass
            continue
        if raw.strip():
            lines.append(raw)
    out: List[ImportRow] = []
    for i, raw in enumerate(lines, 1):
        cells = [_HTML.sub("", c).replace("&nbsp;", " ").strip() for c in raw.split(sep)]
        if len(cells) < 2:
            continue
        tags = cells[tags_col].split() if tags_col is not None and tags_col < len(cells) else []
        out.append(ImportRow(i, default_pair[0], cells[0], default_pair[1], cells[1], tags=tags))
        if len(out) >= MAX_IMPORT_ROWS:
            break
    return out


def parse_xlsx(path: Path, default_pair: Tuple[str, str]) -> List[ImportRow]:
    try:
        from openpyxl import load_workbook          # optional dependency, lazy
    except ImportError:
        raise ValueError("reading .xlsx needs the optional 'openpyxl' package")
    if path.stat().st_size > MAX_IMPORT_BYTES:
        raise ValueError("file is larger than 20 MB")
    try:
        with path.open("rb") as fh:
            wb = load_workbook(fh, read_only=True, data_only=True)
            try:
                ws = wb.active
                if ws is None:
                    raise ValueError("not a readable .xlsx workbook (no active sheet)")
                rows = [["" if c is None else str(c) for c in r] for r in ws.iter_rows(values_only=True)]
            finally:
                wb.close()
    except ValueError:
        raise
    except Exception as exc:                  # BadZipFile, KeyError, InvalidFileException, XML errors ... of a damaged file
        raise ValueError(f"not a readable .xlsx workbook ({type(exc).__name__})") from None
    buf = io.StringIO()
    csv.writer(buf).writerows(r for r in rows[:MAX_IMPORT_ROWS + 1] if any(c.strip() for c in r))
    return parse_csv_text(buf.getvalue(), default_pair)


_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _seg_text(tuv) -> str:
    """Text of the ``<seg>`` child of a TMX ``<tuv>`` ('' when there is none)."""
    seg = tuv.find("seg")
    return "".join(seg.itertext()) if seg is not None else ""


def _context_text(value) -> str:
    """``context_value`` may return a list of keys: the import row wants one comma-separated string."""
    ctx = context_value(value)
    return ctx if isinstance(ctx, str) else ",".join(ctx)


def parse_tmx_or_tbx(text: str) -> List[ImportRow]:
    """TMX (``<tu><tuv xml:lang><seg>``) and TBX-lite (``<termEntry><langSet xml:lang><term>``)."""
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ValueError("XML with a DOCTYPE / entities is refused")
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(text) # nosec B314 - DOCTYPE/ENTITY rejected above
    except ET.ParseError as exc:
        raise ValueError(f"invalid XML: {exc}")
    def short(code: str) -> str:
        return (code or "").strip().lower().split("-")[0].split("_")[0]
    groups: List[List[Tuple[str, str]]] = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "tu":
            groups.append([(short(v.get(_XML_LANG) or v.get("lang") or ""), _seg_text(v))
                           for v in el if v.tag.split("}")[-1] == "tuv"])
        elif tag == "termEntry":
            groups.append([(short(ls.get(_XML_LANG) or ""), "".join(next((t for t in ls.iter() if t.tag.split("}")[-1] == "term"), ET.Element("x")).itertext()))
                           for ls in el if ls.tag.split("}")[-1] == "langSet"])
    out: List[ImportRow] = []
    for n, g in enumerate(groups, 1):
        g = [(l, " ".join(t.split())) for l, t in g if l and t.strip()]
        if len(g) < 2:
            continue
        (sl, st) = g[0]
        for tl, tt in g[1:]:
            out.append(ImportRow(n, sl, st, tl, tt))
        if len(out) >= MAX_IMPORT_ROWS:
            break
    return out


def parse_file(path, default_pair: Tuple[str, str] = ("en", "vi")) -> List[ImportRow]:
    """Rows of a CSV / TSV / Anki .txt / XLSX / TMX / TBX / JSON file. Raises ``ValueError`` with a clear message."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return parse_xlsx(path, default_pair)
    text = _read_text(path)
    if suffix in (".tmx", ".tbx", ".xml"):
        return parse_tmx_or_tbx(text)
    if suffix == ".json":
        from .exporter import _parse_json            # reuse the proven JSON reader (app JSON and row lists)
        return [ImportRow(i, r.source_lang, r.front, r.target_lang, r.back, r.pinyin, _context_text(r.context))
                for i, r in enumerate(_parse_json(path), 1)]
    if suffix in (".txt", ".tsv") and (text.startswith("#") or "\t" in text.split("\n", 1)[0]):
        return parse_anki_text(text, default_pair)
    return parse_csv_text(text, default_pair)


def preview(glossary: Glossary, rows: Sequence[ImportRow]) -> List[ImportRow]:
    """Classify each row against the glossary BEFORE anything is written."""
    snapshot = glossary.snapshot()
    seen: Dict[Tuple[str, str, str, FrozenSet[str]], Tuple[int, str]] = {}
    for row in rows:
        row.status, row.reason, row.existing_id, row.existing_translation = "new", "", "", ""
        if not row.source.strip() or not row.target.strip():
            row.status, row.reason = "invalid", "empty source or translation"
            continue
        if row.source_lang == row.target_lang:
            row.status, row.reason = "invalid", "source and target language are identical"
            continue
        if not is_language_key(row.source_lang) or not is_language_key(row.target_lang):
            row.status, row.reason = "invalid", "unknown language code"
            continue
        ctx = parse_contexts(row.context)
        key = (row.source_lang, normalize_for_match(row.source), row.target_lang, ctx)
        if key in seen:
            line, target = seen[key]
            if target == normalize_for_match(row.target):
                row.status, row.reason = "duplicate", f"same as line {line} of the file"
            else:
                row.status, row.reason = "conflict", f"line {line} of the file translates it differently"
            continue
        seen[key] = (row.line, normalize_for_match(row.target))
        norm = normalize_for_match(row.source)
        for eid, entry in snapshot.items():
            if not isinstance(entry, dict) or parse_contexts(entry.get("context")) != ctx:
                continue
            langs = entry_languages(entry)
            if normalize_for_match(langs.get(row.source_lang, "")) == norm and row.target_lang in langs:
                row.existing_id, row.existing_translation = str(eid), langs[row.target_lang]
                if normalize_for_match(langs[row.target_lang]) == normalize_for_match(row.target):
                    row.status, row.reason = "duplicate", "already in the glossary"
                else:
                    row.status, row.reason = "conflict", "a different translation exists"
                break
    return list(rows)


def commit(glossary: Glossary, rows: Sequence[ImportRow], overwrite_conflicts: Optional[Iterable[int]] = None) -> ImportReport:
    """Write the ``new`` rows with ONE save; ``conflict`` rows are replaced only for the lines in
    ``overwrite_conflicts``. A failing save rolls the batch back (the Glossary guarantees it)."""
    report = ImportReport()
    overwrite = set(overwrite_conflicts or ())
    fresh = [r for r in rows if r.status == "new"]
    batch = [(r.source, r.source_lang, r.target_lang, r.target, r.context, r.pinyin, "", "import") for r in fresh]
    try:
        outcomes = glossary.save_many(batch)
    except OSError as exc:
        report.errors.append(f"could not save: {exc}")
        return report
    for r, out in zip(fresh, outcomes):
        if isinstance(out, ValueError):
            report.errors.append(f"line {r.line}: {out}")
            continue
        report.added += out.action == "added"
        report.updated += out.action == "updated"
        report.skipped += out.action == "skipped"
        extra: Dict[str, object] = {}
        if r.tags:
            extra["tags"] = r.tags
        if r.note:
            extra["note"] = r.note
        if extra:
            glossary.update_entry(out.entry_id, **extra)
    for r in rows:
        if r.status == "conflict" and r.line in overwrite:
            try:
                glossary.save_translation(r.source, r.source_lang, r.target_lang, r.target, context=r.context,
                                          pinyin=r.pinyin, overwrite=True, origin="import")
                report.overwritten += 1
            except (ValueError, OSError) as exc:
                report.errors.append(f"line {r.line}: {exc}")
        elif r.status in ("duplicate", "conflict"):
            report.skipped += 1
        elif r.status == "invalid":
            report.errors.append(f"line {r.line}: {r.reason}")
    return report
