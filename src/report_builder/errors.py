"""Errors that are the user's to fix. The command line prints them without a traceback."""


class ReportError(Exception):
    """Base class for every problem this package reports."""


class SettingsError(ReportError):
    """The settings file is missing something or has something it should not."""


class QueryError(ReportError):
    """A query could not run, or gave a result that cannot go into a sheet."""


class SourceError(ReportError):
    """The database or the CSV folder could not be opened."""


class OutputError(ReportError):
    """The finished workbook could not be saved."""
