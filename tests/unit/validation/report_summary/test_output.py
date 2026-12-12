import inspect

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

pytestmark = pytest.mark.unit

OLD_FULL = (
    "Validation failed: 4 of 5 checks failed\n"
    "  ✓ RequiredColumns('id')\n"
    "  ✗ NotNull('age')           missing_value    1 row   [3]  | 1 missing value in 'age'\n"
    "  ✗ Unique('id')             duplicate_value  1 row   [1]  | 1 duplicate value in 'id' (e.g. 1)\n"
    "  ✗ NumericRange('age')      out_of_range     1 row   [0]\n"
    "    1 value in 'age' below minimum 18 (e.g. 17.0)\n"
    "  ✗ AllowedValues('status')  not_allowed      1 row   [2]\n"
    "    1 value in 'status' not in allowed values (e.g. 'unknown')"
)

OLD_DEFAULT = (
    "\n".join(
        line for line in OLD_FULL.splitlines() if line != "  ✓ RequiredColumns('id')"
    )
    + "\n✓ 1 other check passed (list it with .summary(show_passed=True))"
)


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


def test_summary_default_hides_passing_checks_and_counts_one(mixed_report):
    text = mixed_report.summary()

    assert text == OLD_DEFAULT
    assert "  ✓ RequiredColumns('id')" not in text
    assert "  ✗ NotNull('age')" in text
    assert "  ✗ Unique('id')" in text
    assert "  ✗ NumericRange('age')" in text
    assert "  ✗ AllowedValues('status')" in text
    assert text.count("✗") == 4
    positions = [
        text.index("  ✗ NotNull('age')"),
        text.index("  ✗ Unique('id')"),
        text.index("  ✗ NumericRange('age')"),
        text.index("  ✗ AllowedValues('status')"),
    ]
    assert positions == sorted(positions)
    assert (
        text.splitlines()[-1]
        == "✓ 1 other check passed (list it with .summary(show_passed=True))"
    )


def test_summary_full_mode_matches_legacy_output(mixed_report):
    full = mixed_report.summary(show_passed=True)

    assert full == OLD_FULL
    assert "  ✓ RequiredColumns('id')" in full
    assert "other check passed" not in full


def test_summary_str_delegates_to_summary(mixed_report):
    assert str(mixed_report) == mixed_report.summary()
    assert mixed_report.__str__() == mixed_report.summary()
    assert str(mixed_report) == OLD_DEFAULT


def test_summary_count_singular():
    report = validate(
        pd.DataFrame({"ok": [1], "bad": [None]}),
        [RequiredColumns("ok"), NotNull("bad")],
    )
    assert report.summary().splitlines()[-1] == (
        "✓ 1 other check passed (list it with .summary(show_passed=True))"
    )


def test_summary_count_plural():
    report = validate(
        pd.DataFrame({"ok": [1, 2], "bad": [1, None]}),
        [RequiredColumns("ok"), NotNull("ok"), Unique("ok"), NotNull("bad")],
    )
    assert report.summary().splitlines()[-1] == (
        "✓ 3 other checks passed (list them with .summary(show_passed=True))"
    )


def test_summary_count_omitted_when_no_checks_pass():
    report = validate(pd.DataFrame({"bad": [None]}), [NotNull("bad")])

    text = report.summary()

    assert "other check passed" not in text
    assert "✓" not in text
    assert text.startswith("Validation failed: 1 of 1 checks failed")


def test_summary_passed_report_modes():
    report = validate(
        pd.DataFrame({"id": [1, 2]}),
        [RequiredColumns("id"), NotNull("id")],
    )

    assert str(report) == "Validation passed: 2 checks"
    assert report.summary() == "Validation passed: 2 checks"
    assert report.summary(show_passed=True) == (
        "Validation passed: 2 checks\n  ✓ RequiredColumns('id')\n  ✓ NotNull('id')"
    )
    assert "other check passed" not in report.summary(show_passed=True)


def test_summary_truncates_positions_with_max_rows():
    report = validate(pd.DataFrame({"id": [1] * 8}), [Unique("id")])

    assert "[1, 2, 3, 4, 5] … (+2 more)" in report.summary()
    assert "[1, 2] … (+5 more)" in report.summary(max_rows=2)
    assert "[1] … (+6 more)" in report.summary(max_rows=1)
    assert "[1, 2, 3, 4, 5, 6, 7]" in report.summary(max_rows=7)
    assert "[1, 2, 3, 4, 5, 6, 7]" in report.summary(max_rows=8)
    assert "(+" not in report.summary(max_rows=8)
    full = report.summary(show_passed=True, max_rows=2)
    assert "[1, 2] … (+5 more)" in full
    assert "[1, 2, 3, 4, 5]" not in full


def test_summary_alignment_uses_only_displayed_checks():
    failing = CheckResult(
        0,
        "NotNull",
        ("value",),
        False,
        (Violation("missing_value", ("value",), (0,)),),
    )
    passing = CheckResult(1, "RequiredColumns", ("a_very_long_column_name",), True)
    report = ValidationReport((failing, passing))

    default_line = next(
        line for line in report.summary().splitlines() if "NotNull('value')" in line
    )
    full_line = next(
        line
        for line in report.summary(show_passed=True).splitlines()
        if "NotNull('value')" in line
    )

    assert default_line == "  ✗ NotNull('value')  missing_value  1 row   [0]"
    assert full_line != default_line
    assert len(full_line) > len(default_line)


def test_summary_signature_is_keyword_only_with_defaults():
    parameters = inspect.signature(ValidationReport.summary).parameters

    assert list(parameters) == ["self", "show_passed", "max_rows", "show_hint"]
    assert parameters["show_passed"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["show_passed"].default is False
    assert parameters["max_rows"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["max_rows"].default == 5
    assert parameters["show_hint"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["show_hint"].default is True


def test_summary_does_not_change_repr_or_equality(mixed_report):
    assert repr(mixed_report) == repr(ValidationReport(mixed_report.checks))
    assert mixed_report == ValidationReport(mixed_report.checks)

    mixed_report.summary(show_passed=True, max_rows=2)

    assert repr(mixed_report) == repr(ValidationReport(mixed_report.checks))
    assert mixed_report == ValidationReport(mixed_report.checks)
