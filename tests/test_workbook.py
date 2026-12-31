from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from conftest import Project
from report_builder import ReportError
from report_builder.workbook import INR


def test_formats_titles_and_widths(project: Project) -> None:
    """R14"""
    report = project.run(
        """
        [[sheets]]
        name = "A"
        note = "A note"
        sql = '''SELECT '2026-06-09' AS paid_on, 12345678 AS amount, 0.256 AS share,
                 1200 AS orders, 'x' AS a_long_text_column'''
        [sheets.columns]
        paid_on = { format = "date" }
        amount = { title = "Amount paid", format = "inr" }
        share = { format = "percent", width = 30 }
        """
    )
    sheet = load_workbook(report.path)["A"]
    assert sheet["A2"].value == "A note"
    assert [c.value for c in sheet[4]] == [
        "Paid on",
        "Amount paid",
        "Share",
        "Orders",
        "A long text column",
    ]
    assert sheet["A5"].value == datetime(2026, 6, 9)
    assert (sheet["B5"].value, sheet["B5"].number_format) == (12345678, INR)
    assert (sheet["C5"].value, sheet["C5"].number_format) == (0.256, "0.0%")
    assert sheet["D5"].number_format == "#,##0"
    assert sheet.column_dimensions["C"].width == pytest.approx(30, abs=1)
    assert sheet.column_dimensions["E"].width > len("A long text column")


def test_total_chart_and_frozen_header(project: Project) -> None:
    """R15"""
    text = """
    [[sheets]]
    name = "A"
    sql = "SELECT city, SUM(amount) AS amount FROM sales GROUP BY city"
    total = ["amount"]
    chart = { type = "bar", x = "city", y = "amount" }
    """
    path = project.run(text).path
    sheet = load_workbook(path)["A"]
    assert sheet.freeze_panes == "A5"
    assert sheet["A7"].value == "Total"
    assert sheet["B7"].value == "=SUBTOTAL(109,B5:B6)"
    # The answer is stored too, for previews that cannot calculate.
    assert load_workbook(path, data_only=True)["A"]["B7"].value == 1300
    with ZipFile(path) as parts:
        assert "$B$5:$B$6" in parts.read("xl/charts/chart1.xml").decode()


def test_text_is_never_changed(project: Project) -> None:
    """R16"""
    texts = ["=1+1", "+91 98765", "@SUM(A1)", "https://example.com", "007", "नमस्ते", "a\nb"]
    project.data("CREATE TABLE notes (text TEXT, account INTEGER)")
    values = ", ".join(f"('{t}', 123456789012345678)" for t in texts)
    project.data(f"INSERT INTO notes VALUES {values}")
    report = project.run('[[sheets]]\nname = "A"\nsql = "SELECT * FROM notes"')
    sheet = load_workbook(report.path)["A"]
    for row, text in enumerate(texts, 5):
        assert (sheet.cell(row, 1).value, sheet.cell(row, 1).data_type) == (text, "s")
        assert sheet.cell(row, 2).value == "123456789012345678"
    assert sheet["A5"].hyperlink is None


def test_empty_result_still_makes_a_sheet(project: Project) -> None:
    report = project.run(
        """
        [[sheets]]
        name = "A"
        sql = "SELECT * FROM sales WHERE 0"
        total = ["amount"]
        chart = { type = "line", x = "day", y = "amount" }
        """
    )
    sheet = load_workbook(report.path)["A"]
    assert [c.value for c in sheet[4]] == ["Id", "Day", "City", "Amount"]
    assert sheet.max_row == 4


@pytest.mark.parametrize(
    ("sql", "fmt", "words"),
    [
        ("'soon'", "date", "should be a date like 2026-12-31, but is 'soon'"),
        ("'12a'", "inr", "should be a number, but is '12a'"),
        ("9e999", "number", "Excel cannot store"),
        ("'1857-05-10'", "date", "Excel dates start in 1900"),
    ],
)
def test_values_that_do_not_fit(project: Project, sql: str, fmt: str, words: str) -> None:
    """R3. A failure while writing must not leave a file behind."""
    with pytest.raises(ReportError, match=words) as error:
        project.run(
            f'[[sheets]]\nname = "A"\nsql = "SELECT {sql} AS v"\n'
            f'columns = {{ v = {{ format = "{fmt}" }} }}'
        )
    assert "Sheet 'A', column 'v', row 1" in str(error.value)
    assert list((project.folder / "out").iterdir()) == []


def test_folder_that_cannot_be_written(project: Project) -> None:
    Path(project.folder / "out").write_text("a file, not a folder")
    with pytest.raises(ReportError, match="could not be saved"):
        project.run('[[sheets]]\nname = "A"\nsql = "SELECT 1 AS n"')
