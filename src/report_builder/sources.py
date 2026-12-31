"""Where the data comes from. Every source is opened read-only."""

from __future__ import annotations

import csv
import os
import re
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from .errors import QueryError, SourceError

if TYPE_CHECKING:
    from .settings import Source

Params = Mapping[str, Any]


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: Sequence[tuple[Any, ...]]

    def index(self, name: str, where: str) -> int:
        try:
            return self.columns.index(name)
        except ValueError:
            raise QueryError(
                f"Sheet '{where}' has no column called '{name}'. "
                f"The query returns: {', '.join(self.columns)}."
            ) from None

    def column(self, name: str, where: str) -> list[Any]:
        index = self.index(name, where)
        return [row[index] for row in self.rows]


class Connection(Protocol):
    def query(self, sql: str, params: Params, where: str) -> Table: ...


@contextmanager
def connect(source: Source) -> Iterator[Connection]:
    if source.type == "postgres":
        with _postgres(source.url_env or "") as connection:
            yield connection
        return
    assert source.path is not None
    db = _open_sqlite(source.path) if source.type == "sqlite" else _load_csv(source.path)
    try:
        yield SqliteConnection(db)
    finally:
        db.close()


def make_table(columns: Sequence[str], rows: Sequence[tuple[Any, ...]], where: str) -> Table:
    repeated = {c for c in columns if list(columns).count(c) > 1}
    if repeated:
        raise QueryError(
            f"{where}: two columns are called '{min(repeated)}'. Give one another name with AS."
        )
    return Table(tuple(columns), rows)


# --- SQLite -------------------------------------------------------------------------------------


class SqliteConnection:
    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db

    def query(self, sql: str, params: Params, where: str) -> Table:
        values = {k: v.isoformat() if isinstance(v, date) else v for k, v in params.items()}
        try:
            cursor = self.db.execute(sql, values)
            if cursor.description is None:
                raise QueryError(f"{where}: this is not a SELECT, so it returns nothing to report.")
            return make_table([d[0] for d in cursor.description], cursor.fetchall(), where)
        except (sqlite3.Error, sqlite3.Warning) as error:
            raise QueryError(f"{where}: {_explain_sqlite(str(error))}") from None


def _explain_sqlite(message: str) -> str:
    if missing := re.search(r"supply a value for binding (?:parameter )?:?(\w+)", message):
        return f"the query uses :{missing[1]}, but [params] has no '{missing[1]}'."
    if "readonly" in message or "query_only" in message:
        return "the query tries to change the data. Reports can only read."
    return f"the database said: {message}."


def _open_sqlite(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise SourceError(f"There is no database file at {path}.")
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        db.execute("SELECT count(*) FROM sqlite_master")
    except sqlite3.Error as error:
        raise SourceError(f"{path} could not be opened as a SQLite database: {error}.") from None
    db.execute("PRAGMA query_only = ON")
    db.execute("BEGIN")  # One snapshot, so all sheets describe the same moment.
    return db


# --- CSV ----------------------------------------------------------------------------------------

_NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d+)?")


def _load_csv(folder: Path) -> sqlite3.Connection:
    """Load each CSV file into a table named after the file, so it can be queried with SQL."""
    files = sorted(folder.glob("*.csv")) if folder.is_dir() else []
    if not files:
        raise SourceError(f"There are no .csv files in {folder}.")
    db = sqlite3.connect(":memory:")
    for file in files:
        _load_csv_file(db, file)
    db.commit()
    db.execute("PRAGMA query_only = ON")
    return db


def _load_csv_file(db: sqlite3.Connection, file: Path) -> None:
    try:
        with file.open(newline="", encoding="utf-8-sig") as handle:
            rows = [row for row in csv.reader(handle) if row]
    except (UnicodeDecodeError, csv.Error) as error:
        raise SourceError(f"{file.name} could not be read: {error}.") from None
    if not rows:
        raise SourceError(f"{file.name} is empty. The first line should hold the column names.")
    header, body = [name.strip() for name in rows[0]], rows[1:]
    for number, row in enumerate(body, 2):
        if len(row) != len(header):
            raise SourceError(
                f"{file.name}: record {number} has {len(row)} values, but the first line has "
                f"{len(header)} column names."
            )
    # A column is numeric only if every value is a plain number. Codes such as 00123 stay text.
    kinds = [
        "NUMERIC" if all(_NUMBER.fullmatch(r[i]) for r in body if r[i] != "") else "TEXT"
        for i in range(len(header))
    ]
    table = quote(file.stem)
    columns = ", ".join(f"{quote(n)} {k}" for n, k in zip(header, kinds, strict=True))
    try:
        db.execute(f"CREATE TABLE {table} ({columns})")
        db.executemany(
            f"INSERT INTO {table} VALUES ({', '.join('?' * len(header))})",
            [[None if v == "" else v for v in row] for row in body],
        )
    except sqlite3.Error as error:
        raise SourceError(f"{file.name} could not be loaded: {error}.") from None


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


# --- PostgreSQL ---------------------------------------------------------------------------------

# Finds :name parameters. The other parts come first so that a colon inside quotes, a comment or a
# ::cast is stepped over instead of being taken for a parameter.
_PG_TOKENS = re.compile(
    r"""(?P<skip>'(?:[^']|'')*' | "(?:[^"]|"")*" | --[^\n]* | /\*.*?\*/
        | (?P<tag>\$\w*\$).*?(?P=tag) | ::)
      | :(?P<name>[A-Za-z_]\w*)""",
    re.VERBOSE | re.DOTALL,
)


def to_psycopg(sql: str) -> str:
    """Rewrite ``:name`` as ``%(name)s``, which is how psycopg marks a parameter."""
    parts, end = [], 0
    for match in _PG_TOKENS.finditer(sql):
        parts.append(sql[end : match.start()].replace("%", "%%"))
        if match["name"]:
            parts.append(f"%({match['name']})s")
        else:
            parts.append(match[0].replace("%", "%%"))
        end = match.end()
    return "".join(parts) + sql[end:].replace("%", "%%")


@contextmanager
def _postgres(url_env: str) -> Iterator[Connection]:
    try:
        import psycopg
    except ImportError:
        raise SourceError(
            "PostgreSQL needs one more package. Run: pip install 'psycopg[binary]'"
        ) from None
    url = os.environ.get(url_env)
    if not url:
        raise SourceError(f"The environment variable {url_env} is not set. Put the URL in it.")

    class PostgresConnection:
        def query(self, sql: str, params: Params, where: str) -> Table:
            try:
                cursor = connection.execute(to_psycopg(sql), dict(params))
                if cursor.description is None:
                    raise QueryError(
                        f"{where}: this is not a SELECT, so it returns nothing to report."
                    )
                return make_table([d.name for d in cursor.description], cursor.fetchall(), where)
            except KeyError as error:
                raise QueryError(
                    f"{where}: the query uses :{error.args[0]}, but [params] has no such value."
                ) from None
            except psycopg.errors.ReadOnlySqlTransaction:
                raise QueryError(
                    f"{where}: the query tries to change the data. Reports can only read."
                ) from None
            except psycopg.Error as error:
                message = str(error).splitlines()[0].rstrip(".")
                if missing := re.search(r"parameter missing: (\w+)", message):
                    message = f"the query uses :{missing[1]}, but [params] has no '{missing[1]}'"
                raise QueryError(f"{where}: {message}.") from None

    try:
        connection = psycopg.connect(url)
    except psycopg.Error as error:
        # The message can hold the host and user but never the password.
        raise SourceError(f"Could not connect to PostgreSQL: {str(error).strip()}") from None
    try:
        # One read-only snapshot, so all sheets describe the same moment.
        connection.read_only = True
        connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        yield PostgresConnection()
    finally:
        connection.close()
