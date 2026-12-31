"""Named dates, such as ``@last_month_start``, worked out from the date of the report."""

from __future__ import annotations

import calendar
from collections.abc import Callable
from datetime import date, timedelta

from .errors import SettingsError


def month_start(day: date) -> date:
    return day.replace(day=1)


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _last_month(day: date) -> date:
    """The last day of the month before ``day``."""
    return month_start(day) - timedelta(days=1)


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _financial_year_start(day: date) -> date:
    """India's financial year starts on 1 April."""
    return date(day.year if day.month >= 4 else day.year - 1, 4, 1)


NAMED_DATES: dict[str, Callable[[date], date]] = {
    "today": lambda d: d,
    "yesterday": lambda d: d - timedelta(days=1),
    "week_start": _week_start,
    "week_end": lambda d: _week_start(d) + timedelta(days=6),
    "last_week_start": lambda d: _week_start(d) - timedelta(days=7),
    "last_week_end": lambda d: _week_start(d) - timedelta(days=1),
    "month_start": month_start,
    "month_end": month_end,
    "last_month_start": lambda d: month_start(_last_month(d)),
    "last_month_end": _last_month,
    "year_start": lambda d: date(d.year, 1, 1),
    "financial_year_start": _financial_year_start,
}


def resolve(name: str, as_of: date) -> date:
    """Turn a name without its ``@`` into a date."""
    try:
        return NAMED_DATES[name](as_of)
    except KeyError:
        raise SettingsError(
            f"@{name} is not a date this tool knows. "
            f"Use one of: {', '.join('@' + n for n in NAMED_DATES)}."
        ) from None
