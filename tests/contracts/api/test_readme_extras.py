"""Contract: the README extras table must match the declared pyproject extras."""

import os
import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(
    os.environ.get("BYNAT_VERIFY_SOURCE_ROOT", str(Path(__file__).resolve().parents[3]))
).resolve()
README = ROOT / "README.md"
PYPROJECT = ROOT / "pyproject.toml"
ROW = re.compile(r"^\| `([a-z]+)` \| .* \| `pip install 'bynat\[([a-z]+)\]'` \|$")


def test_readme_extras_table_matches_pyproject():
    rows = [
        match.groups()
        for line in README.read_text(encoding="utf-8").splitlines()
        if (match := ROW.match(line))
    ]
    assert rows
    declared = set(
        tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    ) - {"dev"}
    assert {name for name, _ in rows} == declared
    assert all(name == installed for name, installed in rows)


def test_readme_does_not_invent_an_all_extra():
    assert "bynat[all]" not in README.read_text(encoding="utf-8")
