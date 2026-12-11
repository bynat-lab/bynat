"""Derive a starter validation schema from a sample DataFrame.

The suggestions are heuristics over the sample they are computed from. They
are intended as a starting point for review, not as authoritative business
rules: observed minima and maxima in particular describe the sample, not the
domain. Every returned value is a plain Python type so the result can be
printed as valid Python and passed back to :func:`bynat.validation.validate`.
"""

from typing import Any

import numpy as np
import pandas as pd
from pandas.api import types as ptypes

from bynat.profiling._internal.computations import (
    compute_distinct_count,
    compute_numeric_stats,
)
from bynat.profiling._internal.processing import clean_scalar

from .rules import AllowedValues

__all__ = ["suggest_rules"]


def suggest_rules(
    df: pd.DataFrame, *, max_allowed_values: int = 20
) -> dict[str, dict[str, Any]]:
    """Build a readable, copy-pasteable starter schema for a DataFrame.

    Each column maps to a rule mapping in a fixed order: ``required``,
    ``dtype`` (when one applies), ``not_null``, ``unique``, ``range``, and
    ``allowed``. Suggestions reflect the sample they came from and should be
    reviewed before use; observed minima and maxima are starting points, not
    business rules.

    Args:
        df: The DataFrame to suggest a schema for. It is never modified.
        max_allowed_values: Maximum distinct values before ``allowed`` is
            omitted. Defaults to 20.

    Returns:
        A column-first schema mapping suitable for ``validate``. Column order
        follows ``df.columns`` and rule order follows the order above. A column
        name that appears twice raises ``ValueError``, consistent with
        ambiguous columns. An empty frame (no rows) contains only ``required``
        and ``dtype`` per column; a frame with no columns returns ``{}``.
        Object columns holding date, time, timedelta, or container values are
        left out of ``allowed`` because those values clean to strings/lists and
        would not match the originals on a round-trip.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, ``max_allowed_values``
            is not an integer, or a column name is not a string.
        ValueError: If ``df`` contains duplicate column names or
            ``max_allowed_values`` is negative.

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"id": [1, 2], "age": [20, 30]})
        >>> suggest_rules(df)["id"]["unique"]
        True
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"df must be a pandas.DataFrame, got {type(df).__name__}")
    if not isinstance(max_allowed_values, int) or isinstance(max_allowed_values, bool):
        raise TypeError("max_allowed_values must be an integer")
    if max_allowed_values < 0:
        raise ValueError("max_allowed_values must be non-negative")
    if df.columns.duplicated().any():
        raise ValueError(
            "DataFrame contains duplicate column names; suggest_rules cannot "
            "resolve columns unambiguously"
        )
    if not all(isinstance(column, str) for column in df.columns):
        raise TypeError("DataFrame columns must be strings for suggest_rules")

    schema: dict[str, dict[str, Any]] = {}
    for column in df.columns:
        series = df[column]
        rules: dict[str, Any] = {"required": True}
        if len(df) == 0:
            dtype_rule = _dtype_rule(series)
            if dtype_rule is not None:
                rules["dtype"] = dtype_rule
            schema[column] = rules
            continue

        dtype_rule = _dtype_rule(series)
        if dtype_rule is not None:
            rules["dtype"] = dtype_rule

        if not bool(series.isna().any()):
            rules["not_null"] = True

        non_null = series.dropna()
        if (
            len(non_null) >= 2
            and not ptypes.is_float_dtype(series.dtype)
            and compute_distinct_count(series) == len(non_null)
        ):
            rules["unique"] = True

        if ptypes.is_numeric_dtype(series.dtype) and not ptypes.is_bool_dtype(
            series.dtype
        ):
            stats = compute_numeric_stats(series)
            minimum = stats["min"]
            maximum = stats["max"]
            if minimum is not None and maximum is not None:
                rules["range"] = {
                    "minimum": clean_scalar(minimum),
                    "maximum": clean_scalar(maximum),
                }

        if _allows_allowed_values(series.dtype):
            distinct = _distinct_values(series)
            if (
                0 < len(distinct) <= max_allowed_values
                and len(distinct) < len(non_null) / 2
            ):
                values = _sort_distinct(distinct)
                if (
                    not _has_non_plain_allowed_values(series)
                    and _is_allowed_values_constructible(column, values)
                ):
                    rules["allowed"] = values

        schema[column] = rules
    return schema


def _dtype_rule(series: pd.Series) -> str | None:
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


def _allows_allowed_values(dtype: Any) -> bool:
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
        # object, and category columns.
        return False
    return bool(
        ptypes.is_object_dtype(dtype)
        or ptypes.is_string_dtype(dtype)
        or isinstance(dtype, pd.CategoricalDtype)
    )


def _distinct_values(series: pd.Series) -> list[Any]:
    """Return distinct non-null values, or an empty list when unhashable."""
    non_null = series.dropna()
    try:
        return [clean_scalar(value) for value in non_null.unique()]
    except TypeError:
        return []


def _sort_distinct(values: list[Any]) -> list[Any]:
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


def _has_non_plain_allowed_values(series: pd.Series) -> bool:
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


def _is_allowed_values_constructible(column: str, values: list[Any]) -> bool:
    """Return whether ``AllowedValues`` accepts these candidate values."""
    try:
        AllowedValues(column, values)
    except (TypeError, ValueError):
        return False
    return True
