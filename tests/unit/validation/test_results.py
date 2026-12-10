from dataclasses import FrozenInstanceError
from typing import cast

import pytest

from bynat.validation import CheckResult, ValidationReport, Violation
from bynat.validation.results import ViolationReason

pytestmark = pytest.mark.unit


def test_violation_is_frozen_and_optional_detail_defaults_to_none():
    violation = Violation(
        reason="missing_column", columns=("id",), row_positions=(0, 2)
    )
    assert violation.detail is None
    with pytest.raises(FrozenInstanceError):
        violation.reason = "other"


def test_check_result_defaults_to_no_violations_and_is_frozen():
    check = CheckResult(
        rule_index=0,
        rule_type="RequiredColumns",
        columns=("id",),
        passed=True,
    )
    assert check.violations == ()
    with pytest.raises(FrozenInstanceError):
        check.passed = False


def test_validation_report_passed_is_derived_from_checks():
    passing = CheckResult(0, "RequiredColumns", ("id",), True)
    failing = CheckResult(
        1,
        "NotNull",
        ("value",),
        False,
        (Violation("missing_value", ("value",), (1,)),),
    )
    assert ValidationReport((passing,)).passed is True
    assert ValidationReport((passing, failing)).passed is False


def test_validation_report_rejects_empty_checks():
    with pytest.raises(ValueError, match="at least one check"):
        ValidationReport(())


def test_validation_report_is_frozen():
    report = ValidationReport((CheckResult(0, "RequiredColumns", ("id",), True),))
    with pytest.raises(FrozenInstanceError):
        report.checks = ()


def test_check_result_rejects_inconsistent_passed_and_violations():
    violation = Violation("missing_value", ("value",), (1,))
    with pytest.raises(ValueError, match="passed must equal"):
        CheckResult(0, "NotNull", ("value",), True, (violation,))
    with pytest.raises(ValueError, match="passed must equal"):
        CheckResult(0, "NotNull", ("value",), False, ())


def test_result_models_normalize_list_fields_to_tuples():
    violation = Violation("missing_value", ["value"], [0])
    assert violation.columns == ("value",)
    assert violation.row_positions == (0,)

    check = CheckResult(0, "NotNull", ["value"], False, [violation])
    assert check.columns == ("value",)
    assert check.violations == (violation,)

    report = ValidationReport([check])
    assert report.checks == (check,)


def test_violation_rejects_unknown_reason_code():
    with pytest.raises(ValueError, match="unknown violation reason"):
        Violation(cast(ViolationReason, "not_a_reason"), ("value",), (0,))
