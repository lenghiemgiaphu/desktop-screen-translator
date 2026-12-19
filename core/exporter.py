"""Qt-free exporters and importer for the glossary and translation history.

This module is plain Python (no PyQt5) so it can be unit-tested headlessly.

* :func:`export_anki_csv` -- Anki / Quizlet CSV (UTF-8 with BOM).
* :func:`export_markdown_notes` -- Markdown vocabulary sheet.
* :func:`import_glossary_file` -- merge external JSON / CSV into a :class:`Glossary`.

Both the glossary and the history can be exported directly::

    from core.exporter import export_anki_csv

    export_anki_csv(glossary, "anki.csv")   # Glossary entries
    export_anki_csv(history, "history.csv") # HistoryStore records
"""
from __future__ import annotations

import csv
import json
import logging
import re
from datetime import datetime
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Tuple, Union

from . import jsonsafe
from .context_detector import DOMAIN_LABELS, GLOBAL_CONTEXT
from .glossary import Glossary, entry_languages, entry_pairs, entry_pinyin, parse_contexts
from .history import HistoryStore
from .languages import LANG_MAP

log = logging.getLogger(__name__)

# ------------------------------------------------------------------ constants
ANKI_HEADER = ["Front", "Back", "Pinyin", "Context_Tag"]
_LANG_ORDER = ("en", "zh", "ja", "ko", "vi", "fr", "de", "es", "ru", "th")
_DB_CODES = frozenset(info["db"] for info in LANG_MAP.values())


# --------------------------------------------------------------------- models
@dataclass(frozen=True)
class VocabRow:
    """One exportable term/translation pair."""

    front: str
    back: str
    pinyin: str = ""
    context_tag: str = ""
    date: str = ""


@dataclass
class ImportReport:
    """Outcome of :func:`import_glossary_file`."""

    added: int = 0
    updated: int = 0
    overwritten: int = 0
    skipped: int = 0
    errors: List[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.added + self.updated + self.overwritten + self.skipped


# ------------------------------------------------------------- row extraction
def glossary_rows(glossary: Glossary, source_lang: str = "en",
                  target_lang: str = "vi") -> List[VocabRow]:
    """Flatten a :class:`Glossary` into exportable rows.

    ``front`` is the term in ``source_lang`` (falling back to the first
    available non-target language) and ``back`` is the ``target_lang``
    translation. Entries without a ``target_lang`` translation are skipped.
    """
    if source_lang == target_lang:
        raise ValueError("source and target language must differ")
    rows: List[VocabRow] = []
    for _entry_id, entry in glossary.entries():
        if not isinstance(entry, dict):
            continue
        translations = entry_languages(entry)
        if target_lang not in translations:
            continue
        if source_lang in translations:
            front = translations[source_lang]
        else:
            declared = entry.get("src_lang")
            if isinstance(declared, str) and declared in translations and declared != target_lang:
                front = translations[declared]              # glossary.json entry: its own source
            else:
                front = next((translations[l] for l in _LANG_ORDER
                              if l in translations and l != target_lang), "")
            if not front:
                continue
        rows.append(VocabRow(front=front, back=translations[target_lang],
                             pinyin=entry_pinyin(entry),
                             context_tag=_context_label(entry.get("context"))))
    return rows


def history_rows(history: HistoryStore) -> List[VocabRow]:
    """Flatten a :class:`HistoryStore` into exportable rows (newest first)."""
    rows: List[VocabRow] = []
    for record in history.load():
        if not isinstance(record, dict):
            continue
        date = str(record.get("time", "") or "")
        context_tag = str(record.get("context", "") or "")
        for item in record.get("items") or []:
            if not isinstance(item, dict):
                continue
            front = str(item.get("raw", "") or "").strip()
            back = str(item.get("translated", "") or "").strip()
            if not front or not back:
                continue
            pinyin = str(item.get("pinyin", "") or "")
            rows.append(VocabRow(front=front, back=back, pinyin=pinyin,
                                 context_tag=context_tag, date=date))
    return rows


# ------------------------------------------------------------------ scan results
SCAN_DATE_FORMAT = "%Y-%m-%d %H:%M"
PAIR_CSV_HEADER = ["Source_Lang", "Target_Lang", "Front", "Back", "Pinyin", "Context_Tag"]


def scan_file_name(ext: str, now: Optional[datetime] = None) -> str:
    """Default export name ``scan_YYYYMMDD_HHMM.<ext>``."""
    return f"scan_{(now or datetime.now()).strftime('%Y%m%d_%H%M')}.{ext.lstrip('.')}"


def scan_rows(results: Iterable, target_lang_name: str = "", context_label: str = "",
              now: Optional[datetime] = None) -> List[VocabRow]:
    """Rows for exactly the results shown in the popup: successful ones, in the order shown.

    ``front`` / ``back`` are the clean texts (no ellipsis / shortcut), the same ones Save stores.
    Pure function: no files, no Qt.
    """
    stamp = (now or datetime.now()).strftime(SCAN_DATE_FORMAT)
    rows: List[VocabRow] = []
    for result in results:
        if not getattr(result, "ok", False):
            continue
        front = (result.clean_source or result.source_text or "").strip()
        back = (result.clean_translated or result.translated or "").strip()
        if not front or not back:
            continue
        rows.append(VocabRow(front=front, back=back, pinyin=result.pinyin or "",
                             context_tag=context_label, date=stamp))
    return rows


def scan_records(results: Iterable, target_lang_name: str = "", context_label: str = "",
                 now: Optional[datetime] = None) -> List[dict]:
    """Full-field records (JSON export) for the successful results, in the order shown."""
    stamp = (now or datetime.now()).strftime(SCAN_DATE_FORMAT)
    records: List[dict] = []
    for result in results:
        if not getattr(result, "ok", False):
            continue
        records.append({
            "source_text": result.source_text, "translated": result.translated,
            "clean_source": result.clean_source, "clean_translated": result.clean_translated,
            "pinyin": result.pinyin or "", "source": result.source.value if hasattr(result.source, "value") else str(result.source),
            "score": result.score, "context": context_label, "target_lang": target_lang_name,
            "date": stamp})
    return records


def export_scan_json(records: List[dict], path) -> Path:
    path = Path(path)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def rows_to_tsv(rows: Iterable[VocabRow]) -> str:
    """Tab-separated table (header + rows) for the clipboard; cells are formula-safe and flat."""
    def cell(value: str) -> str:
        return csv_safe(" ".join(str(value).split()))
    lines = ["\t".join(ANKI_HEADER)]
    for row in rows:
        lines.append("\t".join(cell(c) for c in (row.front, row.back, row.pinyin, row.context_tag)))
    return "\n".join(lines)


# --------------------------------------------------------------- glossary pairs
def glossary_pairs(glossary: Glossary) -> List[Tuple[str, str, int]]:
    """``(source_lang, target_lang, entries)`` for every pair that exists, most entries first."""
    pairs = [(src, tgt, n) for (src, tgt), n in glossary.pairs().items()]
    return sorted(pairs, key=lambda p: (-p[2], p[0], p[1]))


def export_glossary_csv(glossary: Glossary, path, pair: Optional[Tuple[str, str]] = None) -> Path:
    """Export the user's Glossary: one ``(src, tgt)`` pair as an Anki CSV, or ``pair=None`` for
    ALL pairs in one file with ``Source_Lang`` / ``Target_Lang`` columns (the importer reads both)."""
    path = Path(path)
    if pair is not None:                       # exactly this direction, no fallback to other pairs
        rows = [VocabRow(front=src_text, back=tgt_text, pinyin=entry_pinyin(entry),
                         context_tag=_context_label(entry.get("context")))
                for _entry_id, entry in glossary.entries()
                for src, src_text, tgt, tgt_text in entry_pairs(entry) if (src, tgt) == tuple(pair)]
        return export_anki_csv(rows, path)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(PAIR_CSV_HEADER)
        for _entry_id, entry in glossary.entries():
            for row in _entry_to_rows(entry):
                writer.writerow([csv_safe(c) for c in (
                    row.source_lang, row.target_lang, row.front, row.back, row.pinyin,
                    _context_label(row.context))])
    return path


def _context_label(raw) -> str:
    """Human readable context tag, e.g. ``Browser`` or ``Browser, IDE``;
    ``General`` for global/missing contexts."""
    contexts = parse_contexts(raw)
    if not contexts:
        return "General"
    return ", ".join(DOMAIN_LABELS.get(c, c.title()) for c in sorted(contexts))


def _coerce_rows(source, source_lang: str, target_lang: str) -> List[VocabRow]:
    """Accept a Glossary, a HistoryStore, or an iterable of VocabRow."""
    if isinstance(source, Glossary):
        return glossary_rows(source, source_lang, target_lang)
    if isinstance(source, HistoryStore):
        return history_rows(source)
    return list(source)


# ------------------------------------------------------------------- sanitizers
# Spreadsheet apps treat a cell that starts with one of these as a formula. The text
# we export comes from OCR (any web page can show ``=HYPERLINK(...)`` on screen) or
# from imported files, so it is untrusted (OWASP "CSV injection").
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"^[+-]?[\d\s().,+-]+$")      # keeps "+84 912 345 678" and "-5" readable


def csv_safe(value: str) -> str:
    """Neutralise spreadsheet formulas by prefixing a single quote (text stays readable)."""
    value = "" if value is None else str(value)
    if value[:1] in _FORMULA_PREFIXES and not _PLAIN_NUMBER.match(value):
        return "'" + value
    return value


# ------------------------------------------------------------------- exports
def export_anki_csv(source: Union[Glossary, HistoryStore, Iterable[VocabRow]],
                    path, source_lang: str = "en",
                    target_lang: str = "vi") -> Path:
    """Write an Anki / Quizlet CSV (UTF-8 with BOM) with columns
    ``Front,Back,Pinyin,Context_Tag``.

    ``source`` may be a :class:`Glossary`, a :class:`HistoryStore`, or an
    iterable of :class:`VocabRow`. Returns the written path.
    """
    path = Path(path)
    rows = _coerce_rows(source, source_lang, target_lang)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(ANKI_HEADER)
        for row in rows:
            writer.writerow([csv_safe(c) for c in (row.front, row.back, row.pinyin, row.context_tag)])
    return path


def export_markdown_notes(source: Union[Glossary, HistoryStore, Iterable[VocabRow]],
                          path, title: str = "Vocabulary sheet",
                          group_by: str = "auto", source_lang: str = "en",
                          target_lang: str = "vi") -> Path:
    """Write a Markdown vocabulary sheet.

    Rows are grouped by context/domain (glossary) or capture date (history)
    and rendered as ``| Term | Translation | Pinyin | Context |`` tables.
    ``group_by`` may be ``"auto"`` (default), ``"context"``, or ``"date"``.
    """
    path = Path(path)
    rows = _coerce_rows(source, source_lang, target_lang)
    lines: List[str] = [f"# {_md(title)}", ""]
    for label, group in _group_rows(rows, group_by):
        lines.append(f"## {_md(label)}")
        lines.append("")
        lines.append("| Term | Translation | Pinyin | Context |")
        lines.append("| --- | --- | --- | --- |")
        for row in group:
            lines.append(f"| {_md(row.front)} | {_md(row.back)} | "
                         f"{_md(row.pinyin)} | {_md(row.context_tag)} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _group_rows(rows: List[VocabRow], group_by: str) -> List[Tuple[str, List[VocabRow]]]:
    if group_by == "auto":
        group_by = "date" if any(r.date for r in rows) else "context"
    if group_by == "date":
        key = lambda r: r.date or "(no date)"
    else:
        key = lambda r: r.context_tag or "General"
    groups: "OrderedDict[str, List[VocabRow]]" = OrderedDict()
    for row in rows:
        groups.setdefault(key(row), []).append(row)
    return list(groups.items())


_MD_SPECIAL = re.compile(r"([\\|<>`\[\]])")


def _md(text: str) -> str:
    """Make a string safe for a Markdown table cell or heading.

    Escapes the characters that could break the table (``|``), inject raw HTML
    (``<`` ``>``) or create links / code spans (``[`` ``]`` backtick).
    """
    flat = " ".join((text or "").split())
    return _MD_SPECIAL.sub(r"\\\1", flat)


# ------------------------------------------------------------------- imports
def import_glossary_file(glossary: Glossary, path,
                         overwrite: bool = False) -> ImportReport:
    """Validate and merge an external JSON or CSV glossary file.

    The file may be:

    * a ``.json`` file that is either a list of row objects
      (``front``/``back``/``source_lang``/``target_lang``/``pinyin``/
      ``context``) or a ``database.json``-style object
      (``entry_id`` -> entry); or
    * a ``.csv`` file with a ``Front,Back,Pinyin,Context_Tag`` header
      (plus optional ``Source_Lang``/``Target_Lang`` columns).

    Valid existing translations are never replaced unless ``overwrite`` is
    True. Invalid rows are collected in the report instead of aborting the
    import. Returns an :class:`ImportReport`.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"glossary file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        rows = _parse_json(path)
    elif suffix == ".csv":
        rows = _parse_csv(path)
    else:
        raise ValueError(f"unsupported glossary file type: {suffix!r} (use .json or .csv)")

    report = ImportReport()
    for index, row in enumerate(rows, 1):
        try:
            action = _merge_row(glossary, row, overwrite)
        except ValueError as exc:
            report.errors.append(f"row {index}: {exc}")
            continue
        if action == "added":
            report.added += 1
        elif action == "updated":
            report.updated += 1
        elif action == "overwritten":
            report.overwritten += 1
        else:
            report.skipped += 1
    return report


@dataclass
class _ImportRow:
    front: str
    back: str
    source_lang: str = "en"
    target_lang: str = "vi"
    pinyin: str = ""
    context: Union[str, List[str]] = GLOBAL_CONTEXT


def _merge_row(glossary: Glossary, row: _ImportRow, overwrite: bool) -> str:
    source_lang = _lang_code(row.source_lang)
    target_lang = _lang_code(row.target_lang)
    context = _normalize_context(row.context)
    _entry_id, action = glossary.merge_entry(
        source_text=row.front, source_lang=source_lang, target_lang=target_lang,
        translated=row.back, context=context, pinyin=row.pinyin,
        overwrite=overwrite)
    return action


def _lang_code(value: str) -> str:
    """Normalise a language to a glossary code (``"English"`` -> ``"en"``)."""
    value = (value or "").strip()
    if not value:
        return "en"
    if value in _DB_CODES:
        return value
    for name, info in LANG_MAP.items():
        if name.casefold() == value.casefold():
            return info["db"]
    return value


def _normalize_context(context) -> Union[str, List[str]]:
    if isinstance(context, (list, tuple)):
        cleaned = [str(c).strip().lower() for c in context if str(c).strip()]
        return cleaned or GLOBAL_CONTEXT
    value = str(context or "").strip().lower()
    return value or GLOBAL_CONTEXT


def _parse_json(path: Path) -> List[_ImportRow]:
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = jsonsafe.load(fh)
    rows: List[_ImportRow] = []
    if isinstance(data, dict):
        for _entry_id, entry in data.items():
            if isinstance(entry, dict):
                rows.extend(_entry_to_rows(entry))
    elif isinstance(data, list):
        for obj in data:
            if isinstance(obj, dict):
                row = _row_from_obj(obj)
                if row is not None:
                    rows.append(row)
    else:
        raise ValueError("JSON must be an object (database.json format) or an array of rows")
    return rows


def _entry_to_rows(entry: dict) -> List[_ImportRow]:
    """Convert a ``database.json``-style entry into (source -> target) rows."""
    translations = entry_languages(entry)
    if not translations:
        return []
    declared = entry.get("src_lang")
    source_lang: Optional[str]
    if isinstance(declared, str) and declared in translations:        # glossary.json entries
        source_lang = declared
    else:
        source_lang = next((l for l in _LANG_ORDER if l in translations), None)
    if source_lang is None:
        return []
    source_text = translations[source_lang]
    pinyin = entry_pinyin(entry)
    context = entry.get("context", GLOBAL_CONTEXT)
    rows: List[_ImportRow] = []
    for target_lang, target_text in translations.items():
        if target_lang == source_lang:
            continue
        rows.append(_ImportRow(front=source_text, back=target_text,
                               source_lang=source_lang, target_lang=target_lang,
                               pinyin=pinyin, context=context))
    return rows


def _parse_csv(path: Path) -> List[_ImportRow]:
    rows: List[_ImportRow] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        try:
            return _read_csv_rows(fh, rows)
        except csv.Error as exc:                       # a stray CR, a field over the 128 KB limit ...
            raise ValueError(f"invalid CSV: {exc}") from None


def _read_csv_rows(fh, rows: List[_ImportRow]) -> List[_ImportRow]:
    reader = csv.DictReader(fh)
    if not reader.fieldnames:
        return rows
    for index, obj in enumerate(reader, 1):
        row = _row_from_obj(obj)
        if row is None:
            log.warning("CSV row %d skipped: missing Front/Back", index)
        else:
            rows.append(row)
    return rows


def _row_from_obj(obj: dict) -> Optional[_ImportRow]:
    front = _first_str(obj, "front", "Front", "term", "Term", "source")
    back = _first_str(obj, "back", "Back", "translation", "Translation", "target")
    if front is None or back is None:
        return None
    source_lang = _first_str(obj, "source_lang", "Source_Lang", "sourceLang") or "en"
    target_lang = _first_str(obj, "target_lang", "Target_Lang", "targetLang") or "vi"
    pinyin = _first_str(obj, "pinyin", "Pinyin") or ""
    return _ImportRow(front=front, back=back, source_lang=source_lang,
                      target_lang=target_lang, pinyin=pinyin,
                      context=_context_from_obj(obj))


def _context_from_obj(obj: dict):
    for key in ("context", "Context_Tag", "Context"):
        if key in obj and obj[key] is not None:
            return obj[key]
    return GLOBAL_CONTEXT


def _first_str(obj: dict, *keys: str) -> Optional[str]:
    for key in keys:
        if key in obj and obj[key] is not None:
            value = str(obj[key]).strip()
            if value:
                return value
    return None
