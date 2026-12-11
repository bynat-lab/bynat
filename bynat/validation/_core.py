"""Private implementation of the declarative validation entry point.

This module owns input/rule preflight and dispatch to the rule-specific
evaluators in :mod:`bynat.validation._evaluators`. The public facade remains
the stable contract; this module is internal and is not re-exported.
"""

from collections.abc import Iterable, Mapping
from typing import Any, cast

import pandas as pd

from ._evaluators import (
    allowed_values_violations,
    custom_violations,
    dtype_violations,
    matches_violations,
    missing_column_violations,
    missing_value_violations,
    numeric_range_violations,
    unique_violations,
)
from ._schema import compile_schema
from .results import CheckResult, ValidationReport
from .rules import (
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Rule,
    Unique,
)

__all__ = ["run_validation"]

_RULE_TYPES: tuple[type[Rule], ...] = (
    RequiredColumns,
    NotNull,
    Unique,
    NumericRange,
    AllowedValues,
    Matches,
    DType,
    Custom,
)


def run_validation(
    df: pd.DataFrame, rules: Iterable[Rule] | Mapping[str, Any]
) -> ValidationReport:
    """Validate a DataFrame against a collection of declarative rules.

    Top-level inputs and rule configurations are validated first, then every
    rule is evaluated in declared order. Each rule produces exactly one
    :class:`~bynat.validation.CheckResult`; data-dependent failures do not stop
    later rules. Malformed inputs raise instead of producing a report.

    Args:
        df: The DataFrame to validate; it is never modified.
        rules: A non-empty iterable of rule objects, or a non-empty
                column-first schema mapping. A schema maps column names to a
                rule key, a mapping of rule keys to arguments, or a list mixing
                those forms; composite ``Unique`` keys are not expressible in
                the shorthand and must use the class directly.

    Returns:
        A :class:`~bynat.validation.ValidationReport` with one check per rule.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, if ``rules`` is a string
            or bytes, a single rule object, or otherwise not iterable, or if any
            element is not a rule object. Schema arguments with unsupported
            types also raise ``TypeError``.
        ValueError: If ``rules`` or a schema column is empty, or a schema rule
            key is unknown or its arguments are invalid.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"df must be a pandas.DataFrame, got {type(df).__name__}")
    if isinstance(rules, Mapping):
        rule_tuple = tuple(compile_schema(cast("Mapping[str, Any]", rules)))
    else:
        if isinstance(rules, (str, bytes)):
            raise TypeError("rules must be an iterable of rule objects, not a string")
        if isinstance(rules, _RULE_TYPES):
            raise TypeError(
                "rules must be an iterable of rule objects, not a single rule"
            )

        try:
            rule_tuple = tuple(rules)
        except TypeError as exc:
            raise TypeError("rules must be an iterable of rule objects") from exc

        if not rule_tuple:
            raise ValueError("rules must contain at least one rule")

        for index, rule in enumerate(rule_tuple):
            if not isinstance(rule, _RULE_TYPES):
                raise TypeError(
                    f"rules[{index}] must be a rule object, got {type(rule).__name__}"
                )

    checks = tuple(
        _evaluate_rule(rule_index, rule, df)
        for rule_index, rule in enumerate(rule_tuple)
    )
    return ValidationReport(checks)


def _evaluate_rule(rule_index: int, rule: Rule, df: pd.DataFrame) -> CheckResult:
    """Evaluate one rule and build its check result.

    Args:
        rule_index: Zero-based position of the rule in the validated collection.
        rule: The configured rule to evaluate.
        df: The DataFrame to check against; it is never modified.

    Returns:
        A :class:`~bynat.validation.CheckResult` with violations ordered by
        target and, for missing values, by row position. ``Unique`` findings
        are ordered ``missing_value``, ``incompatible_value``, then
        ``duplicate_value``; ``NumericRange`` findings are ordered
        ``missing_value`` (when ``missing_policy="fail"``) then
        ``out_of_range``; ``Matches`` findings are ordered ``missing_value``,
        ``incompatible_value``, then ``pattern_mismatch``. ``Custom`` findings
        are ordered ``missing_value`` (when ``missing_policy="fail"``), then at
        most one ``custom_error`` or one custom-reason finding. Reasons with
        row positions list them in ascending order; column-resolution,
        ``incompatible_dtype``, and ``wrong_dtype`` findings carry no positions.
        ``NumericRange`` and ``AllowedValues`` report ``columns=(rule.column,)``
        because they own a single column. ``AllowedValues`` findings are ordered
        ``missing_value``, ``incompatible_value``, then ``not_allowed``.
    """
    if isinstance(rule, RequiredColumns):
        violations = missing_column_violations(rule.columns, df)
        result_columns = rule.columns
    elif isinstance(rule, NotNull):
        violations = missing_value_violations(rule.columns, df)
        result_columns = rule.columns
    elif isinstance(rule, Unique):
        violations = unique_violations(rule, df)
        result_columns = rule.columns
    elif isinstance(rule, NumericRange):
        violations = numeric_range_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, AllowedValues):
        violations = allowed_values_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, Matches):
        violations = matches_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, DType):
        violations = dtype_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, Custom):
        violations = custom_violations(rule, df)
        result_columns = rule.columns
    else:
        # Defensive: the rule-type preflight accepts only _RULE_TYPES.
        raise NotImplementedError(
            f"Rule evaluation for {type(rule).__name__} is not implemented."
        )
    return CheckResult(
        rule_index,
        type(rule).__name__,
        result_columns,
        not violations,
        violations,
    )
