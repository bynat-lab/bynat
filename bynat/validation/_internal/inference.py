"""Dtype and allowed-value inference helpers for starter-schema suggestions."""

import math
from typing import Any

import numpy as np
import pandas as pd
from pandas.api import types as ptypes

from bynat._internal import clean_scalar

from .._types import DTypeKind

__all__ = [
    "collect_distinct_values",
    "count_distinct_if_hashable",
    "has_unrepresentable_values",
    "infer_dtype_rule",
    "is_hashable_series",
    "sort_distinct_values",
    "supports_allowed_rule",
]


def infer_dtype_rule(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> DTypeKind | None:
    """Return a dtype rule that matches the column's dtype, if one applies.

    Args:
        series: The column to inspect.
        non_null: Optional precomputed non-null slice of ``series``. When
            ``None``, ``series.dropna()`` is computed.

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
        non_null = series.dropna() if non_null is None else non_null
        # An empty object column has no non-string values to contradict the
        # string kind, and a missing-only object column is safely typed as
        # string rather than left without a dtype.
        if len(non_null) == 0 or all(isinstance(value, str) for value in non_null):
            return "string"
    return None


def is_hashable_series(series: pd.Series) -> bool:
    """Return whether all non-null values in a Series are hashable.

    Args:
        series: The column to inspect.

    Returns:
        ``True`` for non-object dtypes, or for object dtypes when every
        non-null element supports ``hash(value)``; ``False`` if any non-null
        element raises ``TypeError`` on ``hash(value)``.
    """
    if not ptypes.is_object_dtype(series.dtype):
        return True
    for value in series.dropna():
        try:
            hash(value)
        except TypeError:
            return False
    return True


def supports_allowed_rule(dtype: Any) -> bool:
    """Return whether ``allowed`` is a sensible candidate for a dtype.

    Args:
        dtype: The column dtype to inspect.

    Returns:
        ``True`` for object, string, and categorical dtypes; ``False`` for
        floats and all other dtypes.
    """
    return bool(
        ptypes.is_object_dtype(dtype)
        or ptypes.is_string_dtype(dtype)
        or isinstance(dtype, pd.CategoricalDtype)
    )


def count_distinct_if_hashable(non_null: pd.Series) -> int | None:
    """Count distinct non-null values, or return ``None`` when unhashable.

    Args:
        non_null: The column with nulls already removed.

    Returns:
        The number of distinct values, or ``None`` when the values cannot be
        hashed (for example ``list`` or ``dict`` cells).
    """
    try:
        return int(non_null.nunique())
    except TypeError:
        return None


def collect_distinct_values(
    series: pd.Series, *, non_null: pd.Series | None = None, clean: bool = True
) -> list[Any]:
    """Return distinct non-null values, or an empty list when unhashable.

    Args:
        series: The column to inspect.
        non_null: Optional precomputed non-null slice of ``series``. When
            ``None``, ``series.dropna()`` is computed.
        clean: Whether to pass each value through :func:`clean_scalar`.
            Defaults to True.

    Returns:
        The distinct values in first-seen order, or ``[]`` when the column
        holds unhashable values.
    """
    non_null = series.dropna() if non_null is None else non_null
    try:
        unique = non_null.unique()
    except TypeError:
        return []
    if not clean:
        return list(unique)
    return [clean_scalar(value) for value in unique]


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


def has_unrepresentable_values(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> bool:
    """Return whether a column has values that an ``allowed`` rule cannot carry.

    Object columns can hold dates, times, timedeltas, and containers. Those
    values are cleaned to strings or lists by :func:`clean_scalar`, which would
    not match the original objects during validation, so ``allowed`` is left
    out rather than producing a schema that fails its own round-trip. NumPy
    scalar numbers are accepted because :func:`clean_scalar` turns them into
    plain Python numbers. Non-finite floats are rejected because ``NaN`` and
    ``inf`` cannot round-trip cleanly as ``allowed`` candidates.

    Args:
        series: The column to inspect.
        non_null: Optional precomputed non-null slice of ``series``. When
            ``None``, ``series.dropna()`` is computed.

    Returns:
        bool: True when at least one value cannot be carried by ``allowed``.
    """
    if isinstance(series.dtype, pd.StringDtype):
        return False
    candidates = (
        series.cat.categories
        if isinstance(series.dtype, pd.CategoricalDtype)
        else (series.dropna() if non_null is None else non_null)
    )
    for value in candidates:
        if isinstance(value, (float, np.floating)) and not math.isfinite(float(value)):
            return True
        if isinstance(value, (str, int, float, bool)):
            continue
        if isinstance(value, (np.bool_, np.integer, np.floating)):
            continue
        return True
    return False
