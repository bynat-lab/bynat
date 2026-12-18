from fractions import Fraction

import numpy as np
import pandas as pd
import pytest

from bynat.validation import (
    NotNull,
    NumericRange,
    RequiredColumns,
    _evaluators,
    validate,
)

pytestmark = pytest.mark.unit


def _reasoned(check):
    return [(v.reason, v.columns, v.row_positions) for v in check.violations]


@pytest.mark.parametrize(
    ("values", "rule", "expected"),
    [
        pytest.param([0, 5, 10], NumericRange("value", minimum=0, maximum=10), (), id="inclusive-boundaries-pass"),
        pytest.param([-1, 0, 5, 10, 11], NumericRange("value", minimum=0, maximum=10), (0, 4), id="inclusive-boundaries-and-outside-values"),
        pytest.param([-1, 0, 5, 10, 11], NumericRange("value", minimum=0, maximum=10, inclusive_minimum=False, inclusive_maximum=False), (0, 1, 3, 4), id="exclusive-boundaries-fail"),
        pytest.param([-1, 0, 5, 10, 11], NumericRange("value", minimum=0, maximum=10, inclusive_minimum=False, inclusive_maximum=True), (0, 1, 4), id="exclusive-lower-inclusive-upper"),
        pytest.param([-6, -5, 100], NumericRange("value", minimum=-5), (0,), id="open-upper-bound"),
        pytest.param([-1, 0, 11], NumericRange("value", maximum=10), (2,), id="open-lower-bound"),
        pytest.param([-1, 11, 20], NumericRange("value", minimum=0, maximum=10), (0, 1, 2), id="multiple-out-of-range-positions-are-ascending"),
        pytest.param([0.5, 1.25, 1.26], NumericRange("value", minimum=0.5, maximum=1.25, inclusive_maximum=False), (1, 2), id="float-exclusive-upper-boundaries"),
    ],
)
def test_numeric_range_bound_semantics(values, rule, expected):
    check = validate(pd.DataFrame({"value": values}), [rule]).checks[0]
    assert check.rule_type == "NumericRange"
    assert check.columns == ("value",)
    assert check.passed is (not expected)
    assert _reasoned(check) == (
        [("out_of_range", ("value",), expected)] if expected else []
    )


@pytest.mark.parametrize("dtype", ["Float64", "Int64"], ids=["float", "nullable-int"])
def test_numeric_range_default_missing_policy_skips_missing_values(dtype):
    frame = pd.DataFrame({"value": pd.Series([1, None, -1], dtype=dtype)})
    check = validate(frame, [NumericRange("value", minimum=0, maximum=5)]).checks[0]
    assert _reasoned(check) == [("out_of_range", ("value",), (2,))]


@pytest.mark.parametrize("dtype", ["Float64", "Int64"], ids=["float", "nullable-int"])
def test_numeric_range_missing_policy_fail_reports_missing_then_out_of_range(dtype):
    frame = pd.DataFrame({"value": pd.Series([1, None, -1, None], dtype=dtype)})
    check = validate(
        frame,
        [NumericRange("value", minimum=0, maximum=5, missing_policy="fail")],
    ).checks[0]
    assert _reasoned(check) == [
        ("missing_value", ("value",), (1, 3)),
        ("out_of_range", ("value",), (2,)),
    ]


@pytest.mark.parametrize("dtype", ["int64", "Int64"], ids=["numpy", "nullable"])
def test_numeric_range_preserves_large_integer_precision(dtype):
    frame = pd.DataFrame(
        {"value": pd.Series([2**53, 2**53 + 1, 2**53 + 2], dtype=dtype)}
    )
    rule = NumericRange("value", minimum=2**53, maximum=2**53 + 1)
    check = validate(frame, [rule]).checks[0]
    assert _reasoned(check) == [("out_of_range", ("value",), (2,))]


def test_numeric_range_accepts_nullable_float_dtype_and_boundaries():
    frame = pd.DataFrame({"value": pd.Series([0.5, None, 1.5], dtype="Float64")})
    check = validate(frame, [NumericRange("value", minimum=0.5, maximum=1.5)]).checks[0]
    assert check.passed is True
    assert check.violations == ()


@pytest.mark.parametrize(
    ("values", "dtype"),
    [
        pytest.param([True, False], "bool", id="bool"),
        pytest.param([True, False], "boolean", id="nullable-bool"),
        pytest.param([1 + 2j, 3 + 0j], "complex128", id="complex"),
        pytest.param(["1", "2"], "object", id="text-object"),
        pytest.param([1, "2"], "object", id="mixed-object"),
        pytest.param([None, None], "object", id="object-all-missing"),
    ],
)
def test_numeric_range_rejects_non_numeric_dtypes_without_row_positions(values, dtype):
    frame = pd.DataFrame({"value": pd.Series(values, dtype=dtype)})
    check = validate(frame, [NumericRange("value", minimum=0, maximum=10)]).checks[0]
    assert check.passed is False
    assert _reasoned(check) == [
        (
            "incompatible_dtype",
            ("value",),
            (),
        )
    ]
    expected_dtype = str(pd.Series(values, dtype=dtype).dtype)
    assert (
        check.violations[0].detail
        == f"column 'value' has dtype {expected_dtype}, expected a numeric dtype"
    )


def test_numeric_range_reports_missing_column():
    frame = pd.DataFrame({"value": [1.0]})
    check = validate(frame, [NumericRange("other", minimum=0)]).checks[0]
    assert _reasoned(check) == [("missing_column", ("other",), ())]


def test_numeric_range_reports_ambiguous_column():
    frame = pd.DataFrame([[1.0, 2.0]], columns=["value", "value"])
    check = validate(frame, [NumericRange("value", minimum=0)]).checks[0]
    assert _reasoned(check) == [("ambiguous_column", ("value",), ())]


def test_numeric_range_handles_infinite_values_against_finite_bounds():
    frame = pd.DataFrame({"value": [-float("inf"), 0.0, float("inf")]})
    check = validate(frame, [NumericRange("value", minimum=0, maximum=10)]).checks[0]
    assert _reasoned(check) == [("out_of_range", ("value",), (0, 2))]


def test_numeric_range_inclusive_infinite_bounds_pass():
    frame = pd.DataFrame({"value": [-float("inf"), 0.0, float("inf")]})
    rule = NumericRange("value", minimum=-float("inf"), maximum=float("inf"))
    check = validate(frame, [rule]).checks[0]
    assert check.passed is True


def test_numeric_range_exclusive_infinite_boundaries_exclude_infinities():
    frame = pd.DataFrame({"value": [-float("inf"), 0.0, float("inf")]})
    rule = NumericRange(
        "value",
        minimum=-float("inf"),
        maximum=float("inf"),
        inclusive_minimum=False,
        inclusive_maximum=False,
    )
    check = validate(frame, [rule]).checks[0]
    assert _reasoned(check) == [("out_of_range", ("value",), (0, 2))]


def test_numeric_range_reports_zero_based_positions_not_duplicate_index_labels():
    frame = pd.DataFrame({"value": [0.0, 99.0, 5.0]}, index=[7, 7, 8])
    check = validate(frame, [NumericRange("value", minimum=0, maximum=10)]).checks[0]
    assert _reasoned(check) == [("out_of_range", ("value",), (1,))]


def test_numeric_range_passes_vacuously_on_empty_object_column_and_reports_missing_targets():
    frame = pd.DataFrame({"value": pd.Series([], dtype="object")})
    check = validate(frame, [NumericRange("value", minimum=0, maximum=10)]).checks[0]
    assert check.passed is True
    assert check.violations == ()

    missing = validate(frame, [NumericRange("absent", minimum=0)]).checks[0]
    assert _reasoned(missing) == [("missing_column", ("absent",), ())]


def test_numeric_range_reports_ambiguous_column_on_empty_frame():
    frame = pd.DataFrame(columns=["value", "value"])
    check = validate(frame, [NumericRange("value", minimum=0)]).checks[0]
    assert _reasoned(check) == [("ambiguous_column", ("value",), ())]


def test_numeric_range_does_not_mutate_the_input_frame():
    frame = pd.DataFrame(
        {"value": pd.Series([1, None, 3], dtype="Int64")},
        index=[7, 7, 8],
    )
    before = frame.copy(deep=True)
    validate(frame, [NumericRange("value", minimum=0, maximum=2, missing_policy="fail")])
    pd.testing.assert_frame_equal(frame, before)


def test_numeric_range_continues_with_later_rules_after_data_failure():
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


def _spy_range_fallback(monkeypatch):
    counts = {"below": 0, "above": 0}
    orig_below = _evaluators._is_below
    orig_above = _evaluators._is_above

    def tracked_below(value, rule):
        counts["below"] += 1
        return orig_below(value, rule)

    def tracked_above(value, rule):
        counts["above"] += 1
        return orig_above(value, rule)

    monkeypatch.setattr(_evaluators, "_is_below", tracked_below)
    monkeypatch.setattr(_evaluators, "_is_above", tracked_above)
    return counts


@pytest.mark.parametrize(
    ("frame", "inclusive", "missing_policy", "expected_reasoned"),
    [
        pytest.param(
            pd.DataFrame({"value": [0.4, 0.5, 1.0, 1.5, 1.6]}),
            True,
            "ignore",
            [("out_of_range", ("value",), (0, 4))],
            id="bound-equality-inclusive",
        ),
        pytest.param(
            pd.DataFrame({"value": [0.4, 0.5, 1.0, 1.5, 1.6]}),
            False,
            "ignore",
            [("out_of_range", ("value",), (0, 1, 3, 4))],
            id="bound-equality-exclusive",
        ),
        pytest.param(
            pd.DataFrame({"value": [0.0, float("nan"), 1.0, 2.0]}),
            True,
            "ignore",
            [("out_of_range", ("value",), (0, 3))],
            id="nan-ignore",
        ),
        pytest.param(
            pd.DataFrame({"value": [0.0, float("nan"), 1.0, 2.0]}),
            True,
            "fail",
            [
                ("missing_value", ("value",), (1,)),
                ("out_of_range", ("value",), (0, 3)),
            ],
            id="nan-fail",
        ),
        pytest.param(
            pd.DataFrame({"value": pd.Series([0.0, pd.NA, 1.0, 2.0], dtype="Float64")}),
            True,
            "ignore",
            [("out_of_range", ("value",), (0, 3))],
            id="pd-na-float-ignore",
        ),
        pytest.param(
            pd.DataFrame({"value": pd.Series([0, pd.NA, 1, 2], dtype="Int64")}),
            True,
            "fail",
            [
                ("missing_value", ("value",), (1,)),
                ("out_of_range", ("value",), (0, 3)),
            ],
            id="pd-na-int-fail",
        ),
        pytest.param(
            pd.DataFrame({"value": [-float("inf"), 0.5, 1.0, 1.5, float("inf")]}),
            True,
            "ignore",
            [("out_of_range", ("value",), (0, 4))],
            id="infinities",
        ),
        pytest.param(
            pd.DataFrame({"value": [0, 0.5, 1, 1.5, 2]}),
            True,
            "ignore",
            [("out_of_range", ("value",), (0, 4))],
            id="mixed-int-and-float",
        ),
        pytest.param(
            pd.DataFrame({"value": [0, 1, 2]}),
            True,
            "ignore",
            [("out_of_range", ("value",), (0, 2))],
            id="integer-column",
        ),
    ],
)
def test_numeric_range_python_fallback_matches_vectorized_path(
    monkeypatch, frame, inclusive, missing_policy, expected_reasoned
):
    assert _evaluators._is_fast_bound(Fraction(1, 2)) is False
    assert _evaluators._is_fast_bound(Fraction(3, 2)) is False

    counts = _spy_range_fallback(monkeypatch)
    fallback_rule = NumericRange(
        "value",
        minimum=Fraction(1, 2),
        maximum=Fraction(3, 2),
        inclusive_minimum=inclusive,
        inclusive_maximum=inclusive,
        missing_policy=missing_policy,
    )
    fallback_check = validate(frame, [fallback_rule]).checks[0]
    assert counts["below"] > 0
    assert counts["above"] > 0

    counts["below"] = 0
    counts["above"] = 0
    vector_rule = NumericRange(
        "value",
        minimum=0.5,
        maximum=1.5,
        inclusive_minimum=inclusive,
        inclusive_maximum=inclusive,
        missing_policy=missing_policy,
    )
    vector_check = validate(frame, [vector_rule]).checks[0]
    assert counts["below"] == 0
    assert counts["above"] == 0

    assert fallback_check.passed is vector_check.passed is False
    assert _reasoned(fallback_check) == _reasoned(vector_check) == expected_reasoned
    assert fallback_check.violations[-1].detail is not None
    assert "outside [1/2, 3/2]" in fallback_check.violations[-1].detail


def test_numeric_range_python_fallback_empty_dataframe(monkeypatch):
    counts = _spy_range_fallback(monkeypatch)
    empty_frame = pd.DataFrame({"value": pd.Series([], dtype="float64")})
    fallback_rule = NumericRange(
        "value", minimum=Fraction(1, 2), maximum=Fraction(3, 2)
    )
    vector_rule = NumericRange("value", minimum=0.5, maximum=1.5)

    fallback_check = validate(empty_frame, [fallback_rule]).checks[0]
    vector_check = validate(empty_frame, [vector_rule]).checks[0]
    assert fallback_check.passed is vector_check.passed is True
    assert fallback_check.violations == vector_check.violations == ()

    empty_series = empty_frame["value"]
    empty_missing = np.array([], dtype=bool)
    fb_below, fb_above = _evaluators._numeric_range_masks(
        empty_series, empty_missing, fallback_rule
    )
    vec_below, vec_above = _evaluators._numeric_range_masks(
        empty_series, empty_missing, vector_rule
    )
    assert counts["below"] == 0
    assert counts["above"] == 0
    assert fb_below.dtype == vec_below.dtype == bool
    assert fb_above.dtype == vec_above.dtype == bool
    assert np.array_equal(fb_below, vec_below)
    assert np.array_equal(fb_above, vec_above)
