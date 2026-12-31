"""Turn a settings file and SQL queries into a checked, formatted Excel report."""

from importlib.metadata import PackageNotFoundError, version

from .checks import CheckResult
from .errors import ReportError
from .runner import Report, run
from .settings import Settings, load

try:
    __version__ = version("report-builder")
except PackageNotFoundError:
    __version__ = "0"

__all__ = ["CheckResult", "Report", "ReportError", "Settings", "load", "run"]
