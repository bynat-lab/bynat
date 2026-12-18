import ast
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import cast

import numpy as np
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


def test_violation_from_trusted_positions_fields_and_immutability():
    violation = Violation._from_trusted_positions(
        "missing_value", ("id",), (0, 2), "detail"
    )
    assert violation.reason == "missing_value"
    assert violation.columns == ("id",)
    assert violation.row_positions == (0, 2)
    assert violation.detail == "detail"
    with pytest.raises(FrozenInstanceError):
        violation.reason = "other"


def test_violation_from_trusted_positions_rejects_unknown_reason():
    with pytest.raises(ValueError, match="unknown violation reason"):
        Violation._from_trusted_positions(
            cast(ViolationReason, "not_a_reason"), ("value",), (0,)
        )


def test_violation_from_trusted_positions_rejects_negative_positions_and_bad_types():
    with pytest.raises(ValueError, match="non-negative"):
        Violation._from_trusted_positions("missing_value", ("value",), (0, -1))
    with pytest.raises(ValueError, match="non-negative"):
        Violation._from_trusted_positions("missing_value", ["value"], [-1])
    with pytest.raises(TypeError):
        Violation._from_trusted_positions(
            "missing_value", ("value",), cast(tuple[int, ...], (True,))
        )
    with pytest.raises(TypeError):
        Violation._from_trusted_positions(
            "missing_value", ("value",), (0,), cast(str, 123)
        )


def test_violation_from_trusted_positions_normalizes_lists_consistently_with_init():
    columns_list = ["id"]
    rows_list = np.array([True, False, True]).nonzero()[0].tolist()

    trusted = Violation._from_trusted_positions(
        "missing_value", columns_list, rows_list, "detail"
    )
    public = Violation("missing_value", columns_list, rows_list, "detail")

    assert trusted == public
    assert isinstance(trusted.columns, tuple)
    assert isinstance(trusted.row_positions, tuple)
    assert trusted.columns == ("id",)
    assert trusted.row_positions == (0, 2)

    columns_list.append("other")
    rows_list.append(99)
    assert trusted.columns == ("id",)
    assert trusted.row_positions == (0, 2)


def test_violation_trusted_normalizes_and_validates():
    violation = Violation._trusted("custom_reason", ["id"], [0, 1], "detail")
    assert violation.reason == "custom_reason"
    assert violation.columns == ("id",)
    assert violation.row_positions == (0, 1)
    assert violation.detail == "detail"
    with pytest.raises(FrozenInstanceError):
        violation.detail = "changed"

    with pytest.raises(ValueError):
        Violation._trusted("custom_reason", ["id"], [-1], "detail")
    with pytest.raises(TypeError):
        Violation._trusted("custom_reason", ["id"], [0], cast(str, 123))
    with pytest.raises(TypeError):
        Violation._trusted("custom_reason", cast(list[str], [None]), [0], "detail")


def test_evaluators_do_not_duplicate_violation_allocation():
    from bynat.validation import _evaluators

    assert _evaluators.__file__ is not None
    evaluators_path = Path(_evaluators.__file__).resolve()
    tree = ast.parse(evaluators_path.read_text(encoding="utf-8"))
    func_names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert "_build_violation" not in func_names

    raw_new_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "__new__"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "Violation"
    ]
    assert raw_new_calls == []
