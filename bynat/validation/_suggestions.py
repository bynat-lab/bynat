"""Private implementation of the starter-schema suggestion heuristic.

This module owns the per-column logic behind :func:`bynat.validation.suggest_rules`.
It is internal and is not part of the public API.
"""

from typing import Any, cast

import pandas as pd
from pandas.api import types as ptypes

from bynat._internal import clean_scalar, compute_numeric_stats

from ._internal import (
    collect_distinct_values,
    count_distinct_if_hashable,
    has_unrepresentable_values,
    infer_dtype_rule,
    is_real_numeric_dtype,
    is_supported_allowed_value,
    normalize_column_label,
    sort_distinct_values,
    supports_allowed_rule,
)
from ._types import (
    DEFAULT_MAX_ALLOWED_VALUES,
    AllowedValue,
    SuggestionColumn,
    SuggestionSchema,
)

__all__ = ["build_suggestion"]


def _clean_distinct_values(values: list[Any]) -> list[Any] | None:
    """Clean distinct values, returning ``None`` if a value cannot be converted.

    Cleaning runs only when an ``allowed`` rule can still be emitted, so a
    value that refuses conversion (for example an ``int`` subclass whose
    ``__int__`` raises ``TypeError``) degrades to no ``allowed`` rule instead
    of failing the whole suggestion. Only ``TypeError`` is treated as an
    unrepresentable value; any other exception propagates.

    Args:
        values: Distinct non-null values, in first-seen order.

    Returns:
        The cleaned values, or ``None`` when a value raised ``TypeError``.
    """
    cleaned: list[Any] = []
    for value in values:
        try:
            cleaned.append(clean_scalar(value))
        except TypeError:
            return None
    return cleaned


def build_suggestion(
    df: pd.DataFrame, *, max_allowed_values: int = DEFAULT_MAX_ALLOWED_VALUES
) -> SuggestionSchema:
    """Build a readable, copy-pasteable starter schema for a DataFrame.

    See :func:`bynat.validation.suggest_rules` for examples.

    Args:
        df: The DataFrame to suggest a schema for. It is never modified.
        max_allowed_values: Maximum distinct values before ``allowed`` is
            omitted. Defaults to 20.

    Returns:
        The same column-first schema mapping returned by ``suggest_rules``.

    Raises:
        TypeError: If ``df`` is not a DataFrame, ``max_allowed_values`` is not
            an integer, or a column label is not a supported string/integer.
        ValueError: If ``df`` has duplicate columns or a negative cap.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"df must be a pandas.DataFrame, got {type(df).__name__}")
    if not isinstance(max_allowed_values, int) or isinstance(max_allowed_values, bool):
        raise TypeError("max_allowed_values must be an integer")
    if max_allowed_values < 0:
        raise ValueError("max_allowed_values must be non-negative")
    normalized_columns = tuple(normalize_column_label(column) for column in df.columns)
    if len(set(normalized_columns)) != len(normalized_columns):
        raise ValueError(
            "DataFrame contains duplicate column names; suggest_rules cannot "
            "resolve columns unambiguously"
        )

    schema: SuggestionSchema = {}
    for position, column in enumerate(normalized_columns):
        series = df.iloc[:, position]
        rules: SuggestionColumn = {"required": True}
        na_mask = series.isna()
        has_missing = bool(na_mask.any())
        non_null = series[~na_mask] if has_missing else series
        dtype_rule = infer_dtype_rule(series, non_null=non_null)
        if dtype_rule is not None:
            rules["dtype"] = dtype_rule
        if len(df) == 0:
            schema[column] = rules
            continue

        if not has_missing:
            rules["not_null"] = True

        if len(non_null) >= 2 and not ptypes.is_float_dtype(series.dtype):
            distinct_count = count_distinct_if_hashable(non_null)
            if distinct_count is not None and distinct_count == len(non_null):
                rules["unique"] = True

        if is_real_numeric_dtype(series.dtype):
            stats = compute_numeric_stats(series)
            minimum = stats["min"]
            maximum = stats["max"]
            if minimum is not None and maximum is not None:
                rules["range"] = {
                    "minimum": clean_scalar(minimum),
                    "maximum": clean_scalar(maximum),
                }

        if supports_allowed_rule(series.dtype):
            distinct = collect_distinct_values(series, non_null=non_null, clean=False)
            if (
                0 < len(distinct) <= max_allowed_values
                and len(distinct) < len(non_null) / 2
            ):
                cleaned_values = _clean_distinct_values(distinct)
                values = (
                    sort_distinct_values(cleaned_values)
                    if cleaned_values is not None
                    else None
                )
                if (
                    values is not None
                    and not has_unrepresentable_values(series, non_null=non_null)
                    and all(is_supported_allowed_value(value) for value in values)
                ):
                    rules["allowed"] = cast(list[AllowedValue], values)

        schema[column] = rules
    return schema
