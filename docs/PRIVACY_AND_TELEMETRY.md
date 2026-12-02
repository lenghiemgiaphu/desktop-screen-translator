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

Local files (plain JSON in `%APPDATA%\ContextualUITranslator`, or the project folder when run from
source): `config.json`, `database.json` (glossary), `history.json` (the recognised text of your last
100 captures), `app.log`, `session.lock`. Switch history off in *Settings -> Privacy* or erase it with
*Clear All*. Screenshots are processed in memory and never written to disk.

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
