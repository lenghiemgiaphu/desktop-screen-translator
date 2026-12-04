"""Translate the app's language codes (``gt`` codes of :data:`core.languages.LANG_MAP`) per provider."""
from __future__ import annotations

# app code -> provider code, only where they differ
_DEEPL_TARGET = {"en": "EN-US", "zh-CN": "ZH-HANS", "zh-TW": "ZH-HANT", "pt": "PT-BR"}
_DEEPL_SOURCE = {"zh-CN": "ZH", "zh-TW": "ZH"}
_AZURE = {"zh-CN": "zh-Hans", "zh-TW": "zh-Hant"}
_LIBRE = {"zh-CN": "zh", "zh-TW": "zt"}
_ARGOS = {"zh-CN": "zh", "zh-TW": "zt"}
_NORMALISE_BACK = {"zh-hans": "zh-CN", "zh-hant": "zh-TW", "zh": "zh-CN", "zt": "zh-TW",
                   "en-us": "en", "en-gb": "en", "pt-br": "pt", "pt-pt": "pt", "zh-cn": "zh-CN", "zh-tw": "zh-TW"}


def deepl_target(code: str) -> str:
    return _DEEPL_TARGET.get(code, code.upper())


def deepl_source(code: str) -> str:
    return _DEEPL_SOURCE.get(code, code.upper())


def azure(code: str) -> str:
    return _AZURE.get(code, code)


def libre(code: str) -> str:
    return _LIBRE.get(code, code)


def argos(code: str) -> str:
    return _ARGOS.get(code, code)


def to_app_code(provider_code: str) -> str:
    """A provider's detected-language code -> the app's ``gt`` code (best effort, lower-case input ok)."""
    raw = (provider_code or "").strip()
    if not raw:
        return ""
    return _NORMALISE_BACK.get(raw.lower(), raw.split("-")[0].lower() if "-" in raw and raw.lower() not in _NORMALISE_BACK else raw.lower())


def to_db_code(app_code: str) -> str:
    """``zh-CN`` -> ``zh`` (the glossary's code)."""
    return (app_code or "").split("-")[0].lower()
