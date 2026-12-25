"""Rows for the Glossary / Database manager table (Qt-free, so it can be unit-tested).

The window only renders these rows; everything that decides *what* is shown - which language
pair a row uses, search across all languages, context / pair filters - lives here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .context_detector import DOMAIN_LABELS, GLOBAL_CONTEXT
from .glossary import UNDETERMINED, entry_languages, entry_pair, entry_pinyin, parse_contexts
from .text_search import matches

VIEW_AUTO = "auto"
DEFAULT_PREFER_TARGET = "vi"        # the bundled database is en / zh / vi: show en -> vi by default


def chip_text(code: str) -> str:
    """The small language chip next to a text: ``ZH``, ``EN`` ... and ``?`` for undetermined."""
    return "?" if not code or code == UNDETERMINED else code.upper()


def context_label(raw) -> str:
    contexts = parse_contexts(raw)
    if not contexts:
        return "Global"
    return ", ".join(DOMAIN_LABELS.get(c, c.title()) for c in sorted(contexts))


@dataclass(frozen=True)
class ViewRow:
    entry_id: str
    src_lang: str
    src_text: str
    tgt_lang: str
    tgt_text: str
    pinyin: str
    context: str          # display label
    context_key: str      # "global" or the first domain, for filtering
    created: str          # YYYY-MM-DD or ""
    uses: Optional[int]
    starred: bool
    languages: Tuple[str, ...]
    haystack: str         # text of every language + pinyin + id, for the search box

    @property
    def pair(self) -> str:
        return f"{chip_text(self.src_lang)} \u2192 {chip_text(self.tgt_lang)}" if self.tgt_lang else chip_text(self.src_lang)


def pair_key(src: str, tgt: str) -> str:
    return f"{src}>{tgt}"


def available_pairs(entries: Iterable[Tuple[str, dict]]) -> List[Tuple[str, str, int]]:
    """Every ordered language pair that occurs in some entry, as ``(src, tgt, entries)``."""
    counts: Dict[Tuple[str, str], int] = {}
    for _eid, entry in entries:
        langs = list(entry_languages(entry))
        for src in langs:
            for tgt in langs:
                if src != tgt:
                    counts[(src, tgt)] = counts.get((src, tgt), 0) + 1
    return sorted(((s, t, n) for (s, t), n in counts.items()), key=lambda p: (-p[2], p[0], p[1]))


def _row(entry_id: str, entry: dict, src: str, tgt: str) -> ViewRow:
    langs = entry_languages(entry)
    contexts = parse_contexts(entry.get("context"))
    raw_created = entry.get("created")
    created = raw_created if isinstance(raw_created, str) else ""
    uses = entry.get("uses")
    hay = " ".join([entry_id, *langs.values(), entry_pinyin(entry), str(entry.get("note", ""))])
    return ViewRow(
        entry_id=entry_id, src_lang=src, src_text=langs.get(src, ""), tgt_lang=tgt, tgt_text=langs.get(tgt, ""),
        pinyin=entry_pinyin(entry), context=context_label(entry.get("context")),
        context_key=sorted(contexts)[0] if contexts else GLOBAL_CONTEXT, created=created[:10],
        uses=uses if isinstance(uses, int) and not isinstance(uses, bool) else None,
        starred=entry.get("starred") is True, languages=tuple(langs), haystack=hay)


def build_rows(entries: Sequence[Tuple[str, dict]], view: str = VIEW_AUTO,
               prefer_target: str = DEFAULT_PREFER_TARGET, search: str = "", context_filter: str = "",
               ) -> List[ViewRow]:
    """Rows for the table.

    ``view`` is ``"auto"`` (one row per entry, its own pair from :func:`entry_pair`) or
    ``"src>tgt"`` (only entries that have both languages, shown in that direction).
    ``search`` (see :func:`core.text_search.matches`) looks in every language, the pinyin, the id and the note; ``context_filter`` is
    ``""`` (all), ``"global"`` or a domain.
    """
    rows: List[ViewRow] = []
    for entry_id, entry in entries:
        if not isinstance(entry, dict):
            continue
        langs = entry_languages(entry)
        if not langs:
            continue
        if view == VIEW_AUTO or ">" not in view:
            src, _s, tgt, _t = entry_pair(entry, prefer_target=prefer_target)
        else:
            src, tgt = view.split(">", 1)
            if src not in langs or tgt not in langs:
                continue
        row = _row(entry_id, entry, src, tgt)
        if context_filter:
            contexts = parse_contexts(entry.get("context"))
            if context_filter == GLOBAL_CONTEXT:
                if contexts:
                    continue
            elif context_filter not in contexts:
                continue
        if search and not matches(search, row.haystack):
            continue
        rows.append(row)
    return rows
