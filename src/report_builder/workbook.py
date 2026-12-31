"""Writes the finished workbook."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from .checks import CheckResult
from .errors import QueryError
from .settings import Column, Settings, Sheet
from .sources import Table

MAX_ROWS = 1_048_000  # Excel stops at 1,048,576. This leaves room for the title and total rows.
MAX_TEXT = 32_767

# Excel has no built-in lakh and crore grouping. A format can hold only two conditions, which this
# one spends on crore and lakh, so negative amounts below minus one lakh get western commas.
INR = '[>=10000000]"₹"##\\,##\\,##\\,##0;[>=100000]"₹"##\\,##\\,##0;"₹"#,##0'

NUMBER_FORMATS = {
    "integer": "#,##0",
    "number": "#,##0.00",
    "inr": INR,
    "percent": "0.0%",
    "date": "dd mmm yyyy",
    "datetime": "dd mmm yyyy hh:mm",
}
NUMERIC = ("integer", "number", "inr", "percent")

INK, HEAD, LINE, SOFT = "#17322A", "#1F5C46", "#D5DED9", "#6B7C75"
STATUS_COLOURS = {"Passed": "#1F6B45", "Warning": "#8A5A00", "Failed": "#A32A1E"}


@dataclass(frozen=True)
class Page:
    sheet: Sheet
    table: Table


def write(
    path: Path,
    settings: Settings,
    pages: Sequence[Page],
    results: Sequence[CheckResult],
    params: Mapping[str, Any],
    as_of: date,
    made_at: datetime,
) -> None:
    book = xlsxwriter.Workbook(
        str(path),
        # Text stays text: nothing from the database may turn into a formula or a link.
        {"strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False},
    )
    book.set_properties({"title": settings.title, "comments": "Made by report-builder"})
    book.set_calc_mode("auto")
    styles = _Styles(book)
    for page in pages:
        _write_page(book, styles, settings.title, page)
    _write_checks(book, styles, settings, results, params, as_of, made_at)
    book.close()


class _Styles:
    """Makes each cell format once and reuses it."""

    def __init__(self, book: Any) -> None:
        self.book = book
        self.made: dict[tuple[tuple[str, Any], ...], Any] = {}

    def __call__(self, **options: Any) -> Any:
        options = {"font_name": "Calibri", "font_size": 11, "font_color": INK, **options}
        key = tuple(sorted(options.items()))
        if key not in self.made:
            self.made[key] = self.book.add_format(options)
        return self.made[key]

    def title(self) -> Any:
        return self(bold=True, font_size=15)

    def note(self) -> Any:
        return self(font_color=SOFT)

    def head(self, right: bool = False) -> Any:
        return self(
            bold=True,
            font_color="#FFFFFF",
            bg_color=HEAD,
            align="right" if right else "left",
            valign="vcenter",
            text_wrap=True,
        )

    def cell(self, fmt: str, total: bool = False) -> Any:
        options: dict[str, Any] = {"bottom": 1, "bottom_color": LINE}
        if fmt in NUMBER_FORMATS:
            options["num_format"] = NUMBER_FORMATS[fmt]
        if fmt in ("date", "datetime"):
            options["align"] = "left"
        if total:
            options |= {"bold": True, "top": 1, "top_color": HEAD, "bottom": 0}
        return self(**options)


def _write_page(book: Any, styles: _Styles, report_title: str, page: Page) -> None:
    sheet, table = page.sheet, page.table
    if len(table.rows) > MAX_ROWS:
        raise QueryError(
            f"Sheet '{sheet.name}' has {len(table.rows):,} rows, more than Excel can hold."
        )
    ws = book.add_worksheet(sheet.name)
    ws.hide_gridlines(2)
    ws.write_string(0, 0, f"{report_title}: {sheet.name}", styles.title())
    ws.write_string(1, 0, sheet.note or "", styles.note())

    formats = [
        _format_of(sheet.columns.get(name, Column()), table, i)
        for i, name in enumerate(table.columns)
    ]
    titles = [
        sheet.columns.get(name, Column()).title or name.replace("_", " ").capitalize()
        for name in table.columns
    ]
    head = 3
    for i, title in enumerate(titles):
        ws.write_string(head, i, title, styles.head(right=formats[i] in NUMERIC))
    ws.set_row(head, 22)
    ws.freeze_panes(head + 1, 0)

    first = head + 1
    for r, row in enumerate(table.rows, first):
        for c, value in enumerate(row):
            where = f"Sheet '{sheet.name}', column '{table.columns[c]}', row {r - first + 1}"
            _write_value(ws, r, c, value, formats[c], styles.cell(formats[c]), where)
    last = first + len(table.rows) - 1

    if table.rows:
        ws.autofilter(head, 0, last, len(table.columns) - 1)
    if sheet.total and table.rows:
        _write_total(ws, styles, sheet, table, formats, first, last)
    for c, name in enumerate(table.columns):
        width = sheet.columns.get(name, Column()).width or _width(
            titles[c], table.rows, c, formats[c], name in sheet.total
        )
        ws.set_column(c, c, width)
    if sheet.chart and table.rows:
        _add_chart(book, ws, sheet, table, formats, first, last)

    ws.set_landscape()
    ws.set_paper(9)  # A4
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(head)


def _format_of(column: Column, table: Table, index: int) -> str:
    """The format the settings ask for, or one that suits the values."""
    if column.format:
        return column.format
    values = [row[index] for row in table.rows if row[index] is not None]
    if not values or any(isinstance(v, (str, bool, bytes)) for v in values):
        return "text"
    if all(isinstance(v, datetime) for v in values):
        return "datetime"
    if all(isinstance(v, date) for v in values):
        return "date"
    if all(isinstance(v, int) for v in values):
        return "integer"
    if all(isinstance(v, (int, float, Decimal)) for v in values):
        return "number"
    return "text"


def _write_value(ws: Any, r: int, c: int, value: Any, fmt: str, style: Any, where: str) -> None:
    if value is None:
        ws.write_blank(r, c, None, style)
    elif fmt == "text":
        text = str(value)
        if len(text) > MAX_TEXT:
            raise QueryError(f"{where} has {len(text):,} characters. Excel allows {MAX_TEXT:,}.")
        ws.write_string(r, c, text, style)
    elif fmt in ("date", "datetime"):
        ws.write_datetime(r, c, _as_datetime(value, where), style)
    else:
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise QueryError(f"{where} should be a number, but is {value!r}.")
        if isinstance(value, int) and abs(value) >= 10**15:
            # Excel keeps 15 digits and turns the rest into zeros, which ruins account numbers.
            ws.write_string(r, c, str(value), style)
        elif not math.isfinite(value):
            raise QueryError(f"{where} is {value}, which Excel cannot store.")
        else:
            ws.write_number(r, c, float(value), style)


def _as_datetime(value: Any, where: str) -> datetime:
    """SQLite keeps dates as text, so read ISO text as well as real dates."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise QueryError(
                f"{where} should be a date like 2026-12-31, but is '{value}'."
            ) from None
    if isinstance(value, datetime):
        moment = value.replace(tzinfo=None)  # Excel has no time zones. Keep the clock time.
    elif isinstance(value, date):
        moment = datetime(value.year, value.month, value.day)
    else:
        raise QueryError(f"{where} should be a date, but is {value!r}.")
    if moment.year < 1900:
        raise QueryError(f"{where} is {moment:%Y-%m-%d}. Excel dates start in 1900.")
    return moment


def _write_total(
    ws: Any,
    styles: _Styles,
    sheet: Sheet,
    table: Table,
    formats: Sequence[str],
    first: int,
    last: int,
) -> None:
    r = last + 1
    for c, name in enumerate(table.columns):
        style = styles.cell(formats[c], total=True)
        if name in sheet.total:
            letter = xl_col_to_name(c)
            # A live formula, stored with its answer so previews that cannot calculate show it too.
            # SUBTOTAL(109) leaves out rows hidden by a filter.
            ws.write_formula(
                r,
                c,
                f"=SUBTOTAL(109,{letter}{first + 1}:{letter}{last + 1})",
                style,
                total_of(table, name, sheet.name),
            )
        elif c == 0:
            ws.write_string(r, c, "Total", style)
        else:
            ws.write_blank(r, c, None, style)


def total_of(table: Table, name: str, sheet: str) -> float:
    values = [v for v in table.column(name, sheet) if v is not None]
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise QueryError(f"Sheet '{sheet}': cannot add up {name}, because it has {value!r}.")
    return math.fsum(float(v) for v in values)


def _width(title: str, rows: Sequence[tuple[Any, ...]], c: int, fmt: str, has_total: bool) -> float:
    if fmt in ("date", "datetime"):
        longest = 11 if fmt == "date" else 17
    elif fmt in NUMERIC:
        numbers = [float(row[c]) for row in rows if isinstance(row[c], (int, float, Decimal))]
        biggest = sum(map(abs, numbers)) if has_total else max(map(abs, numbers), default=0)
        longest = len(f"{biggest:,.2f}" if fmt == "number" else f"{biggest:,.0f}") + 2
    else:
        longest = max((len(str(row[c])) for row in rows if row[c] is not None), default=0)
    return min(max(longest, len(title) + 3, 9) + 2, 60)


def _add_chart(
    book: Any,
    ws: Any,
    sheet: Sheet,
    table: Table,
    formats: Sequence[str],
    first: int,
    last: int,
) -> None:
    assert sheet.chart is not None
    x, y = table.index(sheet.chart.x, sheet.name), table.index(sheet.chart.y, sheet.name)
    chart = book.add_chart({"type": sheet.chart.type})
    series: dict[str, Any] = {
        "name": sheet.chart.title,
        "categories": [sheet.name, first, x, last, x],
        "values": [sheet.name, first, y, last, y],
    }
    if sheet.chart.type == "line":
        series["line"] = {"color": HEAD, "width": 2.25}
    else:
        series |= {"fill": {"color": HEAD}, "gap": 60}
    chart.add_series(series)
    chart.set_title({"name": sheet.chart.title, "name_font": {"size": 12, "color": INK}})
    chart.set_legend({"none": True})
    names: dict[str, Any] = {"line": {"color": LINE}, "num_font": {"color": SOFT}}
    values: dict[str, Any] = {
        "num_format": NUMBER_FORMATS.get(formats[y], "General"),
        "major_gridlines": {"visible": True, "line": {"color": LINE}},
        "line": {"none": True},
        "num_font": {"color": SOFT},
    }
    if sheet.chart.type == "bar":
        names["reverse"] = True  # Otherwise Excel draws the first row at the bottom.
        values["label_position"] = "high"
    if formats[x] == "date":
        names |= {"num_format": "dd mmm", "date_axis": True}
    # A bar chart lies on its side, so its names run up the y axis.
    sideways = sheet.chart.type == "bar"
    chart.set_x_axis(values if sideways else names)
    chart.set_y_axis(names if sideways else values)
    chart.set_size({"width": 620, "height": 340})
    ws.insert_chart(first, len(table.columns) + 1, chart)


def _write_checks(
    book: Any,
    styles: _Styles,
    settings: Settings,
    results: Sequence[CheckResult],
    params: Mapping[str, Any],
    as_of: date,
    made_at: datetime,
) -> None:
    ws = book.add_worksheet("Checks")
    ws.hide_gridlines(2)
    ws.write_string(0, 0, f"{settings.title}: Checks", styles.title())
    warnings = sum(not r.passed for r in results)
    summary = f"{len(results) - warnings} of {len(results)} checks passed."
    ws.write_string(1, 0, summary if results else "This report has no checks.", styles.note())
    row = 3
    for c, title in enumerate(("Result", "Sheet", "What was checked", "Detail")):
        ws.write_string(row, c, title, styles.head())
    ws.set_row(row, 22)
    for result in results:
        row += 1
        line = {"bottom": 1, "bottom_color": LINE, "valign": "top"}
        ws.write_string(
            row,
            0,
            result.status,
            styles(bold=True, **(line | {"font_color": STATUS_COLOURS[result.status]})),
        )
        for c, text in enumerate((result.sheet, result.rule, result.detail), 1):
            ws.write_string(row, c, text, styles(text_wrap=True, **line))
    row += 2
    facts = {
        "Report date": f"{as_of:%d %b %Y}",
        "Made at": f"{made_at:%d %b %Y %H:%M %Z}".strip(),
        **{
            f"Value: {k}": f"{v:%d %b %Y}" if isinstance(v, date) else str(v)
            for k, v in params.items()
        },
    }
    for name, text in facts.items():
        ws.write_string(row, 0, name, styles.note())
        ws.write_string(row, 1, text, styles())
        row += 1
    for c, width in enumerate((24, 22, 44, 60)):
        ws.set_column(c, c, width)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
