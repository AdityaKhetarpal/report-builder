import json
from datetime import UTC, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from conftest import BASE, Project
from report_builder.jobs import STATE_FILE, find, run_due
from report_builder.schedule import Schedule

INDIA = ZoneInfo("Asia/Kolkata")


def at(text: str, zone: ZoneInfo = INDIA) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=zone)


@pytest.mark.parametrize(
    ("schedule", "now", "latest", "following"),
    [
        (
            Schedule("day", time(8), INDIA),
            "2026-06-09T07:59",
            "2026-06-08T08:00",
            "2026-06-09T08:00",
        ),
        (
            Schedule("day", time(8), INDIA),
            "2026-06-09T08:00",
            "2026-06-09T08:00",
            "2026-06-10T08:00",
        ),
        (
            Schedule("week", time(9), INDIA, weekday=0),
            "2026-06-07T10:00",
            "2026-06-01T09:00",
            "2026-06-08T09:00",
        ),
        (
            Schedule("month", time(8), INDIA, month_day=1),
            "2027-01-01T07:00",
            "2026-12-01T08:00",
            "2027-01-01T08:00",
        ),
        (
            Schedule("month", time(8), INDIA, month_day=None),
            "2026-03-15T00:00",
            "2026-02-28T08:00",
            "2026-03-31T08:00",
        ),
    ],
)
def test_due_times(schedule: Schedule, now: str, latest: str, following: str) -> None:
    """R17"""
    assert schedule.latest_due(at(now)) == at(latest)
    assert schedule.next_due(at(now)) == at(following)


def test_due_time_uses_the_reports_time_zone() -> None:
    """R17. 03:00 UTC is already past 08:00 in India."""
    schedule = Schedule("day", time(8), INDIA)
    assert schedule.latest_due(datetime(2026, 6, 9, 3, 0, tzinfo=UTC)) == at("2026-06-09T08:00")
    assert schedule.latest_due(datetime(2026, 6, 9, 2, 0, tzinfo=UTC)) == at("2026-06-08T08:00")


def test_clock_changes_do_not_move_the_report() -> None:
    """R17. London goes from UTC+0 to UTC+1 on 29 March 2026."""
    london = ZoneInfo("Europe/London")
    schedule = Schedule("day", time(8), london)
    assert schedule.next_due(at("2026-03-28T09:00", london)).astimezone(UTC).hour == 7


REPORT = """
[params]
start = "@last_month_start"
[schedule]
every = "month"
day = 1
at = "08:00"
timezone = "Asia/Kolkata"
[[sheets]]
name = "A"
sql = "SELECT :start AS start"
"""
OUT = BASE.replace("test.xlsx", "{start}.xlsx")


def made(project: Project) -> list[str]:
    return sorted(p.name for p in (project.folder / "out").glob("*.xlsx"))


def test_each_due_report_is_made_once(project: Project) -> None:
    """R17"""
    paths = [project.write(REPORT, OUT)]
    assert len(run_due(paths, at("2026-06-01T08:00"))) == 1
    assert run_due(paths, at("2026-06-01T08:05")) == []
    assert run_due(paths, at("2026-06-30T23:59")) == []
    assert len(run_due(paths, at("2026-07-01T08:00"))) == 1
    assert made(project) == ["2026-05-01.xlsx", "2026-06-01.xlsx"]


def test_a_late_report_covers_the_right_month(project: Project) -> None:
    """R18. Off from June to 3 August: the 1 August report still covers July."""
    run_due([project.write(REPORT, OUT)], at("2026-08-03T11:00"))
    assert made(project) == ["2026-07-01.xlsx"]


def test_failures_are_retried_then_left(project: Project) -> None:
    """R19"""
    broken = project.write(REPORT.replace("SELECT :start", "SELECT nope, :start"), OUT)
    good = project.folder / "second.toml"
    good.write_text(OUT + REPORT, encoding="utf-8")
    invalid = project.folder / "third.toml"
    invalid.write_text("title = 1", encoding="utf-8")
    now = at("2026-06-01T08:00")

    first = run_due([invalid, broken, good], now)
    assert [bool(o.problem) for o in first] == [True, True, False]
    assert made(project) == ["2026-05-01.xlsx"]
    assert [o.tries for o in run_due([broken], now) + run_due([broken], now)] == [2, 3]
    assert run_due([broken], now) == []

    # A new due date starts again, and a fixed report then works.
    project.write(REPORT, OUT)
    assert run_due([broken], at("2026-07-01T08:00"))[0].problem == ""


def test_a_blocked_report_is_not_recorded_as_done(project: Project) -> None:
    """R9, R19"""
    check = '[[sheets.checks]]\ntype = "rows"\nmin = 2'
    outcome = run_due([project.write(REPORT + check, OUT)], at("2026-06-01T08:00"))[0]
    assert outcome.problem.startswith("A check failed")
    state = json.loads((project.folder / STATE_FILE).read_text())
    assert state["report.toml"]["done"] is False


def test_find_looks_inside_folders(tmp_path: Path) -> None:
    (tmp_path / "b.toml").touch()
    (tmp_path / "a.toml").touch()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "c.toml").touch()
    assert [p.name for p in find([tmp_path])] == ["a.toml", "b.toml"]
