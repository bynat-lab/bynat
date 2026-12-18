import pandas as pd
import pytest

from bynat.validation import (
    AllowedValues,
    CheckResult,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    ValidationReport,
    Violation,
    validate,
)
from bynat.validation._reporting import format_passed_count_lines

pytestmark = pytest.mark.unit


@pytest.fixture
def mixed_report():
    frame = pd.DataFrame(
        {
            "id": [1, 1, 2, 3],
            "age": [17.0, 34.0, 41.0, None],
            "status": ["active", "paused", "unknown", "active"],
        },
        index=["a", "a", "b", "c"],
    )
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


def test_summary_default_singular_hint(mixed_report):
    text = mixed_report.summary()

    assert text.splitlines()[-1] == (
        "✓ 1 other check passed (list it with .summary(show_passed=True))"
    )
    assert "  ✓ RequiredColumns('id')" not in text


def test_summary_default_plural_hint():
    checks = [
        CheckResult(index, "RequiredColumns", (f"ok{index}",), True)
        for index in range(15)
    ]
    checks.extend(
        CheckResult(
            100 + index,
            "NotNull",
            ("bad",),
            False,
            (Violation("missing_value", ("bad",), (0,)),),
        )
        for index in range(4)
    )
    report = ValidationReport(checks)

    assert report.summary().splitlines()[-1] == (
        "✓ 15 other checks passed (list them with .summary(show_passed=True))"
    )


def test_summary_hint_disabled_keeps_original_count_line(mixed_report):
    with_hint = mixed_report.summary()
    without_hint = mixed_report.summary(show_hint=False)

    assert without_hint == "\n".join(
        with_hint.splitlines()[:-1] + ["✓ 1 other check passed"]
    )
    assert "(list" not in without_hint


def test_summary_full_mode_has_no_hint(mixed_report):
    full = mixed_report.summary(show_passed=True)

    assert full == mixed_report.summary(show_passed=True, show_hint=False)
    assert "list it with" not in full
    assert "  ✓ RequiredColumns('id')" in full


def test_summary_passed_report_has_no_hint():
    report = validate(
        pd.DataFrame({"id": [1, 2]}),
        [RequiredColumns("id"), NotNull("id")],
    )

    assert report.summary() == "Validation passed: 2 checks"
    assert "list it with" not in report.summary(show_passed=True)
    assert report.summary(show_passed=True).endswith("  ✓ NotNull('id')")


def test_summary_failed_without_passing_checks_has_no_hint():
    report = validate(pd.DataFrame({"bad": [None]}), [NotNull("bad")])

    assert report.summary(show_hint=True) == report.summary(show_hint=False)
    assert "other check passed" not in report.summary()
    assert "✓" not in report.summary()


@pytest.mark.parametrize(
    "value",
    [None, 1, 0, "yes", 1.0],
    ids=["none", "int-one", "int-zero", "string", "float"],
)
def test_summary_rejects_non_bool_show_hint(mixed_report, value):
    with pytest.raises(TypeError, match="show_hint"):
        mixed_report.summary(show_hint=value)


def test_summary_accepts_bool_show_hint(mixed_report):
    assert mixed_report.summary(show_hint=True) == mixed_report.summary()
    assert mixed_report.summary(show_hint=False) == mixed_report.summary(
        show_hint=False
    )


def test_str_delegates_to_summary_with_hint(mixed_report):
    assert str(mixed_report) == mixed_report.summary()
    assert mixed_report.__str__() == mixed_report.summary()
    assert str(mixed_report).endswith(
        "✓ 1 other check passed (list it with .summary(show_passed=True))"
    )


def test_count_line_wraps_hint_when_too_long():
    count = f"✓ {10**40} other checks passed"
    lines = format_passed_count_lines(10**40, show_hint=True)

    assert lines[0] == count
    assert lines[1] == "  (list them with .summary(show_passed=True))"
    assert len(count) + len(lines[1]) > 100
    assert lines[1].endswith(".summary(show_passed=True))")


def test_count_line_disabled_never_wraps():
    count = f"✓ {10**40} other checks passed"
    lines = format_passed_count_lines(10**40, show_hint=False)

    assert lines == (count,)
