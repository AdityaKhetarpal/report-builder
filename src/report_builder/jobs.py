"""Runs the reports that are due, and remembers which ones have been made.

``report-builder due`` is meant to be started every few minutes by cron or Windows Task Scheduler.
The memory is a small JSON file next to the settings files.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import ReportError, SettingsError
from .runner import Report, run
from .settings import Settings, load

STATE_FILE = ".report-builder.json"
MAX_TRIES = 3


@dataclass(frozen=True)
class Outcome:
    settings_path: Path
    due: datetime | None
    report: Report | None = None
    problem: str = ""
    tries: int = 0

    @property
    def gave_up(self) -> bool:
        return self.tries >= MAX_TRIES


def find(paths: Iterable[Path]) -> list[Path]:
    """Settings files named directly, plus every .toml file inside a named folder."""
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            found += sorted(path.glob("*.toml"))
        elif path.exists():
            found.append(path)
        else:
            raise SettingsError(f"There is nothing at {path}.")
    if not found:
        raise SettingsError("No .toml settings files were found there.")
    return found


def run_due(
    paths: Iterable[Path], now: datetime, tell: Callable[[Outcome], None] = lambda _: None
) -> list[Outcome]:
    """Run each report whose latest due time has not been dealt with yet.

    The report gets the date it was due, not today's date, so a late run covers the right period.
    A failure is recorded and the next report still runs.
    """
    outcomes: list[Outcome] = []
    for path in paths:
        try:
            settings = load(path)
        except ReportError as error:
            outcome = Outcome(path, None, problem=str(error))
        else:
            maybe = _run_if_due(settings, now)
            if maybe is None:
                continue
            outcome = maybe
        outcomes.append(outcome)
        tell(outcome)
    return outcomes


def _run_if_due(settings: Settings, now: datetime) -> Outcome | None:
    if settings.schedule is None:
        return None
    due = settings.schedule.latest_due(now)
    state = _read_state(settings.folder)
    entry = state.get(settings.path.name, {})
    same = entry.get("due") == due.isoformat()
    tries = entry.get("tries", 0) if same else 0
    if same and (entry.get("done") or tries >= MAX_TRIES):
        return None

    tries += 1
    report, problem = None, ""
    try:
        report = run(settings, as_of=due.date())
        if report.blocked:
            problem = "A check failed, so no file was written."
    except ReportError as error:
        problem = str(error)

    state = _read_state(settings.folder)  # Another report may have been recorded meanwhile.
    state[settings.path.name] = {
        "due": due.isoformat(),
        "done": not problem,
        "tries": tries,
        "problem": problem,
    }
    _write_state(settings.folder, state)
    return Outcome(settings.path, due, report, problem, tries)


def _read_state(folder: Path) -> dict[str, Any]:
    try:
        state = json.loads((folder / STATE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise SettingsError(
            f"{folder / STATE_FILE} is damaged: {error}. Delete it to start afresh. "
            "The latest report will then be made again."
        ) from None
    return state if isinstance(state, dict) else {}


def _write_state(folder: Path, state: dict[str, Any]) -> None:
    temporary = folder / f"{STATE_FILE}.tmp"
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, folder / STATE_FILE)
