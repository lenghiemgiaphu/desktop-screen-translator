# Privacy and telemetry

This app reads your screen, so the rules are strict and checked by tests. This page says exactly
what leaves your computer, in which situation, and how that is enforced.

## 1. What leaves your machine

| Data | Where it goes | When |
| :-- | :-- | :-- |
| **Text of the lines to translate** (only those not answered by the glossary or the cache) | Google Translate, over HTTPS, via `deep-translator` (an unofficial endpoint) | Every time you translate something that is not in your glossary |
| **Usage statistics** (numbers and enums, section 2) | *The developer's* Supabase project, over HTTPS | **Only** if you opted in **and** a Supabase URL + key are configured |
| Screenshots, clipboard content, history, glossary, settings | **Nowhere.** They stay on your computer | Never transmitted |
| **Text read aloud** (the `🔊` buttons) and generated **Pinyin** | **Nowhere.** Speech is produced by a local Windows PowerShell process that receives the text through its standard input; Pinyin is computed locally by `pypinyin` | Never transmitted |

Be aware of the first row: if a screen shows something you must not send to a third party (a password
manager, a private message), do not translate it. Glossary hits are answered locally and offline.
The released `.exe` ships with **no** Supabase project configured, so by default no statistics are
sent at all.

### 1.0 What v3.1 stores and what it never sends

| Data | Where | Notes |
| :-- | :-- | :-- |
| Translation memory `tm.sqlite` | your computer only | *Templates* of translated UI lines (`{0} files changed` -> its translation), language, domain, engine id. Concrete numbers, file names and paths are **not** stored. On disk only when `tm_persist` allows it (default: follows *Keep a local history*). Never stored while a sensitive application is in front. Clear it in Settings > Privacy. |
| `corrections.json` | your computer only | Your corrections and OCR fixes; counters are keyed by a hash of the normalised text. Clear it in Settings > Privacy. |
| Window title, address-bar host, URL | **nowhere** | Used only to pick the domain; not logged, not stored, not in telemetry. The optional address-bar read (`web_context_uia`, off) keeps only the host name for 2 seconds. |
| Site name (e.g. "GitHub") | AI engines **only** if *Share the short site name with AI engines* is ticked (off) | AI engines otherwise receive the domain only. |
| Selected text | the translation engines you enabled, like any other recognised text | The copy fallback sends Ctrl+C to the foreground application, which may leave an entry in Windows clipboard history; the app restores your clipboard and marks the restore so that it stays out of history. *UI Automation only* never touches the clipboard. |
| Sensitive applications (password managers) | - | No history record, no translation-memory file, **no online engine** (only the Glossary / Packs / Database / an offline engine answer). Telemetry gets no new field in v3.1 (the `Source` enum is unchanged: a memory answer reports `cache`). |

### 1.1 Translation engines (v3.0)

The first row above describes the default (Google only). Every other engine is **off** until you enable it in
*Settings -> Translation engines*, where each engine shows whether it sends text off the computer. Lines are tried
on the enabled engines in order; the glossary, the database and the cache are always asked first and never leave the machine.

| Engine | Text leaves the computer? | What is sent | Key |
| :-- | :-- | :-- | :-- |
| Offline | no | nothing; a downloaded model runs locally. Only the *Download* button in Settings contacts huggingface.co, which sees your IP address and the name of the model, never a text | none |
| Google | yes | the line text | none |
| MyMemory | yes | the line text and language pair (and the e-mail you typed, if any) | none |
| LibreTranslate | only if the server is not yours | the line text to the endpoint you configured | optional |
| DeepL | yes | the line text; the application name as DeepL's `context` | yours |
| Azure Translator | yes | the line text | yours |
| Google Cloud (API key) | yes | the line text | yours |
| AI (Anthropic / OpenAI-compatible) | yes, unless the endpoint is `localhost` | the line text, the application name, the domain, the text kind and the stored glossary terms found in the lines (as hard constraints) | yours |

* **Screenshots are never sent to any engine.** The AI engine receives recognised text only, and the OCR text is
  marked as data in the prompt (it cannot instruct the model).
* **API keys** are kept in the Windows Credential Manager through `keyring`. Without `keyring` they live in memory
  for the session. They are never written to `config.json`, the log, telemetry or the diagnostics report; error
  messages and log lines pass through a redaction that removes every registered key and common key formats
  (tests grep for this).
* **On-screen guide** (only when you press a button of it) reads one area once per look. If a window at one of 15 points of the area is sensitive, nothing is read (same known gap as watch
  mode). The recognised text is compared on this computer and is neither sent nor stored. The label from the instructions you pasted is translated like any other text, so an online engine
  may receive it (only one that the profiles of all programs found in the area allow) and the translation memory may keep it. The pasted instructions stay in memory until the app closes.
* **Watch mode** (only while you run it) reads one area again and again, so what is on the screen can change while it runs. Before and after each grab it
  checks the windows at 15 points of the area and the foreground window. If another application, an unknown window or a sensitive application is found, it pauses
  and drops the picture. Known gap: a window small enough to fit between the points is not noticed. Text goes only to the free engines that are
  switched on and allowed by the application's profile (also to engines with your own key, if you allow that in Settings > Hotkeys), and is not written to the history. The translation memory works as for any other capture.
* **Update check** (opt-in, off): one HTTPS GET to `api.github.com` for the latest release. Nothing is downloaded or installed.
* **Sync folder** (opt-in): a copy of `glossary.json` is written to the folder you choose; what that folder's provider
  (OneDrive, Dropbox ...) does with it is outside this app.
* **Study log** (`study_log.json`): entry ids, dates and grades only; no text. Examples of scanned sentences are
  stored with a term only if you enable *Keep the scanned sentence as an example*.
* **Diagnostics** (Copy diagnostics): redacted; no device id, no text, no keys or endpoints, the Windows user name is replaced by `<user>`. Exception messages are removed and your
  rules are only counted. (Up to 4.1.0 the copied log lines could contain text of failed requests.)
* **Telemetry** is unchanged: no new field or enum value was added in v3.0. A user-defined domain is reported as `general`.

Local files (plain JSON in `%APPDATA%\ContextualUITranslator`, or the project folder when run from
source): `config.json`, `database.json` (glossary), `history.json` (the recognised text of your last
100 captures), `app.log`, `session.lock`. Switch history off in *Settings -> Privacy* or erase it with
*Clear All*. Failed translation requests are logged without their text since 4.1.1; an `app.log` written by an older version
can contain such text until you delete it, and an unexpected error is logged with its full message. Screenshots are processed in memory and never written to disk.

## 2. Usage statistics (opt-in)

* **Off by default.** If a Supabase project is configured, the app asks once on first start
  (*Share* / *No thanks*). The answer is remembered; you can change it any time in *Settings -> Privacy*.
* Turning it off **discards everything still queued** and stops sending immediately.
* Nothing is ever sent unless the endpoint is `https://` (or localhost for development).

Every event carries a random per-install id (`device_uuid`, a UUID generated once, not linked to
you, your name, your machine name or your IP as seen by the app) and the app version. The server
stamps the time (`now()`); the client never sends one. Additional fields per event:

| Table | Fields | Values |
| :-- | :-- | :-- |
| `translation_events` | `source` | `glossary`, `google`, `cache`, `error` |
| | `latency_ms`, `ocr_ms`, `api_ms`, `render_ms` | integers 0-600000 |
| | `line_count` | integer 0-500 |
| | `glossary_hit`, `is_ocr_empty`, `is_low_confidence` | booleans |
| | `context_domain` | `browser`, `ide`, `design`, `office`, `gaming`, `general`, `academic` |
| | `target_lang` | language code such as `vi`, `zh-CN` |
| `feature_events` | `feature` | `pin_toggle`, `domain_lock`, `save_to_glossary`, `history_open`, `glossary_export`, `tts_play` |
| | `detail` | short token such as `on`, `off`, `ide`, `csv`, or (for `tts_play`) `source` / `target`: which side was read, never the text |
| `session_events` | `event` | `start`, `stop` |
| | `duration_s` | integer (session length) |
| | `reason` | reserved short token |
| | `last_session_clean` | boolean: did the previous session exit cleanly? (crash detection) |
| `error_events` | `error_type` | an exception **class name**, e.g. `KeyError` |
| | `stack` | `file.py:line:function` per frame, at most 8 frames |

### Never collected

Screenshots or pixels; recognised, translated or spoken text; Pinyin; clipboard content; window titles;
URLs; process names; file names or directory names (so no `C:\Users\<you>\...`); **exception
messages** (they can embed OCR text or file names); IP addresses (the app does not record or send
one; as with any HTTPS request the server sees the connection address, so use a project that does
not log it, or no telemetry at all); keystrokes.

## 3. How this is enforced

1. **Validated allow-list** (`core/telemetry.py`). Each event is reduced to the fields above and every
   value must pass a strict validator (an enum, a short `[a-z0-9_]` token, a UUID, a bounded integer,
   a frame-shaped line). A value that fails is **dropped, never cleaned**, so free text cannot pass no
   matter what a caller hands in. Unknown keys and tables yield nothing.
2. **Scrubbed errors.** The uncaught-exception hook sends the class name and `basename:line:function`
   frames. The message is never sent and a raw traceback collapses to nothing in the validator.
3. **The database says no as well** (`supabase/schema.sql`): Row Level Security on every table, an
   `INSERT`-only policy for `anon` plus revoked table privileges, and `CHECK` constraints for every
   column (enums, regexes, ranges, lengths; the stack column rejects any path separator). An anon key
   extracted from the app cannot read data, change data or store arbitrary text.
4. **Opt-in, opt-out wins.** Off by default; disabling discards the queue and the worker re-checks the
   flag before every request.
5. **Never in the way.** Sending happens on a daemon thread with a 3-second timeout; shutdown waits at
   most one second even when the network is black-holed. When the queue is full new events are dropped.
6. **Tests.** `tests/test_telemetry.py` feeds a real traceback containing a Windows profile path and an
   OCR-looking message through the pipeline and asserts neither appears; `tests/test_schema_contract.py`
   parses `schema.sql` and compares columns, enums and limits with the Python allow-list;
   `tests/test_repo_hygiene.py` scans the tree for credentials and user data.

## 4. Check it yourself

```bash
python -m unittest tests.test_telemetry tests.test_schema_contract tests.test_repo_hygiene -v
python main.py --check          # shows "Telemetry: off" unless you configured and enabled it
```

`--check` hides the device id and the API key, so its output is safe to paste into an issue.

## 5. Running your own backend

1. Create a Supabase project and run `psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/schema.sql`
   (PostgreSQL 15+; the script is idempotent and upgrades a v2.1 schema in place).
2. Put the project URL (`https://<ref>.supabase.co/rest/v1`) and the **anon** key in `config.json`
   or in `CUT_SUPABASE_URL` / `CUT_SUPABASE_KEY`. Never put the `service_role` key in the app or the repo.
   Values from the environment are not written back to `config.json`.
3. Read the analytics views (`v_translation_summary` with p50/p95 latency, `v_source_breakdown`,
   `v_feature_usage`, `v_session_summary`, `v_crash_free`, `v_d7_retention`, `v_error_summary`) in the
   Supabase dashboard or with the `service_role` key. The views are `security_invoker` and revoked from
   the app roles, so the anon key cannot read them.
4. Decide a retention period and delete old rows (for example monthly). On request, a user's rows can be
   removed by their `device_uuid` (found in their `config.json`).
