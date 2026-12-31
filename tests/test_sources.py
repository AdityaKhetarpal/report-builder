import os
import sqlite3
from datetime import date

import pytest

from conftest import BASE, Project
from report_builder import ReportError
from report_builder.sources import to_psycopg

CSV = BASE.replace('"sqlite"', '"csv"').replace("data.db", "files")


def test_params_choose_the_period(project: Project) -> None:
    """R5, R7"""
    text = """
    [params]
    start = "@last_month_start"
    end = "@last_month_end"
    [[sheets]]
    name = "A"
    sql = "SELECT id FROM sales WHERE day BETWEEN :start AND :end"
    """
    assert project.run(text, as_of=date(2026, 7, 15)).tables["A"].rows == [(2,), (3,)]
    assert project.run(text, as_of=date(2026, 6, 1)).tables["A"].rows == [(1,)]
    again = project.run(text, as_of=date(2026, 7, 15), overrides={"start": "2026-06-30"})
    assert again.tables["A"].rows == [(3,)]


def test_params_are_never_pasted_into_the_sql(project: Project) -> None:
    """R6"""
    text = """
    [params]
    city = "Delhi"
    [[sheets]]
    name = "A"
    sql = "SELECT id FROM sales WHERE city = :city"
    """
    attack = "x' OR '1'='1"
    assert project.run(text, overrides={"city": attack}).tables["A"].rows == []
    assert len(project.run(text).tables["A"].rows) == 2


@pytest.mark.parametrize(
    "sql", ["DELETE FROM sales", "UPDATE sales SET amount = 0", "DROP TABLE sales"]
)
def test_a_report_cannot_change_the_data(project: Project, sql: str) -> None:
    """R12"""
    with pytest.raises(ReportError, match="Reports can only read"):
        project.run(f'[[sheets]]\nname = "A"\nsql = "{sql}"')
    db = sqlite3.connect(project.folder / "data.db")
    assert db.execute("SELECT count(*), sum(amount) FROM sales").fetchone() == (4, 1300)


@pytest.mark.parametrize(
    ("sql", "words"),
    [
        ("SELECT * FROM slaes", "no such table: slaes"),
        ("SELECT :nope", r"\[params\] has no 'nope'"),
        ("SELECT 1 AS a, 2 AS a", "two columns are called 'a'"),
    ],
)
def test_sql_mistakes_are_explained(project: Project, sql: str, words: str) -> None:
    """R3"""
    with pytest.raises(ReportError, match=words):
        project.run(f'[[sheets]]\nname = "A"\nsql = "{sql}"')


def test_missing_database(project: Project) -> None:
    """R3. Opening a missing file must not create an empty database."""
    with pytest.raises(ReportError, match="no database file"):
        project.run('[[sheets]]\nname = "A"\nsql = "SELECT 1"', BASE.replace("data.db", "no.db"))
    assert not (project.folder / "no.db").exists()


def test_csv_folder(project: Project) -> None:
    """R4"""
    files = project.folder / "files"
    files.mkdir()
    (files / "people.csv").write_text(
        "code,name,amount\n00123,Asha,10\n00456,Vikram,\n", encoding="utf-8-sig"
    )
    (files / "limits.csv").write_text("name,most\nAsha,9.5\n", encoding="utf-8")
    report = project.run(
        '[[sheets]]\nname = "A"\nsql = "SELECT code, amount, most, amount > most AS over '
        'FROM people LEFT JOIN limits USING (name)"',
        CSV,
    )
    assert report.tables["A"].rows == [("00123", 10, 9.5, 1), ("00456", None, None, None)]


def test_csv_with_a_short_line(project: Project) -> None:
    """R3"""
    files = project.folder / "files"
    files.mkdir()
    (files / "a.csv").write_text("x,y\n1,2\n3\n", encoding="utf-8")
    with pytest.raises(ReportError, match=r"a\.csv: record 3 has 1 values"):
        project.run('[[sheets]]\nname = "A"\nsql = "SELECT 1"', CSV)


def test_postgres_parameters() -> None:
    """R6. A colon inside quotes, comments and casts is not a parameter."""
    sql = "SELECT ':a', \"b:c\", x::date, $$:d$$ -- :e\nFROM t /* :f */ WHERE x ~ '5%' AND y=:g"
    assert to_psycopg(sql) == (
        "SELECT ':a', \"b:c\", x::date, $$:d$$ -- :e\nFROM t /* :f */ WHERE x ~ '5%%' AND y=%(g)s"
    )


POSTGRES = pytest.mark.skipif(
    "TEST_POSTGRES_URL" not in os.environ, reason="set TEST_POSTGRES_URL to run"
)
PG_BASE = (
    'title = "T"\noutput = "t.xlsx"\n[source]\ntype = "postgres"\nurl_env = "TEST_POSTGRES_URL"\n'
)


@POSTGRES
def test_postgres(project: Project) -> None:
    """R4, R6"""
    report = project.run(
        """
        [params]
        start = "@month_start"
        [[sheets]]
        name = "A"
        sql = '''SELECT n, (n * 1.5)::numeric AS half, :start AS day, '5%' AS label
                 FROM generate_series(1, 3) AS n'''
        total = ["half"]
        [[sheets.checks]]
        type = "matches"
        column = "half"
        sql = "SELECT 9.0"
        """,
        PG_BASE,
        as_of=date(2026, 6, 9),
    )
    assert report.written
    assert report.tables["A"].rows[0] == (1, 1.5, date(2026, 6, 1), "5%")


@POSTGRES
@pytest.mark.parametrize(
    ("sql", "words"),
    [
        ("CREATE TABLE nope (x int)", "Reports can only read"),
        ("SELECT :nope", "has no 'nope'"),
        ("SELECT * FROM nope", 'relation "nope" does not exist'),
    ],
)
def test_postgres_mistakes(project: Project, sql: str, words: str) -> None:
    """R3, R12"""
    with pytest.raises(ReportError, match=words):
        project.run(f'[[sheets]]\nname = "A"\nsql = "{sql}"', PG_BASE)


def test_postgres_url_not_set(project: Project) -> None:
    pytest.importorskip("psycopg")
    with pytest.raises(ReportError, match="NOT_SET_ANYWHERE is not set"):
        project.run(
            '[[sheets]]\nname = "A"\nsql = "SELECT 1"',
            PG_BASE.replace("TEST_POSTGRES_URL", "NOT_SET_ANYWHERE"),
        )
