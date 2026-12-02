"""Tiny offline source-language guesser used when a result is saved to the Glossary.

Why not ``text_utils.guess_lang_code``? It answers ``"en"`` for every Latin-script text, so a
French or German label would be stored as English without anyone noticing. Here the rules are:

1. A Glossary / Database hit knows its source language for certain (``known``) -> use it.
2. Otherwise the **script** decides (kana, hangul, han, thai, cyrillic, Vietnamese letters).
3. Latin text is only labelled when the function-word heuristic is *confident*; otherwise the
   result is ``"und"`` (undetermined), which the Glossary Manager shows as a ``?`` chip so the
   user can fix it.

Limits: it is a handful of frequent function words and UI words per language, not a language
model. Short strings that are valid in several languages (``Menu``, ``Error``) stay ``"und"``.
Qt-free, no dependencies.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple

UNDETERMINED = "und"
HIGH_CONFIDENCE = 0.6          # Latin heuristic must reach this share of recognised words

_SCRIPTS = (
    ("ja", re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")),      # kana first: Japanese also contains han
    ("ko", re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")),
    ("zh", re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")),
    ("th", re.compile(r"[\u0e00-\u0e7f]")),
    ("ru", re.compile(r"[\u0400-\u04ff]")),
    ("ar", re.compile(r"[\u0600-\u06ff]")),
    ("he", re.compile(r"[\u0590-\u05ff]")),
    ("el", re.compile(r"[\u0370-\u03ff]")),
    ("hi", re.compile(r"[\u0900-\u097f]")),
)
# Letters that only Vietnamese uses (the Latin Extended Additional block holds the tone-marked
# vowels). Plain "é", "ê", "ô", "à" are deliberately NOT here: French and Spanish have them too.
_VIET_ONLY = re.compile("[\u0103\u0111\u01a1\u01b0\u0129\u0169\u0102\u0110\u01a0\u01af\u0128\u0168\u1ea0-\u1ef9]")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)

_WORDS: Dict[str, FrozenSet[str]] = {
    "en": frozenset("""the a an and or of to in on at for with from by is are was were be been this that these
        those it its you your we our they not no yes do does did have has had will would can could should
        what which who how when where why all any more most new old open close save file edit view help
        settings search home back next previous cancel ok apply delete copy paste cut undo redo select
        print download downloads upload folder window tools tool options option about exit quit name
        size date type language account profile password login logout sign share send message messages
        history bookmarks extensions extension branch commit push pull merge terminal run debug build
        project menu please loading error warning update version""".split()),
    "fr": frozenset("""le la les un une des du de et ou est sont ceci cela menu extensions dans sur pour avec par pas ne que qui ce cette
        ces vous nous il elle ils au aux mais plus fichier ouvrir fermer enregistrer modifier affichage
        aide paramètres parametres rechercher accueil précédent suivant annuler appliquer supprimer
        copier coller couper imprimer télécharger telecharger dossier fenêtre fenetre outils options
        propriétés quitter nom taille langue compte connexion partager envoyer historique favoris
        extensions bonjour merci chargement erreur avertissement""".split()),
    "de": frozenset("""menu extensions der die das den dem des ein eine einen und oder ist sind nicht mit von zu im in auf für
        fur an als auch wie was wer wenn dieser diese dieses datei öffnen offnen schließen schliessen
        speichern bearbeiten ansicht hilfe einstellungen suchen startseite zurück zuruck weiter
        abbrechen anwenden löschen loschen kopieren einfügen einfugen ausschneiden drucken
        herunterladen hochladen ordner fenster werkzeuge optionen beenden name größe grosse sprache
        konto anmelden abmelden teilen senden verlauf lesezeichen erweiterungen bitte fehler
        warnung laden""".split()),
    "es": frozenset("""menu error extensions el la los las un una unos unas y o es son en de del al por para con sin no que se su sus
        este esta estos estas archivo abrir cerrar guardar editar ver ayuda configuración configuracion
        buscar inicio atrás atras siguiente anterior cancelar aplicar eliminar borrar copiar pegar
        cortar imprimir descargar subir carpeta ventana herramientas opciones salir nombre tamaño
        tamano idioma cuenta iniciar sesión sesion compartir enviar historial marcadores extensiones
        hola gracias cargando advertencia""".split()),
    # Vietnamese typed without diacritics ("tai ve", "cai dat")
    "vi": frozenset("""menu va cua la khong nhung duoc cho mot cac nay tren trong voi den tu nguoi da se co nhu
        tai ve cai dat mo luu tim kiem trang chu quay lai tiep theo huy ap dung xoa sao chep dan cat
        thu muc cua so cong cu tuy chon thoat ten kich thuoc ngon ngu tai khoan dang nhap xuat chia
        gui lich su dau trang tien ich xin chao cam on loi canh bao""".split()),
}


@dataclass(frozen=True)
class SourceGuess:
    code: str            # language code, or "und"
    confidence: float    # 0..1
    how: str             # "entry" | "script" | "heuristic" | "undetermined"


def script_guess(text: str) -> Optional[str]:
    """Language implied by the script, or ``None`` for Latin / digits / symbols."""
    for code, pattern in _SCRIPTS:
        if pattern.search(text or ""):
            return code
    if _VIET_ONLY.search(text or ""):
        return "vi"
    return None


def guess_latin(text: str) -> Tuple[str, float]:
    """``(code, confidence)`` for Latin-script text; ``("und", 0.0)`` when unsure.

    Confidence is the share of words found in the winning language's list, and is 0 when
    another language scores as well (a word like ``menu`` that exists in several lists).
    """
    words = [w.lower() for w in _WORD.findall(text or "")]
    if not words:
        return UNDETERMINED, 0.0
    scores = sorted(((sum(1 for w in words if w in vocab) / len(words), code)
                     for code, vocab in _WORDS.items()), reverse=True)
    (best, code), (second, _other) = scores[0], scores[1]
    if best <= 0 or second >= best:
        return UNDETERMINED, 0.0
    return code, round(best - (second * 0.5), 3)


def detect_source_lang(text: str, known: str = "") -> SourceGuess:
    """Apply the three Save rules (entry hint -> script -> confident Latin heuristic -> und)."""
    if known and known != UNDETERMINED:
        return SourceGuess(known, 1.0, "entry")
    scripted = script_guess(text)
    if scripted:
        return SourceGuess(scripted, 0.95, "script")
    code, confidence = guess_latin(text)
    if code != UNDETERMINED and confidence >= HIGH_CONFIDENCE:
        return SourceGuess(code, confidence, "heuristic")
    return SourceGuess(UNDETERMINED, confidence, "undetermined")
