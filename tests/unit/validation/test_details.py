import pandas as pd
import pytest

from bynat.validation import (
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    validate,
)
from bynat.validation.results import CheckResult, ValidationReport, Violation

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("frame", "rule", "reason"),
    [
        (pd.DataFrame({"other": [1]}), RequiredColumns("missing"), "missing_column"),
        (
            pd.DataFrame([[1, 2]], columns=["dup", "dup"]),
            RequiredColumns("dup"),
            "ambiguous_column",
        ),
        (pd.DataFrame({"x": [1, None]}), NotNull("x"), "missing_value"),
        (pd.DataFrame({"x": [1, 1]}), Unique("x"), "duplicate_value"),
        (pd.DataFrame({"x": [1, 5]}), NumericRange("x", 0, 2), "out_of_range"),
        (pd.DataFrame({"x": ["a", "b"]}), AllowedValues("x", ["a"]), "not_allowed"),
        (
            pd.DataFrame({"x": [True, False]}),
            NumericRange("x", 0, 2),
            "incompatible_dtype",
        ),
        (pd.DataFrame({"x": [1, "a"]}), Matches("x", r"\d+"), "incompatible_value"),
        (pd.DataFrame({"x": ["a", "b"]}), Matches("x", r"^\d+$"), "pattern_mismatch"),
        (pd.DataFrame({"x": ["a", "b"]}), DType("x", "integer"), "wrong_dtype"),
        (pd.DataFrame({"x": [1, 2]}), Custom("x", lambda s: 1 / 0), "custom_error"),
    ],
)
def test_every_reason_has_non_empty_one_line_detail(frame, rule, reason):
    report = validate(frame, [rule])
    violations = [v for check in report.checks for v in check.violations]
    assert any(v.reason == reason for v in violations)
    for violation in violations:
        assert violation.detail
        assert "\n" not in violation.detail
        assert violation.detail == violation.detail.strip()


def test_detail_examples_are_limited_to_three_in_row_order():
    frame = pd.DataFrame({"x": [1, 2, 3, 4, 5]})
    violation = validate(frame, [NumericRange("x", 0, 2)]).checks[0].violations[0]
    assert violation.reason == "out_of_range"
    assert violation.row_positions == (2, 3, 4)
    assert "3 values" in violation.detail
    assert "3, 4, 5" in violation.detail
    assert violation.detail.count("(e.g. ") == 1


def test_detail_truncates_examples_to_40_characters():
    long_value = "a" * 100
    frame = pd.DataFrame({"x": [long_value]})
    violation = validate(frame, [AllowedValues("x", ["ok"])]).checks[0].violations[0]
    assert violation.reason == "not_allowed"
    assert long_value not in violation.detail
    assert repr(long_value)[:40] in violation.detail
    assert len(repr(long_value)) > 40


def test_str_appends_detail_to_row_violation_line():
    report = validate(pd.DataFrame({"x": [1, 1]}), [Unique("x")])
    text = str(report)
    assert "duplicate_value" in text
    assert "| 1 duplicate value in 'x' (e.g. 1)" in text


def test_str_puts_long_detail_on_indented_line():
    report = validate(pd.DataFrame({"x": [1, 2, 3, 4, 5]}), [NumericRange("x", 0, 2)])
    text = str(report)
    assert "3 values" in text
    assert "\n    3 values in 'x' above maximum 2" in text


def test_str_puts_very_long_detail_on_indented_line():
    long_detail = "x" * 200
    report = ValidationReport((
        CheckResult(
            0,
            "Custom",
            ("x",),
            False,
            (Violation("custom_error", ("x",), (0,), long_detail),),
        ),
    ))
    text = str(report)
    assert f"\n    {long_detail}" in text


def test_to_frame_includes_detail_for_every_violation():
    report = validate(
        pd.DataFrame({"x": [1, None, 3]}),
        [RequiredColumns("x"), Unique("x"), NumericRange("x", 0, 2)],
    )
    frame = report.to_frame()
    assert len(frame) == len(report.checks[0].violations) + len(
        report.checks[1].violations
    ) + len(report.checks[2].violations)
    assert frame["detail"].notna().all()
    assert (frame["detail"].astype(str).str.len() > 0).all()
