"""Duplicate-row counts must not change with object values or frame width."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd
import pytest

from bynat._internal.column_stats import compute_duplicate_rows

_SHARED_NAN = float("nan")


class _UnconvertibleInt(int):
    """A hashable int subclass whose conversion raises TypeError."""

    def __int__(self) -> int:
        raise TypeError("conversion blocked")


def _check_counts(
    values: Sequence[Any],
    expected: int,
    *,
    dtype: Any = object,
    pandas_expected: int | None = None,
) -> None:
    """Assert duplicate counts match pandas alone and with a constant column."""
    series = pd.Series(values, dtype=dtype)
    single = pd.DataFrame({"value": series})
    wide = single.assign(context=0)
    pandas_count = int(single.duplicated(keep="first").sum())
    actual_single = compute_duplicate_rows(single)
    actual_wide = compute_duplicate_rows(wide)

    assert actual_single == actual_wide == expected
    assert pandas_count == (expected if pandas_expected is None else pandas_expected)


def test_duplicate_rows_preserves_numeric_python_equality_in_lists() -> None:
    _check_counts([[1], [1.0], [1], [True]], 3)


def test_duplicate_rows_normalizes_distinct_nested_nan_objects() -> None:
    _check_counts([[float("nan")], [float("nan")]], 1, pandas_expected=0)


def test_duplicate_rows_normalizes_repeated_nested_nan_values() -> None:
    _check_counts([[_SHARED_NAN], [_SHARED_NAN]], 1)


@pytest.mark.parametrize(
    ("values", "expected", "pandas_expected"),
    [
        ([np.array([1]), np.array([1.0])], 1, None),
        pytest.param(
            [np.array([1, 2]), np.array([1.0, 2.0])],
            1,
            0,
            id="equal-two-item-arrays-not-scalar-comparable-by-pandas",
        ),
        ([np.array(1), np.array(1.0)], 1, None),
    ],
)
def test_duplicate_rows_handles_ndarray_cells(
    values: list[object], expected: int, pandas_expected: int | None
) -> None:
    _check_counts(values, expected, pandas_expected=pandas_expected)


def test_duplicate_rows_handles_dict_order_and_numeric_equality() -> None:
    _check_counts(
        [{"a": 1, "b": 2}, {"b": 2.0, "a": 1.0}],
        1,
    )


def test_duplicate_rows_handles_nested_containers() -> None:
    _check_counts([[1, [2]], [1, [2.0]]], 1)


@pytest.mark.parametrize(
    ("values", "expected", "pandas_expected"),
    [
        pytest.param([[1, 2], np.array([1, 2])], 0, 0, id="list-vs-ndarray"),
        pytest.param(
            [np.array([1, 2]), np.array([1, 2])], 1, 0, id="equal-ndarrays"
        ),
        pytest.param([np.array([1]), [1]], 0, 1, id="ndarray-vs-list"),
        pytest.param([np.array(1), 1], 0, 0, id="zero-dimensional-array-vs-scalar"),
        pytest.param(
            [np.array([1, 2]), np.array([[1, 2]])], 0, 0, id="ndarray-shape"
        ),
        pytest.param([{1, 2}, frozenset({1, 2})], 1, 0, id="set-vs-frozenset"),
        pytest.param(
            [np.float32("nan"), float("nan")], 1, 0, id="numpy-vs-python-nan"
        ),
        pytest.param(
            [np.datetime64("NaT", "ns"), pd.NaT], 1, 0, id="numpy-nat-vs-pandas-nat"
        ),
        pytest.param(
            [Decimal("NaN"), Decimal("NaN")], 1, 0, id="decimal-nan-pair"
        ),
        pytest.param(
            [Decimal("NaN"), float("nan")], 1, 0, id="decimal-vs-float-nan"
        ),
        pytest.param(
            [{float("nan")}, {float("nan")}], 1, 0, id="sets-with-distinct-nans"
        ),
        pytest.param(
            [frozenset({float("nan")}), frozenset({float("nan")})],
            1,
            0,
            id="frozensets-with-distinct-nans",
        ),
        pytest.param(
            [{1: float("nan")}, {1: float("nan")}],
            1,
            0,
            id="dicts-with-distinct-nans",
        ),
    ],
)
def test_duplicate_rows_uses_container_kind_and_value_semantics(
    values: list[object], expected: int, pandas_expected: int
) -> None:
    _check_counts(values, expected, pandas_expected=pandas_expected)


def test_duplicate_rows_normalizes_all_top_level_missing_values() -> None:
    _check_counts(
        [None, float("nan"), pd.NA, float("nan")],
        3,
        pandas_expected=1,
    )


def test_duplicate_rows_normalizes_none_and_nan() -> None:
    _check_counts([None, float("nan")], 1, pandas_expected=0)


def test_duplicate_rows_normalizes_nested_none_and_nan() -> None:
    _check_counts([[None], [float("nan")]], 1, pandas_expected=0)


def test_duplicate_rows_keys_tuples_with_nested_missing_values() -> None:
    _check_counts([(None,), (float("nan"),)], 1, pandas_expected=0)


def test_duplicate_rows_keys_frozensets_with_nested_missing_values() -> None:
    _check_counts(
        [frozenset({None}), frozenset({float("nan")})], 1, pandas_expected=0
    )


def test_duplicate_rows_counts_distinct_nested_nan_arrays_and_lists() -> None:
    _check_counts([np.array([float("nan")]) for _ in range(10)], 9, pandas_expected=0)
    _check_counts([[float("nan")] for _ in range(10)], 9, pandas_expected=0)


def test_duplicate_rows_preserves_dict_order_independence() -> None:
    _check_counts([{"a": 1, "b": 2}, {"b": 2, "a": 1}], 1)


def test_duplicate_rows_keeps_list_and_tuple_kinds_distinct() -> None:
    _check_counts([[1], (1,), [1]], 1)


def test_duplicate_rows_treats_set_and_frozenset_as_one_kind() -> None:
    _check_counts([{1, 2}, frozenset({1, 2}), {1, 2}], 2, pandas_expected=1)


def test_duplicate_rows_normalizes_top_level_missing_kinds() -> None:
    values = [None, float("nan"), pd.NA, pd.NaT, None, float("nan"), pd.NA, pd.NaT]
    _check_counts(values, 7, pandas_expected=4)


def test_duplicate_rows_counts_missing_values_with_hashable_objects() -> None:
    _check_counts([None, "same", "same", None], 2)


def test_duplicate_rows_handles_non_object_columns() -> None:
    _check_counts([1, 1, 2], 1, dtype=None)


def test_duplicate_rows_handles_hashable_int_subclass_with_failing_int_conversion() -> None:
    _check_counts([_UnconvertibleInt(7)] * 3, 2)
