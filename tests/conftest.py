from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from report_builder import Report, load, run

BASE = """
title = "Test"
output = "out/test.xlsx"
[source]
type = "sqlite"
path = "data.db"
"""


class Project:
    """A small report in a temporary folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.settings = folder / "report.toml"

    def data(self, sql: str) -> None:
        db = sqlite3.connect(self.folder / "data.db")
        db.executescript(sql)
        db.close()

    def write(self, text: str, base: str = BASE) -> Path:
        self.settings.write_text(base + text, encoding="utf-8")
        return self.settings

    def run(self, text: str, base: str = BASE, **options: Any) -> Report:
        return run(load(self.write(text, base)), **options)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    project = Project(tmp_path)
    project.data(
        """
        CREATE TABLE sales (id INTEGER, day TEXT, city TEXT, amount REAL);
        INSERT INTO sales VALUES
            (1, '2026-05-31', 'Delhi', 100), (2, '2026-06-01', 'Delhi', 250.5),
            (3, '2026-06-30', 'Pune', 49.5), (4, '2026-07-01', 'Pune', 900);
        """
    )
    return project
