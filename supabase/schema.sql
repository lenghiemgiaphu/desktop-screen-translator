-- Contextual UI Screen Translator — telemetry schema (Supabase / PostgreSQL 15+)
--
-- Privacy-first design
--   * The app authenticates with the *anon* key and may only INSERT.
--   * Row Level Security is enabled on every table and `anon` has an INSERT
--     policy only. Table privileges are ALSO revoked (defence in depth), so even
--     a mistakenly added policy could not expose a SELECT / UPDATE / DELETE.
--   * Every column is constrained (enums, regexes, ranges, lengths): an anon key
--     extracted from the app cannot be used to store arbitrary text or huge rows.
--   * No table has a column for captured text, translations, clipboard, window
--     titles, URLs or file paths. Error rows hold an exception *class name* and
--     `file.py:line:function` frames only.
--   * `ts` is stamped by the database (`now()`); the client never sends a time.
--   * The analytics views are `security_invoker` and revoked from anon /
--     authenticated, so only the dashboard / `service_role` can read them.
--
-- Apply (stops at the first error):
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/schema.sql
-- or paste into the Supabase SQL editor. The script is idempotent: running it
-- again, or on top of the v2.1 schema, upgrades in place (new constraints are
-- added NOT VALID, i.e. they apply to new rows and never fail on old data).
--
-- Contract: `tests/test_schema_contract.py` checks that every field the app can
-- send exists here with a compatible CHECK, so Python and SQL cannot drift.

-- ---------------------------------------------------------------------------
-- translation_events — one row per OCR + translation pipeline run
-- ---------------------------------------------------------------------------
create table if not exists public.translation_events (
    id                bigint generated always as identity primary key,
    device_uuid       text        not null,
    app_version       text,
    ts                timestamptz not null default now(),
    source            text,      -- dominant answer source: glossary | google | cache | error
    latency_ms        integer,   -- end-to-end pipeline latency (OCR + translation)
    ocr_ms            integer,   -- OCR stage
    api_ms            integer,   -- translation stage (glossary + cache + Google)
    render_ms         integer,   -- time to build the result cards in the overlay
    line_count        integer,   -- number of translated lines
    glossary_hit      boolean,   -- the glossary answered at least one line
    is_ocr_empty      boolean,   -- an image was captured but OCR found no text
    is_low_confidence boolean,   -- mean OCR word confidence below 60
    context_domain    text,      -- browser | ide | design | office | gaming | general | academic
    target_lang       text       -- target language code, e.g. "vi"
);
-- upgrade path from the v2.1 schema
alter table public.translation_events add column if not exists api_ms integer;
alter table public.translation_events add column if not exists render_ms integer;
alter table public.translation_events add column if not exists is_ocr_empty boolean;
alter table public.translation_events add column if not exists is_low_confidence boolean;

alter table public.translation_events drop constraint if exists translation_events_sane;
alter table public.translation_events add constraint translation_events_sane check (
    device_uuid ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    and (app_version is null or app_version ~ '^[0-9A-Za-z.+-]{1,20}$')
    and (source is null or source in ('glossary', 'google', 'cache', 'error'))
    and (context_domain is null or context_domain in
         ('browser', 'ide', 'design', 'office', 'gaming', 'general', 'academic'))
    and (target_lang is null or target_lang ~ '^[a-z]{2,3}(-[A-Za-z]{2,4})?$')
    and coalesce(latency_ms, 0) between 0 and 600000
    and coalesce(ocr_ms, 0)     between 0 and 600000
    and coalesce(api_ms, 0)     between 0 and 600000
    and coalesce(render_ms, 0)  between 0 and 600000
    and coalesce(line_count, 0) between 0 and 500
) not valid;

create index if not exists translation_events_ts_idx on public.translation_events (ts);
create index if not exists translation_events_device_idx on public.translation_events (device_uuid);

-- ---------------------------------------------------------------------------
-- feature_events — which optional features are used (never their content)
-- ---------------------------------------------------------------------------
create table if not exists public.feature_events (
    id          bigint generated always as identity primary key,
    device_uuid text        not null,
    app_version text,
    ts          timestamptz not null default now(),
    feature     text        not null,  -- pin_toggle | domain_lock | save_to_glossary | history_open | glossary_export | tts_play
    detail      text                   -- short token: on/off, a domain name, csv/md, source/target (tts_play) ...
);

alter table public.feature_events drop constraint if exists feature_events_sane;
alter table public.feature_events add constraint feature_events_sane check (
    device_uuid ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    and (app_version is null or app_version ~ '^[0-9A-Za-z.+-]{1,20}$')
    and feature in ('pin_toggle', 'domain_lock', 'save_to_glossary', 'history_open', 'glossary_export', 'tts_play')
    and (detail is null or detail ~ '^[a-z0-9_]{1,24}$')
) not valid;

create index if not exists feature_events_ts_idx on public.feature_events (ts);

-- ---------------------------------------------------------------------------
-- session_events — app start / stop, with crash detection
-- ---------------------------------------------------------------------------
create table if not exists public.session_events (
    id                 bigint generated always as identity primary key,
    device_uuid        text        not null,
    app_version        text,
    ts                 timestamptz not null default now(),
    event              text        not null,  -- start | stop
    duration_s         integer,               -- on stop: session length in seconds
    reason             text,                  -- reserved short token
    last_session_clean boolean                -- on start: did the previous session exit cleanly? (null = unknown)
);
alter table public.session_events add column if not exists last_session_clean boolean;

alter table public.session_events drop constraint if exists session_events_sane;
alter table public.session_events add constraint session_events_sane check (
    device_uuid ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    and (app_version is null or app_version ~ '^[0-9A-Za-z.+-]{1,20}$')
    and event in ('start', 'stop')
    and coalesce(duration_s, 0) between 0 and 31536000
    and (reason is null or reason ~ '^[a-z0-9_]{1,24}$')
) not valid;

create index if not exists session_events_ts_idx on public.session_events (ts);
create index if not exists session_events_device_idx on public.session_events (device_uuid);

-- ---------------------------------------------------------------------------
-- error_events — uncaught exceptions, metadata only
-- ---------------------------------------------------------------------------
create table if not exists public.error_events (
    id          bigint generated always as identity primary key,
    device_uuid text        not null,
    app_version text,
    ts          timestamptz not null default now(),
    error_type  text        not null,  -- exception class name, e.g. "KeyError"
    stack       text                   -- "file.py:line:function" per frame; no paths, no messages
);
-- v2.1 stored the free-text exception message; v2.2 never sends it (it can hold OCR text / paths)
alter table public.error_events drop column if exists message;

alter table public.error_events drop constraint if exists error_events_sane;
alter table public.error_events add constraint error_events_sane check (
    device_uuid ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    and (app_version is null or app_version ~ '^[0-9A-Za-z.+-]{1,20}$')
    and error_type ~ '^[A-Za-z_][A-Za-z0-9_.]{0,79}$'
    -- frames only: no path separators anywhere, no raw "File ..." traceback lines
    and (stack is null or (char_length(stack) <= 1500 and stack !~ '[\\/]' and stack !~ 'File '))
) not valid;

create index if not exists error_events_ts_idx on public.error_events (ts);

-- ---------------------------------------------------------------------------
-- Row Level Security: anon may INSERT, nothing else
-- ---------------------------------------------------------------------------
do $$
declare
    t text;
begin
    foreach t in array array['translation_events', 'feature_events', 'session_events', 'error_events']
    loop
        execute format('alter table public.%I enable row level security', t);
        execute format('drop policy if exists "anon insert only" on public.%I', t);
        execute format('create policy "anon insert only" on public.%I for insert to anon with check (true)', t);
        -- defence in depth: no table privilege other than INSERT for the app roles
        execute format('revoke all on public.%I from anon, authenticated', t);
        execute format('grant insert on public.%I to anon', t);
    end loop;
end $$;

-- ---------------------------------------------------------------------------
-- Analytics views (read them in the dashboard / with the service_role key)
-- ---------------------------------------------------------------------------

-- Drop every view first: `create or replace view` cannot rename or remove columns, so
-- an upgrade from v2.1 would fail. (v_daily_activity is superseded by v_session_summary.)
drop view if exists public.v_translation_summary, public.v_source_breakdown, public.v_feature_usage,
                    public.v_session_summary, public.v_crash_free, public.v_d7_retention,
                    public.v_error_summary, public.v_daily_activity;

-- Daily translation volume, latency percentiles (p50 / p95) and quality rates
create or replace view public.v_translation_summary with (security_invoker = true) as
select date_trunc('day', ts)                                                   as day,
       count(*)                                                                as translations,
       count(distinct device_uuid)                                             as devices,
       round((percentile_cont(0.5)  within group (order by latency_ms))::numeric, 0) as p50_latency_ms,
       round((percentile_cont(0.95) within group (order by latency_ms))::numeric, 0) as p95_latency_ms,
       round(avg(ocr_ms)::numeric, 0)                                          as avg_ocr_ms,
       round(avg(api_ms)::numeric, 0)                                          as avg_api_ms,
       round(avg(render_ms)::numeric, 0)                                       as avg_render_ms,
       round(100.0 * (count(*) filter (where glossary_hit))      / nullif(count(*), 0), 1) as glossary_hit_pct,
       round(100.0 * (count(*) filter (where is_ocr_empty))      / nullif(count(*), 0), 1) as ocr_empty_pct,
       round(100.0 * (count(*) filter (where is_low_confidence)) / nullif(count(*), 0), 1) as low_confidence_pct
from public.translation_events
group by 1
order by 1 desc;

-- Which answer source serves the requests, per domain
create or replace view public.v_source_breakdown with (security_invoker = true) as
select coalesce(context_domain, 'unknown') as context_domain,
       coalesce(source, 'none')            as source,
       count(*)                            as translations,
       round((percentile_cont(0.5) within group (order by latency_ms))::numeric, 0) as p50_latency_ms
from public.translation_events
group by 1, 2
order by 1, 3 desc;

-- Feature usage
create or replace view public.v_feature_usage with (security_invoker = true) as
select feature,
       coalesce(detail, '-')       as detail,
       count(*)                    as uses,
       count(distinct device_uuid) as devices
from public.feature_events
group by 1, 2
order by 3 desc;

-- Sessions per day and average length
create or replace view public.v_session_summary with (security_invoker = true) as
select date_trunc('day', ts)                                              as day,
       count(*) filter (where event = 'start')                            as sessions,
       count(distinct device_uuid)                                        as active_devices,
       round((avg(duration_s) filter (where event = 'stop'))::numeric, 0) as avg_session_s
from public.session_events
group by 1
order by 1 desc;

-- Stability: share of app starts whose PREVIOUS session ended cleanly
create or replace view public.v_crash_free with (security_invoker = true) as
select date_trunc('day', ts)                                                              as day,
       (count(*) filter (where event = 'start' and last_session_clean is not null))       as starts_with_flag,
       (count(*) filter (where event = 'start' and last_session_clean = false))           as previous_session_crashed,
       round(100.0 * (1 - (count(*) filter (where event = 'start' and last_session_clean = false))::numeric
             / nullif((count(*) filter (where event = 'start' and last_session_clean is not null)), 0)), 1)
                                                                                          as crash_free_pct
from public.session_events
group by 1
order by 1 desc;

-- D7 retention: of the devices first seen on a day, how many started the app again exactly 7 days later
create or replace view public.v_d7_retention with (security_invoker = true) as
with starts as (
    select device_uuid, (ts at time zone 'utc')::date as d
    from public.session_events
    where event = 'start'
    group by 1, 2
), first_seen as (
    select device_uuid, min(d) as d0 from starts group by 1
)
select f.d0                                                          as cohort_day,
       count(*)                                                      as new_devices,
       count(s.device_uuid)                                          as returned_on_d7,
       round(100.0 * count(s.device_uuid) / nullif(count(*), 0), 1)  as d7_retention_pct
from first_seen f
left join starts s on s.device_uuid = f.device_uuid and s.d = f.d0 + 7
group by f.d0
order by f.d0 desc;

-- Uncaught errors by class and app version
create or replace view public.v_error_summary with (security_invoker = true) as
select error_type,
       app_version,
       count(*)                    as occurrences,
       count(distinct device_uuid) as devices,
       max(ts)                     as last_seen
from public.error_events
group by 1, 2
order by 3 desc;

-- The views are for the project owner only
do $$
declare
    v text;
begin
    foreach v in array array['v_translation_summary', 'v_source_breakdown', 'v_feature_usage',
                             'v_session_summary', 'v_crash_free', 'v_d7_retention', 'v_error_summary']
    loop
        execute format('revoke all on public.%I from anon, authenticated', v);
    end loop;
end $$;
