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


@pytest.mark.parametrize(
    "rule",
    [
        pytest.param(Unique("id"), id="unique"),
        pytest.param(NumericRange("value", minimum=0, maximum=10), id="numeric_range"),
        pytest.param(AllowedValues("status", ["a", "b"]), id="allowed_values"),
    ],
)
def test_validate_raises_not_implemented_for_each_unsupported_rule(frame, rule):
    with pytest.raises(NotImplementedError, match="is not implemented yet"):
        validate(frame, [rule])


def test_validate_preflights_unsupported_rules_before_supported_evaluation(frame):
    with pytest.raises(NotImplementedError, match="is not implemented yet"):
        validate(frame, [NotNull("missing"), Unique("id")])
    with pytest.raises(NotImplementedError, match="is not implemented yet"):
        validate(frame, [Unique("id"), RequiredColumns("id")])


def test_validate_mixed_supported_and_unsupported_rules_never_returns_partial_report(
    frame,
):
    with pytest.raises(NotImplementedError, match="is not implemented yet"):
        validate(frame, [RequiredColumns("id"), Unique("id"), NotNull("value")])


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
