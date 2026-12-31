"""Tests a report's SQL on a few made-up rows where the right answer is known.

Test files sit in a ``tests`` folder next to the settings file. See the example that
``report-builder init`` creates.
"""

from __future__ import annotations

import sqlite3
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from .errors import QueryError, ReportError, SettingsError
from .settings import Settings
from .sources import SqliteConnection, Table, connect, quote


@dataclass(frozen=True)
class SqlTestResult:
    name: str
    problem: str
    """Empty when the test passed."""


def run_tests(settings: Settings) -> list[SqlTestResult]:
    if settings.source.type == "postgres":
        raise SettingsError(
            "SQL tests run in SQLite, so they work for sqlite and csv sources but not postgres."
        )
    files = sorted((settings.folder / "tests").glob("*.toml"))
    results = []
    for file in files:
        try:
            raw = tomllib.loads(file.read_text(encoding="utf-8-sig"))
        except tomllib.TOMLDecodeError as error:
            raise SettingsError(f"tests/{file.name} is not valid TOML: {error}.") from None
        for number, test in enumerate(raw.get("test", []), 1):
            name = str(test.get("name", f"{file.stem} {number}"))
            try:
                problem = _run_one(settings, test)
            except ReportError as error:
                problem = str(error)
            results.append(SqlTestResult(name, problem))
    if not results:
        raise SettingsError(f"There are no tests in {settings.folder / 'tests'}.")
    return results


def _run_one(settings: Settings, test: dict[str, Any]) -> str:
    for key in ("sheet", "given", "expect"):
        if key not in test:
            raise SettingsError(f"this test has no '{key}'.")
    unknown = set(test) - {"name", "sheet", "params", "given", "expect"}
    if unknown:
        raise SettingsError(f"'{min(unknown)}' is not a setting a test can have.")
    sheet = next((s for s in settings.sheets if s.name == test["sheet"]), None)
    if sheet is None:
        raise SettingsError(f"there is no sheet called '{test['sheet']}'.")
    params = settings.params_for(
        date(2026, 1, 1), {k: str(v) for k, v in test.get("params", {}).items()}
    )
    db = sqlite3.connect(":memory:")
    try:
        with connect(settings.source) as real:
            for table, rows in test["given"].items():
                _copy_table(db, real, table, rows)
        got = SqliteConnection(db).query(sheet.sql, params, sheet.where)
    finally:
        db.close()
    return _difference(got, test["expect"])


def _copy_table(db: sqlite3.Connection, real: Any, table: str, rows: Sequence[Any]) -> None:
    """Make an empty table with the real one's columns, then add the made-up rows."""
    info = real.query(
        "SELECT name, type FROM pragma_table_info(:t) ORDER BY cid", {"t": table}, "given"
    )
    if not info.rows:
        raise SettingsError(f"given: the real data has no table called '{table}'.")
    kinds = dict(info.rows)
    db.execute(
        f"CREATE TABLE {quote(table)} ({', '.join(f'{quote(n)} {k}' for n, k in kinds.items())})"
    )
    for row in rows:
        for column in row:
            if column not in kinds:
                raise SettingsError(f"given: the real table {table} has no column '{column}'.")
        db.execute(
            f"INSERT INTO {quote(table)} ({', '.join(map(quote, row))}) "
            f"VALUES ({', '.join('?' * len(row))})",
            [_plain(v) for v in row.values()],
        )


def _difference(got: Table, expect: list[dict[str, Any]]) -> str:
    if len(got.rows) != len(expect):
        return f"expected {len(expect)} rows, got {len(got.rows)}: {_show_rows(got)}"
    for number, (row, wanted) in enumerate(zip(got.rows, expect, strict=True), 1):
        for column, value in wanted.items():
            if column not in got.columns:
                raise QueryError(
                    f"the query has no column '{column}'. It returns: {', '.join(got.columns)}."
                )
            actual = row[got.columns.index(column)]
            if not _same(actual, _plain(value)):
                return f"row {number}, {column}: expected {value!r}, got {actual!r}"
    return ""


def _same(actual: Any, wanted: Any) -> bool:
    numbers = (int, float, Decimal)
    if isinstance(actual, numbers) and isinstance(wanted, numbers):
        return abs(float(actual) - float(wanted)) < 1e-6
    return bool(actual == wanted)


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def _show_rows(table: Table) -> str:
    return "; ".join(str(row) for row in table.rows[:5]) or "none"
