import pandas as pd
import pytest

from bynat.validation import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    validate,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def frame() -> pd.DataFrame:
    return pd.DataFrame({"id": [1, 2], "value": [1.0, 2.0], "status": ["a", "b"]})


def test_validate_preserves_declared_rule_order_and_continues_after_data_failure():
    frame = pd.DataFrame({"id": [1, 2], "value": [1.0, None]})
    report = validate(
        frame,
        [NotNull("value"), RequiredColumns("id"), NotNull("missing")],
    )
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.rule_type for check in report.checks] == [
        "NotNull",
        "RequiredColumns",
        "NotNull",
    ]
    assert [check.passed for check in report.checks] == [False, True, False]
    assert report.passed is False
    assert report.checks[0].violations[0].row_positions == (1,)
    assert report.checks[2].violations[0].reason == "missing_column"


def test_validate_emits_one_check_per_rule_in_input_order():
    frame = pd.DataFrame({"id": [1], "value": [1.0], "status": ["a"]})
    report = validate(
        frame,
        [RequiredColumns("id"), NotNull("value"), RequiredColumns("status")],
    )
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.columns for check in report.checks] == [
        ("id",),
        ("value",),
        ("status",),
    ]
    assert all(check.passed for check in report.checks)


def test_validate_evaluates_allowed_values_alongside_supported_rules(frame):
    report = validate(
        frame,
        [
            RequiredColumns("id"),
            AllowedValues("status", ["a", "b"]),
            NotNull("value"),
        ],
    )
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.rule_type for check in report.checks] == [
        "RequiredColumns",
        "AllowedValues",
        "NotNull",
    ]
    assert [check.passed for check in report.checks] == [True, True, True]
    assert report.passed is True


def test_validate_continues_with_later_rules_after_allowed_values_failure(frame):
    report = validate(
        frame,
        [
            AllowedValues("status", ["a"]),
            NotNull("value"),
            RequiredColumns("id"),
        ],
    )
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.passed for check in report.checks] == [False, True, True]
    assert report.checks[0].violations[0].reason == "not_allowed"
    assert report.checks[0].violations[0].row_positions == (1,)
    assert report.passed is False


def test_validate_continues_with_later_rules_after_unique_failure():
    frame = pd.DataFrame({"id": [1, 1], "value": [1.0, 2.0]})
    report = validate(frame, [Unique("id"), NotNull("value"), RequiredColumns("id")])
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.passed for check in report.checks] == [False, True, True]
    assert report.checks[0].violations[0].reason == "duplicate_value"
    assert report.passed is False


def test_validate_continues_with_later_rules_after_numeric_range_failure():
    frame = pd.DataFrame({"id": [1, 2], "value": [1.0, 99.0]})
    report = validate(
        frame,
        [
            NumericRange("value", minimum=0, maximum=10),
            NotNull("value"),
            RequiredColumns("id"),
        ],
    )
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.passed for check in report.checks] == [False, True, True]
    assert report.checks[0].violations[0].reason == "out_of_range"
    assert report.passed is False


def test_validate_does_not_mutate_the_input_frame():
    frame = pd.DataFrame(
        {
            "id": pd.Series([1, None, 3], dtype="Int64"),
            "value": [1.5, None, 3.5],
        },
        index=[7, 7, 8],
    )
    before = frame.copy(deep=True)
    validate(frame, [RequiredColumns(["id", "value"]), NotNull(["id", "value"])])
    pd.testing.assert_frame_equal(frame, before)


def test_validate_passes_on_empty_frame_without_mutating_it():
    frame = pd.DataFrame(columns=["id", "value"])
    before = frame.copy(deep=True)
    report = validate(frame, [RequiredColumns("id"), NotNull("value")])
    assert report.passed is True
    pd.testing.assert_frame_equal(frame, before)
