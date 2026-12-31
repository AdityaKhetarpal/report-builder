"""The ``report-builder`` command."""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import UTC, date, datetime
from importlib.resources import as_file, files
from pathlib import Path

from . import __version__, jobs, sample
from .checks import CheckResult
from .errors import ReportError, SettingsError
from .runner import run
from .settings import load
from .sqltest import run_tests

OK, STOPPED, PROBLEM = 0, 1, 2

EXIT_CODES = """exit codes:
  0  everything worked
  1  a check or a SQL test failed
  2  something needs fixing in the settings, the SQL or the setup"""


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.run(args))
    except ReportError as error:
        print(f"Problem: {error}", file=sys.stderr)
        return PROBLEM
    except KeyboardInterrupt:
        return OK


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="report-builder",
        description="Turn a settings file and SQL into a checked, formatted Excel report.",
        epilog=EXIT_CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"report-builder {__version__}")
    commands = parser.add_subparsers(title="commands", required=True, metavar="command")

    init = commands.add_parser("init", help="create a working example to copy from")
    init.add_argument("folder", type=Path)
    init.set_defaults(run=_init)

    one = commands.add_parser("run", help="make one report now")
    one.add_argument("settings", type=Path)
    one.add_argument(
        "--date", type=_date, metavar="YYYY-MM-DD", help="make it as if today were this date"
    )
    one.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="replace one [params] value",
    )
    one.add_argument(
        "--dry-run", action="store_true", help="run the queries and checks, but write no file"
    )
    one.set_defaults(run=_run)

    test = commands.add_parser("test", help="test the SQL on the made-up rows in tests/")
    test.add_argument("settings", type=Path)
    test.set_defaults(run=_test)

    due = commands.add_parser("due", help="make every report that is due, then stop")
    due.add_argument("paths", type=Path, nargs="+", help="settings files, or folders of them")
    due.set_defaults(run=_due)

    watch = commands.add_parser("watch", help="stay running and make each report when it is due")
    watch.add_argument("paths", type=Path, nargs="+", help="settings files, or folders of them")
    watch.add_argument(
        "--every", type=_minutes, default=5, metavar="MINUTES", help="how often to look (default 5)"
    )
    watch.set_defaults(run=_watch)
    return parser


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text} is not a date like 2026-12-31") from None


def _minutes(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("use a whole number of minutes, 1 or more")
    return int(text)


def _init(args: argparse.Namespace) -> int:
    folder: Path = args.folder
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise SettingsError(f"{folder} already has something in it. Give a new folder name.")
    with as_file(files(__package__) / "template") as template:
        shutil.copytree(template, folder, dirs_exist_ok=True)
    sample.create(folder / "shop.db", date.today())
    print(f"Created an example report in {folder}")
    print(f"Make it with: report-builder run {folder / 'report.toml'}")
    return OK


def _run(args: argparse.Namespace) -> int:
    overrides = {}
    for item in args.param:
        name, equals, value = item.partition("=")
        if not equals:
            raise SettingsError(f"--param needs NAME=VALUE, not '{item}'.")
        overrides[name] = value
    report = run(load(args.settings), args.date, overrides, args.dry_run)
    _print_checks(report.checks)
    if report.blocked:
        print("No file was written, because a check failed.", file=sys.stderr)
        return STOPPED
    print(
        "Everything ran. No file was written (dry run)." if args.dry_run else f"Wrote {report.path}"
    )
    return OK


def _print_checks(checks: tuple[CheckResult, ...]) -> None:
    for check in checks:
        print(f"{check.status:<8} {check.sheet}: {check.rule}. {check.detail}")


def _test(args: argparse.Namespace) -> int:
    results = run_tests(load(args.settings))
    for result in results:
        print(f"{'Failed' if result.problem else 'Passed':<8} {result.name}")
        if result.problem:
            print(f"         {result.problem}")
    return STOPPED if any(r.problem for r in results) else OK


def _due(args: argparse.Namespace) -> int:
    outcomes = jobs.run_due(jobs.find(args.paths), datetime.now(UTC), _tell)
    if any(o.problem and not (o.report and o.report.blocked) for o in outcomes):
        return PROBLEM
    return STOPPED if any(o.problem for o in outcomes) else OK


def _tell(outcome: jobs.Outcome) -> None:
    due = f" (due {outcome.due:%d %b %Y %H:%M})" if outcome.due else ""
    name = f"{datetime.now():%Y-%m-%d %H:%M} {outcome.settings_path}{due}"
    if not outcome.problem and outcome.report:
        print(f"{name}: wrote {outcome.report.path}", flush=True)
        return
    print(f"{name}: {outcome.problem}", file=sys.stderr, flush=True)
    if outcome.report:
        for check in outcome.report.checks:
            if not check.passed:
                print(f"  {check.sheet}: {check.rule}. {check.detail}", file=sys.stderr, flush=True)
    if outcome.gave_up:
        print(f"  Tried {outcome.tries} times. Waiting for the next due date.", file=sys.stderr)


def _watch(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    for path in jobs.find(args.paths):
        schedule = load(path).schedule
        if schedule:
            following = f"{schedule.next_due(now):%d %b %Y %H:%M}"
            print(f"{path}: {schedule.describe()}. Next: {following}", flush=True)
        else:
            print(f"{path}: no [schedule], so it is skipped.", flush=True)
    while True:
        jobs.run_due(jobs.find(args.paths), datetime.now(UTC), _tell)
        time.sleep(args.every * 60)
