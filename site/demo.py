"""Runs the real report_builder package for the website's demo, in the visitor's browser.

build.mjs also runs it once, to put a finished report on the page before anything has loaded.
"""

import json
import math
import shutil
import sqlite3
from datetime import date, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

from report_builder import ReportError, load, run, sample
from report_builder.settings import Column
from report_builder.workbook import NUMERIC, _format_of, total_of

HOME = Path("/demo")
BASE = Path("/base.db")
LAST_DAY = date(2026, 12, 31)
PREVIEW_ROWS = 10

# What happened to the data, as SQL. The dates are filled in with the month being reported.
SCENARIOS = {
    "fine": "",
    "managers": """
        CREATE TABLE managers (store_id INTEGER, manager TEXT);
        INSERT INTO managers VALUES
            (1, 'Meera'), (2, 'Farhan'), (3, 'Kavya'), (3, 'Rohit'), (4, 'Sunil'), (5, 'Tara');
    """,
    "missing": "DELETE FROM orders WHERE strftime('%d', ordered_on) BETWEEN '15' AND '21';",
    "slow": "DELETE FROM orders WHERE store_id = 4 AND id % 5 < 3;",
}


def template() -> dict[str, str]:
    """The example's own files, which the visitor can edit."""
    folder = files("report_builder") / "template"
    names = ["report.toml"] + [
        f"queries/{n}.sql" for n in ("stores", "check_sales", "daily", "products", "refunds")
    ]
    return {name: (folder / name).read_text(encoding="utf-8") for name in names}


def with_managers(sql: str) -> str:
    """The edit someone makes when asked to show each store's manager."""
    return sql.replace("    stores.city,\n", "    stores.city,\n    managers.manager,\n").replace(
        "FROM stores\n", "FROM stores\nJOIN managers ON managers.store_id = stores.id\n"
    )


def make(texts: dict[str, str], as_of: str, scenario: str) -> str:
    """Make one report and describe it as JSON."""
    shutil.rmtree(HOME, ignore_errors=True)
    (HOME / "queries").mkdir(parents=True)
    if not BASE.exists():
        sample.create(BASE, LAST_DAY)
    shutil.copy(BASE, HOME / "shop.db")
    db = sqlite3.connect(HOME / "shop.db")
    db.executescript(SCENARIOS[scenario])
    db.close()
    for name, text in texts.items():
        (HOME / name).write_text(text, encoding="utf-8")
    try:
        settings = load(HOME / "report.toml")
        report = run(settings, as_of=date.fromisoformat(as_of))
        sheets = [_sheet(sheet, report.tables[sheet.name]) for sheet in settings.sheets]
    except ReportError as error:
        return json.dumps({"problem": str(error)})
    return json.dumps(
        {
            "written": report.written,
            "path": str(report.path),
            "file": report.path.name,
            "checks": [
                {"status": c.status, "sheet": c.sheet, "rule": c.rule, "detail": c.detail}
                for c in report.checks
            ],
            "sheets": sheets,
        }
    )


def _sheet(sheet, table) -> dict:
    formats = [
        _format_of(sheet.columns.get(name, Column()), table, i)
        for i, name in enumerate(table.columns)
    ]
    total = None
    if sheet.total and table.rows:
        total = [
            _show(total_of(table, name, sheet.name), formats[i])
            if name in sheet.total
            else ("Total" if i == 0 else "")
            for i, name in enumerate(table.columns)
        ]
    chart = None
    if sheet.chart and table.rows:
        x, y = table.columns.index(sheet.chart.x), table.columns.index(sheet.chart.y)
        chart = {
            "type": sheet.chart.type,
            "title": sheet.chart.title,
            "points": [
                [_show(row[x], formats[x]), _height(row[y]), _show(row[y], formats[y])]
                for row in table.rows[:62]
            ],
        }
    return {
        "name": sheet.name,
        "note": sheet.note or "",
        "columns": [
            {
                "title": sheet.columns.get(name, Column()).title
                or name.replace("_", " ").capitalize(),
                "number": formats[i] in NUMERIC,
                "key": i == 0 or name in sheet.total,
            }
            for i, name in enumerate(table.columns)
        ],
        "rows": [
            [_show(value, formats[i]) for i, value in enumerate(row)]
            for row in table.rows[:PREVIEW_ROWS]
        ],
        "count": len(table.rows),
        "total": total,
        "chart": chart,
    }


def _height(value) -> float:
    return float(value) if isinstance(value, (int, float, Decimal)) else 0.0


def _show(value, fmt: str) -> str:
    """The value as Excel will display it."""
    if value is None:
        return ""
    if fmt in ("date", "datetime"):
        # A report stopped by a check can still hold values that are not dates.
        try:
            moment = datetime.fromisoformat(value) if isinstance(value, str) else value
        except ValueError:
            return value
        if not isinstance(moment, date):
            return str(value)
        return moment.strftime("%d %b %Y" if fmt == "date" else "%d %b %Y %H:%M")
    if fmt not in NUMERIC or not isinstance(value, (int, float, Decimal)):
        return str(value)
    if fmt == "percent":
        return f"{value:.1%}"
    if fmt == "number":
        return f"{value:,.2f}"
    whole = math.floor(abs(value) + 0.5)
    sign = "-" if value < 0 and whole else ""
    if fmt == "integer" or (value < 0 and whole >= 100000):
        return f"{sign}{'₹' if fmt == 'inr' else ''}{whole:,}"
    return f"{sign}₹{_lakh(whole)}"


def _lakh(whole: int) -> str:
    """12345678 as 1,23,45,678: the last three digits, then pairs."""
    head, tail = str(whole)[:-3], str(whole)[-3:]
    pairs = []
    while head:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*pairs, tail])
