import sqlite3
from pathlib import Path

import pytest
from openpyxl import load_workbook

from conftest import Project
from report_builder.cli import main


@pytest.fixture
def example(tmp_path: Path) -> Path:
    folder = tmp_path / "example"
    assert main(["init", str(folder)]) == 0
    return folder


def test_the_example_works_straight_away(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R1, R2, R20"""
    assert main(["run", str(example / "report.toml")]) == 0
    assert "Failed" not in capsys.readouterr().out
    (path,) = (example / "output").glob("*.xlsx")
    book = load_workbook(path, data_only=True)
    assert book.sheetnames == ["Stores", "Daily sales", "Products", "Refunds", "Checks"]
    # The same sales, added up by store, by day and by product.
    totals = {
        name: _total(book[name], column)
        for name, column in [("Stores", 4), ("Daily sales", 3), ("Products", 4)]
    }
    assert len(set(totals.values())) == 1 and totals["Stores"] > 0
    assert not list(example.rglob("*.py"))


def _total(sheet, column: int) -> float:  # type: ignore[no-untyped-def]
    (row,) = [r for r in sheet.iter_rows(min_row=5) if r[0].value == "Total"]
    return row[column - 1].value


def test_missing_days_stop_the_example(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R8, R9, R20"""
    db = sqlite3.connect(example / "shop.db")
    db.execute("DELETE FROM orders WHERE strftime('%d', ordered_on) IN ('10', '11', '12', '13')")
    db.commit()
    db.close()
    assert main(["run", str(example / "report.toml")]) == 1
    assert "No file was written" in capsys.readouterr().err
    assert not (example / "output").exists()


def test_sql_tests(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R13"""
    settings = str(example / "report.toml")
    assert main(["test", settings]) == 0
    query = example / "queries" / "stores.sql"
    query.write_text(query.read_text().replace("AND orders.status = 'paid'", ""))
    assert main(["test", settings]) == 1
    assert "row 1, orders: expected 2, got 3" in capsys.readouterr().out


def test_sql_test_with_a_wrong_column(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R13, R3"""
    tests = example / "tests" / "stores.toml"
    tests.write_text(tests.read_text().replace('status = "paid"', 'state = "paid"', 1))
    assert main(["test", str(example / "report.toml")]) == 1
    assert "the real table orders has no column 'state'" in capsys.readouterr().out


def test_init_never_overwrites(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R1"""
    assert main(["init", str(example)]) == 2
    assert "already has something in it" in capsys.readouterr().err


def test_dry_run_and_past_dates(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R7"""
    settings = str(example / "report.toml")
    assert main(["run", settings, "--dry-run"]) == 0
    assert not (example / "output").exists()
    # The sample holds no data for 2020, so the checks stop it.
    assert main(["run", settings, "--date", "2020-02-01"]) == 1
    assert "Found 0 rows" in capsys.readouterr().out


def test_setup_problems_have_their_own_exit_code(
    tmp_path: Path, project: Project, capsys: pytest.CaptureFixture[str]
) -> None:
    """R3, R20"""
    assert main(["run", str(tmp_path / "missing.toml")]) == 2
    settings = str(project.write('[[sheets]]\nname = "A"\nsql = "SELECT 1"'))
    assert main(["run", settings, "--param", "x=1"]) == 2
    assert main(["run", settings, "--param", "x"]) == 2
    err = capsys.readouterr().err
    assert err.count("Problem: ") == 3 and "Traceback" not in err


def test_due_command(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R17, R20"""
    assert main(["due", str(example)]) == 0
    assert "wrote" in capsys.readouterr().out
    assert main(["due", str(example)]) == 0
    assert capsys.readouterr().out == ""
