"""Shared limits, literal aliases, derived option sets, and result TypedDicts."""

from __future__ import annotations

from typing import Any, Literal, NotRequired, get_args

try:
    from typing_extensions import TypedDict
except ImportError:  # pragma: no cover - fallback when typing_extensions is absent
    from typing import TypedDict

__all__ = [
    "ALLOWED_AGG_FUNCS",
    "AggFunc",
    "AnalyticsResult",
    "CategorizeResult",
    "DropColumnsResult",
    "ExtractKeywordsResult",
    "FILL_STRATEGIES",
    "FillMissingResult",
    "FillStrategy",
    "MAX_COLUMNS",
    "MAX_GROUP_COLUMNS",
    "MAX_PIPELINE_STEPS",
    "MAX_ROWS",
    "MOVE_POSITIONS",
    "ModeTieBreaker",
    "MovePosition",
    "OUTLIER_ACTIONS",
    "OutlierAction",
    "OutliersResult",
    "PipelineResult",
    "PipelineStepResult",
    "RenameResult",
    "RowsResult",
    "SuggestRulesResult",
    "TIE_BREAKERS",
    "VALIDATION_SCHEMA_GUIDE",
    "ValidateResult",
    "ValidationCheckDict",
    "ValidationViolationDict",
]

MAX_ROWS = 500
MAX_COLUMNS = 50
MAX_GROUP_COLUMNS = 10
MAX_PIPELINE_STEPS = 20

FillStrategy = Literal["median", "mean", "mode"]
ModeTieBreaker = Literal["sorted", "first"]
OutlierAction = Literal["flag", "mask", "drop"]
MovePosition = Literal["before", "after"]
AggFunc = Literal["count", "nunique", "sum", "mean", "median", "min", "max"]

FILL_STRATEGIES: frozenset[str] = frozenset(get_args(FillStrategy))
TIE_BREAKERS: frozenset[str] = frozenset(get_args(ModeTieBreaker))
OUTLIER_ACTIONS: frozenset[str] = frozenset(get_args(OutlierAction))
MOVE_POSITIONS: frozenset[str] = frozenset(get_args(MovePosition))
ALLOWED_AGG_FUNCS: frozenset[str] = frozenset(get_args(AggFunc))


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


class CategorizeResult(TypedDict):
    """Result payload for reference-lexicon categorization."""

    rows: list[dict[str, Any]]
    target_col: str
    categorized_count: int
    default_count: int


class RowsResult(TypedDict):
    """Result payload containing transformed table rows."""

    rows: list[dict[str, Any]]


class AnalyticsResult(TypedDict):
    """Result payload returned by analytics operations."""

    data: Any
    title: NotRequired[str]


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
- For composite multi-column uniqueness, pass `composite_unique` to `bynat_validate`, e.g. `[["customer_id", "day"]]` or `[{"columns": ["customer_id", "day"], "missing_policy": "fail"}]`.
"""
