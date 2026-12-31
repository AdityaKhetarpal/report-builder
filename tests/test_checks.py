import pytest
from openpyxl import load_workbook

from conftest import Project
from report_builder import ReportError

ROWS = '''
[[sheets]]
name = "A"
sql = """SELECT * FROM (VALUES {rows})"""
[sheets.columns]
column1 = {{ title = "n" }}
[[sheets.checks]]
'''


@pytest.mark.parametrize(
    ("rows", "check", "problem"),
    [
        ("(1, 'a')", 'type = "not_empty"', ""),
        ("(1, 'a'), (2, 'b')", 'type = "rows"\nmin = 3', "Found 2 rows."),
        ("(1, 'a'), (2, 'b')", 'type = "rows"\nmin = 2\nmax = 2', ""),
        (
            "(1, 'a'), (2, NULL)",
            'type = "not_null"\ncolumn = "column2"',
            "1 missing, first in row 2.",
        ),
        (
            "(1, 'a'), (2, '')",
            'type = "not_null"\ncolumn = "column2"',
            "1 missing, first in row 2.",
        ),
        (
            "(1, 'a'), (1, 'a')",
            'type = "unique"\ncolumns = ["column1", "column2"]',
            "1 repeated. '1, a' appears 2 times.",
        ),
        ("(1, 'a'), (1, 'b')", 'type = "unique"\ncolumns = ["column1", "column2"]', ""),
        ("(-5, 'a')", 'type = "range"\ncolumn = "column1"\nmin = 0', "1 outside, such as -5."),
        ("(0, 'a'), (NULL, 'b')", 'type = "range"\ncolumn = "column1"\nmin = 0\nmax = 0', ""),
        (
            "(1, 'x')",
            'type = "allowed"\ncolumn = "column2"\nvalues = ["a", "b"]',
            "1 not allowed, such as 'x'.",
        ),
        ("(1, 'a'), (2, 'b')", 'type = "matches"\ncolumn = "column1"\nsql = "SELECT 3"', ""),
        (
            "(1, 'a'), (3, 'b')",
            'type = "matches"\ncolumn = "column1"\nsql = "SELECT 3"',
            "The sheet adds up to 4, but the second query says 3. That is 1 too much.",
        ),
    ],
)
def test_each_check(project: Project, rows: str, check: str, problem: str) -> None:
    """R8"""
    report = project.run(ROWS.format(rows=rows) + check)
    assert report.checks[0].passed == (not problem)
    if problem:
        assert report.checks[0].detail == problem
    assert report.written == (not problem)


def test_a_failed_check_leaves_the_last_good_file_alone(project: Project) -> None:
    """R9"""
    good = project.run(ROWS.format(rows="(1, 'a')") + 'type = "not_empty"')
    before = good.path.read_bytes()
    bad = project.run(ROWS.format(rows="(1, 'a')") + 'type = "rows"\nmin = 5')
    assert bad.blocked and not bad.written
    assert good.path.read_bytes() == before
    assert [p.name for p in good.path.parent.iterdir()] == ["test.xlsx"]


def test_a_warning_is_shown_in_the_report(project: Project) -> None:
    """R10, R11"""
    report = project.run(ROWS.format(rows="(1, 'a')") + 'type = "rows"\nmin = 5\nlevel = "warning"')
    assert report.written
    sheet = load_workbook(report.path)["Checks"]
    assert [c.value for c in sheet[5]] == ["Warning", "A", "Has at least 5 rows", "Found 1 row."]
    assert sheet["A2"].value == "0 of 1 checks passed."


def test_the_checks_sheet_is_always_there(project: Project) -> None:
    """R11"""
    report = project.run('[[sheets]]\nname = "A"\nsql = "SELECT 1 AS n"')
    book = load_workbook(report.path)
    assert book.sheetnames == ["A", "Checks"]
    assert book["Checks"]["A2"].value == "This report has no checks."


def test_a_doubled_join_is_caught(project: Project) -> None:
    """R8. The mistake this tool exists for: a second matching row doubles the money."""
    project.data(
        "CREATE TABLE cities (name TEXT, zone TEXT);"
        "INSERT INTO cities VALUES ('Delhi', 'N'), ('Pune', 'W'), ('Pune', 'W');"
    )
    report = project.run(
        """
        [[sheets]]
        name = "Zones"
        sql = "SELECT zone, SUM(amount) AS amount FROM sales JOIN cities ON name = city GROUP BY 1"
        [[sheets.checks]]
        type = "matches"
        column = "amount"
        sql = "SELECT SUM(amount) FROM sales"
        """
    )
    assert report.blocked
    assert report.checks[0].detail.endswith("That is 949.50 too much.")


def test_a_check_on_a_missing_column(project: Project) -> None:
    """R3"""
    with pytest.raises(ReportError, match="no column called 'nope'"):
        project.run(ROWS.format(rows="(1, 'a')") + 'type = "not_null"\ncolumn = "nope"')
