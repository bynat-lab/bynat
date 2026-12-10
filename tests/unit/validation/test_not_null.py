import pandas as pd
import pytest

from bynat.validation import NotNull, validate

pytestmark = pytest.mark.unit


def test_not_null_passes_for_complete_columns():
    frame = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
    report = validate(frame, [NotNull(["id", "name"])])
    assert report.passed is True
    check = report.checks[0]
    assert check.rule_index == 0
    assert check.rule_type == "NotNull"
    assert check.columns == ("id", "name")
    assert check.passed is True
    assert check.violations == ()


@pytest.mark.parametrize(
    ("values", "dtype"),
    [
        ([1, None, 3], "object"),
        ([1.0, float("nan"), 3.0], "float64"),
        ([1, pd.NA, 3], "Int64"),
        (["2020-01-01", None, "2020-01-03"], "datetime64[ns]"),
    ],
    ids=["none", "nan", "pd_na", "nat"],
)
def test_not_null_catches_each_pandas_missing_sentinel(values, dtype):
    frame = pd.DataFrame({"value": pd.Series(values, dtype=dtype)})
    report = validate(frame, [NotNull("value")])
    check = report.checks[0]
    assert check.passed is False
    assert len(check.violations) == 1
    violation = check.violations[0]
    assert violation.reason == "missing_value"
    assert violation.columns == ("value",)
    assert violation.row_positions == (1,)


def test_not_null_reports_exact_zero_based_positions_with_duplicate_index_labels():
    frame = pd.DataFrame({"value": [1.0, None, 3.0, None, 5.0]})
    frame.index = [7, 7, 8, 8, 9]
    report = validate(frame, [NotNull("value")])
    violation = report.checks[0].violations[0]
    assert violation.row_positions == (1, 3)


def test_not_null_reports_every_row_of_an_all_missing_column():
    frame = pd.DataFrame({"value": [None, None, None]})
    report = validate(frame, [NotNull("value")])
    assert report.checks[0].violations[0].row_positions == (0, 1, 2)


def test_not_null_reports_missing_column_as_finding_not_exception():
    frame = pd.DataFrame({"id": [1, 2]})
    report = validate(frame, [NotNull("missing")])
    check = report.checks[0]
    assert check.passed is False
    assert [
        (violation.reason, violation.columns, violation.row_positions)
        for violation in check.violations
    ] == [("missing_column", ("missing",), ())]


def test_not_null_reports_ambiguous_duplicate_label_as_finding():
    frame = pd.DataFrame([[1, 2, 3]], columns=["id", "dup", "dup"])
    report = validate(frame, [NotNull("dup")])
    check = report.checks[0]
    assert check.passed is False
    assert [
        (violation.reason, violation.columns, violation.row_positions)
        for violation in check.violations
    ] == [("ambiguous_column", ("dup",), ())]


def test_not_null_reports_violations_per_target_in_configured_order():
    frame = pd.DataFrame({"a": [1.0, None], "b": [None, 2.0], "c": [1.0, 2.0]})
    report = validate(frame, [NotNull(["c", "a", "b"])])
    violations = report.checks[0].violations
    assert [violation.columns for violation in violations] == [("a",), ("b",)]
    assert [violation.row_positions for violation in violations] == [(1,), (0,)]


def test_not_null_passes_vacuously_on_empty_frame_with_targets():
    frame = pd.DataFrame(columns=["id", "value"])
    report = validate(frame, [NotNull(["id", "value"])])
    assert report.passed is True
    assert report.checks[0].violations == ()


def test_not_null_still_reports_missing_targets_on_empty_frame():
    frame = pd.DataFrame(columns=["id"])
    report = validate(frame, [NotNull(["id", "missing"])])
    assert report.passed is False
    assert [violation.reason for violation in report.checks[0].violations] == [
        "missing_column"
    ]
