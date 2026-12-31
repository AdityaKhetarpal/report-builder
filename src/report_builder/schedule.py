"""When a report is due. Pure date arithmetic, so it can be tested without waiting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from .dates import month_end

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class Schedule:
    every: Literal["day", "week", "month"]
    at: time
    timezone: ZoneInfo
    weekday: int = 0
    """0 is Monday. Used when ``every`` is "week"."""
    month_day: int | None = 1
    """1 to 28, or None for the last day. Used when ``every`` is "month"."""

    def _falls_on(self, day: date) -> bool:
        if self.every == "day":
            return True
        if self.every == "week":
            return day.weekday() == self.weekday
        if self.month_day is None:
            return day == month_end(day)
        return day.day == self.month_day

    def _at(self, day: date) -> datetime:
        return datetime.combine(day, self.at, tzinfo=self.timezone)

    def latest_due(self, now: datetime) -> datetime:
        """The most recent time this report was due, at or before ``now``."""
        day = now.astimezone(self.timezone).date()
        while not (self._falls_on(day) and self._at(day) <= now):
            day -= timedelta(days=1)
        return self._at(day)

    def next_due(self, now: datetime) -> datetime:
        """The next time this report is due, after ``now``."""
        day = now.astimezone(self.timezone).date()
        while not (self._falls_on(day) and self._at(day) > now):
            day += timedelta(days=1)
        return self._at(day)

    def describe(self) -> str:
        when = {
            "day": "every day",
            "week": f"every {WEEKDAYS[self.weekday].capitalize()}",
            "month": "on the last day of every month"
            if self.month_day is None
            else f"on day {self.month_day} of every month",
        }[self.every]
        return f"{when} at {self.at:%H:%M} ({self.timezone.key})"
