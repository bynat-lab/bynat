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


def test_all_extra_combines_every_optional_integration_and_is_documented():
    extras = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]
    assert "all" in extras
    all_deps = extras["all"]
    assert len(all_deps) == len(set(all_deps))
    expected_deps = [
        dep
        for name, deps in extras.items()
        if name not in {"dev", "all"}
        for dep in deps
    ]
    assert set(all_deps) == set(expected_deps)
    assert "bynat[all]" in README.read_text(encoding="utf-8")
