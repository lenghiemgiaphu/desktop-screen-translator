"""Forgiving text search for the windows with a search box (Qt-free).

Vietnamese is often typed without accents when one is in a hurry, so ``cai dat`` finds "Cài đặt". A word that is typed WITH
accents is taken at its word: ``má`` does not find "mà".
"""
from __future__ import annotations

import unicodedata


def fold(text: str) -> str:
    """Lower case without accents ("Cài đặt" -> "cai dat"). "đ" is a letter of its own in Unicode, not d + accent."""
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("\u0111", "d"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def matches(query: str, *texts: str) -> bool:
    """True when every word of ``query`` occurs somewhere in ``texts``. An empty query matches everything."""
    words = unicodedata.normalize("NFC", query).casefold().split()
    if not words:
        return True
    exact = unicodedata.normalize("NFC", "\n".join(texts)).casefold()
    plain = fold(exact)
    return all(word in exact or (word == fold(word) and word in plain) for word in words)
