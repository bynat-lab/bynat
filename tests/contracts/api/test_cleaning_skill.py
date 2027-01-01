"""Run the portable cleaning skill's examples against the active bynat installation."""

import doctest
import os
from pathlib import Path

import pytest

ROOT = Path(
    os.environ.get("BYNAT_VERIFY_SOURCE_ROOT", Path(__file__).resolve().parents[3])
)
SKILL = ROOT / ".agents/skills/bynat-cleaning"


@pytest.mark.integration
def test_cleaning_skill_examples():
    result = doctest.testfile(
        str(SKILL / "references/examples.md"), module_relative=False, encoding="utf-8"
    )
    assert result.attempted > 0
    assert result.failed == 0
