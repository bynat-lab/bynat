"""Pure-Python operations backing the bynat local MCP server.

All table validation, JSON scalar sanitization, and bynat API calls live here
without importing ``mcp`` or ``pydantic`` so the logic stays fast and testable
in core environments where the optional ``mcp`` extra is not installed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal, NotRequired, cast

try:
    from typing_extensions import TypedDict
except ImportError:  # pragma: no cover - fallback when typing_extensions is absent
    from typing import TypedDict

import numpy as np
import pandas as pd

from bynat.analytics import Analyzer
from bynat.cleaning import BaseData
from bynat.profiling import profile
from bynat.validation import Schema, suggest_rules, validate

__all__ = [
    "AnalyticsResult",
    "DropColumnsResult",
    "ExtractKeywordsResult",
    "FillMissingResult",
    "MAX_COLUMNS",
    "MAX_GROUP_COLUMNS",
    "MAX_PIPELINE_STEPS",
    "MAX_ROWS",
    "OutliersResult",
    "PipelineResult",
    "PipelineStepResult",
    "RenameResult",
    "RowsResult",
    "SuggestRulesResult",
    "VALIDATION_SCHEMA_GUIDE",
    "ValidateResult",
    "ValidationCheckDict",
    "ValidationViolationDict",
    "bins_rows",
    "categorical_distribution_rows",
    "drop_by_substring_rows",
    "extract_keywords_rows",
    "fill_missing_from_rows",
    "fill_missing_rows",
    "find_outliers_rows",
    "hierarchical_stats_rows",
    "kpi_value_rows",
    "move_column_rows",
    "normalize_group_cols",
    "numerical_aggregation_rows",
    "pipeline_rows",
    "profile_rows",
    "rename_by_substring_rows",
    "rename_dots_rows",
    "reorder_columns_rows",
    "require_columns",
    "rows_to_frame",
    "suggest_rules_rows",
    "time_series_rows",
    "to_json_scalar",
    "truncate_text_rows",
    "validate_rows",
]

MAX_ROWS = 500
MAX_COLUMNS = 50
MAX_GROUP_COLUMNS = 10
MAX_PIPELINE_STEPS = 20


class PipelineStepResult(TypedDict):
    """Compact summary for a single executed pipeline step."""

    step: int
    op: str
    result: dict[str, Any]


class PipelineResult(TypedDict):
    """Result payload returned by batch pipeline execution."""

    rows: list[dict[str, Any]]
    steps: list[PipelineStepResult]


class RenameResult(TypedDict):
    """Result payload for column-renaming operations."""

    rows: list[dict[str, Any]]
    renamed: dict[str, str]


class FillMissingResult(TypedDict):
    """Result payload for missing-value imputation."""

    rows: list[dict[str, Any]]
    filled_count: int
    remaining_nulls: int


class OutliersResult(TypedDict):
    """Result payload for outlier detection and optional handling."""

    positions: list[int]
    rows: NotRequired[list[dict[str, Any]]]


class SuggestRulesResult(TypedDict):
    """Result payload for starter validation schema suggestion."""

    schema: dict[str, Any]


class ValidationViolationDict(TypedDict):
    """Serialized validation violation entry."""

    reason: str
    columns: list[Any]
    row_positions: list[int]
    detail: str | None


class ValidationCheckDict(TypedDict):
    """Serialized result for a single validation rule check."""

    rule_index: int
    rule_type: str
    columns: list[Any]
    passed: bool
    violations: list[ValidationViolationDict]


class ValidateResult(TypedDict):
    """Result payload for table validation."""

    passed: bool
    summary: str
    checks: list[ValidationCheckDict]


class DropColumnsResult(TypedDict):
    """Result payload for dropping matching columns."""

    rows: list[dict[str, Any]]
    dropped: list[str]


class ExtractKeywordsResult(TypedDict):
    """Result payload for keyword or regex extraction."""

    rows: list[dict[str, Any]]
    added_columns: list[str]


class RowsResult(TypedDict):
    """Result payload containing transformed table rows."""

    rows: list[dict[str, Any]]


class AnalyticsResult(TypedDict):
    """Result payload returned by analytics operations."""

    data: Any
    title: NotRequired[str]


_FILL_STRATEGIES = frozenset({"median", "mean", "mode"})
_TIE_BREAKERS = frozenset({"sorted", "first"})
_OUTLIER_ACTIONS = frozenset({"flag", "mask", "drop"})
_ALLOWED_AGG_FUNCS = frozenset({
    "count",
    "nunique",
    "sum",
    "mean",
    "median",
    "min",
    "max",
})

VALIDATION_SCHEMA_GUIDE = """# bynat Validation Schema Guide (JSON MCP)

Pass a column-first JSON object to `bynat_validate(rows, schema)`.
Each key is a column name. Each value is:
- a single rule name string (e.g. `"unique"`),
- an object mapping rule names to arguments (e.g. `{"range": [0, 100]}`), or
- a list mixing both forms (e.g. `["required", "not_null", {"range": [0, 100]}]`).

## Supported Rules

| Rule key | Value | Meaning |
| --- | --- | --- |
| `required` | `true` or bare `"required"` | Column must exist in the table. |
| `not_null` | `true` or bare `"not_null"` | Column must have no missing values. |
| `unique` | `true` or bare `"unique"` | Column values must not repeat. |
| `range` | `[min, max]` (`null` for unbounded) | Numeric values stay within bounds. |
| `allowed` | `[v1, v2, ...]` | Non-null values come from this list. |
| `matches` | `"<regex>"` | Text values match the regular expression. |
| `dtype` | `"numeric"`, `"string"`, `"boolean"`, `"datetime"`, etc. | Column dtype matches the expected kind. |

Notes:
- Use `bynat_suggest_rules` first to draft a starter schema, then tighten rules before calling `bynat_validate`.
- Python-only `"custom"` rules are not accepted over JSON MCP.
- Composite multi-column `Unique` checks are available in the Python library (`bynat.validation.Unique`).
"""


def to_json_scalar(value: Any) -> Any:
    """Convert NumPy, pandas, and container values into JSON-safe Python objects.

    Args:
        value: Arbitrary scalar, mapping, sequence, or nested structure.

    Returns:
        A JSON-serializable Python value with ``NaN``/``Inf``/``pd.NA`` mapped
        to ``None``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (float, np.floating)):
        numeric = float(value)
        return None if not math.isfinite(numeric) else numeric
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): to_json_scalar(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_scalar(item) for item in value]
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return value
    if isinstance(missing, (bool, np.bool_)) and missing:
        return None
    return value


def _validate_cell(value: Any, row_index: int, column: str) -> None:
    """Validate that a single cell is a flat JSON scalar.

    Args:
        value: Candidate cell value.
        row_index: Zero-based row position for error reporting.
        column: Column name for error reporting.

    Raises:
        ValueError: If the cell contains a non-finite float or unsupported type.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(
                f"Row {row_index}, column {column!r} has non-finite number {value!r}. "
                "Use null for missing values."
            )
        return
    raise ValueError(
        f"Row {row_index}, column {column!r} has unsupported value type "
        f"{type(value).__name__}. Use strings, finite numbers, booleans, or null."
    )


def rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Validate flat JSON records and convert them into a pandas DataFrame.

    Args:
        rows: Sequence of 1 to 500 record mappings sharing the same 1 to 50
            nonblank column names.

    Returns:
        A ``pandas.DataFrame`` constructed from the validated records.

    Raises:
        ValueError: If row count, column count, column names, key consistency,
            or cell value types violate the MCP table contract.
    """
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Supply 1 to {MAX_ROWS} JSON record objects.")
    if len(rows) > MAX_ROWS:
        raise ValueError(
            f"Received {len(rows)} rows; maximum is {MAX_ROWS}. "
            "Use the Python bynat library for larger tables."
        )
    if not isinstance(rows[0], dict):
        raise ValueError("Row 0 must be a JSON object mapping column names to values.")

    keys = rows[0].keys()
    if not keys or len(keys) > MAX_COLUMNS:
        raise ValueError(f"Supply 1 to {MAX_COLUMNS} nonblank column names.")
    for key in keys:
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"Column names must be nonblank strings; got {key!r}.")

    expected_cols = list(keys)
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                f"Row {idx} must be a JSON object mapping column names to values."
            )
        if row.keys() != keys:
            missing = [col for col in expected_cols if col not in row]
            extra = [col for col in row if col not in keys]
            details: list[str] = []
            if missing:
                details.append(f"missing {missing}")
            if extra:
                details.append(f"unexpected {extra}")
            raise ValueError(
                f"Row {idx} has different columns ({', '.join(details)}). "
                "Use the same columns in every row and supply null for missing values."
            )
        for col, value in row.items():
            _validate_cell(value, idx, col)

    return pd.DataFrame(rows)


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


def normalize_group_cols(
    frame: pd.DataFrame,
    group: str | list[str],
    target: str,
) -> list[str]:
    """Validate and normalize one or more hierarchy grouping columns.

    Args:
        frame: Input DataFrame.
        group: Single column name or ordered list of grouping columns.
        target: Target column name, which must be distinct from group columns.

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
    if target in group_cols:
        raise ValueError(
            f"Target column {target!r} cannot also be used as a group column."
        )

    cols_with_nulls = [col for col in group_cols if frame[col].isna().any()]
    if cols_with_nulls:
        raise ValueError(
            f"Resolve missing labels in group column(s) {cols_with_nulls} first."
        )
    return group_cols


def _require_numeric_target(frame: pd.DataFrame, target: str) -> None:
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


def _require_positive_int(value: int, name: str) -> None:
    """Validate that a parameter is a non-bool integer >= 1.

    Args:
        value: Candidate integer value.
        name: Parameter name for error messages.

    Raises:
        ValueError: If ``value`` is a bool, non-int, or less than 1.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be an integer greater than or equal to 1.")


def _validate_filters(frame: pd.DataFrame, filters: dict[str, Any] | None) -> None:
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


def _validate_agg_func(agg_func: str) -> str:
    """Validate an aggregation function name for analytics tools.

    Args:
        agg_func: Requested aggregation function name.

    Returns:
        The validated aggregation function name.

    Raises:
        ValueError: If ``agg_func`` is not in the supported allowlist.
    """
    if agg_func not in _ALLOWED_AGG_FUNCS:
        allowed = sorted(_ALLOWED_AGG_FUNCS)
        raise ValueError(
            f"Unsupported agg_func {agg_func!r}. Choose one of: {allowed}."
        )
    return agg_func


def profile_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Profile 1 to 500 flat JSON records for missing values, types, and duplicates.

    Args:
        rows: Input JSON record list.

    Returns:
        JSON-serializable profiling report dictionary.
    """
    frame = rows_to_frame(rows)
    return cast(dict[str, Any], to_json_scalar(profile(frame).to_dict()))


def rename_dots_rows(
    rows: list[dict[str, Any]],
    separator: str = "_",
) -> RenameResult:
    """Replace dots in column names with a separator, rejecting collisions.

    Args:
        rows: Input JSON record list.
        separator: Replacement string for dots. Defaults to ``"_"``.

    Returns:
        Dictionary with ``"rows"`` and ``"renamed"`` mapping of changed names.

    Raises:
        ValueError: If ``separator`` is empty or dot replacement creates
            duplicate or blank column names.
    """
    if not isinstance(separator, str) or not separator:
        raise ValueError("separator must be a non-empty string.")
    frame = rows_to_frame(rows)
    names = BaseData(frame).rename_all_DOTS(unified_separator=separator).columns
    if any(not str(name).strip() for name in names):
        raise ValueError("Replacement separator produced a blank column name.")
    if not names.is_unique:
        raise ValueError("Rename conflicting columns before replacing dots.")
    mapping = dict(zip(frame.columns, names, strict=True))
    renamed = {old: new for old, new in mapping.items() if old != new}
    return {
        "rows": [{mapping[k]: v for k, v in row.items()} for row in rows],
        "renamed": renamed,
    }


def fill_missing_rows(
    rows: list[dict[str, Any]],
    target: str,
    group: str | list[str],
    strategy: str = "median",
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: str = "sorted",
) -> FillMissingResult:
    """Fill missing values using hierarchical group statistics.

    Args:
        rows: Input JSON record list.
        target: Column whose missing values should be filled.
        group: One grouping column name or an ordered hierarchy of column names.
        strategy: Imputation strategy (``"median"``, ``"mean"``, or ``"mode"``).
        min_samples: Minimum observed rows required in a group.
        fallback_global: Whether to fall back to the global statistic when no
            group meets ``min_samples``.
        tie_breaker: Mode tie-breaking rule (``"sorted"`` or ``"first"``).

    Returns:
        Dictionary with ``"rows"``, ``"filled_count"``, and ``"remaining_nulls"``.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    if strategy not in _FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy {strategy!r}. Choose one of: {sorted(_FILL_STRATEGIES)}."
        )
    if tie_breaker not in _TIE_BREAKERS:
        raise ValueError(
            f"Invalid tie_breaker {tie_breaker!r}. Choose one of: {sorted(_TIE_BREAKERS)}."
        )
    _require_positive_int(min_samples, "min_samples")

    frame = rows_to_frame(rows)
    require_columns(frame, [target], "target")
    group_cols = normalize_group_cols(frame, group, target)
    if strategy in {"median", "mean"}:
        _require_numeric_target(frame, target)
    elif frame[target].isna().all():
        raise ValueError(
            f"Target column {target!r} has no non-null values to compute mode."
        )

    filled = BaseData(frame).fill_missing(
        target,
        strategy=cast(Literal["median", "mean", "mode"], strategy),
        hierarchy_cols=group_cols,
        min_samples=min_samples,
        fallback_global=fallback_global,
        tie_breaker=cast(Literal["sorted", "first"], tie_breaker),
    )
    output = [row.copy() for row in rows]
    changed = frame[target].isna() & filled[target].notna()
    for i in frame.index[changed]:
        output[int(i)][target] = to_json_scalar(filled.at[i, target])
    return {
        "rows": output,
        "filled_count": int(changed.sum()),
        "remaining_nulls": int(filled[target].isna().sum()),
    }


def find_outliers_rows(
    rows: list[dict[str, Any]],
    target: str,
    group: str | list[str],
    min_samples: int = 5,
    fallback_global: bool = False,
    action: str = "flag",
) -> OutliersResult:
    """Detect IQR outliers per group and optionally mask or drop them.

    Args:
        rows: Input JSON record list.
        target: Numeric column to inspect for outliers.
        group: One grouping column name or an ordered hierarchy of column names.
        min_samples: Minimum observed rows required in a group.
        fallback_global: Whether to fall back to global IQR when no group meets
            ``min_samples``.
        action: One of ``"flag"`` (positions only), ``"mask"`` (replace with
            ``None``), or ``"drop"`` (remove flagged rows).

    Returns:
        Dictionary containing zero-based outlier ``"positions"``, plus
        ``"rows"`` when ``action`` is ``"mask"`` or ``"drop"``.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    if action not in _OUTLIER_ACTIONS:
        raise ValueError(
            f"Invalid action {action!r}. Choose one of: {sorted(_OUTLIER_ACTIONS)}."
        )
    _require_positive_int(min_samples, "min_samples")

    frame = rows_to_frame(rows)
    _require_numeric_target(frame, target)
    group_cols = normalize_group_cols(frame, group, target)

    masked = BaseData(frame).handle_outliers(
        target,
        hierarchy_cols=group_cols,
        min_samples=min_samples,
        fallback_global=fallback_global,
    )
    flagged = frame[target].notna() & masked[target].isna()
    positions = [int(i) for i in frame.index[flagged].tolist()]
    result: OutliersResult = {"positions": positions}
    if action == "mask":
        flagged_set = set(positions)
        output = [row.copy() for row in rows]
        for idx in flagged_set:
            output[idx][target] = None
        result["rows"] = output
    elif action == "drop":
        flagged_set = set(positions)
        result["rows"] = [
            row.copy() for idx, row in enumerate(rows) if idx not in flagged_set
        ]
    return result


def suggest_rules_rows(
    rows: list[dict[str, Any]],
    max_allowed_values: int = 20,
) -> SuggestRulesResult:
    """Suggest a starter column-first validation schema for JSON records.

    Args:
        rows: Input JSON record list.
        max_allowed_values: Maximum distinct values before ``allowed`` is omitted.

    Returns:
        Dictionary with ``"schema"`` containing the JSON-safe starter schema.

    Raises:
        ValueError: If ``max_allowed_values`` is negative or input rows are invalid.
    """
    if isinstance(max_allowed_values, bool) or not isinstance(max_allowed_values, int):
        raise ValueError("max_allowed_values must be a non-negative integer.")
    if max_allowed_values < 0:
        raise ValueError("max_allowed_values must be a non-negative integer.")
    frame = rows_to_frame(rows)
    suggested = suggest_rules(frame, max_allowed_values=max_allowed_values)
    return {"schema": to_json_scalar(suggested)}


def _normalize_rule_spec(spec: Any, col: Any) -> Any:
    """Normalize JSON schema rule specs for ``bynat.validation.validate``.

    Converts JSON ``[min, max]`` arrays for ``range`` into 2-tuples and rejects
    Python-callable ``custom`` rules.

    Args:
        spec: Single rule key, mapping of rule args, or list of either.
        col: Column name for error messages.

    Returns:
        Normalized rule specification compatible with ``validate()``.

    Raises:
        ValueError: If any rule specification references ``"custom"``.
    """
    if spec == "custom":
        raise ValueError(
            f"Column {col!r}: the 'custom' rule requires a Python callable "
            "and is not supported over JSON MCP."
        )
    if isinstance(spec, Mapping):
        if "custom" in spec:
            raise ValueError(
                f"Column {col!r}: the 'custom' rule requires a Python callable "
                "and is not supported over JSON MCP."
            )
        normalized: dict[str, Any] = {}
        for key, value in spec.items():
            if key == "range" and isinstance(value, list) and len(value) == 2:
                normalized[key] = (value[0], value[1])
            else:
                normalized[key] = value
        return normalized
    if isinstance(spec, list):
        return [_normalize_rule_spec(item, col) for item in spec]
    return spec


def _normalize_schema_for_validation(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a JSON validation schema into ``bynat.validation`` format.

    Args:
        schema: Column-first validation schema mapping.

    Returns:
        Normalized schema mapping ready for :func:`bynat.validation.validate`.
    """
    return {col: _normalize_rule_spec(spec, col) for col, spec in schema.items()}


def validate_rows(
    rows: list[dict[str, Any]],
    schema: dict[str, Any],
    max_examples: int = 3,
) -> ValidateResult:
    """Validate JSON records against a column-first declarative schema.

    Args:
        rows: Input JSON record list.
        schema: Non-empty mapping of column names to rule specifications.
        max_examples: Maximum number of example values per violation.

    Returns:
        Dictionary containing ``"passed"``, ``"summary"``, and ``"checks"``.

    Raises:
        ValueError: If ``rows``, ``schema``, or ``max_examples`` is invalid.
    """
    if not isinstance(schema, Mapping) or not schema:
        raise ValueError(
            "schema must be a non-empty JSON object mapping columns to rules."
        )
    _require_positive_int(max_examples, "max_examples")
    normalized_schema = _normalize_schema_for_validation(schema)

    frame = rows_to_frame(rows)
    report = validate(frame, cast(Schema, normalized_schema), max_examples=max_examples)
    return {
        "passed": report.passed,
        "summary": report.summary(show_passed=False),
        "checks": [
            {
                "rule_index": check.rule_index,
                "rule_type": check.rule_type,
                "columns": list(check.columns),
                "passed": check.passed,
                "violations": [
                    {
                        "reason": violation.reason,
                        "columns": list(violation.columns),
                        "row_positions": list(violation.row_positions),
                        "detail": violation.detail,
                    }
                    for violation in check.violations
                ],
            }
            for check in report.checks
        ],
    }


def rename_by_substring_rows(
    rows: list[dict[str, Any]],
    old_substring: str,
    new_substring: str,
) -> RenameResult:
    """Rename columns by replacing a literal substring.

    Args:
        rows: Input JSON record list.
        old_substring: Non-empty literal substring to match.
        new_substring: Replacement text.

    Returns:
        Dictionary with ``"rows"`` and ``"renamed"`` mapping of changed names.

    Raises:
        ValueError: If ``old_substring`` is empty or renaming produces blank or
            duplicate column names.
    """
    if not isinstance(old_substring, str) or not old_substring:
        raise ValueError("old_substring must be a non-empty string.")
    if not isinstance(new_substring, str):
        raise ValueError("new_substring must be a string.")
    frame = rows_to_frame(rows)
    names = BaseData(frame).rename_by_substring(old_substring, new_substring).columns
    if any(not str(name).strip() for name in names):
        raise ValueError("Renaming produced a blank column name.")
    if not names.is_unique:
        raise ValueError("Renaming produced duplicate column names.")
    mapping = dict(zip(frame.columns, names, strict=True))
    renamed = {old: new for old, new in mapping.items() if old != new}
    return {
        "rows": [{mapping[k]: v for k, v in row.items()} for row in rows],
        "renamed": renamed,
    }


def drop_by_substring_rows(
    rows: list[dict[str, Any]],
    substring: str,
) -> DropColumnsResult:
    """Drop all columns whose names contain a literal substring.

    Args:
        rows: Input JSON record list.
        substring: Non-empty literal substring identifying columns to drop.

    Returns:
        Dictionary with ``"rows"`` and ``"dropped"`` column names.

    Raises:
        ValueError: If ``substring`` is empty or would drop every column.
    """
    if not isinstance(substring, str) or not substring:
        raise ValueError("substring must be a non-empty string.")
    frame = rows_to_frame(rows)
    dropped = [col for col in frame.columns if substring in col]
    if len(dropped) == len(frame.columns):
        raise ValueError(
            f"Substring {substring!r} would drop all columns {list(frame.columns)}."
        )
    result = BaseData(frame).drop_by_substring(substring)
    kept = set(result.columns)
    return {
        "rows": [{k: v for k, v in row.items() if k in kept} for row in rows],
        "dropped": dropped,
    }


def extract_keywords_rows(
    rows: list[dict[str, Any]],
    source_cols: list[str],
    keywords_by_column: dict[str, list[str]],
    remove_extracted: bool = False,
    use_regex: bool = False,
) -> ExtractKeywordsResult:
    """Extract case-insensitive keyword or regex matches into new columns.

    Args:
        rows: Input JSON record list.
        source_cols: Existing columns to search within.
        keywords_by_column: Mapping of output column names to ordered keyword
            or regex lists.
        remove_extracted: Whether to remove matched keywords from source columns.
        use_regex: Whether to interpret keyword entries as regular expressions.

    Returns:
        Dictionary with ``"rows"`` and ``"added_columns"``.

    Raises:
        ValueError: If ``source_cols`` or ``keywords_by_column`` is empty or
            invalid.
    """
    frame = rows_to_frame(rows)
    if not isinstance(source_cols, list) or not source_cols:
        raise ValueError("source_cols must be a non-empty list of column names.")
    require_columns(frame, source_cols, "source")
    if not isinstance(keywords_by_column, dict) or not keywords_by_column:
        raise ValueError(
            "keywords_by_column must be a non-empty object mapping target columns to keyword lists."
        )
    for target_col, kw_list in keywords_by_column.items():
        if not isinstance(target_col, str) or not target_col.strip():
            raise ValueError(
                f"Target column names must be nonblank strings; got {target_col!r}."
            )
        if (
            not isinstance(kw_list, list)
            or not kw_list
            or not all(isinstance(item, str) and item for item in kw_list)
        ):
            raise ValueError(
                f"Keywords for column {target_col!r} must be a non-empty list of non-empty strings."
            )

    before_cols = set(frame.columns)
    result = cast(Any, BaseData(frame)).extract_keywords(
        *source_cols,
        remove_extracted=remove_extracted,
        use_regex=use_regex,
        **keywords_by_column,
    )
    added = [col for col in result.columns if col not in before_cols]
    return {
        "rows": to_json_scalar(result.to_dict(orient="records")),
        "added_columns": added,
    }


def truncate_text_rows(
    rows: list[dict[str, Any]],
    delimiters_by_column: dict[str, str],
    regex: bool = True,
) -> RowsResult:
    """Truncate text values after a delimiter or regular expression per column.

    Args:
        rows: Input JSON record list.
        delimiters_by_column: Mapping of existing column names to delimiter
            strings or regex patterns.
        regex: Whether to interpret delimiters as regular expressions.

    Returns:
        Dictionary with ``"rows"`` containing the truncated records.

    Raises:
        ValueError: If ``delimiters_by_column`` is empty or references unknown
            columns.
    """
    frame = rows_to_frame(rows)
    if not isinstance(delimiters_by_column, dict) or not delimiters_by_column:
        raise ValueError(
            "delimiters_by_column must be a non-empty object mapping columns to delimiters."
        )
    require_columns(frame, list(delimiters_by_column.keys()), "target")
    result = cast(Any, BaseData(frame)).truncate_after_substring(
        regex=regex,
        **delimiters_by_column,
    )
    return {"rows": to_json_scalar(result.to_dict(orient="records"))}


def categorical_distribution_rows(
    rows: list[dict[str, Any]],
    column: str,
    top_n: int | None = None,
    show_others: bool = False,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Compute value counts for a categorical column.

    Args:
        rows: Input JSON record list.
        column: Categorical column name.
        top_n: Optional maximum number of top categories to keep.
        show_others: Whether to collapse remaining categories into ``"Others"``.
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable distribution payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [column], "distribution")
    _validate_filters(frame, filters)
    if top_n is not None:
        _require_positive_int(top_n, "top_n")
    result = Analyzer(frame).get_categorical_distribution(
        x_col=column,
        top_n=top_n,
        show_others=show_others,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def numerical_aggregation_rows(
    rows: list[dict[str, Any]],
    group_col: str,
    value_col: str,
    agg_func: str = "mean",
    round_value: int = 2,
    top_n: int | None = None,
    show_others: bool = False,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Aggregate a numeric column grouped by a categorical column.

    Args:
        rows: Input JSON record list.
        group_col: Grouping column name.
        value_col: Numeric column to aggregate.
        agg_func: Aggregation function (``count``, ``nunique``, ``sum``,
            ``mean``, ``median``, ``min``, or ``max``).
        round_value: Decimal places for rounding aggregated values.
        top_n: Optional limit for top groups.
        show_others: Whether to collapse remaining groups into ``"Others"``.
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable aggregation payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [group_col], "group")
    require_columns(frame, [value_col], "value")
    _validate_filters(frame, filters)
    validated_agg = _validate_agg_func(agg_func)
    if top_n is not None:
        _require_positive_int(top_n, "top_n")
    result = Analyzer(frame).get_numerical_aggregation(
        x_col=group_col,
        y_col=value_col,
        agg_func=validated_agg,
        round_value=round_value,
        top_n=top_n,
        show_others=show_others,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def kpi_value_rows(
    rows: list[dict[str, Any]],
    column: str,
    agg_func: str = "count",
    round_value: int = 2,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Compute a single scalar KPI summary for a column.

    Args:
        rows: Input JSON record list.
        column: Column to summarize.
        agg_func: Aggregation function (``count``, ``nunique``, ``sum``,
            ``mean``, ``median``, ``min``, or ``max``).
        round_value: Decimal places for rounding.
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable KPI payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [column], "kpi")
    _validate_filters(frame, filters)
    validated_agg = _validate_agg_func(agg_func)
    result = Analyzer(frame).get_kpi_value(
        column=column,
        agg_func=validated_agg,
        round_value=round_value,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def bins_rows(
    rows: list[dict[str, Any]],
    column: str,
    bins: int = 10,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Compute histogram bin counts for a numeric column.

    Args:
        rows: Input JSON record list.
        column: Numeric column to bin.
        bins: Number of histogram bins (>= 1).
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable histogram payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    _require_numeric_target(frame, column)
    _validate_filters(frame, filters)
    _require_positive_int(bins, "bins")
    result = Analyzer(frame).get_bins(col=column, bins=bins, filters=filters)
    return cast(AnalyticsResult, to_json_scalar(result))


def time_series_rows(
    rows: list[dict[str, Any]],
    date_col: str,
    time_period: str = "M",
    value_col: str | None = None,
    agg_func: str = "count",
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Aggregate records over time periods with empty periods filled in.

    Args:
        rows: Input JSON record list.
        date_col: Column containing date/timestamp strings.
        time_period: Pandas offset/period alias (e.g. ``"D"``, ``"W"``, ``"M"``,
            ``"Q"``, ``"Y"``).
        value_col: Optional numeric column to aggregate; counts rows if omitted.
        agg_func: Aggregation function (``count``, ``nunique``, ``sum``,
            ``mean``, ``median``, ``min``, or ``max``).
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable time-series payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [date_col], "date")
    if value_col is not None:
        require_columns(frame, [value_col], "value")
    _validate_filters(frame, filters)
    validated_agg = _validate_agg_func(agg_func)
    result = Analyzer(frame).get_time_series(
        date_col=date_col,
        time_period=time_period,
        num_col=value_col,
        agg_func=validated_agg,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def reorder_columns_rows(
    rows: list[dict[str, Any]],
    first_cols: list[str],
) -> RowsResult:
    """Move specified columns to the front while preserving row scalar types.

    Args:
        rows: Input JSON record list.
        first_cols: Non-empty list of distinct existing column names.

    Returns:
        Dictionary with reordered ``"rows"``.

    Raises:
        ValueError: If ``first_cols`` is empty, duplicated, or references
            unknown columns.
    """
    frame = rows_to_frame(rows)
    if not isinstance(first_cols, list) or not first_cols:
        raise ValueError("first_cols must be a non-empty list of column names.")
    if not all(isinstance(col, str) and col.strip() for col in first_cols):
        raise ValueError("first_cols must contain nonblank column name strings.")
    if len(set(first_cols)) != len(first_cols):
        raise ValueError(f"first_cols must be distinct; got {first_cols}.")
    require_columns(frame, first_cols, "reorder")
    ordered_cols = list(BaseData(frame).reorder_columns(*first_cols).columns)
    return {"rows": [{col: row[col] for col in ordered_cols} for row in rows]}


def move_column_rows(
    rows: list[dict[str, Any]],
    col_to_move: str,
    col_target: str,
    position: str = "after",
) -> RowsResult:
    """Move a single column immediately before or after a target column.

    Args:
        rows: Input JSON record list.
        col_to_move: Column name to reposition.
        col_target: Anchor column name.
        position: ``"before"`` or ``"after"``. Defaults to ``"after"``.

    Returns:
        Dictionary with reordered ``"rows"``.

    Raises:
        ValueError: If ``position`` is invalid, columns are identical, or
            either column is missing.
    """
    if position not in {"before", "after"}:
        raise ValueError(f"Invalid position {position!r}. Choose 'before' or 'after'.")
    frame = rows_to_frame(rows)
    require_columns(frame, [col_to_move, col_target], "move")
    if col_to_move == col_target:
        raise ValueError("col_to_move and col_target must be distinct columns.")
    ordered_cols = list(
        BaseData(frame)
        .move_column(
            col_to_move,
            col_target,
            position=cast(Literal["before", "after"], position),
        )
        .columns
    )
    return {"rows": [{col: row[col] for col in ordered_cols} for row in rows]}


def hierarchical_stats_rows(
    rows: list[dict[str, Any]],
    target: str,
    group: str | list[str],
    strategy: str = "median",
    tie_breaker: str = "sorted",
) -> dict[str, Any]:
    """Compute hierarchical group summary statistics for a target column.

    Args:
        rows: Input JSON record list.
        target: Target column to summarize.
        group: One grouping column name or an ordered hierarchy of column names.
        strategy: Statistic to compute (``"median"``, ``"mean"``, or ``"mode"``).
        tie_breaker: Mode tie-breaking rule (``"sorted"`` or ``"first"``).

    Returns:
        Dictionary with ``"stats"`` containing JSON-safe summary entries.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    if strategy not in _FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy {strategy!r}. Choose one of: {sorted(_FILL_STRATEGIES)}."
        )
    if tie_breaker not in _TIE_BREAKERS:
        raise ValueError(
            f"Invalid tie_breaker {tie_breaker!r}. Choose one of: {sorted(_TIE_BREAKERS)}."
        )
    frame = rows_to_frame(rows)
    require_columns(frame, [target], "target")
    group_cols = normalize_group_cols(frame, group, target)
    if strategy in {"median", "mean"}:
        _require_numeric_target(frame, target)
    elif frame[target].isna().all():
        raise ValueError(
            f"Target column {target!r} has no non-null values to compute mode."
        )
    raw_stats = cast(Any, BaseData(frame)).get_hierarchical_stats(
        target,
        strategy=strategy,
        hierarchy_cols=group_cols,
        tie_breaker=tie_breaker,
        output_type=dict,
    )
    if isinstance(raw_stats, pd.DataFrame):
        payload = raw_stats.to_dict(orient="records")
    else:
        payload = raw_stats
    return {"stats": to_json_scalar(payload)}


def fill_missing_from_rows(
    rows: list[dict[str, Any]],
    reference_rows: list[dict[str, Any]],
    target: str,
    group: str | list[str] | None = None,
    match_cols: list[str] | None = None,
    strategy: str = "median",
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: str = "sorted",
) -> FillMissingResult:
    """Fill missing values in ``rows`` using statistics from ``reference_rows``.

    Args:
        rows: Target JSON record list containing missing values.
        reference_rows: Reference JSON record list supplying observed statistics.
        target: Column to impute.
        group: Optional hierarchy grouping column name or ordered list.
        match_cols: Optional exact-match key columns shared by both tables.
        strategy: Imputation statistic (``"median"``, ``"mean"``, or ``"mode"``).
        min_samples: Minimum observed rows required in a reference group.
        fallback_global: Whether to fall back to the reference global statistic.
        tie_breaker: Mode tie-breaking rule (``"sorted"`` or ``"first"``).

    Returns:
        Dictionary with ``"rows"``, ``"filled_count"``, and ``"remaining_nulls"``.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    if strategy not in _FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy {strategy!r}. Choose one of: {sorted(_FILL_STRATEGIES)}."
        )
    if tie_breaker not in _TIE_BREAKERS:
        raise ValueError(
            f"Invalid tie_breaker {tie_breaker!r}. Choose one of: {sorted(_TIE_BREAKERS)}."
        )
    _require_positive_int(min_samples, "min_samples")

    frame = rows_to_frame(rows)
    ref_frame = rows_to_frame(reference_rows)
    require_columns(frame, [target], "target")
    require_columns(ref_frame, [target], "reference target")

    if strategy in {"median", "mean"}:
        if not frame[target].isna().all():
            _require_numeric_target(frame, target)
        _require_numeric_target(ref_frame, target)
    elif ref_frame[target].isna().all():
        raise ValueError(
            f"Reference column {target!r} has no non-null values to compute mode."
        )

    group_cols: list[str] | None = None
    if group is not None:
        group_cols = normalize_group_cols(frame, group, target)
        normalize_group_cols(ref_frame, group, target)

    validated_match_cols: list[str] | None = None
    if match_cols is not None:
        if not isinstance(match_cols, list) or not match_cols:
            raise ValueError("match_cols must be a non-empty list of column names.")
        if not all(isinstance(col, str) and col.strip() for col in match_cols):
            raise ValueError("match_cols must contain nonblank column name strings.")
        require_columns(frame, match_cols, "match")
        require_columns(ref_frame, match_cols, "reference match")
        if target in match_cols:
            raise ValueError(
                f"Target column {target!r} cannot also be used in match_cols."
            )
        validated_match_cols = list(match_cols)

    if not group_cols and not validated_match_cols and not fallback_global:
        raise ValueError(
            "Supply group, match_cols, or fallback_global=True for fill_missing_from."
        )

    filled = cast(Any, BaseData(frame)).fill_missing_from(
        ref_frame,
        target,
        match_cols=validated_match_cols,
        strategy=strategy,
        hierarchy_cols=group_cols,
        min_samples=min_samples,
        fallback_global=fallback_global,
        tie_breaker=tie_breaker,
    )
    output = [row.copy() for row in rows]
    changed = frame[target].isna() & filled[target].notna()
    for i in frame.index[changed]:
        output[int(i)][target] = to_json_scalar(filled.at[i, target])
    return {
        "rows": output,
        "filled_count": int(changed.sum()),
        "remaining_nulls": int(filled[target].isna().sum()),
    }


_PIPELINE_OPS: dict[str, Any] = {
    "rename_dots": rename_dots_rows,
    "rename_by_substring": rename_by_substring_rows,
    "drop_by_substring": drop_by_substring_rows,
    "reorder_columns": reorder_columns_rows,
    "move_column": move_column_rows,
    "fill_missing": fill_missing_rows,
    "find_outliers": find_outliers_rows,
    "extract_keywords": extract_keywords_rows,
    "truncate_text": truncate_text_rows,
    "profile": profile_rows,
    "suggest_rules": suggest_rules_rows,
    "validate": validate_rows,
}


def pipeline_rows(
    rows: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> PipelineResult:
    """Run a sequence of cleaning and validation operations in a single call.

    Each step is a mapping ``{"op": "<name>", "args": {...}}``. Whenever a step
    returns ``"rows"``, those rows feed the next step and are omitted from the
    step summary to keep the response compact.

    Args:
        rows: Input JSON record list.
        steps: Ordered list of 1 to 20 pipeline step mappings.

    Returns:
        Dictionary with final ``"rows"`` and compact per-step ``"steps"``
        summaries.

    Raises:
        ValueError: If ``rows``, ``steps``, any op name, or any step arguments
            are invalid.
    """
    rows_to_frame(rows)
    if not isinstance(steps, list) or not steps:
        raise ValueError(f"Supply 1 to {MAX_PIPELINE_STEPS} pipeline steps.")
    if len(steps) > MAX_PIPELINE_STEPS:
        raise ValueError(
            f"Received {len(steps)} steps; maximum is {MAX_PIPELINE_STEPS}."
        )

    current_rows = [row.copy() for row in rows]
    step_results: list[PipelineStepResult] = []
    allowed_ops = sorted(_PIPELINE_OPS)

    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(
                f"Step {idx} must be a JSON object with 'op' and optional 'args'."
            )
        op_name = step.get("op")
        if not isinstance(op_name, str) or op_name not in _PIPELINE_OPS:
            raise ValueError(
                f"Step {idx} has unsupported op {op_name!r}. Choose one of: {allowed_ops}."
            )
        op_args = step.get("args", {})
        if not isinstance(op_args, dict):
            raise ValueError(f"Step {idx} ({op_name}): 'args' must be a JSON object.")
        if "rows" in op_args:
            raise ValueError(
                f"Step {idx} ({op_name}): do not pass 'rows' inside step args."
            )
        try:
            output = _PIPELINE_OPS[op_name](current_rows, **op_args)
        except TypeError as exc:
            raise ValueError(f"Step {idx} ({op_name}): {exc}") from exc

        if isinstance(output, dict) and "rows" in output:
            current_rows = output["rows"]
            summary = {k: v for k, v in output.items() if k != "rows"}
        else:
            summary = dict(output)
        step_results.append({"step": idx, "op": op_name, "result": summary})

    return {"rows": current_rows, "steps": step_results}
