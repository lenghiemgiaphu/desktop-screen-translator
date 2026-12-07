# Decisions

Decisions taken where the handover prompt left a choice. Each line says what, why, and what would change it.

| # | Decision | Why | Revisit when |
| :-- | :-- | :-- | :-- |
| 1 | One delivery (v3.0.0) instead of five releases. | The owner asked for the final complete version without per-release acceptance. | - |
| 2 | Only **Google** is enabled by default; every other engine is off. | Privacy rule 4: nothing new may send text anywhere until the user turns it on. | - |
| 3 | The legacy single-backend translator path is kept while only Google is enabled; the engine chain is used otherwise. | The legacy path is the one verified on the owner's machine (rate limit, retry, failure cache); the chain is new. | After the chain is verified on Windows, make it the only path. |
| 4 | `Source` enum unchanged; the engine name travels in `TranslationResult.engine / engine_label`. | Avoids a telemetry enum change (schema + docs + contract test). | A real need to report engines in telemetry. |
| 5 | Offline engine = **Argos Translate** (CTranslate2 + Opus-MT, MIT). NLLB was not chosen. | Python API with pack management, small per-pair packs. Pack availability is read at run time; no list is promised. | A pair the user needs is missing from Argos. |
| 6 | Free web fallback = **MyMemory** (no key) and **LibreTranslate** (self-host / user endpoint). | MyMemory needs no key; LibreTranslate can be fully local. Terms are documented in `docs/ENGINES.md` with a "verify" note: they could not be re-checked offline. | Terms change. |
| 7 | AI engine speaks the Anthropic and OpenAI-compatible HTTP APIs with `urllib` (no SDK dependency). | Zero new dependency; endpoint / model are user settings. The default Anthropic model name is `claude-haiku-5-5`. | A provider needs streaming or tool use. |
| 8 | Keys: `keyring` when installed, else session memory; never a file. | Rule 4. | - |
| 9 | Windows OCR through the `winrt-*` packages; ONNX OCR through `rapidocr-onnxruntime`. Both optional, both lazy. | Maintained projections / Apache-2.0 model package; sizes must be measured per build (`scripts/dependency_sizes.py`). | A package drops Python 3.14 support. |
| 10 | `Auto` OCR runs Tesseract first (CJK packs configured: ONNX first) and stops at the first confident result. | Keeps the benchmarked path fast; extra backends only cost time when the first result is weak. | Benchmarks on real screenshots. |
| 11 | SM-2 as published; one schedule per entry (not per card type). | Simplest correct model; card types only change how a card is shown. | Users want per-direction scheduling. |
| 12 | SRS fields live inside the glossary entry; studying does not change `updated`. | They travel with backups / sync; sync and "recently edited" must not see study progress as an edit. | - |
| 13 | Sync = local working copy + merged remote copy (three-way by id and `updated`), not "glossary.json lives in the cloud folder". | A cloud client may create its own conflict copies or lock the file; merging is safe against both. | - |
| 14 | `hotkey_backend = auto`: `RegisterHotKey`; falls back to the keyboard hook only when native hotkeys are unavailable. A combination owned by another program is reported, not hooked. | Avoids double firing; keeps the old path as a fallback. | - |
| 15 | Hover actions on cards are off by default (`hover_actions`). | They hide buttons until hover / focus; unverified on a real desktop, so opt-in. | After manual QA. |
| 16 | Card "add note" and "report wrong OCR" were not built. | The note needs a place to live in a result that is not saved yet; "report" has no destination that respects rule 4. | A concrete design. |
| 17 | Golden images are not shipped; the test generates them on first run and fails on large diffs afterwards (`GOLDEN_STRICT=1` fails when missing). | Fonts differ per machine; references must come from the CI platform. | The first green CI run: commit the PNGs. |
| 18 | User-defined domains are reported to telemetry as `general`. | The telemetry enum is a closed list in the schema. | - |
| 19 | `i18n` covers the new surfaces and the tray menu; the popup toolbar and older dialog texts stay English (their tests pin the English labels). | Retrofitting every literal without a desktop to check layout was judged riskier than leaving them. | A pass with the Vietnamese UI on a real screen. |
| 20 | Site rules are plain text (host / title contains / title starts); no user regular expressions. A user rule list is capped at 200 rules and 80 characters per pattern. | ReDoS: a pattern typed in Settings runs on every capture. | A real need that plain text cannot express. |
| 21 | A profile name before "Microsoft Edge" in a window title is NOT stripped. | It cannot be told apart from the end of the page title ("... - Stack Overflow - Microsoft Edge"); keeping it never loses a site name. | Edge exposes the profile separately. |
| 22 | The address-bar host (UI Automation) is off by default and marked experimental; it reduces the text to a hostname inside the reader, with a 150 ms timeout and a 2 s cache per window. | Privacy rule 4 and the hotkey latency budget. Control names are locale dependent, so the reader looks for the Chromium class name / Firefox automation id. | Verified on Windows. |
| 23 | The translation memory stores templates, not concrete lines, and learns only from an unambiguous alignment (every value exactly once, unchanged, no extra numbers). | Engines mangle placeholders, and a wrong template is worse than none. | - |
| 24 | A translation-memory answer reports `Source.CACHE` with `engine = "memory"` (badge *Memory*); a user correction reports `engine = "user"` (badge *Edited*). | Keeps the telemetry `Source` enum unchanged (decision 4). | - |
| 25 | Memory persistence follows `save_history` unless `tm_persist` is `on` / `off`. | The memory holds derived text of what you translated, so it follows the same privacy choice as the history. | - |
| 26 | The selected-text hotkey defaults to `Ctrl+Shift+F10` (no double-tap gesture). | Free next to the other F-key hotkeys; `RegisterHotKey` cannot express a double tap. | A conflict report from users. |
| 27 | In a sensitive application with no offline engine, lines are not translated at all (an error card says why). | Better than silently sending a password-manager screen to an online engine. | - |
| 28 | Pack entries are plain glossary entries with the pack id in `entry["pack"]`; a pack loads as a read-only `Glossary(kind="pack")`. Lookup order Glossary -> packs -> Database. | Reuses the tested lookup and ranking code. | - |
| 29 | The starter packs skip terms already in `database.json` and are flagged `reviewed = false`. | Enabling a pack must not change an answer the Database already gives; no one has reviewed the Vietnamese yet. | A native-speaker review. |
| 30 | The glossary scan is indexed by (number set, length) in pure Python; `rapidfuzz` is not required for the index. | The index removes exactly the candidates the old checks removed (test: identical results to a full scan), so it is testable without `rapidfuzz`. | A measured need for a faster index. |

