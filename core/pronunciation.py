"""Pronunciation helpers: Pinyin, Japanese Romaji, Korean romanization and the text-to-speech voice language.

Pure Python, no Qt. ``pypinyin`` (Chinese) and ``pykakasi`` (Japanese) are *optional* runtime
dependencies: when one is not installed its function returns "" instead of raising, so the app (and
the test-suite) keep working. Korean needs no dependency.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from .text_utils import guess_lang_code, has_cjk_reading_script, has_han, has_hangul, has_kana

log = logging.getLogger(__name__)

_UNSET = object()
_pypinyin = _UNSET            # the imported module, ``None`` when unavailable (resolved lazily, once)
_kakasi = _UNSET              # same, for pykakasi

# spaces that pypinyin's per-syllable output puts before closing punctuation / after opening brackets
_SPACE_BEFORE_PUNCT = re.compile(r"\s+(?=[,.;:!?)\]}\u3001\u3002\uff0c\uff01\uff1f\uff1b\uff1a\uff09\u300d\u300f\u2026])")
_SPACE_AFTER_OPEN = re.compile(r"(?<=[(\[{\uff08\u300c\u300e])\s+")


def _load_pypinyin():
    global _pypinyin
    if _pypinyin is _UNSET:
        try:
            import pypinyin as module
            _pypinyin = module
        except Exception:  # noqa: BLE001 - missing or broken optional dependency
            log.info("pypinyin is not available; Pinyin generation is disabled")
            _pypinyin = None
    return _pypinyin


def pinyin_available() -> bool:
    return _load_pypinyin() is not None


def _tidy(text: str) -> str:
    text = " ".join(text.split())
    text = _SPACE_BEFORE_PUNCT.sub("", text)
    return _SPACE_AFTER_OPEN.sub("", text).strip()


def to_pinyin(text: str) -> str:
    """Tone-marked Pinyin of ``text`` (``"nǐ hǎo"``), or ``""``.

    Returns ``""`` when the text has no Han characters, when ``pypinyin`` is missing, or
    when it fails. Non-Chinese fragments of a mixed string are kept as they are.
    """
    if not isinstance(text, str) or not has_han(text):
        return ""
    module = _load_pypinyin()
    if module is None:
        return ""
    try:
        syllables = module.pinyin(text, style=module.Style.TONE, errors="default")
    except Exception:  # noqa: BLE001 - never break a translation over a pronunciation aid
        log.debug("pypinyin failed", exc_info=True)
        return ""
    return _tidy(" ".join(item[0] for item in syllables if item and item[0]))


# ------------------------------------------------------------------ Japanese
def _load_kakasi():
    global _kakasi
    if _kakasi is _UNSET:
        try:
            import pykakasi as module
            _kakasi = module
        except Exception:  # noqa: BLE001 - missing or broken optional dependency
            log.info("pykakasi is not available; Japanese readings are disabled")
            _kakasi = None
    return _kakasi


def to_japanese_reading(text: str) -> str:
    """Space-separated Hepburn Romaji (``"nihongo no tekisuto"``), or ``""``.

    Requires Kana in the text, so Chinese is never read as Japanese. Word boundaries are pykakasi's.
    """
    if not isinstance(text, str) or not has_kana(text):
        return ""
    module = _load_kakasi()
    if module is None:
        return ""
    try:
        items = module.kakasi().convert(text)
        parts = [str(item.get("hepburn") or item.get("orig") or "").strip() for item in items]
    except Exception:  # noqa: BLE001 - never break a translation over a pronunciation aid
        log.debug("pykakasi failed", exc_info=True)
        return ""
    return _tidy(" ".join(p for p in parts if p))


# ------------------------------------------------------------------ Korean (Revised Romanization)
_HANGUL_BASE, _HANGUL_LAST = 0xAC00, 0xD7A3
_INITIALS = ("g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h")
_MEDIALS = ("a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we",
            "wi", "yu", "eu", "ui", "i")
# Finals, indexed like Unicode: pronunciation before a consonant or at the end of a word
_CODAS = ("", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t",
          "t", "ng", "t", "t", "k", "t", "p", "t")
# Finals before a vowel (liaison): (what stays in this syllable, what starts the next one)
_LIAISON = {1: ("", "g"), 2: ("", "kk"), 3: ("k", "s"), 4: ("", "n"), 5: ("n", "j"), 6: ("", "n"),
            7: ("", "d"), 8: ("", "r"), 9: ("l", "g"), 10: ("l", "m"), 11: ("l", "b"), 12: ("l", "s"),
            13: ("l", "t"), 14: ("l", "p"), 15: ("", "r"), 16: ("", "m"), 17: ("", "b"), 18: ("p", "s"),
            19: ("", "s"), 20: ("", "ss"), 22: ("", "j"), 23: ("", "ch"), 24: ("", "k"), 25: ("", "t"),
            26: ("", "p"), 27: ("", "")}
_H_FINALS = {27: "", 6: "n", 15: "l"}            # ㅎ, ㄶ, ㅀ -> the coda left once ㅎ merges forward
_ASPIRATED = {0: "k", 3: "t", 12: "ch"}          # ㄱ ㄷ ㅈ after ㅎ
_NASALIZED = {"k": "ng", "t": "n", "p": "m"}
_IEUNG, _N, _R, _M, _I = 11, 2, 5, 6, 20


def _join_syllables(final: int, initial: int, medial: int):
    """``(coda, onset)`` romanization at a syllable boundary, with the standard sound changes."""
    coda, onset = _CODAS[final], _INITIALS[initial]
    if not final:
        return coda, onset
    if initial == _IEUNG:
        if final == 7 and medial == _I:          # palatalization: 굳이 -> guji
            return "", "j"
        if final == 25 and medial == _I:         # 같이 -> gachi
            return "", "ch"
        return _LIAISON.get(final, (coda, ""))
    if final in _H_FINALS and initial in _ASPIRATED:
        return _H_FINALS[final], _ASPIRATED[initial]
    if initial == _R:
        if coda in ("n", "l"):                   # 신라 -> silla
            return "l", "l"
        if coda in ("m", "ng"):                  # 종로 -> jongno
            return coda, "n"
        if coda in ("k", "p"):                   # 독립 -> dongnip
            return _NASALIZED[coda], "n"
    if initial == _N and coda == "l":            # 설날 -> seollal
        return "l", "l"
    if initial in (_N, _M):                      # 합니다 -> hamnida
        coda = _NASALIZED.get(coda, coda)
    return coda, onset


def to_korean_romanization(text: str) -> str:
    """Revised Romanization of the Hangul in ``text`` (other characters and spacing are kept), or ``""``.

    Applies liaison, nasalization, liquid assimilation, palatalization and ㅎ aspiration inside a word.
    Dictionary-dependent exceptions (for example inserted ㄴ in compounds) are not covered.
    """
    if not isinstance(text, str) or not has_hangul(text):
        return ""
    out, onset = [], None                        # onset: decided by the previous syllable's final
    for i, ch in enumerate(text):
        code = ord(ch)
        if not _HANGUL_BASE <= code <= _HANGUL_LAST:
            out.append(ch)
            onset = None
            continue
        initial, rest = divmod(code - _HANGUL_BASE, 588)
        medial, final = divmod(rest, 28)
        start = _INITIALS[initial] if onset is None else onset
        following = ord(text[i + 1]) if i + 1 < len(text) else 0
        if _HANGUL_BASE <= following <= _HANGUL_LAST:
            next_initial, next_rest = divmod(following - _HANGUL_BASE, 588)
            coda, onset = _join_syllables(final, next_initial, next_rest // 28)
        else:
            coda, onset = _CODAS[final], None
        out.append(start + _MEDIALS[medial] + coda)
    return "".join(out).strip()


# ------------------------------------------------------------------ pair helper
def pinyin_for_pair(source: str, translated: str, existing: str = "") -> str:
    """Reading for a card: keep a curated value, otherwise generate it for the CJK side (source first).

    The name predates Japanese / Korean support; Kana -> Romaji, Hangul -> romanization, Han -> Pinyin.
    """
    if isinstance(existing, str) and existing.strip():
        return existing
    for side in (source or "", translated or ""):
        if not has_cjk_reading_script(side):
            continue
        if has_kana(side):
            return to_japanese_reading(side)
        if has_hangul(side):
            return to_korean_romanization(side)
        return to_pinyin(side) if has_han(side) else ""
    return ""


_TTS_LANG = {"zh": "zh-CN", "ja": "ja", "ko": "ko", "vi": "vi"}


def guess_tts_lang(text: str, default: str = "en") -> str:
    """Voice language for reading ``text`` aloud, judged from its script.

    Kana -> ``ja``, Hangul -> ``ko``, Han -> ``zh-CN``, Vietnamese diacritics -> ``vi``;
    anything else -> ``default``.
    """
    return _TTS_LANG.get(guess_lang_code(text or ""), default)
