"""Unit tests for validate_targets.py, using fake fetchers instead of databases."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import validate_targets as vt  # noqa: E402


def fixed(names):
    return lambda row_id: list(names)


def failing(row_id):
    raise ConnectionError("could not connect to server\nsecond line")


class CheckTests(unittest.TestCase):
    def test_insert_found_once_on_every_target_passes(self):
        results = vt.check(900301, "GG_PG_INSERT", {
            "Oracle 26ai": fixed(["GG_PG_INSERT"]),
            "SQL Server 2022": fixed(["GG_PG_INSERT"]),
            "PostgreSQL 16": fixed(["GG_PG_INSERT"]),
        })
        self.assertEqual([r.status for r in results], ["PASS"] * 3)
        self.assertEqual(vt.exit_code(results, require_all=True), 0)

    def test_wrong_value_fails(self):
        results = vt.check(900301, "GG_PG_UPDATED", {"PostgreSQL 16": fixed(["GG_PG_INSERT"])})
        self.assertEqual(results[0].status, "FAIL")
        self.assertEqual(vt.exit_code(results, require_all=False), 1)

    def test_duplicate_row_fails(self):
        results = vt.check(900301, "GG_PG_INSERT", {"PostgreSQL 16": fixed(["GG_PG_INSERT", "GG_PG_INSERT"])})
        self.assertEqual(results[0].status, "FAIL")
        self.assertIn("2 row(s)", results[0].detail)

    def test_absent_row_passes_and_leftover_row_fails(self):
        results = vt.check(900301, None, {
            "Oracle 26ai": fixed([]),
            "PostgreSQL 16": fixed(["GG_PG_UPDATED"]),
        })
        self.assertEqual([r.status for r in results], ["PASS", "FAIL"])

    def test_connection_error_is_reported_on_one_line(self):
        results = vt.check(900301, None, {"SQL Server 2022": failing, "PostgreSQL 16": fixed([])})
        self.assertEqual(results[0].status, "ERROR")
        self.assertEqual(results[0].detail, "ConnectionError: could not connect to server")
        self.assertEqual(results[1].status, "PASS")
        self.assertEqual(vt.exit_code(results, require_all=False), 1)

    def test_skipped_targets(self):
        results = vt.check(900301, None, {"Oracle 26ai": None, "PostgreSQL 16": fixed([])})
        self.assertEqual(results[0].status, "SKIPPED")
        self.assertEqual(vt.exit_code(results, require_all=False), 0)
        self.assertEqual(vt.exit_code(results, require_all=True), 1)

    def test_nothing_checked_is_a_failure(self):
        results = vt.check(900301, None, {"Oracle 26ai": None})
        self.assertEqual(vt.exit_code(results, require_all=False), 1)

    def test_markdown_table(self):
        results = vt.check(900301, None, {"PostgreSQL 16": fixed([])})
        table = vt.to_markdown(900301, None, results)
        self.assertIn("expected: no rows", table)
        self.assertIn("| PostgreSQL 16 | PASS | 0 rows |", table)

    def test_no_settings_means_skipped(self):
        for name in ("PG_CONNINFO", "ORA26_DSN", "MSSQL_ODBC"):
            self.assertNotIn(name, __import__("os").environ, "test assumes a clean environment")
        self.assertTrue(all(f is None for f in vt.default_fetchers().values()))


if __name__ == "__main__":
    unittest.main()
