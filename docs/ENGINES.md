# Translation engines

Order of the pipeline: **Glossary -> Database -> cache -> engine chain**. The chain walks the enabled engines in the
order shown in Settings; the first that answers wins, a failing one hands the same lines to the next. Only Google is
enabled by default. What each engine sends: `docs/PRIVACY_AND_TELEMETRY.md` section 1.1.

| Engine | Needs | Batch | Detects language | Notes |
| :-- | :-- | :-- | :-- | :-- |
| Google | `deep-translator` | yes (joined lines, per-line fallback) | no | unofficial web endpoint; 4 requests/s |
| MyMemory | nothing (optional e-mail) | no (one request per line) | no | the source language is guessed on this computer (English when unsure); about 480 bytes per request |
| LibreTranslate | an endpoint URL (key optional) | yes | yes | self-host to stay local |
| Offline | one download in Settings | yes | no | the source language is guessed on this computer (English when unsure); see below |
| DeepL | your key | yes | yes | free keys (`:fx`) use `api-free.deepl.com`; the app name is sent as `context` (not billed) |
| Azure Translator | your key (+ region) | yes | yes | |
| Google Cloud (API key) | your key | yes (128 lines / 5 000 chars per request) | yes | official Cloud Translation - Basic (v2) API |
| AI (LLM) | endpoint, model, key (not for localhost) | yes (40 lines / 6 000 chars per request) | no | strict JSON, validated; see below |

## Terms of use (verify before relying on them)
These notes were written offline and could not be re-checked against the providers' current pages.
- **Google (unofficial endpoint via deep-translator) - the DEFAULT engine**: not an official API and not covered by a stable contract or service level; it can rate-limit (the reference installation's log shows repeated back-offs), change or stop working, and its terms of use may not permit automated use. It is the default only because it works with zero set-up. The first-run guide shows a one-time hint (decision #34); for reliability enable the offline engine or an engine with your own key.
- **MyMemory**: free anonymous use has a small daily character allowance and a per-request size limit; adding an e-mail raises the allowance. Check translated.net's current terms. On the owner's computer it answered on 2027-01-01 while Google refused requests; its quality was not measured.
- **LibreTranslate**: the server is open source (AGPL); a public instance may require an API key. The app only calls its HTTP API.
- **DeepL / Azure / Google Cloud / Anthropic / OpenAI-compatible**: your account, your key, your terms and prices.
- **OPUS-MT** (Helsinki-NLP): the model cards state Apache-2.0. CTranslate2 is MIT, SentencePiece Apache-2.0.
- **Argos Translate**: MIT; language packs have their own licences (shown by Argos when you install).

## Offline translation
*Settings > Translation engines > Offline > Download*, then *Save*. From then on the engine needs no network, no account and has no limit.
It stands behind Google in the default order, so it answers when Google refuses; drag it to the top to use it first.

- **Models.** OPUS-MT models converted to CTranslate2. `core/offline_models.py` pins the revision, size and SHA-256 of each file; a file that differs is deleted.
  They are stored in `offline_models/` inside the data folder.
- **Quality** (an informal look at about 50 lines on 2027-01-01, no measurement): English to Vietnamese is usable for menus and sentences, with wrong choices such as *Sign in* -> *Ký vào* and
  *Branch* -> *Chi nhánh*; your glossary is asked first and corrects such terms. Placeholders such as `{0}` can get lost. Chinese to Vietnamese is usable for sentences and poor for short labels.
- **Cost.** 76 MB (English) and 158 MB (Chinese) on disk. In that look a line took about 20 ms on four cloud CPU cores and the English model about 180 MB of memory in all; not measured on Windows.
- **Runtime.** `core/engines/local_model.py` calls CTranslate2 and SentencePiece directly. Argos Translate is not needed for these models: it requires PyTorch for its sentence splitter.
- **C++ runtime.** PyQt5 brings `msvcp140.dll` 14.26, with which CTranslate2 crashes the program. `core/cpp_runtime.py` loads the copy of Windows first; where that is older than 14.40 the engine
  stays off and Settings says why.
- **Lines in other languages** go to the next engine.
- **Other languages.** Packs of an installed `argostranslate` are still used (`requirements-extras.txt`, source installation only).
- **A local language model** (Ollama, llama.cpp): use the *AI (LLM)* engine with the OpenAI-compatible protocol and a `localhost` endpoint. It gets the application and your glossary terms, which OPUS-MT does not.

## Google Cloud Translation with your own key
The default *Google* engine needs no key and has no place for one. *Google Cloud (API key)* is a separate engine for the official API
(checked on 2026-12-24 against Google's [API reference](https://docs.cloud.google.com/translate/docs/reference/rest/v2/translate),
[quotas](https://docs.cloud.google.com/translate/quotas) and [prices](https://cloud.google.com/products/translate/pricing); prices can change).

1. In the Google Cloud console create a project, link a billing account and enable the **Cloud Translation API**.
2. *APIs & Services > Credentials > Create credentials > API key*. Edit the key and, under *API restrictions*, allow only the Cloud Translation API.
3. In the app: *Settings > Translation engines > Google Cloud (API key)*, paste the key, press *Test connection*, tick the engine and move it above *Google*
   (or untick *Google* if nothing may go to the unofficial endpoint).

Cost: the first 500 000 characters of a month are free, then 20 USD per million characters. A budget alert only informs you; to stop spending, lower the
API's daily character quota in the console. Hover translate never uses this engine, because it runs without a key press for each request. Watch mode uses it only
after you switch on *Settings > Hotkeys > Let watch mode use engines with your key*; it then sends at most 30 requests per minute.
The on-screen guide may use it: each new step or *Look again* translates one label, if it is not already in the glossary or the memory.
The key is sent in a header, never in a URL. Anyone who has the key can spend your money: never commit it or paste it into a chat.

## Error handling
`ErrorKind`: `RATE_LIMIT` (back-off with jitter, at most 3 tries inside the engine's time budget, then fall back), `NETWORK`,
`BAD_RESPONSE` (wrong number of lines, empty line, not JSON), `AUTH` (key missing / rejected: the engine is paused for 10 minutes)
and `QUOTA` (paused for an hour). Three consecutive failures open an engine's circuit for 30 s, doubling after each failed trial up to 5 minutes.
When every engine that may be asked is paused and none was asked, the ones paused by `NETWORK` errors are tried anyway, so translation works as soon as the network is back.
The `google` engine closes a silent connection after 10 s.
It reuses its connection for up to 60 s and accepts no cookies.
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

## Endpoint policy (v4.0, decision #31)
Endpoints typed in Settings for LibreTranslate, Azure and the AI engine must be `https://`. Plain `http://` is accepted only for
this computer (`localhost`, `127.0.0.1`, `[::1]`). A private-LAN IP over `http` needs the per-engine `allow_lan_http` setting
(unencrypted traffic: use only on a network you trust). Settings shows a warning next to a refused endpoint. Telemetry follows
the same rule.
