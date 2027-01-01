"""Integer and mixed-label validation behavior."""

from __future__ import annotations

from typing import Any, cast

import numpy as np
import pandas as pd
import pytest

from bynat.cleaning import BaseData
from bynat.validation import (
    AllowedValues,
    CheckResult,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    Violation,
    suggest_rules,
    validate,
)
from bynat.validation._schema import compile_schema

pytestmark = pytest.mark.unit


def test_integer_only_schema_round_trip():
    df = pd.DataFrame([[1, 20.0], [2, 25.0], [3, 30.0]], columns=[0, 1])
    schema = suggest_rules(df)

    assert list(schema) == [0, 1]
    assert all(type(column) is int for column in schema)
    assert validate(df, schema).passed


def test_read_csv_like_header_none_round_trip():
    import io

    df = pd.read_csv(io.StringIO("1,20\n2,25\n3,30\n"), header=None)
    schema = suggest_rules(df)

    assert list(schema) == [0, 1]
    assert all(type(column) is int for column in schema)
    assert validate(df, schema).passed


def test_mixed_labels_keep_order_and_types():
    df = pd.DataFrame(
        [[1, 10, 20], [2, 20, 25]],
        columns=["id", 0, "0"],
    )
    schema = suggest_rules(df)

    assert list(schema) == ["id", 0, "0"]
    assert type(schema["id"]) is dict
    assert type(schema[0]) is dict
    assert type(schema["0"]) is dict
    assert validate(df, schema).passed


def test_zero_and_string_zero_resolve_independently():
    df = pd.DataFrame([[1, 10], [2, 20]], columns=[0, "0"])
    schema = suggest_rules(df)
    assert list(schema) == [0, "0"]
    assert validate(df, schema).passed

    without_integer = df.drop(columns=0)
    report = validate(without_integer, [RequiredColumns(0), NotNull("0")])
    reasons = [
        violation.reason for check in report.checks for violation in check.violations
    ]
    assert reasons == ["missing_column"]


def test_zero_and_string_zero_targets_are_distinct():
    int_missing = pd.DataFrame([[None, "a"], [None, "b"]], columns=[0, "0"])
    report = validate(int_missing, [NotNull(0), NotNull("0")])
    int_check = next(check for check in report.checks if check.columns == (0,))
    string_check = next(check for check in report.checks if check.columns == ("0",))
    assert int_check.passed is False
    assert int_check.violations[0].row_positions == (0, 1)
    assert string_check.passed is True

    string_missing = pd.DataFrame([[0, None], [1, None]], columns=[0, "0"])
    report = validate(string_missing, [NotNull(0), NotNull("0")])
    int_check = next(check for check in report.checks if check.columns == (0,))
    string_check = next(check for check in report.checks if check.columns == ("0",))
    assert int_check.passed is True
    assert string_check.passed is False
    assert string_check.violations[0].row_positions == (0, 1)


def test_schema_compile_integer_and_mixed_keys():
    df = pd.DataFrame(
        [[1, 10, 3], [2, 20, 4], [3, 30, 5]],
        columns=[0, "0", 1],
    )
    schema = compile_schema({
        0: ["required", "unique"],
        "0": ["not_null"],
        1: {"range": (0, 100)},
    })

    assert schema[0].columns == (0,)
    assert schema[1].columns == (0,)
    assert schema[2].columns == ("0",)
    assert isinstance(schema[3], NumericRange)
    assert schema[3].column == 1
    assert validate(df, schema).passed


def test_rule_constructors_accept_integer_labels():
    assert RequiredColumns(0).columns == (0,)
    assert NotNull(0).columns == (0,)
    assert Unique([0, 1]).columns == (0, 1)
    assert NumericRange(0, minimum=0, maximum=10).column == 0
    assert AllowedValues(0, [1, 2]).column == 0
    assert Matches(0, r"^\d+$").column == 0
    assert DType(0, "integer").column == 0
    assert Custom([0, "0"], lambda frame: frame[0] >= 0).columns == (0, "0")


def test_integer_labels_across_rule_types():
    numeric_df = pd.DataFrame([[1], [2]], columns=[0])
    assert validate(numeric_df, [NumericRange(0, minimum=0, maximum=10)]).passed
    assert validate(numeric_df, [AllowedValues(0, [1, 2])]).passed
    assert validate(numeric_df, [DType(0, "integer")]).passed

    text_df = pd.DataFrame([["1"], ["2"]], columns=[0])
    assert validate(text_df, [Matches(0, r"^\d+$")]).passed
    bad = validate(text_df, [Matches(0, r"^z")])
    assert bad.checks[0].violations[0].reason == "pattern_mismatch"
    assert bad.checks[0].violations[0].columns == (0,)

    single_custom = validate(numeric_df, [Custom(0, lambda series: series > 0)])
    assert single_custom.passed


def test_composite_unique_mixed_integer_string_labels():
    df = pd.DataFrame([[1, "a"], [1, "a"]], columns=[0, "0"])
    report = validate(df, [Unique([0, "0"])])

    violations = report.checks[0].violations
    assert len(violations) == 1
    assert violations[0].reason == "duplicate_value"
    assert violations[0].columns == (0, "0")
    assert violations[0].row_positions == (1,)


def test_numpy_integer_targets_are_normalized():
    zero = cast(Any, np.int64(0))
    one = cast(Any, np.int64(1))
    assert RequiredColumns(zero).columns == (0,)
    assert type(RequiredColumns(zero).columns[0]) is int
    assert Unique([zero, one]).columns == (0, 1)
    assert compile_schema({zero: "required"}) == [RequiredColumns(0)]
    assert NumericRange(zero, minimum=0).column == 0


def test_composite_unique_integer_columns():
    df = pd.DataFrame([[1, 1], [1, 1], [2, 2]], columns=[0, 1])
    report = validate(df, [Unique([0, 1])])

    violations = report.checks[0].violations
    assert len(violations) == 1
    assert violations[0].reason == "duplicate_value"
    assert violations[0].columns == (0, 1)
    assert violations[0].row_positions == (1,)


def test_custom_multiple_integer_columns():
    df = pd.DataFrame([[1, 2], [3, 2]], columns=[0, 1])
    report = validate(
        df,
        [Custom([0, 1], lambda frame: frame[0] < frame[1], reason="order")],
    )

    violations = report.checks[0].violations
    assert len(violations) == 1
    assert violations[0].reason == "order"
    assert violations[0].columns == (0, 1)
    assert violations[0].row_positions == (1,)


def test_validate_rejects_unsupported_dataframe_labels():
    for columns in ([0, 1.5], [True, 1], [("a",)], [float("nan")], [b"abc"]):
        data = [[1, 2]] if len(columns) == 2 else [[1]]
        df = pd.DataFrame(data, columns=columns)
        with pytest.raises(TypeError, match="column label must be str or int"):
            validate(df, [RequiredColumns(0)])


def test_missing_and_ambiguous_integer_columns():
    df = pd.DataFrame([[1], [2]], columns=[0])
    missing = validate(df.drop(columns=0), [RequiredColumns(0)])
    assert missing.checks[0].violations[0].reason == "missing_column"

    duplicated = pd.DataFrame([[1, 1], [2, 2]], columns=[0, 0])
    ambiguous = validate(duplicated, [RequiredColumns(0)])
    assert ambiguous.checks[0].violations[0].reason == "ambiguous_column"


def test_report_repr_distinguishes_integer_and_string_zero():
    df = pd.DataFrame({0: [1, None], "0": [None, 2]})
    report = validate(df, [NotNull(0), NotNull("0")])
    text = str(report)

    assert "NotNull(0)" in text
    assert "NotNull('0')" in text
    assert "1 missing value in 0" in text
    assert "1 missing value in '0'" in text

    frame = report.to_frame()
    assert frame["columns"].tolist() == [(0,), ("0",)]
    assert "1 missing value in 0" in frame["detail"].tolist()
    assert "1 missing value in '0'" in frame["detail"].tolist()


def test_report_incompatible_integer_detail():
    df = pd.DataFrame([[1], ["x"]], columns=[0])
    report = validate(df, [Matches(0, r"^a$")])
    detail = report.checks[0].violations[0].detail
    assert detail is not None

    assert "1 value in 0" in detail
    assert "in '0'" not in detail


def test_report_incompatible_numpy_integer_detail():
    df = pd.DataFrame([[1], ["x"]], columns=[np.int64(0)])
    report = validate(df, [Matches(np.int64(0), r"^a$")])
    detail = report.checks[0].violations[0].detail
    assert detail is not None

    assert "1 value in 0" in detail
    assert "np.int64" not in detail


def test_violation_and_check_result_normalize_numpy_sequences():
    violation = Violation(
        "missing_value",
        [cast(Any, np.int64(0)), "0"],
        [0, 1],
    )
    assert violation.columns == (0, "0")
    assert type(violation.columns[0]) is int

    check = CheckResult(
        0,
        "NotNull",
        [cast(Any, np.int64(0)), "0"],
        False,
        (violation,),
    )
    assert check.columns == (0, "0")
    assert type(check.columns[0]) is int


def test_suggest_rules_rejects_unsupported_labels():
    for columns in ([True], [1.5], [("a",)], [float("nan")], [b"abc"]):
        df = pd.DataFrame([[1]], columns=columns)
        with pytest.raises(TypeError, match="column label must be str or int"):
            suggest_rules(df)


def test_compile_schema_rejects_unsupported_keys():
    for key in (True, 1.5, ("a",), float("nan"), b"abc"):
        with pytest.raises(TypeError, match="column label must be str or int"):
            compile_schema(cast(Any, {key: "required"}))


def test_numpy_integer_dataframe_columns_round_trip():
    df = pd.DataFrame([[1, 10], [2, 20]], columns=[np.int64(0), np.int64(1)])
    schema = suggest_rules(df)

    assert list(schema) == [0, 1]
    assert all(type(column) is int for column in schema)
    assert validate(df, schema).passed
    assert df.bynat.validate(schema).passed
    assert BaseData(df).validate(schema).passed
    assert df.bynat.suggest_rules() == schema
    assert BaseData(df).suggest_rules() == schema


def test_mixed_integer_string_schema_round_trip_through_accessors():
    df = pd.DataFrame([[1, 10, "a"], [2, 20, "b"]], columns=[0, "0", "id"])
    schema = suggest_rules(df)

    assert list(schema) == [0, "0", "id"]
    assert df.bynat.validate(schema).passed
    assert BaseData(df).validate(schema).passed


def test_failed_rows_resolves_integer_duplicate_keys():
    df = pd.DataFrame([[1, 1], [1, 1], [2, 2]], columns=[0, 1])
    report = validate(df, [Unique([0, 1])])

    assert len(report.failed_rows(df, include_originals=True)) == 2
    assert len(report.failed_rows(df, include_originals=False)) == 1


def test_result_types_normalize_numpy_labels():
    violation = Violation("missing_value", [cast(Any, np.int64(0))], [0])
    assert violation.columns == (0,)
    assert type(violation.columns[0]) is int

    check = CheckResult(0, "NotNull", [cast(Any, np.int64(0))], False, (violation,))
    assert check.columns == (0,)
    assert type(check.columns[0]) is int


def test_result_types_reject_unsupported_columns():
    for columns in ([True], [1.5], [("a",)], [float("nan")], [b"abc"]):
        with pytest.raises(TypeError, match="str or int"):
            Violation("missing_value", cast(Any, columns), [0])
        with pytest.raises(TypeError, match="str or int"):
            CheckResult(0, "NotNull", cast(Any, columns), False)


def test_violation_accepts_scalar_string_and_integer_targets():
    assert Violation("missing_value", "0", [0]).columns == ("0",)
    assert Violation("missing_value", 0, [0]).columns == (0,)
    assert CheckResult(0, "NotNull", "0", True).columns == ("0",)
    assert CheckResult(0, "NotNull", 0, True).columns == (0,)
