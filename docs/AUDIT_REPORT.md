# Pre-release audit (v2.1.0 -> v2.2.0)

An adversarial review of the release candidate covering privacy, concurrency, packaging and the truthfulness
of the documentation. This file records what was found, how each issue was reproduced, and how it was fixed.
All findings below are **fixed in v2.2.0** and have a regression test unless noted.

**Method.** Full read of `core/`, `ui/`, `main.py`, `config.py`, `build.spec`, `supabase/schema.sql`, the docs
and the tests; execution of the test suite and of `scripts/benchmark.py`; targeted scripts to reproduce
suspected bugs (marked **reproduced**).

**Baseline.** 279 tests passed; the benchmark table in the README reproduced exactly (CER / WER) with the
documented command.

## P0: privacy / release blockers

| # | Finding | Evidence | Fix |
| :-- | :-- | :-- | :-- |
| P0-1 | **Error telemetry leaked paths and text.** `error_events.message` was `str(exc)` and `stack` the full traceback; the sanitiser only truncated. A `FileNotFoundError` for `C:\Users\<name>\...` or a `ValueError` quoting OCR text went out unchanged, contradicting "no file names". | **reproduced** | `exception_payload()` sends the class name and `file.py:line:function` frames. `message` is gone from the allow-list and the schema. Every field is validated (enum / token / UUID / bounded int); failing values are dropped. |
| P0-2 | **`supabase/schema.sql` did not execute and was weaker than documented.** `count(filter (*, glossary_hit))` is invalid SQL; no `CHECK` constraints (an extracted anon key could store arbitrary rows); the analytics views run with owner rights and, under Supabase's default grants, are readable through the API. | static (no PostgreSQL available in the audit sandbox) | Valid SQL; `CHECK` on every column; table privileges revoked from `anon`/`authenticated` except `INSERT`; views are `security_invoker` and revoked; idempotent (`drop ... if exists`, `NOT VALID` constraints) so it upgrades a v2.1 database. `tests/test_schema_contract.py` parses the file and compares it with the Python allow-list. |

## P1: functional / packaging

| # | Finding | Evidence | Fix |
| :-- | :-- | :-- | :-- |
| P1-1 | Opting out did not stop events already queued (5 of 5 were sent); enabling at runtime never started the worker. | **reproduced** | `set_enabled(False)` drains the queue; the worker re-checks the flag per event; `set_enabled(True)` starts the worker. |
| P1-2 | Exiting while offline blocked the GUI thread for ~5 s (flush + stop + join) plus up to 2 s of pool wait. | **reproduced** (5.00 s measured) | `stop(timeout=1.0)` is the only wait; request timeout 3 s; pool wait 1 s. |
| P1-3 | `Glossary.reload()` read the file outside the lock; a concurrent `save()` was overwritten by the stale copy and then lost on disk. A non-object JSON file emptied the in-memory glossary. | **reproduced** (deterministic interleaving) | Read-and-swap under the lock; unreadable / non-object files keep the in-memory copy. |
| P1-4 | CSV export wrote OCR text starting with `=`, `+`, `-`, `@` unchanged (spreadsheet formula injection). | **reproduced** | `csv_safe()` prefixes a quote (plain numbers such as `+84 912 345 678` stay readable). Markdown export escapes HTML, links and table breakers. |
| P1-5 | A frozen build wrote its data next to the `.exe`: under `Program Files` or on a read-only drive settings were silently lost and the unguarded `shutil.copy` of the seed glossary crashed start-up (windowed build: no message). | static | Data in `%APPDATA%\ContextualUITranslator`; the seed copy is guarded; unwritable folders fall back to a temp dir. Bundled Tesseract (`vendor/tesseract`) is found via `_MEIPASS` and `TESSDATA_PREFIX` is set. |
| P1-6 | "Re-translate" grabbed the screen without hiding the result window; a pinned or clamped window covering the region made it OCR its own translation. | static (needs Windows to observe) | The window hides, the desktop repaints, then the region is captured. |
| P1-7 | Hotkey callbacks for re-translate and clipboard ran on the `keyboard` hook thread and created Qt widgets there. | static | The callbacks emit signals (queued onto the GUI thread), as the capture hotkey already did. |

## P2: accuracy, UX, documentation

| Finding | Fix |
| :-- | :-- |
| Telemetry `source` values (`google`, ...) differed from the schema comment and the tests (`"Google"`); `pinned=` / `domain=` extras were silently dropped so `feature_events.detail` was empty. | Single enum shared by code, schema and tests; features send `detail`. |
| Requested metrics were missing: `api_ms`, `render_ms`, `is_ocr_empty`, `is_low_confidence`, `last_session_clean`, p50/p95, D7 retention, crash-free rate. | Added, with `core/pipeline_events.py`, `core/session_guard.py` and new views. |
| `--check` printed the device id and API key. | Redacted. |
| Telemetry was on by default for a screen-capture app. | Opt-in with a one-time consent question. |
| `history.json` could not be disabled. | *Settings -> Privacy -> Keep a local history*. |
| Glossary export was hard-wired to English -> Vietnamese. | Uses the active target language. |
| Default clipboard hotkey `Ctrl+Shift+V` collided with "paste as plain text"; the setting was labelled "image" although it translates text; two hotkeys were undocumented. | `Ctrl+Shift+F9`, label fixed, README updated. |
| Environment-supplied Supabase values were written back to `config.json`. | Never persisted. |
| README: stale test count, outdated file tree, incomplete Tesseract bundling advice, no note that results depend on the benchmark seed. | Updated; benchmark claims re-verified. |
| PRIVACY doc claimed "oldest events are dropped" (the newest are), "no file names" (see P0-1) and that `--check` tests telemetry. | Rewritten to match the code. |
| The release zip stored backslash paths (extracts as flat files on Linux / macOS). | `scripts/make_release_zip.py` writes `/`, one top-level folder, no user data. |

## P3: cleanup

Dead helper removed; an internal build-process comment removed from `config.py`; `.gitignore` gained `dist/`, `build/`,
`.env`, `session.lock`; `.gitattributes` and LF line endings; requirements bounded and `rapidfuzz` /
`pyinstaller` listed; the snipper releases its full-screen grabs; Tesseract calls time out after 30 s;
stuck translation threads are capped; endpoints must be `https`; `WorkerSignals` is created without a Qt parent.

## Follow-up found after release (v2.3.0)

The uncaught-exception hook only forwarded to `sys.__excepthook__` (stderr). A windowed `.exe` has no stderr and
`app.log` received nothing, so an exception inside a button handler (export, re-scan, glossary manager) was invisible.
v2.3.0 logs every uncaught exception to the local `app.log` (`tests/test_repo_hygiene.py` guards it).

## What this audit could not verify

* The PostgreSQL script was reviewed and parsed for structure, not executed. Run it with
  `psql -v ON_ERROR_STOP=1 -f supabase/schema.sql` and confirm with the anon key that `GET /rest/v1/v_translation_summary`
  and every `select` return a permission error.
* Qt behaviour (tray, snipper, overlay), Win32 foreground detection, High-DPI / multi-monitor capture, the
  `keyboard` hooks and the PyInstaller build are covered by static contract tests and the manual checklist
  ([`MANUAL_QA.md`](MANUAL_QA.md)), not by automated execution.
* OCR accuracy is measured on synthetic images on Linux only.
