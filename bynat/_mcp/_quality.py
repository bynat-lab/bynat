"""Profiling, rule-suggestion, and validation operations for MCP."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from bynat.profiling import profile
from bynat.validation import (
    AllowedValues,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Rule,
    Schema,
    Unique,
    suggest_rules,
    validate,
)

from ._internal import require_positive_int, rows_to_frame, to_json_scalar
from ._types import SuggestRulesResult, ValidateResult

__all__ = ["profile_rows", "suggest_rules_rows", "validate_rows"]


def profile_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Profile 1 to 500 flat JSON records for missing values, types, and duplicates.

    Args:
        rows: Input JSON record list.

    Returns:
        JSON-serializable profiling report dictionary.
    """
    frame = rows_to_frame(rows)
    return cast(dict[str, Any], to_json_scalar(profile(frame).to_dict()))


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


def _build_single_rule(column: Any, key: str, args: Any) -> Rule:
    """Compile one JSON schema rule entry into a public validation rule object.

    Args:
        column: Column name associated with the rule.
        key: Rule key name.
        args: Rule arguments or ``None``.

    Returns:
        Instantiated public validation :class:`~bynat.validation.Rule`.

    Raises:
        ValueError: If the rule key is unknown or its arguments are invalid.
    """
    if key == "required":
        if args is None or args is True:
            return RequiredColumns(column)
        raise ValueError(f"Column {column!r}: 'required' expects null or true.")
    if key == "not_null":
        if args is None or args is True:
            return NotNull(column)
        raise ValueError(f"Column {column!r}: 'not_null' expects null or true.")
    if key == "unique":
        if args is None or args is True:
            return Unique(column)
        if isinstance(args, Mapping):
            return Unique(column, **dict(args))
        raise ValueError(
            f"Column {column!r}: 'unique' expects null, true, or an options object."
        )
    if key == "range":
        if isinstance(args, Mapping):
            return NumericRange(column, **dict(args))
        if isinstance(args, tuple) and len(args) == 2:
            return NumericRange(column, minimum=args[0], maximum=args[1])
        raise ValueError(
            f"Column {column!r}: 'range' expects [min, max] or an options object."
        )
    if key == "allowed":
        if isinstance(args, Mapping):
            if "values" not in args:
                raise ValueError(f"Column {column!r}: 'allowed' requires 'values'.")
            options = {k: v for k, v in args.items() if k != "values"}
            return AllowedValues(column, args["values"], **options)
        if isinstance(args, (list, tuple, set, frozenset)):
            return AllowedValues(column, args)
        raise ValueError(
            f"Column {column!r}: 'allowed' expects a list or an options object."
        )
    if key == "matches":
        if isinstance(args, str):
            return Matches(column, args)
        if isinstance(args, Mapping):
            options = dict(args)
            pattern = options.pop("pattern", None)
            if pattern is None:
                raise ValueError(f"Column {column!r}: 'matches' requires 'pattern'.")
            return Matches(column, pattern, **options)
        raise ValueError(
            f"Column {column!r}: 'matches' expects a regex string or an options object."
        )
    if key == "dtype":
        if isinstance(args, str):
            return DType(column, cast(Any, args))
        if isinstance(args, Mapping):
            options = dict(args)
            kind = options.pop("kind", None)
            if kind is None:
                raise ValueError(f"Column {column!r}: 'dtype' requires 'kind'.")
            return DType(column, cast(Any, kind), **options)
        raise ValueError(
            f"Column {column!r}: 'dtype' expects a dtype string or an options object."
        )
    raise ValueError(f"Unknown rule {key!r} for column {column!r}.")


def _compile_schema_to_rules(schema: Mapping[str, Any]) -> list[Rule]:
    """Compile a normalized JSON schema mapping into public validation rules.

    Args:
        schema: Normalized column-first validation schema mapping.

    Returns:
        Ordered list of public validation rule instances.

    Raises:
        ValueError: If any column specification or rule is invalid.
    """
    rules: list[Rule] = []
    for column, spec in schema.items():
        if isinstance(spec, str):
            rules.append(_build_single_rule(column, spec, None))
        elif isinstance(spec, Mapping):
            if not spec:
                raise ValueError(f"Column {column!r} has no rules.")
            for key, args in spec.items():
                rules.append(_build_single_rule(column, key, args))
        elif isinstance(spec, list):
            if not spec:
                raise ValueError(f"Column {column!r} has no rules.")
            for item in spec:
                if isinstance(item, str):
                    rules.append(_build_single_rule(column, item, None))
                elif isinstance(item, Mapping):
                    if not item:
                        raise ValueError(f"Column {column!r} has no rules.")
                    for key, args in item.items():
                        rules.append(_build_single_rule(column, key, args))
                else:
                    raise ValueError(
                        f"Column {column!r}: invalid rule item {item!r}."
                    )
        else:
            raise ValueError(f"Column {column!r}: invalid rule specification {spec!r}.")
    return rules


def _compile_composite_unique(
    composite_unique: list[list[str] | dict[str, Any]],
) -> list[Unique]:
    """Validate and compile composite uniqueness specifications into rules.

    Args:
        composite_unique: Non-empty list of column lists or option mappings.

    Returns:
        List of :class:`~bynat.validation.Unique` rule instances.

    Raises:
        ValueError: If any entry is malformed, has fewer than 2 distinct
            nonblank columns, or specifies an invalid ``missing_policy``.
    """
    if not isinstance(composite_unique, list) or not composite_unique:
        raise ValueError("composite_unique must be a non-empty list.")
    rules: list[Unique] = []
    for idx, entry in enumerate(composite_unique):
        policy: str = "ignore"
        if isinstance(entry, list):
            cols = entry
        elif isinstance(entry, dict):
            allowed_keys = {"columns", "missing_policy"}
            extra_keys = set(entry.keys()) - allowed_keys
            if extra_keys:
                raise ValueError(
                    f"composite_unique[{idx}] has unexpected keys: {sorted(extra_keys)}."
                )
            if "columns" not in entry or not isinstance(entry["columns"], list):
                raise ValueError(
                    f"composite_unique[{idx}] must include a 'columns' list."
                )
            cols = entry["columns"]
            policy = entry.get("missing_policy", "ignore")
            if policy not in {"ignore", "fail"}:
                raise ValueError(
                    f"composite_unique[{idx}] has invalid missing_policy {policy!r}. "
                    "Choose 'ignore' or 'fail'."
                )
        else:
            raise ValueError(
                f"composite_unique[{idx}] must be a list of column names or an object "
                "with 'columns' and optional 'missing_policy'."
            )
        if not all(isinstance(col, str) and col.strip() for col in cols):
            raise ValueError(
                f"composite_unique[{idx}] columns must be nonblank strings."
            )
        if len(cols) < 2 or len(set(cols)) != len(cols):
            raise ValueError(
                f"composite_unique[{idx}] requires at least 2 distinct columns; got {cols}."
            )
        rules.append(Unique(cols, missing_policy=cast(Any, policy)))
    return rules


def validate_rows(
    rows: list[dict[str, Any]],
    schema: dict[str, Any] | None = None,
    max_examples: int = 3,
    composite_unique: list[list[str] | dict[str, Any]] | None = None,
) -> ValidateResult:
    """Validate JSON records against a declarative schema and/or composite keys.

    Args:
        rows: Input JSON record list.
        schema: Column-first mapping of column names to rule specifications.
            Required when ``composite_unique`` is omitted.
        max_examples: Maximum number of example values per violation.
        composite_unique: Optional list of multi-column uniqueness specs, each
            either a list of >= 2 column names or
            ``{"columns": [...], "missing_policy": "ignore" | "fail"}``.

    Returns:
        Dictionary containing ``"passed"``, ``"summary"``, and ``"checks"``.

    Raises:
        ValueError: If ``rows``, ``schema``, ``composite_unique``, or
            ``max_examples`` is invalid.
    """
    require_positive_int(max_examples, "max_examples")
    if composite_unique is None:
        if not isinstance(schema, Mapping) or not schema:
            raise ValueError(
                "schema must be a non-empty JSON object mapping columns to rules."
            )
        normalized_schema = _normalize_schema_for_validation(schema)
        frame = rows_to_frame(rows)
        report = validate(
            frame, cast(Schema, normalized_schema), max_examples=max_examples
        )
    else:
        unique_rules = _compile_composite_unique(composite_unique)
        all_rules: list[Rule] = []
        if schema is not None:
            if not isinstance(schema, Mapping):
                raise ValueError(
                    "schema must be a JSON object mapping columns to rules."
                )
            if schema:
                normalized_schema = _normalize_schema_for_validation(schema)
                all_rules.extend(_compile_schema_to_rules(normalized_schema))
        all_rules.extend(unique_rules)
        frame = rows_to_frame(rows)
        report = validate(frame, all_rules, max_examples=max_examples)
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
