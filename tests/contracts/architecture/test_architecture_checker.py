from pathlib import Path

import pytest

from tools import check_architecture

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_architecture_checker_reports_zero_violations() -> None:
    assert check_architecture.check_paths([REPO_ROOT / "bynat"]) == []


def test_architecture_checker_self_tests_pass() -> None:
    assert check_architecture.run_self_tests() == 0
