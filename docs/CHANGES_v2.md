# Change log (v2.0 - v3.0)

## v3.1.0 - "Smarter context, translation memory, accuracy and a correction loop"

Phase 0 (defects found while reading v3.0):
- **Digit-blind fuzzy match fixed.** "Step 2" / "Page 12" / "Python 3.12" no longer match the stored "Step 1" / "Page 1" /
  "Python 3.11" (`numeric_tokens`: ASCII + full-width digits, decimals, versions, Chinese numerals). `term_hints` got the same guard.
- **Translation cache key** is now (text, target, domain, engine fingerprint); the cached value keeps the engine label and the
  detected language; replacing the engine chain clears the cache.
- **Lens payload** pairs results with OCR blocks by block index (an EMPTY result no longer makes the Lens "unavailable").
- Clipboard / history sessions remember their lines (Re-scan, domain lock and language change work for them) and delayed
  animations / timers never touch a deleted widget (the two failures of the last test run).

New: site-level context (A1), translation memory with learned templates (A2), selected text without OCR (A3), corrections and
OCR-fix memory (A4), shareable domain packs (A5), sensitive applications and per-application profiles (A6). See README 2.1.

Not verified on a real Windows desktop: see `docs/MANUAL_QA.md` "v3.1".

## v3.0.1 - first run of the offscreen Qt tests on a real Windows machine (12 failures fixed)

Real defects found by `pytest tests/ui` and fixed in the code:
- **Clipboard sessions could not be re-scanned or re-translated.** `MultiLineOverlay.start_job(texts=...)` never stored
  the lines, so Re-scan was disabled, the domain lock and the language box had nothing to re-translate. It now keeps them.
- **Manager window: the detail panel did not follow the selection** (it only refreshed on reload). Fixed.
- **Manager window opened sorted by id DESCENDING** (Qt's default indicator), so "row 0" was the newest entry. It now opens
  id-ascending; a saved header state still wins.
- Popup toolbar: spacing 6 -> 4 px and Save padding 12 -> 10 px so long Save labels ("Saved 2 - 1 failed") fit at 360 px.
- Study summary said "N cards" but counted answers (a failed card is asked twice): the label now says "reviews".
- `PipelineJob` no longer assumes the telemetry sink has an `enabled` attribute.

Test-layer fixes (the tests were wrong, not the app):
- `tests/ui/conftest.py` gives Qt's `offscreen` platform real fonts on Windows (`QT_QPA_FONTDIR`): without them Qt printed
  `QFontDatabase: Cannot find font directory` for every test and measured widgets with a fallback font (toolbar 483 px
  instead of ~280 px). **Golden images made before this change must be regenerated** (see `docs/MANUAL_QA.md`).
- Live-refresh test now shows the window (the listener is registered in `showEvent`); the edit test selects by id;
  Ctrl+S is tested through its `QShortcut` (offscreen windows are not reliably "active"); the resize test sends a real
  `MouseMove` event (`QTest.mouseMove` only moves the OS cursor in Qt 5); `RecordingTelemetry` has `enabled`.

## v3.0.0 - "Heavyweight" release (delivered as one package)

Written without a Windows desktop and without PyQt5 in the build sandbox: everything Qt-free is covered by tests
that run (see `docs/PERFORMANCE.md` for what was measured); the Qt layer and every Windows behaviour are listed as
unverified in `docs/MANUAL_QA.md` ("v3.0"). Old `config.json`, `database.json`, `glossary.json` and `history.json`
files load unchanged (new keys fall back to defaults; no schema migration was needed).

### Design system and UI
- `ui/styles.py`: spacing / radius / elevation / motion / type tokens; themes Midnight Glass, Sepia Paper and *System*
  (follows Windows live); `derive_accent()` for the Windows accent colour with AA clamping; new component styles
  (chip, banner, toast, palette, study, key capture); non-text contrast pairs (focus ring, 3:1).
- New UI modules: `icons` / `icon_data` (vector set), `skeleton`, `illustrations`, `toast`, `effects`, `dwm`, `palette_dialog`,
  `key_capture`, `onboarding`, `detail_panel`, `tools_dialogs`, `study_window`, `lens`, `app_extras`, `hotkeys_native`.
- Popup: compact mode, multi-select cards (Save / Export / Copy act on the selection), card "more" menu (copy source,
  copy both, web search), glossary-hit highlight and tooltip, kind-specific error text, `Ctrl+K` / `Ctrl+R` / `Ctrl+E` /
  `Ctrl+M` / `Ctrl+A`, opacity for an unpinned popup, auto-hide, shimmer + staged loading, staggered entry (effects Full only).
- Settings rewritten with left navigation, live theme preview, per-section reset, engine list (drag to reorder, Test
  connection off the GUI thread, keys to the Credential Manager), custom domains, app rules, sync, backups.
- Glossary / Database manager: star / today filter chips, density toggle, detail panel, empty state, Tools menu
  (duplicates, bulk edit, find & replace), command palette incl. entries, import with preview.

### Engines and OCR
- `core/engines/`: `TranslationEngine` interface, chain with pacing / jittered back-off / circuit breaker / fallback,
  Google, MyMemory, LibreTranslate, DeepL, Azure, offline (Argos, pack management), AI engine with context-aware prompts and
  strict JSON validation; `core/secrets.py`; error taxonomy now `RATE_LIMIT / NETWORK / BAD_RESPONSE / AUTH / QUOTA`.
- `HybridTranslator` keeps its legacy path while only Google is enabled; with other engines it uses the chain and fills
  `engine`, `engine_label` and `detected_lang` on `TranslationResult` (the badge shows the engine; `Source` is unchanged so telemetry is too).
- `Glossary.term_hints()` feeds stored terms to engines as constraints (1.9 ms for 30 lines against 5 000 entries).
- `core/ocr/`: backend interface, Tesseract, Windows OCR (WinRT), RapidOCR (ONNX), `AutoOcr` selector with fallback on
  empty / weak results, experimental UI Automation text. `OcrResult.backend` names the backend used.

### Features
- Lens, hover translate, card selection (`core/lens_layout.py`, `ui/lens.py`).
- Study: `core/srs.py` (SM-2), `core/study.py` (cards, log, statistics, quiz), `ui/study_window.py`; SRS fields are registered
  as non-language keys; studying does not bump `updated`.
- Glossary tools (`core/glossary_tools.py`), sync + backups (`core/sync.py`), exports (`core/exporter_extra.py`: full JSON, `.apkg`).
- App-level: native hotkeys (`core/winhotkey.py`), i18n (`core/i18n.py`), updates, diagnostics, autostart, portable mode, installer.

### Fixes found on the way
- `Glossary.term_hints` was 127 ms; a substring pre-check made it 1.9 ms.
- `sanitize_app_rules` validated against a global registry instead of the config being sanitised (caught by a config test).
- The accent derivation first produced a focus ring below 3:1 for some colours (caught by the new contrast test).

### Tests
New: `test_engines`, `test_engine_chain`, `test_ocr_backends`, `test_srs_study`, `test_glossary_tools`, `test_sync_backup`,
`test_v3_core`, `test_lens_icons_dwm`, `test_import_smoke`, extended `test_ui_themes`; offscreen `tests/ui/test_qt_v3.py` and
`tests/ui/test_golden.py` (need PyQt5 + pytest-qt). Updated on purpose: `test_ui_themes` (14 px window radius, new font stack,
11 pt translation), `test_repo_hygiene` (the hotkey-callback test now reads `_hotkey_actions`).

---

# v2.0 change log

Each batch of the v2.0 upgrade keeps the invariants: `core/` stays Qt-free (enforced by
`tests/test_architecture.py`), old `config.json` / `database.json` files load unchanged (missing
keys fall back to `DEFAULTS`), and the 125 original tests still pass untouched.

## Batch 1: academic UI redesign and OCR refinement

### UI
| Area | Change |
| :-- | :-- |
| `config.py` | New `theme` key (`academic_light` default, `studio_dark`); `sanitize()` normalises (`" Studio-Dark "` -> `studio_dark`) and rejects anything else. Also fixed a latent crash: a non-string `last_target_lang` (e.g. a list) raised `TypeError` inside `sanitize()`. |
| `ui/styles.py` | Rewritten as a token-driven engine: a frozen `Palette` per theme and `overlay_qss / card_qss / dialog_qss / copied_qss / badge_qss(kind, theme)` (+ `saved_qss`). No Qt import. Includes `contrast_ratio()` so the tests can verify WCAG AA for every text/background pair. |
| `ui/overlay.py` | No hardcoded hex colours (a unit test greps for them). `ResultCard` is three bands: pills / source row / divider + translation, with a dedicated Pinyin sub-line under the Chinese side. New `📌` pin and a compact domain-lock dropdown next to the context pill. |
| `ui/settings_dialog.py` | Appearance dropdown with live preview. |
| `main.py` | A pinned overlay is updated in place by a new capture (`update_capture`) instead of being closed and recreated; the tray icon follows the theme accent. |
| `core/context_detector.py` | `DOMAIN_OVERRIDE_CHOICES`, `normalize_domain_override()`, `resolve_context()` (pure, tested). |

Design decisions worth knowing:
- *Pin* (**changed in v2.4.0**, this line used to say pin only changed lifetime because the overlay was always topmost): an **unpinned** popup goes behind the window you click, like any Windows window; a **pinned** popup stays on top. Both can be moved and resized. A pinned window also ignores `Esc`, survives new captures and keeps its position, size, language and domain lock. z-order uses `SetWindowPos` (`ui/zorder.py`); the window flag is never toggled at runtime.
- If the domain lock changes while OCR is still running, the finished job is discarded and re-run with the new domain, so the user never sees a result for the wrong domain.
- Pinyin sits under *whichever* text is Chinese (source or translation), not always under the translation, so it always annotates the text it belongs to (`core.text_utils.pinyin_side`).
- Saving with `+ Save` uses the *effective* domain, so locking *Academic* stores `"context": "academic"`.

### OCR (`core/ocr_engine.py`, `core/text_utils.py`)
Failure analysis of the 2 / 20 block-structure failures and the 10 % WER of the monospace case found two causes:
1. `main.py` (confidence ~0) was merged into the label above it: `looks_like_code("main.py")` was false and a lowercase start counts as a continuing sentence.
2. Tesseract splits `glossary.lookup(text)` after the dot (`glossary. lookup`) because the narrow `.` glyph sits in a full-width cell.

Changes: indentation-jump rule (`> 0.8 x line height`, centred text exempt); expanded `_CODE_START` / operator checks, file names and dotted identifiers as code, English-looking starters (`let`, `with`, `type` ...) need a code symbol; `is_short_code_token()` so valid short code / STEM lines survive `MIN_WEAK_LINE_ALNUM`; fixed-pitch detection and dot / bracket re-gluing; weak valid operators and an infix `=` survive the stray-symbol filter; STEM helpers (`is_math_symbol`, `has_math_symbols`, `stem_spacing`, `join_text(..., tight=)`, `pinyin_side`).

### Evidence
See README section 6 and `docs/benchmark_results.md` (with a before/after table against `docs/benchmark_baseline_v1.json`).

## v2.2.0: pre-release audit fixes

Full findings, reproduction steps and verification: [`AUDIT_REPORT.md`](AUDIT_REPORT.md).

| Area | Change |
| :-- | :-- |
| Privacy | Error events carry the exception class and `file.py:line:function` frames only; messages and directories are never sent. The sanitiser validates every value (enums, tokens, UUID, bounded ints) and drops what fails. The client no longer sends a timestamp. |
| Telemetry lifecycle | Opt-in by default with a one-time consent question; opting out discards queued events; enabling at runtime starts the worker; shutdown is bounded to ~1 s; endpoints must be `https`. |
| New metrics | `api_ms`, `render_ms`, `is_ocr_empty`, `is_low_confidence`, `last_session_clean` (lock-file crash detection) and views for p50/p95 latency, D7 retention and crash-free rate. |
| Supabase | `schema.sql` fixed (invalid `FILTER` syntax), `CHECK` constraints on every column, revoked table privileges, `security_invoker` views revoked from the app roles, idempotent upgrade from v2.1. |
| Concurrency | `Glossary.reload()` is atomic with `save()` (lost-update race); hotkey callbacks emit Qt signals instead of touching widgets on the keyboard thread; `WorkerSignals` no longer has the overlay as Qt parent; stuck translation threads are capped; Tesseract calls have a timeout. |
| Correctness | Re-translate hides the overlay before grabbing the screen; glossary export uses the active target language; a transient read error no longer empties the in-memory glossary. |
| Exports | CSV cells that start with `=`, `+`, `-`, `@` are neutralised (formula injection); Markdown output escapes HTML, links and table breakers. |
| Packaging | Frozen builds keep data in `%APPDATA%\ContextualUITranslator`; bundled Tesseract (`vendor/tesseract`) with `TESSDATA_PREFIX`; SHA-256 checksums; `make_release_zip.py` writes forward-slash paths; bounded dependency versions; CI on Windows + Linux. |
| Config | Environment-supplied Supabase values are never persisted; `--check` redacts the device id and key; default clipboard hotkey is `ctrl+shift+f9` (not "paste as plain text"); new `save_history` switch. |
| Tests | 352 tests (was 279): privacy, opt-out, bounded shutdown, schema contract, glossary race, CSV injection, config paths, repo hygiene and static Qt-threading contracts. |

## v2.3.0: automatic Pinyin and read-aloud

| Area | Change |
| :-- | :-- |
| Pinyin | New `core/pronunciation.py` (Qt-free): `to_pinyin()` (tone marks, optional `pypinyin`, empty string when the package is missing) and `guess_tts_lang()`. `HybridTranslator` fills `TranslationResult.pinyin` on the glossary, Google and cache paths: a curated glossary value is kept, otherwise the Chinese side (decided by the same `chinese_side()` rule the cards use) is annotated. History cards created before this version are annotated on display. |
| Save | `+ Save` stores the Pinyin in the user's glossary entry. The bundled `database.json` is untouched. |
| Read aloud | New `ui/tts.py`: `SpeechEngine` runs a constant PowerShell program (`-EncodedCommand`) with `System.Speech`; the text arrives on stdin as UTF-8, the voice hint is allow-listed and travels in an environment variable, `shell=False`, `CREATE_NO_WINDOW`. A new utterance terminates the previous process; `stop()` is bounded to 0.3 s; no-op on non-Windows / without PowerShell. |
| UI | A `🔊` button on the source row and on the translation row of every card (live results and history), styled with the Copy-button tokens (WCAG AA verified in both themes). One shared engine; closing the result window or exiting stops the speech first. |
| Telemetry | New `tts_play` feature event with `detail` = `source` or `target` (never text); `core/telemetry.py`, `schema.sql`, the privacy page and the contract tests are in sync. |
| Diagnostics | Uncaught exceptions are now also written to the local `app.log` (previously only to stderr, which a windowed `.exe` does not have, so a failing button handler failed silently). |
| Packaging | `pypinyin` added to `requirements.txt`; `build.spec` collects its submodules and data so the frozen build generates Pinyin offline. |

## v2.4.0: two stores (Database / Glossary), safe saving, offscreen UI tests

Implements hand-over prompt 1/2 (WP0 and WP1). The popup toolbar (Save / Export on the scan), the
window system and everything in prompt 2 are **not** part of this release.

| Area | Change |
| :-- | :-- |
| Crash | `GlossaryEntryEditor` called the non-existent `QComboBox.setCurrentData()`; editing (or double-clicking) any Global / context-less entry raised `AttributeError` (7 times in the owner's `app.log`). Now `setCurrentIndex(findData())`. Regression-tested offscreen and by a static guard in `test_repo_hygiene.py`. |
| Stores | `Glossary(path, kind="database" \| "glossary")`. `services.database` = seed `database.json`; `services.glossary` = user `glossary.json` (IDs `GL_0001`, metadata `created / updated / origin / app / uses / note / starred / src_lang`). `glossary.json` is created by the first successful save, never at startup. The default `kind` is `"database"`, so existing callers and tests are unchanged. |
| Schema | One definition of "what is a language": `NON_LANGUAGE_KEYS`, `entry_languages()`, `entry_pair()`, `entry_pinyin()` in `core/glossary.py`. The four copies of the reserved-key set (glossary, exporter, dialog x2) are gone and a test fails if one reappears. A key now counts as a language only if it looks like a language code, so metadata can never be mistaken for one. |
| Lookup | `HybridTranslator([glossary, database])`: best of `(adjusted, base, context matched, store priority)`; the Glossary wins ties (`LOOKUP_ORDER`, decision D1). Badge `Glossary • 95%` vs `Local DB • 95%` (`TranslationResult.origin`). Telemetry `glossary_hit` is still one boolean, so **no schema change**. A Glossary entry that wins a lookup gets `uses += 1` (never fatal). |
| Merge | **Context-aware** (bug fix): match on text *and* equal context set; *Branch* (IDE) / *Branch* (Office) are two entries. Matching is in the source or target language, so the reverse direction does not duplicate. New `save_translation() -> SaveOutcome(entry_id, action)`; `add_entry` / `merge_entry` are thin wrappers. Saving the same thing twice is idempotent: the file is not rewritten. |
| Clean text | `TranslationResult.clean_source / clean_translated` (`core.text_utils.clean_ui_text`) remove `…` and the shortcut, including the `Mở…  (Ctrl+O)` form the Local-DB path renders. Save stores those. Side effect of `decompose_ui_text(...).core`: a trailing full stop is not stored either. |
| CRUD | `update_entry` can clear fields (empty string; Pinyin can finally be removed) and set a context list; typed metadata; `delete_many`, `contains`, `touch`, `import_entries` (one save). |
| Safety | Rolling `<file>.bak1..3` before every overwrite; a failed save rolls the memory back (a card that says *Not saved* really is not stored); an unreadable file at startup is never overwritten and a corrupt one is moved to `.corrupt`; temp-file + `os.replace` under the lock as before. |
| UI | Overlay *+ Save* uses `save_translation` (card shows *✓ Saved* / *✓ Already saved* / *Not saved*). Glossary Manager shows the user Glossary, has *Import from Database…* (D3); new tray item *Database Manager…* opens the same dialog over `database.json` (*Open database.json* stays). Dialog uses `entry_pair`, so zh→en entries display correctly, multi-context entries keep all domains when edited, and unknown domains (e.g. *academic*) are not silently turned into Global. |
| Repo | Removed `config.json`, `app.log`, `history.json`, `session.lock`, caches; `database.json` is the 31 curated entries (the owner's test entry `skibiid` is gone). `test_verify_zip_flags_backslashes_and_user_data` was mis-indented outside its class (it asked pytest for a fixture called `self`); fixed. `glossary.json` and `*.bak*` are ignored / never zipped. |
| Tests | `tests/test_glossary_stores.py` (Qt-free) and `tests/ui/` (pytest-qt, offscreen; skipped when PyQt5 / pytest-qt are absent). CI: `test` (unchanged), `lint` (ruff, narrow rules) and `ui` (windows-latest, Python 3.12). |

Changed behaviour you may notice: importing a file whose rows have no context no longer merges into an
existing entry that has a context (`test_json_list_format` was updated, a test for the new rule added).
Known limitation: `guess_lang_code()` still labels every Latin-script text `en`; the pipeline only knows the
source language for Glossary / Database hits (`TranslationResult.src_lang`), because `deep-translator` does
not expose Google's detected language.

### v2.4.0, part 2 (WP2 to WP7)

| WP | Change |
| :-- | :-- |
| text / language | `core/text_utils.clean_for_glossary`: always strips the shortcut and the ellipsis; a trailing period only when the text has 3 words or fewer (`"Print..   Ctrl+P"` -> `Print`, `"This is a sentence."` stays). Used for both sides of a saved pair. New `core/langguess.py`: (1) a Glossary / Database hit knows its source language, (2) otherwise the script decides, (3) Latin text only when the function-word heuristic is confident, else `src_lang = "und"` (shown as a `?` chip in the manager), (4) a save is **never** skipped as "source and target look identical" when the texts differ: the guess was wrong, so `und`. `und` matches any language when looking for an existing entry, so it never duplicates a concrete-language entry. Limitation: the heuristic is a few hundred function / UI words per language, not a language model; short ambiguous strings (`Menu`, `Cache`) stay `und`. |
| WP2 | Toolbar `[Re-scan v] [Export v] [Glossary] ...... [Save]` on one row, Save last after the stretch (checked at 360 px in both themes). **Save** saves every successful result shown through one path (`core/save_service.save_results`, one file write); idempotent (`Saved 3` / `Already saved` / `Saved 2 - 1 failed`); label `Save (N)`; Ctrl+S; inline `StatusLine` (no tray balloons for primary feedback). The per-card `+ Save` uses the same function, appears on **all** successful cards (Local DB, Glossary, Google, Cache) and starts as `Saved` when the pair is already in the Glossary. **Export** = exactly the successful results shown (menu: Anki CSV, Markdown, JSON, copy as table; `core/exporter.scan_rows`), never a database. Tray *Export Glossary...* exports the user Glossary with a pair chooser (all pairs -> `Source_Lang` / `Target_Lang` columns). Tray left click -> Glossary Manager, double click -> capture. Telemetry: one `save_to_glossary` event per Save press, no counts. Fixes: no `checked` bool into `emit()`, no `pin_toggle` event at construction. |
| WP4 | `ui/zorder.py` + `ui/pinnable.py` (mixin used by the popup and both manager windows). Unpinned: goes behind the clicked window (directly behind the foreground window, not just `HWND_NOTOPMOST`), unless the new foreground window belongs to this process; pinned: stays on top. The first show of an unpinned popup is temporarily topmost. Resize from all four edges and corners (6 px zones, correct cursors) plus a grip glyph; `startSystemMove` for dragging. Geometry persisted per screen (`overlay_geometry`, `glossary_geometry`, `database_geometry`). New setting *When the popup is not pinned: move behind other windows / stay on top*. |
| WP3 | The Glossary / Database managers are **non-modal top-level windows** (native title bar: double-click maximises, snap layouts work, F11 full screen, Esc leaves it), one instance per mode, pinnable. Columns ID, Source, Translation, Pair (language chips, `?` for undetermined), Pinyin, Context, Added, Uses, Starred; all resizable / movable, header state persisted, sorting with the id in `Qt.UserRole`. *View as* by language pair. Editor: source / target language, multi-context list, note, star, Pinyin auto-fill, *All translations* table; editing keeps every other language and key. Duplicate, multi-delete, Undo / Redo (20), Export of selected / filtered / all rows, context menu, debounced search over all languages and Pinyin, live refresh while Save runs in the popup (`Glossary.add_listener`, bridged by a signal; 1 s poll for external edits). Database mode: banner, *Reset to bundled...* (backup + undoable). |
| WP5 | Re-scan is a split button (Smart / same snapshot / live / new area) and always updates the **same** window. The last capture is kept in memory only (Settings -> Privacy, default on). Smart compares the live grab with the snapshot (`core/rescan.py`): blank or strongly different -> the snapshot is used and the status line says so; a live grab with no text falls back to the snapshot. The fixed 120 ms sleep is replaced by: hide, wait until hidden, `DwmFlush` (or `WDA_EXCLUDEFROMCAPTURE` while grabbing, feature-detected). Busy state on the button, inline result ("Re-scanned - 4 lines" / "Nothing found"), DEBUG log of grab size and 64x64 hashes. Clipboard sessions re-translate the stored text; history windows disable the button. Reproduction of the owner's report is **not** done here (see report): H1 (transient menu) is what Smart / snapshot address. |
| WP6 | Shared limiter (4 req/s, `RateLimiter`), exponential back-off with jitter (3 tries within the timeout budget), a rate-limited batch no longer falls back to one request per line, 30 s failure cache per (text, target), `ErrorKind` (`RATE_LIMIT` / `NETWORK` / `BAD_RESPONSE`, classifier pluggable), kind-specific error text, **Retry** button (only the failed lines; one automatic retry for rate limits). History: no identical record within 60 s, time stored as `YYYY-MM-DD HH:MM`, old `DD/MM HH:MM` still readable (`parse_history_time`). |
| WP7 | `database.json`: Pinyin of UI_001 (`rèn wù`), UI_007 and UI_002 (lower case, one syllable per character); a test compares every curated Pinyin with pypinyin (skipped when it is not installed). A once-per-session tray message "Something went wrong - details in app.log" from the uncaught-exception hook. README split into Database / Glossary. |
