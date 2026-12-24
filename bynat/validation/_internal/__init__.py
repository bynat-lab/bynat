"""Internal helpers for the validation package. Not part of the public API."""

from .allowed import is_supported_allowed_value, snapshot_allowed_values
from .arguments import (
    ensure_tuple,
    normalize_column_label,
    normalize_column_sequence,
    normalize_columns,
    require_real,
    validate_frame_labels,
    validate_missing_policy,
)
from .details import (
    ExampleOptions,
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
    count_distinct_if_hashable,
    has_unrepresentable_values,
    infer_dtype_rule,
    is_hashable_series,
    sort_distinct_values,
    supports_allowed_rule,
)
from .positions import (
    ValidationFrameCache,
    any_missing_mask,
    locate_single_column,
    missing_value_positions,
)
from .unique_groups import (
    unique_key_groups,
    unique_violation_arrays,
    unique_violation_positions,
)

__all__ = [
    "ExampleOptions",
    "ValidationFrameCache",
    "any_missing_mask",
    "append_examples",
    "collapse_whitespace",
    "collect_distinct_values",
    "count_distinct_if_hashable",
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
    "is_hashable_series",
    "is_real_numeric_dtype",
    "is_supported_allowed_value",
    "locate_single_column",
    "matches_dtype_kind",
    "missing_value_positions",
    "normalize_column_label",
    "normalize_column_sequence",
    "normalize_columns",
    "require_real",
    "sample_cell_values",
    "snapshot_allowed_values",
    "sort_distinct_values",
    "supports_allowed_rule",
    "unique_key_groups",
    "unique_violation_arrays",
    "unique_violation_positions",
    "validate_frame_labels",
    "validate_missing_policy",
]
