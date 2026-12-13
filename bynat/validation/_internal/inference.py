"""Dtype and allowed-value inference helpers for starter-schema suggestions."""

from typing import Any

import numpy as np
import pandas as pd
from pandas.api import types as ptypes

from bynat._internal import clean_scalar

from .._types import DTypeKind

__all__ = [
    "collect_distinct_values",
    "has_unrepresentable_values",
    "infer_dtype_rule",
    "sort_distinct_values",
    "supports_allowed_rule",
]


def infer_dtype_rule(series: pd.Series) -> DTypeKind | None:
    """Return a dtype rule that matches the column's dtype, if one applies.

    Args:
        series: The column to inspect.

    Returns:
        ``"bool"``, ``"integer"``, ``"float"``, ``"string"``,
        ``"datetime"``, or ``"category"`` when the declared dtype supports
        it; ``None`` when no rule would pass on the sample (notably object
        columns with mixed or non-string values).
    """
    dtype = series.dtype
    if ptypes.is_bool_dtype(dtype):
        return "bool"
    if isinstance(dtype, pd.CategoricalDtype):
        return "category"
    if isinstance(dtype, pd.StringDtype):
        return "string"
    if ptypes.is_datetime64_any_dtype(dtype):
        return "datetime"
    if ptypes.is_integer_dtype(dtype):
        return "integer"
    if ptypes.is_float_dtype(dtype):
        return "float"
    if ptypes.is_object_dtype(dtype):
        non_null = series.dropna()
        # An empty object column has no non-string values to contradict the
        # string kind, and a missing-only object column is safely typed as
        # string rather than left without a dtype.
        if len(non_null) == 0 or all(isinstance(value, str) for value in non_null):
            return "string"
    return None


def supports_allowed_rule(dtype: Any) -> bool:
    """Return whether ``allowed`` is a sensible candidate for a dtype.

    Args:
        dtype: The column dtype to inspect.

    Returns:
        ``True`` for object, string, and categorical dtypes; ``False`` for
        floats and all other dtypes.
    """
    if ptypes.is_float_dtype(dtype):
        # Floating columns are skipped for uniqueness but can still have a
        # small, stable category set; the task limits allowed to string,
        # object, and categorical columns.
        return False
    return bool(
        ptypes.is_object_dtype(dtype)
        or ptypes.is_string_dtype(dtype)
        or isinstance(dtype, pd.CategoricalDtype)
    )


def collect_distinct_values(series: pd.Series) -> list[Any]:
    """Return distinct non-null values, or an empty list when unhashable."""
    non_null = series.dropna()
    try:
        return [clean_scalar(value) for value in non_null.unique()]
    except TypeError:
        return []


def sort_distinct_values(values: list[Any]) -> list[Any]:
    """Sort distinct values, falling back to a stable type/repr key.

    Args:
        values: Distinct non-null values.

    Returns:
        The sorted values, or a type/repr-keyed sort when natural ordering
        fails (for example mixed types).
    """
    try:
        return sorted(values)
    except TypeError:
        return sorted(values, key=lambda value: (type(value).__name__, repr(value)))


def has_unrepresentable_values(series: pd.Series) -> bool:
    """Return whether a column has values that an ``allowed`` rule cannot carry.

    Object columns can hold dates, times, timedeltas, and containers. Those
    values are cleaned to strings or lists by :func:`clean_scalar`, which would
    not match the original objects during validation, so ``allowed`` is left
    out rather than producing a schema that fails its own round-trip. NumPy
    scalar numbers are accepted because :func:`clean_scalar` turns them into
    plain Python numbers.
    """
    for value in series.dropna():
        if isinstance(value, (str, int, float, bool)):
            continue
        if isinstance(value, np.generic) and isinstance(
            value, (np.bool_, np.integer, np.floating)
        ):
            continue
        return True
    return False
