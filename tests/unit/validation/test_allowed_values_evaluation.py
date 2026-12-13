import datetime
from collections.abc import Collection
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from bynat.validation import AllowedValues, NotNull, RequiredColumns, validate
from bynat.validation._types import AllowedValue

pytestmark = pytest.mark.unit


def _frame(values: list[object], index: list[int] | None = None) -> pd.DataFrame:
    series = pd.Series(values, dtype=object)
    if index is not None:
        series.index = index
    return pd.DataFrame({"status": series})


@pytest.mark.parametrize(
    ("values", "allowed"),
    [
        pytest.param([1, 2, 3], [1, 2, 3], id="ints"),
        pytest.param([1.5, 2.5], [1.5, 2.5], id="floats"),
        pytest.param(["a", "b"], ["a", "b"], id="strings"),
        pytest.param([True, False], [True, False], id="bools"),
        pytest.param([b"a"], [b"a"], id="bytes"),
        pytest.param([Decimal("1.5")], [Decimal("1.5")], id="decimal"),
        pytest.param([datetime.date(2024, 1, 2)], [datetime.date(2024, 1, 2)], id="date"),
        pytest.param([np.int64(3)], [np.int64(3)], id="numpy-scalar"),
    ],
)
def test_allowed_values_accepts_matching_scalars(
    values: list[object], allowed: Collection[AllowedValue]
) -> None:
    report = validate(_frame(values), [AllowedValues("status", allowed)])
    assert report.checks[0].passed is True


def test_allowed_values_rejects_text_and_int_as_different_candidates():
    report = validate(_frame(["1", 2]), [AllowedValues("status", [1, 2])])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == ["not_allowed"]
    assert violations[0].row_positions == (0,)


def test_allowed_values_empty_allowed_collection_rejects_every_non_missing_row():
    report = validate(_frame(["a", "b"]), [AllowedValues("status", [])])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == ["not_allowed"]
    assert violations[0].row_positions == (0, 1)


def test_allowed_values_matches_nested_tuple_candidate():
    rule = AllowedValues("status", [(1, (2, 3)), "plain"])
    report = validate(_frame([(1, (2, 3)), "plain", (4, 5)]), [rule])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == ["not_allowed"]
    assert violations[0].row_positions == (2,)


def test_allowed_values_matches_frozenset_candidate_ignoring_member_order():
    rule = AllowedValues("status", [frozenset({"a", "b"})])
    report = validate(_frame([frozenset({"b", "a"}), frozenset({"a"})]), [rule])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == ["not_allowed"]
    assert violations[0].row_positions == (1,)


def test_allowed_values_skips_missing_by_default():
    report = validate(_frame(["ok", None, "bad"]), [AllowedValues("status", ["ok"])])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == ["not_allowed"]
    assert violations[0].row_positions == (2,)


def test_allowed_values_reports_missing_under_fail_policy_with_sorted_positions():
    frame = _frame(["ok", None, float("nan"), "bad"])
    report = validate(frame, [AllowedValues("status", ["ok"], missing_policy="fail")])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == [
        "missing_value",
        "not_allowed",
    ]
    assert violations[0].row_positions == (1, 2)
    assert violations[1].row_positions == (3,)


def test_allowed_values_none_candidate_does_not_override_missing_policy():
    frame = _frame([None, "ok"])
    failing = validate(frame, [AllowedValues("status", [None, "ok"], missing_policy="fail")])
    assert [v.reason for v in failing.checks[0].violations] == ["missing_value"]
    assert failing.checks[0].violations[0].row_positions == (0,)
    ignoring = validate(frame, [AllowedValues("status", [None, "ok"])])
    assert ignoring.checks[0].passed is True


def test_allowed_values_reports_missing_and_ambiguous_columns():
    frame = pd.DataFrame({"dup": [1, 2], "other": [3, 4]}, columns=["dup", "other", "dup"])
    report = validate(frame, [AllowedValues("absent", ["a"]), AllowedValues("dup", ["1"])])
    assert [check.passed for check in report.checks] == [False, False]
    assert [v.reason for v in report.checks[0].violations] == ["missing_column"]
    assert report.checks[1].violations[0].reason == "ambiguous_column"
    assert report.checks[1].violations[0].row_positions == ()


def test_allowed_values_empty_frame_passes_vacuously_or_reports_missing_target():
    frame = pd.DataFrame({"status": pd.Series([], dtype=object)})
    assert validate(frame, [AllowedValues("status", ["a"])]).checks[0].passed is True
    missing = validate(frame, [AllowedValues("absent", ["a"])])
    assert missing.checks[0].violations[0].reason == "missing_column"


def test_allowed_values_marks_multi_element_numpy_array_cell_incompatible():
    frame = _frame(["ok", np.array([1, 2]), "bad"])
    report = validate(frame, [AllowedValues("status", ["ok"])])
    violations = report.checks[0].violations
    assert [v.reason for v in violations] == ["incompatible_value", "not_allowed"]
    assert violations[0].row_positions == (1,)
    assert violations[1].row_positions == (2,)
    assert violations[0].detail is not None
    assert "array(" not in violations[0].detail


def test_allowed_values_treats_unhashable_list_cell_as_not_allowed():
    frame = _frame([[1, 2], "ok"])
    report = validate(frame, [AllowedValues("status", [(1, 2), "ok"])])
    violations = report.checks[0].violations
    assert [violation.reason for violation in violations] == ["not_allowed"]
    assert violations[0].row_positions == (0,)


def test_allowed_values_continues_after_incomparable_candidate_to_later_match():
    frame = _frame([np.array(5), 5])
    report = validate(frame, [AllowedValues("status", [(5,), 5])])
    assert report.checks[0].passed is True


def test_allowed_values_orders_missing_incompatible_and_not_allowed_findings():
    frame = _frame([np.nan, np.array([1, 2]), "zzz", "ok"])
    report = validate(frame, [AllowedValues("status", ["ok"], missing_policy="fail")])
    violations = report.checks[0].violations
    assert [v.reason for v in violations] == [
        "missing_value",
        "incompatible_value",
        "not_allowed",
    ]
    assert violations[0].row_positions == (0,)
    assert violations[1].row_positions == (1,)
    assert violations[2].row_positions == (2,)


def test_allowed_values_uses_zero_based_positions_with_duplicate_index_labels():
    frame = _frame(["ok", "ok", "bad"], index=[0, 0, 7])
    report = validate(frame, [AllowedValues("status", ["ok"])])
    assert report.checks[0].violations[0].row_positions == (2,)


def test_allowed_values_does_not_mutate_the_input_frame():
    frame = _frame(["ok", np.array([1, 2]), "bad"], index=[3, 3, 4])
    frame["code"] = pd.Series([1, None, 3], dtype="Int64")
    before = frame.copy(deep=True)
    rules = [AllowedValues("status", ["ok", frozenset({"a"})]), RequiredColumns(["status", "code"])]
    validate(frame, rules)
    pd.testing.assert_frame_equal(frame, before)


def test_allowed_values_continues_with_later_rules_after_failure():
    frame = pd.DataFrame({"id": [1, 2], "status": ["ok", "bad"], "value": [1.0, 2.0]})
    rules = [AllowedValues("status", ["ok"]), NotNull("value"), RequiredColumns("id")]
    report = validate(frame, rules)
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.rule_type for check in report.checks] == [
        "AllowedValues",
        "NotNull",
        "RequiredColumns",
    ]
    assert [check.passed for check in report.checks] == [False, True, True]
    assert report.checks[0].columns == ("status",)
    assert report.checks[0].violations[0].reason == "not_allowed"
    assert report.checks[0].violations[0].row_positions == (1,)
    assert report.passed is False


def test_allowed_values_empty_collection_with_missing_fail_orders_findings():
    frame = _frame([None, "a"])
    report = validate(frame, [AllowedValues("status", [], missing_policy="fail")])
    violations = report.checks[0].violations
    assert [v.reason for v in violations] == ["missing_value", "not_allowed"]
    assert violations[0].row_positions == (0,)
    assert violations[1].row_positions == (1,)

