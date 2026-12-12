"""Private implementation of the starter-schema suggestion heuristic.

This module owns the per-column logic behind :func:`bynat.validation.suggest_rules`.
It is internal and is not part of the public API.
"""

from collections.abc import Collection
from typing import Any, cast

import pandas as pd
from pandas.api import types as ptypes

from bynat._internal import clean_scalar, compute_distinct_count, compute_numeric_stats

from ._internal import (
    collect_distinct_values,
    has_unrepresentable_values,
    infer_dtype_rule,
    normalize_column_label,
    sort_distinct_values,
    supports_allowed_rule,
)
from ._types import (  # noqa: F401  # RuleArgs is needed by get_type_hints for SuggestionSchema
    ColumnLabel,
    RuleArgs,
    SuggestionColumn,
    SuggestionSchema,
)
from .rules import AllowedValue, AllowedValues

__all__ = ["build_suggestion", "can_build_allowed_values"]


def build_suggestion(
    df: pd.DataFrame, *, max_allowed_values: int = 20
) -> SuggestionSchema:
    """Build a readable, copy-pasteable starter schema for a DataFrame.

    See :func:`bynat.validation.suggest_rules` for the public contract, examples,
    and error behavior. This private entry point exists so the facade and accessor
    can call the implementation directly.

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
    if df.columns.duplicated().any():
        raise ValueError(
            "DataFrame contains duplicate column names; suggest_rules cannot "
            "resolve columns unambiguously"
        )

    schema: SuggestionSchema = {}
    normalized_columns = tuple(normalize_column_label(column) for column in df.columns)
    for column in normalized_columns:
        series = df.loc[:, cast(Any, column)]
        rules: SuggestionColumn = {"required": True}
        if len(df) == 0:
            dtype_rule = infer_dtype_rule(series)
            if dtype_rule is not None:
                rules["dtype"] = dtype_rule
            schema[column] = rules
            continue

        dtype_rule = infer_dtype_rule(series)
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

        if supports_allowed_rule(series.dtype):
            distinct = collect_distinct_values(series)
            if (
                0 < len(distinct) <= max_allowed_values
                and len(distinct) < len(non_null) / 2
            ):
                values = sort_distinct_values(distinct)
                if not has_unrepresentable_values(series) and can_build_allowed_values(
                    column, values
                ):
                    rules["allowed"] = cast(list[AllowedValue], values)

        schema[column] = rules
    return schema


def can_build_allowed_values(
    column: ColumnLabel,
    values: Collection[object],
) -> bool:
    """Return True if ``AllowedValues`` accepts these sampled values."""
    try:
        AllowedValues(column, cast(Collection[AllowedValue], values))
    except (TypeError, ValueError):
        return False
    return True
