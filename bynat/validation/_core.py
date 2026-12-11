"""Private implementation of the declarative validation entry point.

This module owns private input/rule preflight, dispatch to the rule-specific
evaluators, and evaluation for the public ``bynat.validation.validate`` facade.
The public facade remains the stable contract; this module is internal and is
not re-exported.
"""

from collections.abc import Iterable, Mapping
from numbers import Real
from typing import Any, cast

import numpy as np
import pandas as pd
from pandas.api.extensions import ExtensionDtype

from ._internal import missing_value_positions, resolve_column_positions
from ._schema import compile_schema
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


def validate(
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
        ``out_of_range``. Reasons with row positions list them in ascending
        order; column-resolution and ``incompatible_dtype`` findings carry no
        positions. ``NumericRange`` reports ``columns=(rule.column,)`` because
        it owns a single column. ``AllowedValues`` findings are ordered
        ``missing_value``, ``incompatible_value``, then ``not_allowed`` and it
        reports ``columns=(rule.column,)`` because it owns a single column.
    """
    if isinstance(rule, RequiredColumns):
        violations = _missing_column_violations(rule.columns, df)
        result_columns = rule.columns
    elif isinstance(rule, NotNull):
        violations = _missing_value_violations(rule.columns, df)
        result_columns = rule.columns
    elif isinstance(rule, Unique):
        violations = _unique_violations(rule, df)
        result_columns = rule.columns
    elif isinstance(rule, NumericRange):
        violations = _numeric_range_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, AllowedValues):
        violations = _allowed_values_violations(rule, df)
        result_columns = (rule.column,)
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


def _unique_violations(rule: Unique, df: pd.DataFrame) -> tuple[Violation, ...]:
    """Build uniqueness violations for one configured key.

    Args:
        rule: The uniqueness rule whose columns form the key.
        df: The DataFrame to check against; it is never modified.

    Returns:
        One ``missing_column`` or ``ambiguous_column`` violation per unresolved
        target in configured order, with no value findings when any target
        cannot be resolved exactly once. Otherwise, when ``missing_policy`` is
        ``"fail"``, one ``missing_value`` violation covering the key columns
        and the sorted union of rows with a missing component. Rows with any
        missing component are excluded from duplicate detection under either
        policy. ``incompatible_value`` findings then cover rows whose key
        contains an unhashable value (lists, dicts, and similar), followed by
        one ``duplicate_value`` finding whose positions are the later
        occurrences of keys whose first complete occurrence is hashable; the
        first occurrence is the reference and is never reported. All row
        positions are zero-based positions, never DataFrame index labels, and
        are ascending within each finding.
    """
    positions: dict[str, int] = {}
    violations: list[Violation] = []
    for column in rule.columns:
        matches = resolve_column_positions(df, column)
        if matches is None:
            violations.append(Violation("missing_column", (column,), ()))
        elif len(matches) > 1:
            violations.append(Violation("ambiguous_column", (column,), ()))
        else:
            positions[column] = matches[0]
    if violations:
        return tuple(violations)

    missing_rows = [False] * len(df)
    for position in positions.values():
        for row_position in missing_value_positions(df.iloc[:, position]):
            missing_rows[row_position] = True

    missing_positions = tuple(
        row_position for row_position, missing in enumerate(missing_rows) if missing
    )
    if rule.missing_policy == "fail" and missing_positions:
        violations.append(Violation("missing_value", rule.columns, missing_positions))

    values = df.iloc[:, list(positions.values())].to_numpy(dtype=object)
    seen: dict[tuple[object, ...], int] = {}
    duplicates: list[int] = []
    incompatible: list[int] = []
    for row_position, row in enumerate(values):
        if missing_rows[row_position]:
            continue
        key = tuple(row)
        try:
            hash(key)
        except TypeError:
            incompatible.append(row_position)
            continue
        if key in seen:
            duplicates.append(row_position)
        else:
            seen[key] = row_position

    if incompatible:
        violations.append(
            Violation(
                "incompatible_value",
                rule.columns,
                tuple(incompatible),
                "unhashable value in key column(s)",
            )
        )
    if duplicates:
        violations.append(Violation("duplicate_value", rule.columns, tuple(duplicates)))
    return tuple(violations)


def _is_supported_numeric_dtype(
    dtype: ExtensionDtype | np.dtype,
) -> bool:
    """Return whether a dtype supports exact numeric range comparisons.

    Args:
        dtype: A pandas or NumPy dtype.

    Returns:
        ``True`` for real integer or floating dtypes, including nullable
        integer/float extensions; ``False`` for boolean, complex, and all other
        dtypes such as text/object and datetime.
    """
    if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
        return False
    return pd.api.types.is_integer_dtype(dtype) or pd.api.types.is_float_dtype(dtype)


def _is_out_of_range(value: Real, rule: NumericRange) -> bool:
    """Return whether a non-missing value violates the configured bounds.

    Args:
        value: A non-missing numeric value, compared without casting.
        rule: The numeric-range rule whose bounds and inclusivity flags apply.

    Returns:
        ``True`` when the value is outside the range under the configured
        inclusive/exclusive flags; unset bounds are ignored. A value is
        reported at most once even if both bounds fail (possible when equal
        bounds are exclusive).
    """
    minimum = cast(Real, rule.minimum) if rule.minimum is not None else None
    maximum = cast(Real, rule.maximum) if rule.maximum is not None else None
    if minimum is not None:
        if rule.inclusive_minimum:
            if value < minimum:
                return True
        elif value <= minimum:
            return True
    if maximum is not None:
        if rule.inclusive_maximum:
            if value > maximum:
                return True
        elif value >= maximum:
            return True
    return False


def _numeric_range_violations(
    rule: NumericRange, df: pd.DataFrame
) -> tuple[Violation, ...]:
    """Build range violations for one configured numeric column.

    Args:
        rule: The numeric-range rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.

    Returns:
        One ``missing_column`` or ``ambiguous_column`` violation when the
        target cannot be resolved exactly once, with no value findings.
        Otherwise an empty frame passes vacuously before dtype inspection. A
        non-numeric dtype (boolean, complex, or text/object) produces one
        ``incompatible_dtype`` violation with no row positions. For supported
        numeric dtypes, missing rows are excluded from comparison; under
        ``"fail"`` they also produce one ``missing_value`` violation with
        sorted positions, and one ``out_of_range`` violation lists every
        non-missing violating position in ascending zero-based order. When
        both findings occur, ``missing_value`` precedes ``out_of_range``.
    """
    column = rule.column
    positions = resolve_column_positions(df, column)
    if positions is None:
        return (Violation("missing_column", (column,), ()),)
    if len(positions) > 1:
        return (Violation("ambiguous_column", (column,), ()),)
    if len(df) == 0:
        return ()
    series = df.iloc[:, positions[0]]
    if not _is_supported_numeric_dtype(series.dtype):
        return (
            Violation(
                "incompatible_dtype",
                (column,),
                (),
                "dtype is not a supported numeric dtype",
            ),
        )
    values = series.to_numpy(dtype=object)
    missing = missing_value_positions(series)
    missing_set = set(missing)
    out_of_range = [
        row_position
        for row_position, value in enumerate(values)
        if row_position not in missing_set and _is_out_of_range(cast(Real, value), rule)
    ]
    violations: list[Violation] = []
    if rule.missing_policy == "fail" and missing:
        violations.append(Violation("missing_value", (column,), missing))
    if out_of_range:
        violations.append(Violation("out_of_range", (column,), tuple(out_of_range)))
    return tuple(violations)


def _allowed_values_violations(
    rule: AllowedValues, df: pd.DataFrame
) -> tuple[Violation, ...]:
    """Build allowed-value violations for one configured column.

    Args:
        rule: The allowed-values rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.

    Returns:
        One ``missing_column`` or ``ambiguous_column`` violation when the
        target cannot be resolved exactly once, with no value findings.
        Otherwise an empty frame passes vacuously. Missing rows are excluded
        from membership checks and, under ``"fail"``, are reported as one
        ``missing_value`` violation with sorted zero-based positions; a
        configured ``None`` candidate does not change that. For non-missing
        rows, membership is evaluated in candidate order with normal Python
        equality and no coercion: a row that equals an allowed candidate is
        valid, a row that compares cleanly false to every candidate is
        ``not_allowed``, and a row whose comparison raises or returns a
        non-scalar/non-boolean result is ``incompatible_value`` unless a later
        candidate produces a valid match. Findings are ordered
        ``missing_value``, ``incompatible_value``, then ``not_allowed``, one
        aggregated finding per category with ascending zero-based positions.
        Details never contain raw cell values.
    """
    column = rule.column
    positions = resolve_column_positions(df, column)
    if positions is None:
        return (Violation("missing_column", (column,), ()),)
    if len(positions) > 1:
        return (Violation("ambiguous_column", (column,), ()),)
    if len(df) == 0:
        return ()

    series = df.iloc[:, positions[0]]
    missing = missing_value_positions(series)
    missing_set = set(missing)
    values = series.to_numpy(dtype=object)

    incompatible: list[int] = []
    not_allowed: list[int] = []
    for row_position, value in enumerate(values):
        if row_position in missing_set:
            continue
        matched = False
        has_incomparable_comparison = False
        for candidate in rule.allowed_values:
            try:
                result = value == candidate
            except Exception:
                has_incomparable_comparison = True
                continue
            if isinstance(result, np.bool_):
                result = bool(result)
            elif not isinstance(result, bool):
                has_incomparable_comparison = True
                continue
            if result:
                matched = True
                break
        if matched:
            continue
        if has_incomparable_comparison:
            incompatible.append(row_position)
        else:
            not_allowed.append(row_position)

    violations: list[Violation] = []
    if rule.missing_policy == "fail" and missing:
        violations.append(Violation("missing_value", (column,), missing))
    if incompatible:
        violations.append(
            Violation(
                "incompatible_value",
                (column,),
                tuple(incompatible),
                "value could not be compared with any allowed candidate",
            )
        )
    if not_allowed:
        violations.append(Violation("not_allowed", (column,), tuple(not_allowed)))
    return tuple(violations)
