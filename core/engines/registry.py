"""Build an :class:`EngineChain` from the user's configuration (engine order, enabled flags, settings, keys)."""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence

from .. import secrets
from ..offline_models import FOLDER, ModelStore
from .base import TranslationEngine
from .chain import EngineChain
from .llm import LLMEngine, UsageMeter

ENGINE_IDS = ("google", "offline", "mymemory", "libretranslate", "deepl", "azure", "google_cloud", "llm")
# Which engines send recognised text to a third party (Settings shows this; all but google/offline are off by default)
ENGINE_LABELS = {"google": "Google", "offline": "Offline", "mymemory": "MyMemory",
                 "libretranslate": "LibreTranslate", "deepl": "DeepL", "azure": "Azure Translator",
                 "google_cloud": "Google Cloud (API key)", "llm": "AI (LLM)"}
KEY_NAMES = {"deepl": "deepl", "azure": "azure", "google_cloud": "google_cloud", "llm": "llm",
             "libretranslate": "libretranslate"}
DEFAULT_ORDER = [{"id": "google", "enabled": True}, {"id": "offline", "enabled": False},
                 {"id": "mymemory", "enabled": False}, {"id": "libretranslate", "enabled": False},
                 {"id": "deepl", "enabled": False}, {"id": "azure", "enabled": False},
                 {"id": "google_cloud", "enabled": False}, {"id": "llm", "enabled": False}]


def sanitize_engine_list(raw) -> List[Dict[str, object]]:
    """Valid, de-duplicated ``[{"id", "enabled"}]``; unknown ids dropped; missing engines appended (disabled).

    Without a usable list (absent, damaged or empty) the default order applies."""
    if not isinstance(raw, list) or not raw:
        return [dict(d) for d in DEFAULT_ORDER]
    out: List[Dict[str, object]] = []
    seen = set()
    for item in raw:
        if isinstance(item, dict) and item.get("id") in ENGINE_IDS and item["id"] not in seen:
            seen.add(item["id"])
            out.append({"id": item["id"], "enabled": bool(item.get("enabled", False))})
    for default in DEFAULT_ORDER:
        if default["id"] not in seen:
            out.append({"id": default["id"], "enabled": False})
    return out


def sanitize_engine_settings(raw) -> Dict[str, Dict[str, str]]:
    """Non-secret per-engine settings (endpoint, model, region ...). Anything key-like is refused."""
    allowed = {"endpoint", "model", "region", "protocol", "email", "price_in", "price_out", "max_tokens", "allow_lan_http"}
    out: Dict[str, Dict[str, str]] = {}
    if not isinstance(raw, dict):
        return out
    for eid, values in raw.items():
        if eid not in ENGINE_IDS or not isinstance(values, dict):
            continue
        clean = {k: str(v).strip()[:300] for k, v in values.items() if k in allowed and isinstance(v, (str, int, float))}
        if clean:
            out[eid] = clean
    return out


def offline_store() -> ModelStore:
    """The models downloaded from Settings."""
    import config                                            # late: config imports this module
    return ModelStore(config.data_dir() / FOLDER)


def build_engine(engine_id: str, settings: Dict[str, Dict[str, str]],
                 meter: Optional[UsageMeter] = None,
                 google_backend: Optional[Callable[[str, str, str], str]] = None) -> Optional[TranslationEngine]:
    s = settings.get(engine_id, {})
    if engine_id == "google":
        from .google import GoogleEngine
        return GoogleEngine(google_backend)
    if engine_id == "offline":
        from .offline import OfflineEngine
        return OfflineEngine(store=offline_store())
    if engine_id == "mymemory":
        from .mymemory import MyMemoryEngine
        return MyMemoryEngine(email=s.get("email", ""))
    if engine_id == "libretranslate":
        from .libretranslate import LibreTranslateEngine
        return LibreTranslateEngine(s.get("endpoint", ""), secrets.get_secret("libretranslate"),
                                    allow_lan_http=_truthy(s.get("allow_lan_http")))
    if engine_id == "deepl":
        from .deepl import DeepLEngine
        return DeepLEngine(secrets.get_secret("deepl"))
    if engine_id == "azure":
        from .azure import AzureEngine
        return AzureEngine(secrets.get_secret("azure"), s.get("region", ""), s.get("endpoint", ""))
    if engine_id == "google_cloud":
        from .google_cloud import GoogleCloudEngine
        return GoogleCloudEngine(secrets.get_secret("google_cloud"))
    if engine_id == "llm":
        try:
            max_tokens = int(s.get("max_tokens", "1500"))
        except ValueError:
            max_tokens = 1500
        return LLMEngine(s.get("protocol", "anthropic"), s.get("endpoint", ""), s.get("model", ""),
                         secrets.get_secret("llm"), max_tokens, meter,
                         allow_lan_http=_truthy(s.get("allow_lan_http")))
    return None


def _truthy(value: object) -> bool:
    return value is True or str(value).strip().lower() in ("1", "true", "yes", "on")


def is_default_chain(order: Sequence[Dict[str, object]]) -> bool:
    """True when Google is the only enabled engine: the translator then uses its built-in chain (never paused after errors).

    An order without any enabled engine is NOT the default: the user switched everything off, so nothing may be sent."""
    enabled = [o["id"] for o in order if o.get("enabled")]
    return enabled == ["google"]


def build_chain(order: Sequence[Dict[str, object]], settings: Dict[str, Dict[str, str]],
                meter: Optional[UsageMeter] = None, **chain_kwargs) -> EngineChain:
    engines: List[TranslationEngine] = []
    for item in order:
        if not item.get("enabled"):
            continue
        engine = build_engine(str(item["id"]), settings, meter)
        if engine is not None:
            engines.append(engine)
    return EngineChain(engines, **chain_kwargs)
