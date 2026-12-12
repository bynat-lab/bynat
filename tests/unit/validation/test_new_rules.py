from typing import Any, cast

import pandas as pd
import pytest

from bynat.cleaning import BaseData
from bynat.validation import (
    Custom,
    DType,
    Matches,
    RequiredColumns,
    validate,
)

pytestmark = pytest.mark.unit


def _assert_equal_entry_points(df, rules, schema=None):
    expected = validate(df, rules)
    assert df.bynat.validate(rules) == expected
    assert BaseData(df).validate(rules) == expected
    if schema is not None:
        assert validate(df, schema) == expected
    return expected


def _assert_details(report):
    for check in report.checks:
        for violation in check.violations:
            assert violation.detail
            assert "\n" not in violation.detail
            assert len(violation.detail) > 0


def test_matches_pass_and_fail_with_full_and_search():
    passing_frame = pd.DataFrame({"code": ["12345", "99999"]})
    failing_frame = pd.DataFrame({"code": ["12345", "abcde", "x12345"]})

    passing = validate(passing_frame, [Matches("code", r"^\d{5}$")])
    assert passing.passed is True

    failing = validate(failing_frame, [Matches("code", r"^\d{5}$")])
    assert failing.passed is False
    violation = failing.checks[0].violations[0]
    assert violation.reason == "pattern_mismatch"
    assert violation.columns == ("code",)
    assert violation.row_positions == (1, 2)
    assert "2 values" in violation.detail
    assert "'abcde'" in violation.detail
    _assert_details(failing)

    search = validate(
        pd.DataFrame({"code": ["12345", "x12345"]}),
        [Matches("code", "123", full=False)],
    )
    assert search.passed is True

    case_sensitive = validate(failing_frame, [Matches("code", "abc", full=False)])
    assert case_sensitive.passed is False
    case_frame = pd.DataFrame({"code": ["ABC", "abc"]})
    case_insensitive = validate(
        case_frame, [Matches("code", "abc", full=False, case=False)]
    )
    assert case_insensitive.passed is True
    case_sensitive_pass = validate(case_frame, [Matches("code", "abc", full=False)])
    assert case_sensitive_pass.passed is False


def test_matches_invalid_regex_raises_in_constructor():
    with pytest.raises(ValueError):
        Matches("code", r"[")


def test_matches_missing_policies():
    df = pd.DataFrame({"code": ["12345", None, "abcde"]})

    ignored = validate(df, [Matches("code", r"^\d{5}$")])
    assert ignored.passed is False
    assert [v.reason for v in ignored.checks[0].violations] == ["pattern_mismatch"]
    assert ignored.checks[0].violations[0].row_positions == (2,)

    failing = validate(df, [Matches("code", r"^\d{5}$", missing_policy="fail")])
    reasons = [v.reason for v in failing.checks[0].violations]
    assert reasons == ["missing_value", "pattern_mismatch"]
    assert failing.checks[0].violations[0].row_positions == (1,)


def test_matches_incompatible_non_string_values():
    df = pd.DataFrame({"code": [12345, "abcde", None]})
    report = validate(df, [Matches("code", r"^\d{5}$")])
    reasons = [v.reason for v in report.checks[0].violations]
    assert reasons == ["incompatible_value", "pattern_mismatch"]
    incompatible = report.checks[0].violations[0]
    assert incompatible.row_positions == (0,)
    assert "not a string" in incompatible.detail
    assert "12345" not in incompatible.detail


def test_matches_missing_and_duplicate_columns():
    df = pd.DataFrame({"code": ["12345"]})
    missing = validate(df, [Matches("other", r"\d+")])
    assert missing.checks[0].violations[0].reason == "missing_column"
    assert missing.checks[0].violations[0].row_positions == ()

    duplicated = pd.DataFrame([[1, 2]], columns=["code", "code"])
    ambiguous = validate(duplicated, [Matches("code", r"\d+")])
    assert ambiguous.checks[0].violations[0].reason == "ambiguous_column"
    assert ambiguous.checks[0].violations[0].row_positions == ()


def test_matches_schema_key_and_entry_points():
    df = pd.DataFrame({"code": ["12345", "abcde"]})
    rule = Matches("code", r"^\d{5}$")
    schema = {"code": {"matches": r"^\d{5}$"}}
    report = _assert_equal_entry_points(df, [rule], schema)
    assert report.passed is False

    mapping_schema = {"code": {"matches": {"pattern": r"123", "full": False}}}
    assert validate(df, mapping_schema) == validate(
        df, [Matches("code", "123", full=False)]
    )


def test_dtype_pass_and_fail_for_each_kind():
    frame = pd.DataFrame({
        "integer": [1, 2],
        "float": [1.5, 2.5],
        "boolean": [True, False],
        "text": ["a", "b"],
        "when": pd.to_datetime(["2024-01-01", "2024-01-02"]),
        "cat": pd.Categorical(["a", "b"]),
    })
    passing = validate(
        frame,
        [
            DType("integer", "integer"),
            DType("float", "float"),
            DType("boolean", "bool"),
            DType("text", "string"),
            DType("when", "datetime"),
            DType("cat", "category"),
        ],
    )
    assert passing.passed is True

    failing = validate(frame, [DType("integer", "float")])
    assert failing.passed is False
    violation = failing.checks[0].violations[0]
    assert violation.reason == "wrong_dtype"
    assert violation.row_positions == ()
    assert "int64" in violation.detail
    assert "float" in violation.detail
    _assert_details(failing)


def test_dtype_bool_is_not_numeric_or_integer():
    df = pd.DataFrame({"flag": [True, False]})
    assert validate(df, [DType("flag", "numeric")]).passed is False
    assert validate(df, [DType("flag", "integer")]).passed is False
    assert validate(df, [DType("flag", "bool")]).passed is True


def test_dtype_invalid_kind_lists_valid_kinds():
    with pytest.raises(ValueError, match="kind must be one of"):
        DType("value", cast(Any, "decimal"))
    with pytest.raises(ValueError, match="numeric"):
        DType("value", cast(Any, "decimal"))
    with pytest.raises(ValueError, match="kind must be one of"):
        DType("value", cast(Any, 123))


def test_dtype_missing_and_duplicate_columns():
    df = pd.DataFrame({"value": [1, 2]})
    missing = validate(df, [DType("other", "integer")])
    assert missing.checks[0].violations[0].reason == "missing_column"
    assert missing.checks[0].violations[0].row_positions == ()

    duplicated = pd.DataFrame([[1, 2]], columns=["value", "value"])
    ambiguous = validate(duplicated, [DType("value", "integer")])
    assert ambiguous.checks[0].violations[0].reason == "ambiguous_column"
    assert ambiguous.checks[0].violations[0].row_positions == ()


def test_dtype_schema_key_and_entry_points():
    df = pd.DataFrame({"value": [1, 2], "text": ["a", "b"]})
    rule = DType("value", "integer")
    schema = {"value": {"dtype": "integer"}}
    report = _assert_equal_entry_points(df, [rule], schema)
    assert report.passed is True
    assert validate(df, {"value": {"dtype": {"kind": "integer"}}}) == report


def test_custom_pass_and_fail_with_single_column():
    df = pd.DataFrame({"value": [1, 2, 3]})
    passing = validate(df, [Custom("value", lambda s: s > 0)])
    assert passing.passed is True

    failing = validate(df, [Custom("value", lambda s: s > 1)])
    assert failing.passed is False
    violation = failing.checks[0].violations[0]
    assert violation.reason == "custom_failed"
    assert violation.row_positions == (0,)
    assert "custom rule 'custom_failed'" in violation.detail
    _assert_details(failing)


def test_custom_custom_reason_is_snake_case():
    with pytest.raises(ValueError, match="snake_case"):
        Custom("value", lambda s: s > 0, reason="Bad Reason")
    with pytest.raises(ValueError, match="snake_case"):
        Custom("value", lambda s: s > 0, reason="has-hyphen")
    assert (
        Custom("value", lambda s: s > 0, reason="out_of_range").reason == "out_of_range"
    )


def test_custom_requires_callable_and_non_empty_columns():
    with pytest.raises(TypeError):
        Custom("value", None)
    with pytest.raises(ValueError, match="at least one column"):
        Custom([], lambda s: s)
    with pytest.raises(ValueError, match="snake_case"):
        Custom("value", lambda s: s, reason=cast(Any, 123))


def test_custom_multi_column_and_missing_policy_ignore():
    df = pd.DataFrame({"x": [1, 2, None], "y": [4, 5, 6]})
    seen = {}

    def predicate(frame):
        seen["index"] = list(frame.index)
        seen["columns"] = list(frame.columns)
        return frame["x"] + frame["y"] > 5

    report = validate(df, [Custom(["x", "y"], predicate)])
    assert seen["index"] == [0, 1]
    assert seen["columns"] == ["x", "y"]
    assert report.passed is False
    assert report.checks[0].violations[0].row_positions == (0,)


def test_custom_missing_policy_fail():
    df = pd.DataFrame({"x": [1, None, -3]})
    report = validate(df, [Custom("x", lambda s: s > 0, missing_policy="fail")])
    reasons = [v.reason for v in report.checks[0].violations]
    assert reasons == ["missing_value", "custom_failed"]
    assert report.checks[0].violations[0].row_positions == (1,)
    assert report.checks[0].violations[1].row_positions == (2,)


def test_custom_never_crashes_and_reports_errors():
    df = pd.DataFrame({"value": [1, 2, 3]})

    def raises(frame):
        raise ValueError("boom")

    report = validate(df, [Custom("value", raises), RequiredColumns("value")])
    assert len(report.checks) == 2
    assert report.checks[0].violations[0].reason == "custom_error"
    assert report.checks[0].violations[0].row_positions == ()
    assert "ValueError: boom" in report.checks[0].violations[0].detail
    assert report.checks[1].passed is True


def test_custom_rejects_wrong_length_nan_and_non_bool():
    df = pd.DataFrame({"value": [1, 2, 3]})

    wrong_length = validate(df, [Custom("value", lambda s: [True, False])])
    assert wrong_length.checks[0].violations[0].reason == "custom_error"
    assert "returned 2 values" in wrong_length.checks[0].violations[0].detail

    nan_result = validate(
        df, [Custom("value", lambda s: pd.Series([True, None, False]))]
    )
    assert nan_result.checks[0].violations[0].reason == "custom_error"
    assert "non-boolean" in nan_result.checks[0].violations[0].detail

    int_result = validate(df, [Custom("value", lambda s: [1, 0, 1])])
    assert int_result.checks[0].violations[0].reason == "custom_error"
    assert "non-boolean" in int_result.checks[0].violations[0].detail


def test_custom_maps_positions_with_duplicate_index():
    df = pd.DataFrame({"value": [10, 20, 30]}, index=[0, 0, 1])
    seen = {}

    def predicate(series):
        seen["index"] = list(series.index)
        return series > 25

    report = validate(df, [Custom("value", predicate)])
    assert seen["index"] == [0, 0, 1]
    assert report.checks[0].violations[0].row_positions == (0, 1)


def test_custom_schema_key_and_entry_points():
    df = pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]})
    rule = Custom("x", lambda s: s > 1)
    schema = {"x": {"custom": lambda s: s > 1}}
    report = _assert_equal_entry_points(df, [rule], schema)
    assert report.passed is False

    custom_schema = {"x": {"custom": {"func": lambda s: s > 1, "reason": "too_small"}}}
    assert validate(df, custom_schema) == validate(
        df, [Custom("x", lambda s: s > 1, reason="too_small")]
    )


def test_custom_missing_and_duplicate_columns():
    df = pd.DataFrame({"x": [1, 2]})
    missing = validate(df, [Custom("other", lambda s: s > 0)])
    assert missing.checks[0].violations[0].reason == "missing_column"
    assert missing.checks[0].violations[0].row_positions == ()

    duplicated = pd.DataFrame([[1, 2]], columns=["x", "x"])
    ambiguous = validate(duplicated, [Custom("x", lambda s: s > 0)])
    assert ambiguous.checks[0].violations[0].reason == "ambiguous_column"
    assert ambiguous.checks[0].violations[0].row_positions == ()
