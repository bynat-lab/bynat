from pathlib import Path

import pytest

import bynat
from tools import check_architecture

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_DIR = Path(bynat.__file__).resolve().parent


def test_architecture_checker_reports_zero_violations() -> None:
    assert PACKAGE_DIR.is_dir()
    assert check_architecture.check_paths([PACKAGE_DIR], config_path=REPO_ROOT / "pyproject.toml") == []


def test_architecture_checker_self_tests_pass() -> None:
    assert check_architecture.run_self_tests() == 0
