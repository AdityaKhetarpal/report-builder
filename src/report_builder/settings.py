"""Reads a settings file and turns it into checked, typed objects.

Every problem is reported as a SettingsError that names the place in the file, because the person
reading the message wrote the settings and not this code.
"""

from __future__ import annotations

import difflib
import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .checks import CHECK_TYPES, Check
from .dates import resolve
from .errors import SettingsError
from .schedule import WEEKDAYS, Schedule

FORMATS = ("text", "integer", "number", "inr", "percent", "date", "datetime")
SOURCE_TYPES = ("sqlite", "postgres", "csv")
CHART_TYPES = ("bar", "column", "line")
RESERVED_SHEETS = ("checks", "history")  # Excel keeps "History" for itself.

ParamValue = str | int | float | bool | date


@dataclass(frozen=True)
class Source:
    type: str
    path: Path | None = None
    url_env: str | None = None


@dataclass(frozen=True)
class Column:
    title: str | None = None
    format: str | None = None
    width: float | None = None


@dataclass(frozen=True)
class Chart:
    type: str
    x: str
    y: str
    title: str


@dataclass(frozen=True)
class Sheet:
    name: str
    sql: str
    where: str
    """Where the SQL came from, for error messages."""
    note: str | None = None
    columns: Mapping[str, Column] = field(default_factory=dict)
    total: tuple[str, ...] = ()
    chart: Chart | None = None
    checks: tuple[Check, ...] = ()


@dataclass(frozen=True)
class Settings:
    path: Path
    title: str
    output: str
    source: Source
    params: Mapping[str, ParamValue]
    sheets: tuple[Sheet, ...]
    schedule: Schedule | None = None

    @property
    def folder(self) -> Path:
        return self.path.parent

    def params_for(
        self, as_of: date, overrides: Mapping[str, str] | None = None
    ) -> dict[str, ParamValue]:
        """The values the queries receive for a report dated ``as_of``."""
        overrides = overrides or {}
        for name in overrides:
            if name not in self.params:
                raise SettingsError(
                    f"{self.path.name} has no param called '{name}'." + _closest(name, self.params)
                )
        return {
            name: _param_value(overrides.get(name, value), as_of)
            for name, value in self.params.items()
        }

    def output_for(self, params: Mapping[str, ParamValue]) -> Path:
        """The output path with ``{param}`` parts filled in, such as ``{month_start:%Y-%m}``."""

        def fill(match: re.Match[str]) -> str:
            name, spec = match["name"], match["spec"] or ""
            if name not in params:
                raise SettingsError(
                    f"output: there is no param called '{name}'." + _closest(name, params)
                )
            try:
                text = format(params[name], spec)
            except ValueError:
                raise SettingsError(
                    f"output: '{spec}' does not work for {name}, which is {params[name]!r}."
                ) from None
            return re.sub(r'[\\/:*?"<>|]', "-", text)

        return self.folder / re.sub(r"\{(?P<name>\w+)(?::(?P<spec>[^}]*))?\}", fill, self.output)


def load(path: str | Path) -> Settings:
    """Read and check a settings file."""
    path = Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise SettingsError(f"There is no settings file at {path}.") from None
    except IsADirectoryError:
        raise SettingsError(f"{path} is a folder. Give the settings file inside it.") from None
    except UnicodeDecodeError:
        raise SettingsError(f"{path} is not saved as UTF-8 text.") from None
    except tomllib.TOMLDecodeError as error:
        raise SettingsError(f"{path.name} is not valid TOML: {error}.") from None
    try:
        return _settings(path, _Table(raw, ""))
    except SettingsError as error:
        raise SettingsError(f"{path.name}: {error}") from None


class _Table:
    """One table of the file. Remembers which keys were read, so leftovers can be reported."""

    def __init__(self, raw: Mapping[str, Any], where: str) -> None:
        self.raw = raw
        self.where = where
        self.known: list[str] = []

    def at(self, key: str) -> str:
        return f"{self.where}.{key}" if self.where else key

    def get(self, key: str, kind: type | tuple[type, ...], what: str, default: Any = None) -> Any:
        self.known.append(key)
        value = self.raw.get(key, default)
        if value is None:
            return None
        allowed = kind if isinstance(kind, tuple) else (kind,)
        # bool is a kind of int in Python, but "min = true" is a mistake.
        if not isinstance(value, kind) or (isinstance(value, bool) and bool not in allowed):
            raise SettingsError(f"{self.at(key)} should be {what}, not {value!r}.")
        return value

    def need(self, key: str, kind: type | tuple[type, ...], what: str) -> Any:
        value = self.get(key, kind, what)
        if value is None or value == "":
            # The usual reason is a typo in the key itself.
            typo = difflib.get_close_matches(key, [k for k in self.raw if k not in self.known], 1)
            hint = f" Did you mean '{key}' where it says '{typo[0]}'?" if typo else ""
            raise SettingsError(f"{self.at(key)} is missing. It should be {what}.{hint}")
        return value

    def choice(self, key: str, options: Iterable[str], default: str | None = None) -> str:
        options = tuple(options)
        value = self.get(key, str, f"one of {', '.join(options)}", default)
        if value is None:
            raise SettingsError(f"{self.at(key)} is missing. Use one of: {', '.join(options)}.")
        if value not in options:
            raise SettingsError(
                f"{self.at(key)} is '{value}'. Use one of: {', '.join(options)}."
                + _closest(value, options)
            )
        return str(value)

    def names(self, key: str) -> tuple[str, ...]:
        value = self.get(key, list, "a list of column names", [])
        if not all(isinstance(v, str) for v in value):
            raise SettingsError(f"{self.at(key)} should be a list of column names.")
        return tuple(value)

    def table(self, key: str) -> _Table | None:
        value = self.get(key, dict, "a table")
        return None if value is None else _Table(value, self.at(key))

    def tables(self, key: str) -> list[tuple[str, _Table]]:
        """The named tables inside a table, such as each [sheets.columns.<name>]."""
        outer = self.table(key)
        if outer is None:
            return []
        inner = []
        for name in outer.raw:
            entry = outer.table(name)
            if entry is not None:
                inner.append((name, entry))
        return inner

    def finish(self) -> None:
        for key in self.raw:
            if key not in self.known:
                raise SettingsError(
                    f"{self.at(key)} is not a setting this tool knows." + _closest(key, self.known)
                )


def _closest(word: str, options: Iterable[str]) -> str:
    match = difflib.get_close_matches(word, list(options), 1)
    return f" Did you mean '{match[0]}'?" if match else ""


def _settings(path: Path, top: _Table) -> Settings:
    title = top.need("title", str, "the report's name")
    output = top.need("output", str, "a file name ending in .xlsx")
    if not output.lower().endswith(".xlsx"):
        raise SettingsError(f"output should end in .xlsx, not '{output}'.")
    source_table = top.table("source")
    if source_table is None:
        raise SettingsError("[source] is missing. It says where the data is.")
    source = _source(path.parent, source_table)
    params = _params(top.table("params"))
    schedule = _schedule(top.table("schedule"))
    raw_sheets = top.get("sheets", list, "a list of [[sheets]]", [])
    if not raw_sheets:
        raise SettingsError("Add at least one [[sheets]] section.")
    sheets = tuple(
        _sheet(path.parent, _Table(raw, f"sheets[{number}]"))
        for number, raw in enumerate(raw_sheets, 1)
    )
    top.finish()
    seen: set[str] = set()
    for sheet in sheets:
        if sheet.name.lower() in seen:
            raise SettingsError(f"Two sheets are called '{sheet.name}'. Excel needs unique names.")
        seen.add(sheet.name.lower())
    settings = Settings(path, title, output, source, params, sheets, schedule)
    settings.output_for(settings.params_for(date(2026, 1, 1)))  # Finds bad {names} early.
    return settings


def _source(folder: Path, table: _Table) -> Source:
    kind = table.choice("type", SOURCE_TYPES)
    if kind == "postgres":
        source = Source(
            kind,
            url_env=table.need(
                "url_env", str, "the name of the environment variable that holds the database URL"
            ),
        )
    else:
        what = "the database file" if kind == "sqlite" else "the folder of CSV files"
        source = Source(kind, path=folder / table.need("path", str, what))
    table.finish()
    return source


def _params(table: _Table | None) -> dict[str, ParamValue]:
    params: dict[str, ParamValue] = {}
    for name in table.raw if table else ():
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise SettingsError(f"params.{name} should use only letters, numbers and _.")
        value = table.raw[name] if table else None
        if not isinstance(value, (str, int, float, bool, date)):
            raise SettingsError(f"params.{name} should be text, a number or a date.")
        _param_value(value, date(2026, 1, 1))
        params[name] = value
    return params


def _param_value(value: ParamValue, as_of: date) -> ParamValue:
    if isinstance(value, str) and value.startswith("@"):
        return resolve(value[1:], as_of)
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise SettingsError(f"{value} is not a real date.") from None
    return value


def _schedule(table: _Table | None) -> Schedule | None:
    if table is None:
        return None
    every = table.choice("every", ("day", "week", "month"))
    raw_at = table.need("at", (str, time), 'a time such as "08:00"')
    try:
        at = raw_at if isinstance(raw_at, time) else time.fromisoformat(raw_at)
    except ValueError:
        raise SettingsError(f'schedule.at should be a time such as "08:00", not "{raw_at}".') from (
            None
        )
    zone = table.need("timezone", str, 'a time zone such as "Asia/Kolkata"')
    try:
        timezone = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise SettingsError(
            f'schedule.timezone "{zone}" is not a known time zone. Try "Asia/Kolkata".'
        ) from None
    weekday = 0
    month_day: int | None = 1
    if every == "week":
        weekday = WEEKDAYS.index(table.choice("day", WEEKDAYS))
    elif every == "month":
        day = table.get("day", (int, str), 'a number from 1 to 28, or "last"', 1)
        if day != "last" and not (isinstance(day, int) and 1 <= day <= 28):
            raise SettingsError(
                f'schedule.day should be 1 to 28, or "last", not {day!r}. '
                "Not every month has a 29th."
            )
        month_day = None if day == "last" else day
    table.finish()
    return Schedule(every, at, timezone, weekday, month_day)  # type: ignore[arg-type]


def _sheet(folder: Path, table: _Table) -> Sheet:
    name = table.need("name", str, "the name on the sheet's tab")
    if len(name) > 31 or re.search(r"[\[\]:*?/\\]", name) or name.strip("'") != name:
        raise SettingsError(
            f"{table.at('name')}: Excel does not allow '{name}'. Use up to 31 characters, "
            "without [ ] : * ? / \\ and without a quote at either end."
        )
    if name.lower() in RESERVED_SHEETS:
        raise SettingsError(f"{table.at('name')}: '{name}' is reserved. Choose another name.")
    table.where = f"sheet '{name}'"
    sql, where = _sql(folder, table)
    columns = {}
    for column, entry in table.tables("columns"):
        columns[column] = Column(
            title=entry.get("title", str, "text"),
            format=entry.choice("format", FORMATS) if "format" in entry.raw else None,
            width=entry.get("width", (int, float), "a number of characters"),
        )
        entry.finish()
    raw_checks = table.get("checks", list, "a list of [[sheets.checks]]", [])
    checks = tuple(
        _check(folder, _Table(raw, f"sheet '{name}', check {number}"))
        for number, raw in enumerate(raw_checks, 1)
    )
    chart = _chart(name, table.table("chart"))
    sheet = Sheet(
        name=name,
        sql=sql,
        where=where,
        note=table.get("note", str, "text"),
        columns=columns,
        total=table.names("total"),
        chart=chart,
        checks=checks,
    )
    table.finish()
    return sheet


def _sql(folder: Path, table: _Table) -> tuple[str, str]:
    """SQL is either written in place (``sql``) or kept in its own file (``query``)."""
    inline = table.get("sql", str, "a SQL query")
    file = table.get("query", str, "the path of a .sql file")
    if (inline is None) == (file is None):
        raise SettingsError(f"{table.where} needs either query (a .sql file) or sql, and not both.")
    if inline is not None:
        return inline, table.where
    try:
        return (folder / file).read_text(encoding="utf-8-sig"), str(file)
    except OSError:
        raise SettingsError(f"{table.at('query')}: there is no file at {file}.") from None


def _chart(sheet: str, table: _Table | None) -> Chart | None:
    if table is None:
        return None
    chart = Chart(
        type=table.choice("type", CHART_TYPES),
        x=table.need("x", str, "a column name"),
        y=table.need("y", str, "a column name"),
        title=table.get("title", str, "text", sheet),
    )
    table.finish()
    return chart


def _check(folder: Path, table: _Table) -> Check:
    kind = table.choice("type", CHECK_TYPES)
    level = table.choice("level", ("error", "warning"), "error")
    number = (int, float)
    options: dict[str, Any] = {}
    if kind == "rows":
        options["min"] = table.get("min", int, "a whole number")
        options["max"] = table.get("max", int, "a whole number")
    elif kind == "unique":
        options["columns"] = table.names("columns")
        if not options["columns"]:
            raise SettingsError(f"{table.at('columns')} is missing. List the columns to compare.")
    elif kind != "not_empty":
        options["column"] = table.need("column", str, "a column name")
    if kind == "range":
        options["min"] = table.get("min", number, "a number")
        options["max"] = table.get("max", number, "a number")
    if kind in ("rows", "range") and options["min"] is None and options["max"] is None:
        raise SettingsError(f"{table.where} needs min, max or both.")
    if kind == "allowed":
        options["values"] = tuple(table.need("values", list, "a list of values"))
    if kind == "matches":
        options["sql"], options["where"] = _sql(folder, table)
        options["tolerance"] = table.get("tolerance", number, "a number", 0.005)
    table.finish()
    return Check(kind, level, options)
