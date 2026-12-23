"""Save scan results into the Glossary (Qt-free, used by the popup's Save buttons).

One place decides what is stored for a result (clean text on both sides, source language by the
rules in :mod:`core.langguess`, context from the active domain) so the per-card ``+ Save`` and
the toolbar ``Save`` can never disagree.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Tuple, Union

from .context_detector import GENERAL, GLOBAL_CONTEXT
from .glossary import Glossary, SaveOutcome
from .langguess import UNDETERMINED, detect_source_lang
from .translator import TranslationResult


@dataclass(frozen=True)
class PreparedPair:
    source_text: str
    source_lang: str          # a language code or "und"
    translated: str
    pinyin: str = ""


@dataclass
class SaveReport:
    added: int = 0
    updated: int = 0
    skipped: int = 0          # already in the Glossary (nothing written)
    failed: int = 0
    reasons: List[str] = field(default_factory=list)

    @property
    def saved(self) -> int:
        return self.added + self.updated

    @property
    def total(self) -> int:
        return self.saved + self.skipped + self.failed

    @property
    def label(self) -> str:
        """Button / status text: ``Saved 3``, ``Already saved``, ``Saved 2 - 1 failed`` ..."""
        if self.saved:
            return f"Saved {self.saved}" + (f" - {self.failed} failed" if self.failed else "")
        if self.failed:
            return f"Not saved - {self.failed} failed" if self.failed > 1 else "Not saved"
        return "Already saved" if self.skipped else "Nothing to save"

    @property
    def tooltip(self) -> str:
        return "\n".join(self.reasons)


def context_for(domain: Optional[str]) -> str:
    """The Glossary context for the active domain (``general`` -> ``global``)."""
    return GLOBAL_CONTEXT if not domain or domain == GENERAL else domain


def prepare_pair(result: TranslationResult, target_code: str) -> Union[PreparedPair, str]:
    """What to store for ``result``, or a human-readable reason why nothing can be stored."""
    if not result.ok:
        return "no translation to save"
    source, translated = result.clean_source, result.clean_translated
    if not source or not translated:
        return "no translatable text"
    if source.casefold() == translated.casefold():
        return "translation is the same as the source"
    code = detect_source_lang(source, known=result.src_lang).code
    if code == target_code:
        # Source and translation differ, so the guess "same language as the target" was wrong:
        # keep the entry, mark the language as undetermined (never drop the user's save).
        code = UNDETERMINED
    return PreparedPair(source, code, translated, result.pinyin or "")


def is_saved(glossary: Glossary, result: TranslationResult, target_code: str, domain: Optional[str]) -> bool:
    pair = prepare_pair(result, target_code)
    if isinstance(pair, str):
        return False
    context = context_for(domain)
    return glossary.contains(pair.source_lang, pair.source_text, target_code, context)


def saved_note(glossary: Glossary, result: TranslationResult, target_code: str,
               domain: Optional[str]) -> str:
    """The note already stored for ``result`` ("" when there is none)."""
    pair = prepare_pair(result, target_code)
    if isinstance(pair, str):
        return ""
    entry = glossary.find_entry(pair.source_lang, pair.source_text, target_code, context_for(domain))
    note = entry.get("note", "") if entry else ""
    return note if isinstance(note, str) else ""


def pending_count(glossary: Glossary, results: Iterable[TranslationResult], target_code: str,
                  domain: Optional[str]) -> int:
    """Number of results that Save would still store (savable and not in the Glossary yet)."""
    count = 0
    for result in results:
        pair = prepare_pair(result, target_code)
        if not isinstance(pair, str) and not glossary.contains(
                pair.source_lang, pair.source_text, target_code, context_for(domain)):
            count += 1
    return count


def save_results(glossary: Glossary, results: Sequence[TranslationResult], target_code: str,
                 domain: Optional[str], app: str = "", *, note: str = "",
                 tags: Optional[Sequence[str]] = None) -> SaveReport:
    """Store every successful result with one file write. Idempotent (re-saving reports ``skipped``).

    ``note`` / ``tags`` are attached to every stored result (see :meth:`Glossary.save_translation`).
    """
    report = SaveReport()
    rows: List[tuple] = []
    context = context_for(domain)
    for result in results:
        if not result.ok:                       # ERROR / EMPTY are never saved (and never counted)
            continue
        pair = prepare_pair(result, target_code)
        if isinstance(pair, str):
            report.failed += 1
            report.reasons.append(f"{(result.source_text or '?')[:40]}: {pair}")
            continue
        rows.append((pair.source_text, pair.source_lang, target_code, pair.translated, context,
                     pair.pinyin, app, "scan") + ((note, tags) if note or tags else ()))
    if not rows:
        return report
    try:
        outcomes = glossary.save_many(rows)
    except OSError as exc:
        report.failed += len(rows)
        report.reasons.append(str(exc))
        return report
    for row, outcome in zip(rows, outcomes):
        if isinstance(outcome, SaveOutcome):
            if outcome.action == "added":
                report.added += 1
            elif outcome.action == "skipped":
                report.skipped += 1
            else:
                report.updated += 1
        else:
            report.failed += 1
            report.reasons.append(f"{row[0][:40]}: {outcome}")
    return report
