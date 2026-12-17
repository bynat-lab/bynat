import pandas as pd
import pytest

from bynat.validation import RequiredColumns, validate

pytestmark = pytest.mark.unit


def test_required_columns_passes_when_all_targets_are_present():
    frame = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
    report = validate(frame, [RequiredColumns(["id", "name"])])
    assert report.passed is True
    check = report.checks[0]
    assert check.rule_index == 0
    assert check.rule_type == "RequiredColumns"
    assert check.columns == ("id", "name")
    assert check.passed is True
    assert check.violations == ()


def test_required_columns_reports_one_missing_column_violation_per_absent_target():
    frame = pd.DataFrame({"id": [1, 2]})
    report = validate(frame, [RequiredColumns(["id", "missing", "other"])])
    check = report.checks[0]
    assert check.passed is False
    assert [violation.reason for violation in check.violations] == [
        "missing_column",
        "missing_column",
    ]
    assert [violation.columns for violation in check.violations] == [
        ("missing",),
        ("other",),
    ]
    assert all(violation.row_positions == () for violation in check.violations)
    assert check.columns == ("id", "missing", "other")


def test_required_columns_reports_missing_targets_in_configured_order():
    frame = pd.DataFrame({"a": [1]})
    report = validate(frame, [RequiredColumns(["c", "a", "b"])])
    violations = report.checks[0].violations
    assert [violation.columns for violation in violations] == [("c",), ("b",)]


def test_required_columns_passes_when_target_exists_but_contains_nulls():
    frame = pd.DataFrame({"id": [None, None]})
    report = validate(frame, [RequiredColumns("id")])
    assert report.passed is True
    assert report.checks[0].violations == ()


def test_required_columns_reports_ambiguous_duplicate_label():
    frame = pd.DataFrame([[1, 2, 3], [4, 5, 6]], columns=["id", "dup", "dup"])
    report = validate(frame, [RequiredColumns("dup")])
    check = report.checks[0]
    assert check.passed is False
    assert [
        (violation.reason, violation.columns) for violation in check.violations
    ] == [("ambiguous_column", ("dup",))]


def test_required_columns_unrelated_duplicate_label_does_not_make_unique_target_ambiguous():
    frame = pd.DataFrame([[1, 2, 3]], columns=["id", "dup", "dup"])
    report = validate(frame, [RequiredColumns("id")])
    assert report.passed is True


def test_required_columns_passes_when_targets_exist_on_empty_frame():
    frame = pd.DataFrame(columns=["id", "value"])
    report = validate(frame, [RequiredColumns(["id", "value"])])
    assert report.passed is True
    assert report.checks[0].violations == ()


def test_required_columns_still_reports_missing_targets_on_empty_frame():
    frame = pd.DataFrame(columns=["id"])
    report = validate(frame, [RequiredColumns(["id", "missing"])])
    assert report.passed is False
    assert [violation.reason for violation in report.checks[0].violations] == [
        "missing_column"
    ]
