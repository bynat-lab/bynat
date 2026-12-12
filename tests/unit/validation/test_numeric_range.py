import pandas as pd
import pytest

from bynat.validation import NotNull, NumericRange, RequiredColumns, validate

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
