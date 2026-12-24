import pandas as pd
import pytest

from bynat.validation import (
    AllowedValues,
    CheckResult,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    ValidationError,
    ValidationReport,
    Violation,
    validate,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": [1, 1, 2, 3],
            "age": [17.0, 34.0, 41.0, None],
            "status": ["active", "paused", "unknown", "active"],
        },
        index=["a", "a", "b", "c"],
    )


@pytest.fixture
def report(frame):
    return validate(
        frame,
        [
            RequiredColumns("id"),
            NotNull("age"),
            Unique("id"),
            NumericRange("age", minimum=18, maximum=99),
            AllowedValues("status", ["active", "paused"]),
        ],
    )


def test_str_passed_report():
    report = validate(
        pd.DataFrame({"id": [1, 2]}),
        [RequiredColumns("id"), NotNull("id")],
    )

    assert str(report) == "Validation passed: 2 checks"
    assert report.summary(show_passed=True) == (
        "Validation passed: 2 checks\n  ✓ RequiredColumns('id')\n  ✓ NotNull('id')"
    )


def test_str_failed_report_summary_and_lines(report):
    text = str(report)

    assert text.startswith("Validation failed: 4 of 5 checks failed\n")
    assert "  ✓ RequiredColumns('id')" not in text
    assert "  ✗ NotNull('age')" in text
    assert "missing_value" in text
    assert "[3]" in text
    assert text.count("✗") == 4
    assert (
        text.splitlines()[-1]
        == "✓ 1 other check passed (list it with .summary(show_passed=True))"
    )

    full = report.summary(show_passed=True)
    assert "  ✓ RequiredColumns('id')" in full
    assert "other check passed" not in full


def test_str_truncates_row_positions():
    report = validate(pd.DataFrame({"id": [1] * 8}), [Unique("id")])

    assert "[1, 2, 3, 4, 5] … (+2 more)" in str(report)


def test_str_no_row_violation_uses_detail():
    report = ValidationReport((
        CheckResult(
            0,
            "RequiredColumns",
            ("missing",),
            False,
            (
                Violation(
                    "missing_column",
                    ("missing",),
                    (),
                    "column 'missing' is not present",
                ),
            ),
        ),
    ))

    text = str(report)

    assert "missing_column" in text
    assert "column 'missing' is not present" in text


def test_str_multiple_violations_show_rule_name_once():
    report = ValidationReport((
        CheckResult(
            0,
            "Unique",
            ("id",),
            False,
            (
                Violation("missing_value", ("id",), (0,)),
                Violation("duplicate_value", ("id",), (1, 2)),
            ),
        ),
    ))

    text = str(report)

    assert text.count("Unique('id')") == 1
    assert "missing_value" in text
    assert "duplicate_value" in text


def test_str_does_not_change_repr_or_equality():
    report = validate(
        pd.DataFrame({"id": [1, 1]}),
        [RequiredColumns("id"), Unique("id")],
    )

    assert repr(report) == repr(ValidationReport(report.checks))
    assert report == ValidationReport(report.checks)


def test_to_frame_columns_values_and_dtypes(report):
    frame = report.to_frame()

    assert list(frame.columns) == [
        "rule_index",
        "rule_type",
        "columns",
        "reason",
        "row_positions",
        "n_rows",
        "detail",
    ]
    assert len(frame) == sum(len(check.violations) for check in report.checks)

    first = frame.iloc[0]
    assert first["rule_index"] == 1
    assert first["rule_type"] == "NotNull"
    assert first["columns"] == ("age",)
    assert first["reason"] == "missing_value"
    assert first["row_positions"] == (3,)
    assert first["n_rows"] == 1
    assert pd.api.types.is_integer_dtype(frame["rule_index"])
    assert pd.api.types.is_integer_dtype(frame["n_rows"])


def test_to_frame_empty_when_passed():
    report = validate(pd.DataFrame({"id": [1]}), [RequiredColumns("id")])
    frame = report.to_frame()

    assert frame.empty
    assert list(frame.columns) == [
        "rule_index",
        "rule_type",
        "columns",
        "reason",
        "row_positions",
        "n_rows",
        "detail",
    ]
    assert str(frame["rule_index"].dtype) == "int64"
    assert str(frame["n_rows"].dtype) == "int64"


def test_failed_rows_uses_positions_not_labels(report, frame):
    result = report.failed_rows(frame)

    assert result.index.tolist() == ["a", "a", "b", "c"]
    assert result["id"].tolist() == [1, 1, 2, 3]

    renumbered = frame.set_index(pd.Index([10, 20, 30, 40]))
    renumbered_result = report.failed_rows(renumbered)

    assert renumbered_result.index.tolist() == [10, 20, 30, 40]
    assert renumbered_result["id"].tolist() == [1, 1, 2, 3]


def test_failed_rows_filters_by_rule_index_and_reason(report, frame):
    only_unique = report.failed_rows(frame, rule_index=2)

    assert only_unique.index.tolist() == ["a"]
    assert only_unique["id"].tolist() == [1]

    missing = report.failed_rows(frame, reason="missing_value")

    assert missing.index.tolist() == ["c"]

    mixed = report.failed_rows(
        frame,
        rule_index=[1, 3],
        reason=["out_of_range", "missing_value"],
    )

    assert mixed.index.tolist() == ["a", "c"]


def test_failed_rows_empty_result_keeps_columns(report, frame):
    result = report.failed_rows(frame, rule_index=99)

    assert result.empty
    assert list(result.columns) == list(frame.columns)


def test_failed_rows_mismatched_frame_raises(report, frame):
    with pytest.raises(ValueError, match="doesn't match"):
        report.failed_rows(frame.iloc[:3])


def test_failed_rows_does_not_mutate_frame(report, frame):
    before = frame.copy(deep=True)

    report.failed_rows(frame)

    pd.testing.assert_frame_equal(frame, before)


def test_failed_rows_rejects_non_dataframe(report):
    with pytest.raises(TypeError, match="df must be a pandas.DataFrame"):
        report.failed_rows([1, 2, 3])


def test_failed_rows_rejects_bad_filter_types(report, frame):
    with pytest.raises(TypeError, match="rule_index"):
        report.failed_rows(frame, rule_index=True)

    with pytest.raises(TypeError, match="reason"):
        report.failed_rows(frame, reason=1)


def test_raise_if_failed_passing_returns_same_report():
    report = validate(pd.DataFrame({"id": [1]}), [RequiredColumns("id")])

    assert report.raise_if_failed() is report


def test_raise_if_failed_failed_carries_report(report):
    with pytest.raises(ValidationError) as excinfo:
        report.raise_if_failed()

    error = excinfo.value
    assert type(error) is ValidationError
    assert isinstance(error, ValueError)
    assert error.report is report
    assert str(error) == str(report)


def test_raise_if_failed_can_be_chained():
    report = validate(
        pd.DataFrame({"id": [1]}),
        [RequiredColumns("id")],
    ).raise_if_failed()

    assert report.passed is True
