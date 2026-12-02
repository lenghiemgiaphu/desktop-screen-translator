"""Python <-> SQL contract: what the app can send must match ``supabase/schema.sql``.

No database is needed: the SQL file is parsed. This catches the classes of bug the
pre-release audit found by hand (comment/enum drift, missing columns, invalid
syntax, views readable by anon).
"""
import re
import unittest
from pathlib import Path

from core import telemetry

SCHEMA = (Path(__file__).resolve().parent.parent / "supabase" / "schema.sql").read_text(encoding="utf-8")
CODE = re.sub(r"--[^\n]*", "", SCHEMA)                       # SQL without comments
TABLES = tuple(telemetry._FIELDS)


def columns(table: str) -> dict:
    match = re.search(r"create table if not exists public\.%s \((.*?)\n\);" % table, CODE, re.S)
    assert match, table
    cols = {}
    for line in match.group(1).splitlines():
        m = re.match(r"\s{4}(\w+)\s+(bigint|text|integer|boolean|timestamptz)\b", line)
        if m:
            cols[m.group(1)] = m.group(2)
    return cols


def constraint(table: str) -> str:
    match = re.search(r"alter table public\.%s add constraint \w+ check \((.*?)\) not valid;" % table, CODE, re.S)
    assert match, f"no CHECK constraint on {table}"
    return match.group(1)


class SchemaContractTests(unittest.TestCase):
    def test_every_telemetry_field_has_a_column_and_vice_versa(self):
        for table in TABLES:
            sendable = set(telemetry._FIELDS[table]) | set(telemetry._COMMON_FIELDS)
            cols = set(columns(table)) | self._added_columns(table)
            self.assertEqual(sendable, cols - {"id", "ts"}, table)

    @staticmethod
    def _added_columns(table: str) -> set:
        return set(re.findall(r"alter table public\.%s add column if not exists (\w+)" % table, CODE))

    def test_column_types_match_validators(self):
        kinds = {"bool": "boolean"}
        for table in TABLES:
            cols = columns(table)
            for field, kind in telemetry._FIELDS[table].items():
                if field not in cols:
                    continue            # added by the upgrade path; covered above
                expected = "integer" if kind.startswith("int:") else kinds.get(kind, "text")
                self.assertEqual(cols[field], expected, f"{table}.{field}")

    def test_enum_values_are_identical(self):
        enum_fields = {"source": "source", "context_domain": "domain", "feature": "feature", "event": "event"}
        for table in TABLES:
            check = constraint(table)
            for field, enum in enum_fields.items():
                if f"enum:{enum}" not in telemetry._FIELDS[table].get(field, ""):
                    continue
                match = re.search(r"\b%s in\s*\(([^)]*)\)" % field, check)
                self.assertTrue(match, f"{table}.{field} has no IN (...) check")
                self.assertEqual(set(re.findall(r"'([^']+)'", match.group(1))),
                                 set(telemetry._ENUMS[enum]), f"{table}.{field}")

    def test_integer_limits_are_identical(self):
        for table in TABLES:
            check = constraint(table)
            for field, kind in telemetry._FIELDS[table].items():
                if not kind.startswith("int:"):
                    continue
                m = re.search(r"coalesce\(%s, 0\)\s+between 0 and (\d+)" % field, check)
                self.assertTrue(m, f"{table}.{field} has no range check")
                self.assertEqual(int(m.group(1)), int(kind[4:]), f"{table}.{field}")

    def test_no_table_can_store_free_text_or_content(self):
        forbidden = {"message", "text", "ocr_text", "translated", "clipboard", "window_title", "url", "path"}
        for table in TABLES:
            self.assertFalse(forbidden & set(columns(table)), table)

    def test_every_table_has_rls_and_an_insert_only_anon_policy(self):
        loop = re.search(r"foreach t in array array\[([^\]]*)\]", CODE)
        self.assertEqual(set(re.findall(r"'(\w+)'", loop.group(1))), set(TABLES))
        self.assertIn("enable row level security", CODE)
        self.assertIn("for insert to anon with check (true)", CODE)
        self.assertIn("revoke all on public.%I from anon, authenticated", CODE)
        self.assertIn("grant insert on public.%I to anon", CODE)
        self.assertNotRegex(CODE, r"for\s+(select|update|delete|all)\b")
        self.assertNotRegex(CODE, r"grant\s+(select|update|delete|all)\b")

    def test_views_are_not_readable_by_anon(self):
        views = re.findall(r"create or replace view public\.(\w+)\s+with \(security_invoker = true\)", CODE)
        self.assertGreaterEqual(len(views), 6)
        self.assertEqual(len(views), len(re.findall(r"create or replace view", CODE)),
                         "every view must be security_invoker")
        revoked = re.search(r"foreach v in array array\[([^\]]*)\]", CODE).group(1)
        self.assertEqual(set(re.findall(r"'(\w+)'", revoked)), set(views))

    def test_views_report_the_documented_metrics(self):
        for needle in ("percentile_cont(0.5)", "percentile_cont(0.95)", "p50_latency_ms", "p95_latency_ms",
                       "d7_retention_pct", "crash_free_pct", "last_session_clean", "is_low_confidence"):
            self.assertIn(needle, CODE)

    def test_known_invalid_syntax_is_gone(self):
        self.assertNotIn("count(filter", CODE)                       # audit: invalid aggregate FILTER
        self.assertEqual(CODE.count("("), CODE.count(")"))
        self.assertEqual(len(re.findall(r"\$\$", CODE)) % 2, 0)

    def test_upgrade_path_is_idempotent(self):
        self.assertIn("drop view if exists", CODE)
        self.assertIn("drop constraint if exists", CODE)
        self.assertIn('drop policy if exists "anon insert only"', CODE)
        self.assertIn("drop column if exists message", CODE)

    def test_client_never_supplies_the_timestamp(self):
        for table in TABLES:
            self.assertNotIn("ts", telemetry._FIELDS[table])
            self.assertEqual(columns(table)["ts"], "timestamptz")
        self.assertEqual(len(re.findall(r"ts\s+timestamptz not null default now\(\)", CODE)), len(TABLES))


if __name__ == "__main__":
    unittest.main()
