"""The checks a sheet has to pass before a report is written."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .errors import QueryError
from .sources import Table

CHECK_TYPES = ("not_empty", "rows", "not_null", "unique", "range", "allowed", "matches")

RunQuery = Callable[[str, str], Table]
"""Runs a second query. Takes the SQL and where it came from."""


@dataclass(frozen=True)
class Check:
    type: str
    level: str
    options: Mapping[str, Any]


@dataclass(frozen=True)
class CheckResult:
    sheet: str
    rule: str
    """What was checked, in words."""
    level: str
    passed: bool
    detail: str

    @property
    def status(self) -> str:
        if self.passed:
            return "Passed"
        return "Failed" if self.level == "error" else "Warning"


def run_check(sheet: str, check: Check, table: Table, run_query: RunQuery) -> CheckResult:
    rule, problem, detail = _CHECKS[check.type](sheet, check.options, table, run_query)
    return CheckResult(sheet, rule, check.level, not problem, problem or detail)


# Each check returns the rule in words, the problem ("" when there is none) and the detail to show
# when it passed.
_Outcome = tuple[str, str, str]


def _rows(sheet: str, options: Mapping[str, Any], table: Table, _: RunQuery) -> _Outcome:
    low, high = options.get("min"), options.get("max")
    count = len(table.rows)
    found = f"{count:,} row{'' if count == 1 else 's'}"
    bad = (low is not None and count < low) or (high is not None and count > high)
    return f"Has {_span(low, high)} rows", f"Found {found}." if bad else "", f"{found}."


def _not_empty(sheet: str, options: Mapping[str, Any], table: Table, _: RunQuery) -> _Outcome:
    problem = "" if table.rows else "The query returned no rows."
    return "Has at least one row", problem, f"{len(table.rows):,} found."


def _not_null(sheet: str, options: Mapping[str, Any], table: Table, _: RunQuery) -> _Outcome:
    name = options["column"]
    values = table.column(name, sheet)
    missing = [row for row, value in enumerate(values, 1) if value is None or value == ""]
    problem = f"{len(missing):,} missing, first in row {missing[0]}." if missing else ""
    return f"{name} is never missing", problem, f"{len(values):,} values present."


def _unique(sheet: str, options: Mapping[str, Any], table: Table, _: RunQuery) -> _Outcome:
    names = options["columns"]
    keys = list(zip(*(table.column(name, sheet) for name in names), strict=True))
    repeated = [(key, times) for key, times in Counter(keys).items() if times > 1]
    problem = ""
    if repeated:
        key, times = repeated[0]
        shown = ", ".join(str(part) for part in key)
        problem = f"{len(repeated):,} repeated. '{shown}' appears {times} times."
    return f"{' + '.join(names)} is never repeated", problem, f"{len(keys):,} different values."


def _range(sheet: str, options: Mapping[str, Any], table: Table, _: RunQuery) -> _Outcome:
    name, low, high = options["column"], options.get("min"), options.get("max")
    values = [v for v in table.column(name, sheet) if v is not None]
    bad = [
        v
        for v in map(lambda v: _number(v, name, sheet), values)
        if (low is not None and v < low) or (high is not None and v > high)
    ]
    problem = f"{len(bad):,} outside, such as {_show(bad[0])}." if bad else ""
    return f"{name} is {_span(low, high)}", problem, f"{len(values):,} values in range."


def _allowed(sheet: str, options: Mapping[str, Any], table: Table, _: RunQuery) -> _Outcome:
    name, allowed = options["column"], options["values"]
    values = table.column(name, sheet)
    bad = [v for v in values if v is not None and v not in allowed]
    problem = f"{len(bad):,} not allowed, such as '{bad[0]}'." if bad else ""
    return (
        f"{name} is one of: {', '.join(map(str, allowed))}",
        problem,
        f"{len(values):,} values allowed.",
    )


def _matches(sheet: str, options: Mapping[str, Any], table: Table, run: RunQuery) -> _Outcome:
    name = options["column"]
    total = sum(_number(v, name, sheet) for v in table.column(name, sheet) if v is not None)
    other = run(options["sql"], options["where"])
    if len(other.rows) != 1 or len(other.columns) != 1:
        raise QueryError(
            f"{options['where']}: a 'matches' check needs a query that returns one number, but it "
            f"returned {len(other.rows)} rows and {len(other.columns)} columns."
        )
    expected = _number(other.rows[0][0] or 0, "the matching total", sheet)
    gap = total - expected
    problem = ""
    if abs(gap) > options["tolerance"]:
        problem = (
            f"The sheet adds up to {_show(total)}, but the second query says {_show(expected)}. "
            f"That is {_show(abs(gap))} too {'much' if gap > 0 else 'little'}."
        )
    return f"Total {name} matches a second query", problem, f"Both say {_show(total)}."


_CHECKS: dict[str, Callable[[str, Mapping[str, Any], Table, RunQuery], _Outcome]] = {
    "not_empty": _not_empty,
    "rows": _rows,
    "not_null": _not_null,
    "unique": _unique,
    "range": _range,
    "allowed": _allowed,
    "matches": _matches,
}


def _number(value: Any, column: str, sheet: str) -> float:
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return float(value)
    raise QueryError(f"Sheet '{sheet}': {column} should hold numbers, but has {value!r}.")


def _show(value: float) -> str:
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def _span(low: float | None, high: float | None) -> str:
    if low is None:
        return f"at most {_show(high or 0)}"
    if high is None:
        return f"at least {_show(low)}"
    return f"between {_show(low)} and {_show(high)}"


def blocking(results: Sequence[CheckResult]) -> list[CheckResult]:
    """The failures that stop a report from being written."""
    return [r for r in results if not r.passed and r.level == "error"]
