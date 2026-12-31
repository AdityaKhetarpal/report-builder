"""Makes one report: run the queries, run the checks, and only then write the file."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from . import workbook
from .checks import CheckResult, blocking, run_check
from .errors import OutputError
from .settings import ParamValue, Settings
from .sources import Table, connect


@dataclass(frozen=True)
class Report:
    """What happened when a report was run."""

    path: Path
    """Where the file is, or where it would have gone."""
    written: bool
    as_of: date
    params: Mapping[str, ParamValue]
    checks: tuple[CheckResult, ...]
    tables: Mapping[str, Table]

    @property
    def blocked(self) -> bool:
        return bool(blocking(self.checks))


def run(
    settings: Settings,
    as_of: date | None = None,
    overrides: Mapping[str, str] | None = None,
    dry_run: bool = False,
) -> Report:
    """Run a report. The file is written only if no error-level check fails."""
    now = datetime.now(settings.schedule.timezone if settings.schedule else None)
    as_of = as_of or now.date()
    params = settings.params_for(as_of, overrides)
    path = settings.output_for(params)

    pages: list[workbook.Page] = []
    results: list[CheckResult] = []
    with connect(settings.source) as connection:
        for sheet in settings.sheets:
            table = connection.query(sheet.sql, params, sheet.where)
            # Look up every column the settings mention, so a typo stops here with a clear message.
            for name in (*sheet.columns, *sheet.total):
                table.index(name, sheet.name)
            if sheet.chart:
                table.index(sheet.chart.x, sheet.name)
                table.index(sheet.chart.y, sheet.name)
            pages.append(workbook.Page(sheet, table))
            results += [
                run_check(
                    sheet.name,
                    check,
                    table,
                    lambda sql, where: connection.query(sql, params, where),
                )
                for check in sheet.checks
            ]

    write = not dry_run and not blocking(results)
    if write:
        _write_safely(path, settings, pages, results, params, as_of, now)
    return Report(
        path, write, as_of, params, tuple(results), {p.sheet.name: p.table for p in pages}
    )


def _write_safely(
    path: Path,
    settings: Settings,
    pages: list[workbook.Page],
    results: list[CheckResult],
    params: Mapping[str, ParamValue],
    as_of: date,
    now: datetime,
) -> None:
    """Write next to the target and then swap, so a crash never leaves half a workbook."""
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(suffix=".tmp", prefix=".report-", dir=path.parent)
        os.close(handle)
        temporary = Path(name)
        workbook.write(temporary, settings, pages, results, params, as_of, now)
        os.chmod(temporary, 0o644)  # mkstemp makes files only the owner can read.
        os.replace(temporary, path)
    except OSError as error:
        raise OutputError(
            f"{path} could not be saved: {error.strerror or error}. "
            "If it is open in Excel, close it and try again."
        ) from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
