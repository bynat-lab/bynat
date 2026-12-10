import pandas as pd
import pytest

from bynat.validation import NotNull, RequiredColumns, Unique, validate

pytestmark = pytest.mark.unit


def _violations(report, index=0):
    return report.checks[index].violations


def _reasoned(check):
    return [(v.reason, v.columns, v.row_positions) for v in check.violations]


def test_unique_passes_for_single_column_key():
    frame = pd.DataFrame({"id": [1, 2, 3]})
    check = validate(frame, [Unique("id")]).checks[0]
    assert check.passed is True
    assert check.rule_index == 0
    assert check.rule_type == "Unique"
    assert check.columns == ("id",)
    assert check.violations == ()


def test_unique_reports_later_duplicate_occurrences_with_zero_based_positions():
    frame = pd.DataFrame({"id": [1, 2, 1, 1]})
    assert _reasoned(validate(frame, [Unique("id")]).checks[0]) == [
        ("duplicate_value", ("id",), (2, 3))
    ]


def test_unique_uses_row_positions_not_duplicate_index_labels():
    frame = pd.DataFrame({"id": [5, 5, 6]}, index=[7, 7, 8])
    violations = _violations(validate(frame, [Unique("id")]))
    assert [v.row_positions for v in violations] == [(1,)]
    assert violations[0].reason == "duplicate_value"


def test_unique_reports_all_later_duplicate_positions_in_ascending_order():
    frame = pd.DataFrame({"id": [1, 1, 2, 2]})
    violations = _violations(validate(frame, [Unique("id")]))
    assert [v.reason for v in violations] == ["duplicate_value"]
    assert [position for v in violations for position in v.row_positions] == [1, 3]


def test_unique_passes_for_composite_keys():
    frame = pd.DataFrame({"a": [1, 1, 2], "b": ["x", "y", "x"]})
    check = validate(frame, [Unique(["a", "b"])]).checks[0]
    assert check.passed is True
    assert check.columns == ("a", "b")


def test_unique_reports_duplicate_composite_keys_for_later_rows():
    frame = pd.DataFrame({"a": [1, 1, 2, 1], "b": ["x", "y", "x", "x"]})
    assert _reasoned(validate(frame, [Unique(["a", "b"])]).checks[0]) == [
        ("duplicate_value", ("a", "b"), (3,))
    ]


def test_unique_ignores_rows_with_missing_keys_by_default():
    frame = pd.DataFrame({"id": [None, None, 1]})
    assert validate(frame, [Unique("id")]).checks[0].passed is True


@pytest.mark.parametrize(
    ("values", "dtype"),
    [
        ([1, None, 2], "object"),
        ([1.0, float("nan"), 2.0], "float64"),
        ([1, pd.NA, 2], "Int64"),
        (["2020-01-01", None, "2020-01-02"], "datetime64[ns]"),
    ],
    ids=["none", "nan", "pd_na", "nat"],
)
def test_unique_default_policy_ignores_each_pandas_missing_sentinel(values, dtype):
    frame = pd.DataFrame({"key": pd.Series(values, dtype=dtype)})
    assert validate(frame, [Unique("key")]).checks[0].passed is True


def test_unique_missing_policy_fail_reports_every_row_with_a_missing_component():
    frame = pd.DataFrame({"id": [1, None, 3, float("nan")]})
    assert _reasoned(validate(frame, [Unique("id", missing_policy="fail")]).checks[0]) == [
        ("missing_value", ("id",), (1, 3))
    ]


def test_unique_missing_policy_fail_composite_uses_one_violation_with_union_positions():
    frame = pd.DataFrame({"a": [1, None, 2, 3], "b": ["x", "y", None, "x"]})
    assert _reasoned(
        validate(frame, [Unique(["a", "b"], missing_policy="fail")]).checks[0]
    ) == [("missing_value", ("a", "b"), (1, 2))]


def test_unique_missing_policy_fail_excludes_missing_rows_from_duplicate_detection():
    frame = pd.DataFrame({"id": [None, None, 1]})
    check = validate(frame, [Unique("id", missing_policy="fail")]).checks[0]
    assert _reasoned(check) == [("missing_value", ("id",), (0, 1))]


def test_unique_reports_missing_column():
    frame = pd.DataFrame({"id": [1, 2]})
    check = validate(frame, [Unique("missing")]).checks[0]
    assert _reasoned(check) == [("missing_column", ("missing",), ())]


def test_unique_reports_ambiguous_column():
    frame = pd.DataFrame([[1, 2, 3]], columns=["id", "dup", "dup"])
    check = validate(frame, [Unique("dup")]).checks[0]
    assert _reasoned(check) == [("ambiguous_column", ("dup",), ())]


def test_unique_does_not_evaluate_partial_keys_when_a_column_is_unresolved():
    frame = pd.DataFrame([[1, 2]], columns=["id", "id"])
    check = validate(frame, [Unique(["id", "missing"])]).checks[0]
    assert _reasoned(check) == [
        ("ambiguous_column", ("id",), ()),
        ("missing_column", ("missing",), ()),
    ]


def test_unique_reports_unhashable_key_values_without_leaking_raw_values():
    frame = pd.DataFrame({"row": [0, 1, 2]})
    frame["key"] = [[1], [1], 2]
    check = validate(frame, [Unique("key")]).checks[0]
    assert _reasoned(check) == [("incompatible_value", ("key",), (0, 1))]
    assert check.violations[0].detail is not None
    assert "[1]" not in repr(check.violations[0])
    assert validate(frame, [Unique("key")]).checks[0].violations == check.violations


def test_unique_excludes_unhashable_rows_from_duplicate_detection():
    frame = pd.DataFrame({"row": [0, 1, 2, 3]})
    frame["key"] = [[1], [1], 1, 1]
    assert _reasoned(validate(frame, [Unique("key")]).checks[0]) == [
        ("incompatible_value", ("key",), (0, 1)),
        ("duplicate_value", ("key",), (3,)),
    ]


def test_unique_passes_vacuously_on_empty_frame_with_targets():
    frame = pd.DataFrame(columns=["id", "day"])
    check = validate(frame, [Unique(["id", "day"])]).checks[0]
    assert check.passed is True
    assert check.violations == ()


def test_unique_still_reports_missing_targets_on_empty_frame():
    frame = pd.DataFrame(columns=["id"])
    check = validate(frame, [Unique(["id", "missing"])]).checks[0]
    assert check.passed is False
    assert [v.reason for v in check.violations] == ["missing_column"]


def test_validate_continues_with_later_rules_when_unique_fails():
    frame = pd.DataFrame({"id": [1, 1], "value": [1.0, None]})
    report = validate(frame, [Unique("id"), NotNull("value"), RequiredColumns("id")])
    assert [check.rule_index for check in report.checks] == [0, 1, 2]
    assert [check.passed for check in report.checks] == [False, False, True]
    assert report.checks[0].violations[0].reason == "duplicate_value"
    assert report.checks[1].violations[0].reason == "missing_value"


def test_validate_does_not_mutate_the_input_frame():
    frame = pd.DataFrame(
        {"id": [1, 1], "key": pd.Series([1, None], dtype="Int64")}, index=[7, 7]
    )
    before = frame.copy(deep=True)
    validate(frame, [Unique(["id", "key"], missing_policy="fail")])
    pd.testing.assert_frame_equal(frame, before)
