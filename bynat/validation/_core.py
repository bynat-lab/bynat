"""Private implementation of the declarative validation entry point.

This module owns substantive input/rule validation, the preflight that rejects
deferred rule families before evaluation, and evaluation for the currently
implemented rule families. The public ``bynat.validation.validate`` facade
delegates here and stays a stable public contract.
"""

from collections.abc import Iterable

import pandas as pd

from ._internal import missing_value_positions, resolve_column_positions
from .results import CheckResult, ValidationReport, Violation
from .rules import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Rule,
    Unique,
)

__all__ = ["validate"]

_RULE_TYPES: tuple[type[Rule], ...] = (
    RequiredColumns,
    NotNull,
    Unique,
    NumericRange,
    AllowedValues,
)

_UNSUPPORTED_RULE_TYPES: tuple[type[Rule], ...] = (
    Unique,
    NumericRange,
    AllowedValues,
)


def validate(df: pd.DataFrame, rules: Iterable[Rule]) -> ValidationReport:
    """Validate a DataFrame against a collection of declarative rules.

    Top-level inputs and rule configurations are validated first, then every
    rule is evaluated in declared order. Each rule produces exactly one
    :class:`~bynat.validation.CheckResult`; data-dependent failures do not stop
    later rules. Malformed inputs raise instead of producing a report.

    Args:
        df: The DataFrame to validate; it is never modified.
        rules: A non-empty iterable of rule objects.

    Returns:
        A :class:`~bynat.validation.ValidationReport` with one check per rule.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame or an element is not one
            of the known rule objects.
        ValueError: If ``rules`` is empty.
        NotImplementedError: If any rule is ``Unique``, ``NumericRange``, or
            ``AllowedValues``, whose evaluation is deferred.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"df must be a pandas.DataFrame, got {type(df).__name__}")
    if isinstance(rules, (str, bytes)):
        raise TypeError("rules must be an iterable of rule objects, not a string")
    if isinstance(rules, _RULE_TYPES):
        raise TypeError("rules must be an iterable of rule objects, not a single rule")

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

    for index, rule in enumerate(rule_tuple):
        if isinstance(rule, _UNSUPPORTED_RULE_TYPES):
            raise NotImplementedError(
                f"Rule evaluation for {type(rule).__name__} at rules[{index}] "
                "is not implemented yet; this build evaluates RequiredColumns "
                "and NotNull only."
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
        target and, for missing values, by row position.
    """
    if isinstance(rule, RequiredColumns):
        violations = _missing_column_violations(rule.columns, df)
    elif isinstance(rule, NotNull):
        violations = _missing_value_violations(rule.columns, df)
    else:
        raise NotImplementedError(
            f"Rule evaluation for {type(rule).__name__} is not implemented yet; "
            "this build evaluates RequiredColumns and NotNull only."
        )
    return CheckResult(
        rule_index,
        type(rule).__name__,
        rule.columns,
        not violations,
        violations,
    )


def _missing_column_violations(
    columns: tuple[str, ...], df: pd.DataFrame
) -> tuple[Violation, ...]:
    """Build one missing/ambiguous violation per unresolvable target.

    Args:
        columns: Target column labels in configured order.
        df: The DataFrame to check.

    Returns:
        Violations for absent or duplicated labels; present labels produce no
        violation because column presence is independent of values.
    """
    violations: list[Violation] = []
    for column in columns:
        positions = resolve_column_positions(df, column)
        if positions is None:
            violations.append(Violation("missing_column", (column,), ()))
        elif len(positions) > 1:
            violations.append(Violation("ambiguous_column", (column,), ()))
    return tuple(violations)


def _missing_value_violations(
    columns: tuple[str, ...], df: pd.DataFrame
) -> tuple[Violation, ...]:
    """Build one missing-value violation per target containing nulls.

    Args:
        columns: Target column labels in configured order.
        df: The DataFrame to check.

    Returns:
        Findings in configured target order: for each target in order, a
        ``missing_column`` or ``ambiguous_column`` violation when the label is
        absent or duplicated, otherwise a ``missing_value`` violation listing
        its zero-based row positions when the column contains nulls. Row
        positions are in ascending positional order within each target.
    """
    violations: list[Violation] = []
    for column in columns:
        positions = resolve_column_positions(df, column)
        if positions is None:
            violations.append(Violation("missing_column", (column,), ()))
        elif len(positions) > 1:
            violations.append(Violation("ambiguous_column", (column,), ()))
        else:
            row_positions = missing_value_positions(df.iloc[:, positions[0]])
            if row_positions:
                violations.append(Violation("missing_value", (column,), row_positions))
    return tuple(violations)
