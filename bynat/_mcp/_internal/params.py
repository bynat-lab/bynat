"""Column, target, group, filter, and option validation helpers for MCP tools."""

from __future__ import annotations

from typing import Any

import pandas as pd

from .._types import (
    ALLOWED_AGG_FUNCS,
    FILL_STRATEGIES,
    MAX_GROUP_COLUMNS,
    MOVE_POSITIONS,
    OUTLIER_ACTIONS,
    TIE_BREAKERS,
)

__all__ = [
    "normalize_group_cols",
    "normalize_target_cols",
    "require_columns",
    "require_numeric_target",
    "require_positive_int",
    "validate_agg_func",
    "validate_filters",
    "validate_move_position",
    "validate_outlier_action",
    "validate_strategy",
    "validate_tie_breaker",
]


def require_columns(frame: pd.DataFrame, columns: list[str], role: str) -> None:
    """Verify that requested columns exist in the DataFrame.

    Args:
        frame: Input DataFrame.
        columns: Column names required for the operation.
        role: Human-readable role label used in error messages.

    Raises:
        ValueError: If any column is absent, listing the available columns.
    """
    available = list(frame.columns)
    missing = [col for col in columns if col not in frame.columns]
    if missing:
        raise ValueError(
            f"Unknown {role} column(s): {missing}. Available columns: {available}."
        )


def normalize_target_cols(target: str | list[str]) -> list[str]:
    """Validate and normalize one or more target column names.

    Args:
        target: Single target column name or non-empty list of distinct names.

    Returns:
        Normalized ordered list of target column names.

    Raises:
        ValueError: If ``target`` is not a string/list of strings, is empty,
            contains blanks, or contains duplicate names.
    """
    if isinstance(target, str):
        target_cols = [target]
    elif isinstance(target, list) and all(isinstance(col, str) for col in target):
        target_cols = list(target)
    else:
        raise ValueError("target must be a column name string or a list of strings.")

    if not target_cols:
        raise ValueError("Supply at least 1 target column.")
    if any(not col.strip() for col in target_cols):
        raise ValueError("Target column names must be nonblank strings.")
    if len(set(target_cols)) != len(target_cols):
        raise ValueError(f"Target columns must be distinct; got {target_cols}.")
    return target_cols


def normalize_group_cols(
    frame: pd.DataFrame,
    group: str | list[str],
    target: str | list[str],
) -> list[str]:
    """Validate and normalize one or more hierarchy grouping columns.

    Args:
        frame: Input DataFrame.
        group: Single column name or ordered list of grouping columns.
        target: Target column name or list of target column names, which must
            be distinct from group columns.

    Returns:
        Normalized ordered list of grouping column names.

    Raises:
        ValueError: If ``group`` is empty, too long, contains blanks/duplicates,
            overlaps ``target``, references unknown columns, or contains nulls.
    """
    if isinstance(group, str):
        group_cols = [group]
    elif isinstance(group, list) and all(isinstance(col, str) for col in group):
        group_cols = list(group)
    else:
        raise ValueError("group must be a column name string or a list of strings.")

    if not group_cols or len(group_cols) > MAX_GROUP_COLUMNS:
        raise ValueError(f"Supply 1 to {MAX_GROUP_COLUMNS} grouping column(s).")
    if any(not col.strip() for col in group_cols):
        raise ValueError("Grouping column names must be nonblank strings.")
    if len(set(group_cols)) != len(group_cols):
        raise ValueError(f"Grouping columns must be distinct; got {group_cols}.")

    require_columns(frame, group_cols, "group")
    target_cols = [target] if isinstance(target, str) else list(target)
    overlap = [col for col in target_cols if col in group_cols]
    if overlap:
        if isinstance(target, str):
            raise ValueError(
                f"Target column {target!r} cannot also be used as a group column."
            )
        raise ValueError(
            f"Target column(s) {overlap} cannot also be used as group column(s)."
        )

    cols_with_nulls = [col for col in group_cols if frame[col].isna().any()]
    if cols_with_nulls:
        raise ValueError(
            f"Resolve missing labels in group column(s) {cols_with_nulls} first."
        )
    return group_cols


def require_numeric_target(frame: pd.DataFrame, target: str) -> None:
    """Validate that a target column exists and is numeric (non-boolean).

    Args:
        frame: Input DataFrame.
        target: Target column name.

    Raises:
        ValueError: If ``target`` is missing, boolean, or non-numeric.
    """
    require_columns(frame, [target], "target")
    series = frame[target]
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        raise ValueError(
            f"Target column {target!r} must contain numeric values with at least one non-null number."
        )


def require_positive_int(value: int, name: str) -> None:
    """Validate that a parameter is a non-bool integer >= 1.

    Args:
        value: Candidate integer value.
        name: Parameter name for error messages.

    Raises:
        ValueError: If ``value`` is a bool, non-int, or less than 1.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be an integer greater than or equal to 1.")


def validate_filters(frame: pd.DataFrame, filters: dict[str, Any] | None) -> None:
    """Validate optional analytics filters against existing columns.

    Args:
        frame: Input DataFrame.
        filters: Optional mapping of column names to filter criteria.

    Raises:
        ValueError: If ``filters`` is not a dict or references unknown columns.
    """
    if filters is None:
        return
    if not isinstance(filters, dict):
        raise ValueError(
            "filters must be a JSON object mapping column names to values."
        )
    require_columns(frame, list(filters.keys()), "filter")


def validate_agg_func(agg_func: str) -> str:
    """Validate an aggregation function name for analytics tools.

    Args:
        agg_func: Requested aggregation function name.

    Returns:
        The validated aggregation function name.

    Raises:
        ValueError: If ``agg_func`` is not in the supported allowlist.
    """
    if agg_func not in ALLOWED_AGG_FUNCS:
        allowed = sorted(ALLOWED_AGG_FUNCS)
        raise ValueError(
            f"Unsupported agg_func {agg_func!r}. Choose one of: {allowed}."
        )
    return agg_func


def validate_strategy(strategy: str) -> str:
    """Validate an imputation or summary statistics strategy name.

    Args:
        strategy: Requested strategy name.

    Returns:
        The validated strategy name.

    Raises:
        ValueError: If ``strategy`` is not in ``FILL_STRATEGIES``.
    """
    if strategy not in FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy {strategy!r}. Choose one of: {sorted(FILL_STRATEGIES)}."
        )
    return strategy


def validate_tie_breaker(tie_breaker: str) -> str:
    """Validate a mode tie-breaking strategy name.

    Args:
        tie_breaker: Requested tie-breaker name.

    Returns:
        The validated tie-breaker name.

    Raises:
        ValueError: If ``tie_breaker`` is not in ``TIE_BREAKERS``.
    """
    if tie_breaker not in TIE_BREAKERS:
        raise ValueError(
            f"Invalid tie_breaker {tie_breaker!r}. Choose one of: {sorted(TIE_BREAKERS)}."
        )
    return tie_breaker


def validate_outlier_action(action: str) -> str:
    """Validate an outlier handling action name.

    Args:
        action: Requested action name.

    Returns:
        The validated action name.

    Raises:
        ValueError: If ``action`` is not in ``OUTLIER_ACTIONS``.
    """
    if action not in OUTLIER_ACTIONS:
        raise ValueError(
            f"Invalid action {action!r}. Choose one of: {sorted(OUTLIER_ACTIONS)}."
        )
    return action


def validate_move_position(position: str) -> str:
    """Validate a relative column move position.

    Args:
        position: Requested placement (``"before"`` or ``"after"``).

    Returns:
        The validated position name.

    Raises:
        ValueError: If ``position`` is not in ``MOVE_POSITIONS``.
    """
    if position not in MOVE_POSITIONS:
        raise ValueError(f"Invalid position {position!r}. Choose 'before' or 'after'.")
    return position
