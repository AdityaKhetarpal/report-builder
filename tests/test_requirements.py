"""Every requirement in docs/requirements.md has to be named by at least one test."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_every_requirement_has_a_test() -> None:
    text = (ROOT / "docs" / "requirements.md").read_text(encoding="utf-8")
    wanted = re.findall(r"^- \*\*(R\d+)\*\*", text, re.MULTILINE)
    assert len(wanted) == 20
    tests = "\n".join(
        p.read_text(encoding="utf-8")
        for p in Path(__file__).parent.glob("test_*.py")
        if p != Path(__file__)
    )
    covered = set(re.findall(r"\bR\d+\b", tests))
    assert [r for r in wanted if r not in covered] == []
