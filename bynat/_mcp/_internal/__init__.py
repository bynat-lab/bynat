"""Internal record-conversion and parameter-validation helpers for ``bynat._mcp``."""

from .params import (
    normalize_group_cols,
    normalize_target_cols,
    require_columns,
    require_numeric_target,
    require_positive_int,
    validate_agg_func,
    validate_filters,
    validate_move_position,
    validate_outlier_action,
    validate_strategy,
    validate_tie_breaker,
)
from .records import rows_to_frame, to_json_scalar

__all__ = [
    "normalize_group_cols",
    "normalize_target_cols",
    "require_columns",
    "require_numeric_target",
    "require_positive_int",
    "rows_to_frame",
    "to_json_scalar",
    "validate_agg_func",
    "validate_filters",
    "validate_move_position",
    "validate_outlier_action",
    "validate_strategy",
    "validate_tie_breaker",
]
