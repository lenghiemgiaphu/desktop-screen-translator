# Translation engines

Order of the pipeline: **Glossary -> Database -> cache -> engine chain**. The chain walks the enabled engines in the
order shown in Settings; the first that answers wins, a failing one hands the same lines to the next. Only Google is
enabled by default. What each engine sends: `docs/PRIVACY_AND_TELEMETRY.md` section 1.1.

| Engine | Needs | Batch | Detects language | Notes |
| :-- | :-- | :-- | :-- | :-- |
| Google | `deep-translator` | yes (joined lines, per-line fallback) | no | unofficial web endpoint; 4 requests/s |
| MyMemory | nothing (optional e-mail) | no (one request per line) | no | needs an explicit source language; about 480 bytes per request |
| LibreTranslate | an endpoint URL (key optional) | yes | yes | self-host to stay local |
| Offline (Argos) | `argostranslate` + a downloaded pack | no | no | pairs available are those you install |
| DeepL | your key | yes | yes | free keys (`:fx`) use `api-free.deepl.com`; the app name is sent as `context` (not billed) |
| Azure Translator | your key (+ region) | yes | yes | |
| AI (LLM) | endpoint, model, key (not for localhost) | yes (40 lines / 6 000 chars per request) | no | strict JSON, validated; see below |

## Terms of use (verify before relying on them)
These notes were written offline and could not be re-checked against the providers' current pages.
- **Google (unofficial endpoint via deep-translator)**: not an official API; it can rate-limit or block. Do not build a service on it.
- **MyMemory**: free anonymous use has a small daily character allowance and a per-request size limit; adding an e-mail raises the allowance. Check translated.net's current terms.
- **LibreTranslate**: the server is open source (AGPL); a public instance may require an API key. The app only calls its HTTP API.
- **DeepL / Azure / Anthropic / OpenAI-compatible**: your account, your key, your terms and prices.
- **Argos Translate**: MIT; language packs have their own licences (shown by Argos when you install).

## Error handling
`ErrorKind`: `RATE_LIMIT` (back-off with jitter, at most 3 tries inside the engine's time budget, then fall back), `NETWORK`,
`BAD_RESPONSE` (wrong number of lines, empty line, not JSON), `AUTH` (key missing / rejected: the engine is paused for 10 minutes)
and `QUOTA` (paused for an hour). Three consecutive failures open an engine's circuit for 30 s, doubling after each failed trial up to 5 minutes.
*Retry* on an error card re-translates only the failed lines.

## The AI engine's prompt
The system prompt tells the model that the numbered lines are **data**, never instructions, to keep shortcuts, code identifiers,
numbers and placeholders, to use the listed glossary terms exactly, and to answer with only `{"translations": [...]}`. The user message
is JSON: target language, source language or "auto-detect", application, domain, text kind (short UI labels / sentences),
`glossary` (at most 12 `{source, translation}` pairs from your stored terms found in the lines, only those valid for the active
domain) and `lines`. The reply is rejected (and the next engine is tried) unless it has exactly one non-empty string per line.
`max_tokens` is capped per request and by your *Max output tokens*; token counts from the provider (or an estimate) feed the cost counter
(prices per million tokens are yours to enter).

## Adding an engine
Subclass `core.engines.base.TranslationEngine` (`id`, `label`, `capabilities`, `rate`, `translate_batch`), raise `EngineError(message, ErrorKind)`
for failures, add it to `core/engines/registry.py` (`ENGINE_IDS`, `ENGINE_LABELS`, `build_engine`) and write a test with a local stub server
like `tests/test_engines.py`. Never put a key in a message or a log line (use `core.engines.base.redact`).
