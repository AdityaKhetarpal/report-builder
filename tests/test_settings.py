from datetime import date

import pytest

from conftest import BASE, Project
from report_builder import ReportError, load
from report_builder.dates import NAMED_DATES, resolve

SHEET = '[[sheets]]\nname = "A"\nsql = "SELECT 1 AS n"\n'


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", "Add at least one [[sheets]]"),
        ('[[sheets]]\nnme = "A"\nsql = "SELECT 1"', "Did you mean 'name' where it says 'nme'?"),
        (SHEET + "totl = ['n']", "sheet 'A'.totl is not a setting this tool knows. Did you mean"),
        (SHEET + SHEET, "Two sheets are called 'A'"),
        (SHEET + 'query = "a.sql"', "either query (a .sql file) or sql"),
        ('[[sheets]]\nname = "A"\nquery = "none.sql"', "there is no file at none.sql"),
        ('[[sheets]]\nname = "a/b"\nsql = "SELECT 1"', "Excel does not allow 'a/b'"),
        ('[[sheets]]\nname = "Checks"\nsql = "SELECT 1"', "'Checks' is reserved"),
        (SHEET + 'columns = { n = { format = "rupees" } }', "Use one of: text, integer"),
        (SHEET + '[[sheets.checks]]\ntype = "uniqe"', "Did you mean 'unique'?"),
        (SHEET + '[[sheets.checks]]\ntype = "rows"', "needs min, max or both"),
        (SHEET + '[[sheets.checks]]\ntype = "rows"\nmin = true', "a whole number, not True"),
        ('[params]\nstart = "@last_mnth"\n' + SHEET, "@last_mnth is not a date this tool knows"),
        ('[params]\nstart = "2026-02-30"\n' + SHEET, "2026-02-30 is not a real date"),
        (
            '[schedule]\nevery = "month"\nday = 31\nat = "08:00"\ntimezone = "Asia/Kolkata"\n'
            + SHEET,
            "Not every month has a 29th",
        ),
        (
            '[schedule]\nevery = "day"\nat = "8am"\ntimezone = "Asia/Kolkata"\n' + SHEET,
            'a time such as "08:00"',
        ),
        (
            '[schedule]\nevery = "day"\nat = "08:00"\ntimezone = "India"\n' + SHEET,
            "not a known time zone",
        ),
        ("x = [", "is not valid TOML"),
    ],
)
def test_mistakes_are_explained_in_words(project: Project, text: str, words: str) -> None:
    """R3"""
    with pytest.raises(ReportError) as error:
        load(project.write(text))
    assert "report.toml: " in str(error.value) or "not valid TOML" in str(error.value)
    assert words in str(error.value)


def test_named_dates(project: Project) -> None:
    """R5"""
    day = date(2026, 3, 1)  # A Sunday, just after a short month.
    assert {name: resolve(name, day).isoformat() for name in NAMED_DATES} == {
        "today": "2026-03-01",
        "yesterday": "2026-02-28",
        "week_start": "2026-02-23",
        "week_end": "2026-03-01",
        "last_week_start": "2026-02-16",
        "last_week_end": "2026-02-22",
        "month_start": "2026-03-01",
        "month_end": "2026-03-31",
        "last_month_start": "2026-02-01",
        "last_month_end": "2026-02-28",
        "year_start": "2026-01-01",
        "financial_year_start": "2025-04-01",
    }
    assert resolve("last_month_end", date(2028, 3, 31)) == date(2028, 2, 29)
    assert resolve("last_month_start", date(2027, 1, 15)) == date(2026, 12, 1)
    assert resolve("financial_year_start", date(2026, 4, 1)) == date(2026, 4, 1)


def test_output_name_uses_params(project: Project) -> None:
    base = BASE.replace("test.xlsx", "{city}-{start:%Y-%m}.xlsx")
    settings = load(project.write('[params]\ncity = "a/b"\nstart = "@month_start"\n' + SHEET, base))
    path = settings.output_for(settings.params_for(date(2026, 6, 9)))
    assert path == project.folder / "out" / "a-b-2026-06.xlsx"
    with pytest.raises(ReportError, match="no param called 'nope'"):
        load(project.write(SHEET, BASE.replace("test.xlsx", "{nope}.xlsx")))
