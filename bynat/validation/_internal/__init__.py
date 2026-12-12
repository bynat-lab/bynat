"""Internal helpers for the validation package. Not part of the public API."""

from .allowed import is_supported_allowed_value, snapshot_allowed_values
from .arguments import (
    MissingPolicy,
    ensure_tuple,
    normalize_column_label,
    normalize_column_sequence,
    normalize_columns,
    require_real,
    validate_missing_policy,
)
from .details import (
    append_examples,
    collapse_whitespace,
    describe_ambiguous_column,
    describe_custom_error,
    describe_custom_failed,
    describe_duplicates,
    describe_incompatible,
    describe_missing,
    describe_missing_column,
    describe_wrong_dtype,
    sample_cell_values,
)
from .dtypes import is_real_numeric_dtype, matches_dtype_kind
from .inference import (
    collect_distinct_values,
    has_unrepresentable_values,
    infer_dtype_rule,
    sort_distinct_values,
    supports_allowed_rule,
)
from .keys import unique_key_groups
from .positions import missing_value_positions, resolve_column_positions

__all__ = [
    "MissingPolicy",
    "append_examples",
    "collapse_whitespace",
    "collect_distinct_values",
    "describe_ambiguous_column",
    "describe_custom_error",
    "describe_custom_failed",
    "describe_duplicates",
    "describe_incompatible",
    "describe_missing",
    "describe_missing_column",
    "describe_wrong_dtype",
    "ensure_tuple",
    "has_unrepresentable_values",
    "infer_dtype_rule",
    "is_real_numeric_dtype",
    "is_supported_allowed_value",
    "matches_dtype_kind",
    "missing_value_positions",
    "normalize_columns",
    "require_real",
    "resolve_column_positions",
    "sample_cell_values",
    "snapshot_allowed_values",
    "sort_distinct_values",
    "supports_allowed_rule",
    "unique_key_groups",
    "validate_missing_policy",
]
