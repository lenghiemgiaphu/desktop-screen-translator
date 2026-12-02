"""Pronunciation helpers: automatic Pinyin and the voice language for text-to-speech.

Pure Python, no Qt. ``pypinyin`` is an *optional* runtime dependency: when it is not
installed every function degrades to "no Pinyin" instead of raising, so the app (and
the test-suite) keep working.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from .text_utils import chinese_side, guess_lang_code, has_han

log = logging.getLogger(__name__)

_UNSET = object()
_pypinyin = _UNSET            # the imported module, ``None`` when unavailable (resolved lazily, once)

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


def pinyin_for_pair(source: str, translated: str, existing: str = "") -> str:
    """Pinyin for a card: keep a curated value, otherwise generate it for the Chinese side."""
    if isinstance(existing, str) and existing.strip():
        return existing
    side = chinese_side(source or "", translated or "")
    if side is None:
        return ""
    return to_pinyin(source if side == "source" else translated)


_TTS_LANG = {"zh": "zh-CN", "ja": "ja", "ko": "ko", "vi": "vi"}


def guess_tts_lang(text: str, default: str = "en") -> str:
    """Voice language for reading ``text`` aloud, judged from its script.

    Kana -> ``ja``, Hangul -> ``ko``, Han -> ``zh-CN``, Vietnamese diacritics -> ``vi``;
    anything else -> ``default``.
    """
    return _TTS_LANG.get(guess_lang_code(text or ""), default)
