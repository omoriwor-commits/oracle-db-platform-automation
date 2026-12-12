#!/usr/bin/env python3
"""Check one test row on every GoldenGate target and print an evidence table.

Examples:
  python validate_targets.py --id 900301 --expect GG_PG_INSERT
  python validate_targets.py --id 900301 --absent
  python validate_targets.py --id 900301 --absent --require-all

Connection settings come from environment variables, so no host names or
passwords live in the repository. A target without settings is SKIPPED.

  PostgreSQL : PG_CONNINFO  (libpq string, e.g. "host=pgtarget dbname=ggtarget user=ggadmin")
               plus PGPASSWORD                       -- needs: pip install "psycopg[binary]"
  Oracle 26ai: ORA26_DSN, ORA26_USER, ORA26_PASSWORD -- needs: pip install oracledb
  SQL Server : MSSQL_ODBC   (full ODBC connection string) -- needs: pip install pyodbc

Exit code 0 when every checked target passes (and, with --require-all, none
was skipped); 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

# One query per target. Each returns the NAME values for the given ID.
QUERIES = {
    "PostgreSQL 16": "SELECT name FROM hola.test1 WHERE id = %s",
    "Oracle 26ai": "SELECT name FROM hola.test1 WHERE id = :1",
    "SQL Server 2022": "SELECT name FROM dbo.TEST1 WHERE id = ?",
}

Fetcher = Callable[[int], List[Optional[str]]]


@dataclass
class Result:
    target: str
    status: str  # PASS, FAIL, SKIPPED or ERROR
    detail: str


def _postgres_fetcher() -> Optional[Fetcher]:
    conninfo = os.environ.get("PG_CONNINFO")
    if not conninfo:
        return None

    def fetch(row_id: int) -> List[Optional[str]]:
        import psycopg

        with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
            cur.execute(QUERIES["PostgreSQL 16"], (row_id,))
            return [row[0] for row in cur.fetchall()]

    return fetch


def _oracle_fetcher() -> Optional[Fetcher]:
    dsn = os.environ.get("ORA26_DSN")
    if not dsn:
        return None

    def fetch(row_id: int) -> List[Optional[str]]:
        import oracledb

        with oracledb.connect(
            user=os.environ["ORA26_USER"], password=os.environ["ORA26_PASSWORD"], dsn=dsn
        ) as conn, conn.cursor() as cur:
            cur.execute(QUERIES["Oracle 26ai"], [row_id])
            return [row[0] for row in cur.fetchall()]

    return fetch


def _sqlserver_fetcher() -> Optional[Fetcher]:
    conn_str = os.environ.get("MSSQL_ODBC")
    if not conn_str:
        return None

    def fetch(row_id: int) -> List[Optional[str]]:
        import pyodbc

        with pyodbc.connect(conn_str) as conn:
            cur = conn.cursor()
            cur.execute(QUERIES["SQL Server 2022"], row_id)
            return [row[0] for row in cur.fetchall()]

    return fetch


def default_fetchers() -> Dict[str, Optional[Fetcher]]:
    return {
        "Oracle 26ai": _oracle_fetcher(),
        "SQL Server 2022": _sqlserver_fetcher(),
        "PostgreSQL 16": _postgres_fetcher(),
    }


def check(row_id: int, expect: Optional[str], fetchers: Dict[str, Optional[Fetcher]]) -> List[Result]:
    """expect=None means the row must be absent; otherwise exactly one row with that name."""
    results = []
    for target, fetch in fetchers.items():
        if fetch is None:
            results.append(Result(target, "SKIPPED", "no connection settings"))
            continue
        try:
            names = fetch(row_id)
        except Exception as exc:  # report every target, even if one fails to connect
            results.append(Result(target, "ERROR", type(exc).__name__ + ": " + str(exc).splitlines()[0]))
            continue
        if expect is None:
            ok = len(names) == 0
            detail = "0 rows" if ok else f"{len(names)} row(s): {names}"
        else:
            ok = names == [expect]
            detail = f"1 row, {expect}" if ok else f"{len(names)} row(s): {names}"
        results.append(Result(target, "PASS" if ok else "FAIL", detail))
    return results


def to_markdown(row_id: int, expect: Optional[str], results: List[Result]) -> str:
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    wanted = f"one row, {expect}" if expect is not None else "no rows"
    lines = [
        f"Validation of ID {row_id} at {when} (expected: {wanted})",
        "",
        "| Target | Result | Detail |",
        "|---|---|---|",
    ]
    lines += [f"| {r.target} | {r.status} | {r.detail} |" for r in results]
    return "\n".join(lines)


def exit_code(results: List[Result], require_all: bool) -> int:
    checked = [r for r in results if r.status != "SKIPPED"]
    if not checked:
        return 1
    if any(r.status in ("FAIL", "ERROR") for r in results):
        return 1
    if require_all and len(checked) != len(results):
        return 1
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--id", type=int, required=True, help="test row ID, e.g. 900301")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--expect", help="NAME value the row must have")
    group.add_argument("--absent", action="store_true", help="the row must not exist")
    parser.add_argument("--require-all", action="store_true", help="fail if any target was skipped")
    args = parser.parse_args(argv)

    expect = None if args.absent else args.expect
    results = check(args.id, expect, default_fetchers())
    print(to_markdown(args.id, expect, results))
    return exit_code(results, args.require_all)


if __name__ == "__main__":
    sys.exit(main())
