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


def test_validate_all_five_rule_families_together() -> None:
    frame = pd.DataFrame(
        {
            "id": [1, 1, None, 3],
            "age": [17.0, None, 34.0, 101.0],
            "status": ["active", "unknown", None, "paused"],
        },
        index=[10, 10, 20, 20],
    )
    before = frame.copy(deep=True)
    report = validate(
        frame,
        [
            RequiredColumns("id"),
            NotNull("age"),
            Unique("id", missing_policy="fail"),
            NumericRange("age", minimum=18, maximum=99, missing_policy="fail"),
            AllowedValues("status", ["active", "paused"], missing_policy="fail"),
        ],
    )

    assert len(report.checks) == 5
    assert [check.rule_index for check in report.checks] == [0, 1, 2, 3, 4]
    assert [check.rule_type for check in report.checks] == [
        "RequiredColumns",
        "NotNull",
        "Unique",
        "NumericRange",
        "AllowedValues",
    ]
    assert [check.passed for check in report.checks] == [True, False, False, False, False]
    assert [check.columns for check in report.checks] == [
        ("id",),
        ("age",),
        ("id",),
        ("age",),
        ("status",),
    ]
    assert report.passed is False
    assert [
        [
            (violation.reason, violation.columns, violation.row_positions)
            for violation in check.violations
        ]
        for check in report.checks
    ] == [
        [],
        [("missing_value", ("age",), (1,))],
        [
            ("missing_value", ("id",), (2,)),
            ("duplicate_value", ("id",), (1,)),
        ],
        [
            ("missing_value", ("age",), (1,)),
            ("out_of_range", ("age",), (0, 3)),
        ],
        [
            ("missing_value", ("status",), (2,)),
            ("not_allowed", ("status",), (1,)),
        ],
    ]
    pd.testing.assert_frame_equal(frame, before)


def test_validate_shared_missing_target_across_all_five_rules() -> None:
    frame = pd.DataFrame(
        {
            "id": [1, 1, None, 3],
            "age": [17.0, None, 34.0, 101.0],
            "status": ["active", "unknown", None, "paused"],
        },
        index=[10, 10, 20, 20],
    )
    report = validate(
        frame,
        [
            RequiredColumns("absent"),
            NotNull("absent"),
            Unique("absent"),
            NumericRange("absent", minimum=0),
            AllowedValues("absent", ["x"]),
        ],
    )

    assert len(report.checks) == 5
    assert [check.rule_index for check in report.checks] == [0, 1, 2, 3, 4]
    assert [check.rule_type for check in report.checks] == [
        "RequiredColumns",
        "NotNull",
        "Unique",
        "NumericRange",
        "AllowedValues",
    ]
    assert [check.passed for check in report.checks] == [False] * 5
    assert report.passed is False
    for check in report.checks:
        assert [
            (violation.reason, violation.columns, violation.row_positions)
            for violation in check.violations
        ] == [("missing_column", ("absent",), ())]


def test_validate_empty_frame_all_five_rules_pass() -> None:
    frame = pd.DataFrame(
        {
            "id": pd.Series([], dtype="int64"),
            "age": pd.Series([], dtype="float64"),
            "status": pd.Series([], dtype="object"),
        }
    )
    report = validate(
        frame,
        [
            RequiredColumns("id"),
            NotNull("age"),
            Unique("id"),
            NumericRange("age", minimum=0),
            AllowedValues("status", ["x"]),
        ],
    )

    assert len(report.checks) == 5
    assert [check.rule_index for check in report.checks] == [0, 1, 2, 3, 4]
    assert [check.rule_type for check in report.checks] == [
        "RequiredColumns",
        "NotNull",
        "Unique",
        "NumericRange",
        "AllowedValues",
    ]
    assert [check.passed for check in report.checks] == [True] * 5
    assert all(not check.violations for check in report.checks)
    assert report.passed is True
