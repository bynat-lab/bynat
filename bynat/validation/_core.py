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
    Custom,
    DType,
    DTypeKind,
    Matches,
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
    Matches,
    DType,
    Custom,
)

_MAX_EXAMPLES = 3
_EXAMPLE_CHARS = 40

def _one_line(text: str) -> str:
    """Collapse whitespace so a detail stays a single line.

    Args:
        text: The text to normalize.

    Returns:
        The text with whitespace collapsed to single spaces.
    """
    return " ".join(text.split())


def _truncate_example(text: str) -> str:
    """Truncate one repr'd example to the configured character limit.

    Args:
        text: The repr'd example to truncate.

    Returns:
        The input when it fits, otherwise its first 40 characters.
    """
    return text if len(text) <= _EXAMPLE_CHARS else text[:_EXAMPLE_CHARS]


def _example(value: object) -> str:
    """Return a repr'd, truncated example value.

    Args:
        value: The raw cell value.

    Returns:
        The repr of a NumPy-scalar-cleaned value, truncated to 40 characters.
    """
    if isinstance(value, np.generic):
        value = value.item()
    return _truncate_example(repr(value))


def _columns_label(columns: tuple[str, ...] | list[str]) -> str:
    """Return a stable column label for detail text."""
    if len(columns) == 1:
        return repr(columns[0])
    return repr(list(columns))


def _examples(
    df: pd.DataFrame,
    column_positions: tuple[int, ...] | list[int],
    row_positions: tuple[int, ...] | list[int],
    limit: int = _MAX_EXAMPLES,
) -> list[str]:
    """Return up to three example values in ascending row order.

    Args:
        df: The frame being validated; it is never modified.
        column_positions: Zero-based positions of the columns to sample.
        row_positions: Zero-based row positions to sample.
        limit: Maximum number of examples.

    Returns:
        Repr'd, truncated values. Single-column targets yield scalar
        representations; multi-column targets yield tuple representations.
    """
    positions = list(row_positions)[:limit]
    if len(column_positions) == 1:
        column_position = column_positions[0]
        return [
            _example(df.iloc[row_position, column_position])
            for row_position in positions
        ]
    return [
        _example(
            tuple(
                df.iloc[row_position, column_position]
                for column_position in column_positions
            )
        )
        for row_position in positions
    ]


def _with_examples(message: str, examples: list[str]) -> str:
    """Append an ``(e.g. ...)`` clause when examples exist.

    Args:
        message: The base detail message.
        examples: Up to three repr'd example values.

    Returns:
        The message with an examples clause, or the message unchanged.
    """
    if not examples:
        return message
    return f"{message} (e.g. {', '.join(examples)})"


def _missing_detail(
    columns: tuple[str, ...] | list[str],
    row_positions: tuple[int, ...] | list[int],
) -> str:
    """Describe a missing-value violation in one line.

    Args:
        columns: Target column label or labels.
        row_positions: Zero-based row positions with missing values.

    Returns:
        A single-line count and column description.
    """
    count = len(row_positions)
    if len(columns) == 1:
        noun = "value" if count == 1 else "values"
        return _one_line(f"{count} missing {noun} in {repr(columns[0])}")
    noun = "row" if count == 1 else "rows"
    return _one_line(
        f"{count} {noun} with missing values in {repr(list(columns))}"
    )


def _duplicate_detail(
    columns: tuple[str, ...] | list[str],
    row_positions: tuple[int, ...] | list[int],
    df: pd.DataFrame,
    positions_by_column: dict[str, int],
) -> str:
    """Describe a duplicate-value violation with example key values.

    Args:
        columns: Target column label or labels.
        row_positions: Zero-based row positions of later duplicate occurrences.
        df: The frame being validated; it is never modified.
        positions_by_column: Zero-based column positions keyed by column name.

    Returns:
        A single-line count, column description, and up to three example keys.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    key_positions = tuple(positions_by_column[column] for column in columns)
    message = (
        f"{count} duplicate {noun} in {_columns_label(columns)}"
    )
    return _one_line(
        _with_examples(message, _examples(df, key_positions, row_positions))
    )


def _out_of_range_detail(
    rule: NumericRange,
    df: pd.DataFrame,
    column_position: int,
    row_positions: tuple[int, ...],
) -> str:
    """Describe range violations with example values and the failing bound.

    Args:
        rule: The numeric-range rule whose bounds are reported.
        df: The frame being validated; it is never modified.
        column_position: Zero-based position of the offending column.
        row_positions: Zero-based row positions of the violations.

    Returns:
        A single-line message with the count, the failing bound, and up to
        three example values.
    """

    def side(value: object) -> str:
        """Classify one non-missing value against the configured bounds.

        Args:
            value: A non-missing numeric value.

        Returns:
            "below", "above", or "outside" depending on the failing bound.
        """
        numeric_value = cast(Real, value)
        minimum = cast(Real | None, rule.minimum)
        maximum = cast(Real | None, rule.maximum)
        if minimum is not None:
            if numeric_value < minimum or (
                not rule.inclusive_minimum and numeric_value == minimum
            ):
                return "below"
        if maximum is not None:
            if numeric_value > maximum or (
                not rule.inclusive_maximum and numeric_value == maximum
            ):
                return "above"
        return "outside"

    values = [df.iloc[row_position, column_position] for row_position in row_positions]
    sides = {side(value) for value in values}
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    if sides == {"below"}:
        message = f"{count} {noun} in {rule.column!r} below minimum {rule.minimum}"
    elif sides == {"above"}:
        message = f"{count} {noun} in {rule.column!r} above maximum {rule.maximum}"
    elif sides == {"below", "above"}:
        message = (
            f"{count} {noun} in {rule.column!r} outside "
            f"[{rule.minimum}, {rule.maximum}]"
        )
    else:
        message = f"{count} {noun} in {rule.column!r} outside the configured range"
    return _one_line(_with_examples(message, _examples(df, (column_position,), row_positions)))


def _not_allowed_detail(
    rule: AllowedValues,
    df: pd.DataFrame,
    column_position: int,
    row_positions: tuple[int, ...],
) -> str:
    """Describe disallowed values with example values.

    Args:
        rule: The allowed-values rule whose values are reported.
        df: The frame being validated; it is never modified.
        column_position: Zero-based position of the offending column.
        row_positions: Zero-based row positions of the violations.

    Returns:
        A single-line message with the count and up to three example values.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    message = f"{count} {noun} in {rule.column!r} not in allowed values"
    return _one_line(
        _with_examples(message, _examples(df, (column_position,), row_positions))
    )


def _incompatible_value_detail(
    column: str | tuple[str, ...] | list[str],
    row_positions: tuple[int, ...] | list[int],
    *,
    expected: str,
) -> str:
    """Describe values that could not be evaluated, without raw values.

    Args:
        column: Column label or label list for the affected values.
        row_positions: Zero-based row positions of the incompatible values.
        expected: Plain-English description of why the values are incompatible.

    Returns:
        A single-line message with the count; no raw cell values are included.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    label = repr(column) if isinstance(column, str) else _columns_label(tuple(column))
    return _one_line(f"{count} {noun} in {label} {expected}")


def _wrong_dtype_detail(column: str, actual_dtype: str, expected: str) -> str:
    """Describe a dtype mismatch and name the actual dtype.

    Args:
        column: The target column label.
        actual_dtype: The column's actual dtype string.
        expected: Plain-English description of the expected dtype.

    Returns:
        A single-line message naming both dtypes.
    """
    return _one_line(
        f"column {column!r} has dtype {actual_dtype}, expected {expected}"
    )


def _missing_column_detail(column: str) -> str:
    """Describe an absent target column.

    Args:
        column: The column label that was not found.

    Returns:
        The one-line detail ``column 'name' not found``.
    """
    return _one_line(f"column {column!r} not found")


def _ambiguous_column_detail(column: str) -> str:
    """Describe a target column that occurs more than once.

    Args:
        column: The duplicated column label.

    Returns:
        The one-line detail naming the duplicated column.
    """
    return _one_line(f"column {column!r} appears more than once")


def _custom_failed_detail(reason: str, row_positions: tuple[int, ...] | list[int]) -> str:
    """Describe rows rejected by a custom predicate.

    Args:
        reason: The machine-readable custom rule reason.
        row_positions: Zero-based row positions of the rejected rows.

    Returns:
        A single-line message with the rejected-row count.
    """
    count = len(row_positions)
    noun = "row" if count == 1 else "rows"
    return _one_line(f"{count} {noun} did not satisfy custom rule {reason!r}")


def _custom_error_detail(message: object) -> str:
    """Describe a custom-predicate failure without emitting a traceback.

    Args:
        message: The exception type and message, or a shape problem.

    Returns:
        The one-line detail prefixed with ``Custom check error:``.
    """
    return _one_line(f"Custom check error: {message}")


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
    elif isinstance(rule, Matches):
        violations = _matches_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, DType):
        violations = _dtype_violations(rule, df)
        result_columns = (rule.column,)
    elif isinstance(rule, Custom):
        violations = _custom_violations(rule, df)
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
            violations.append(
                Violation(
                    "missing_column",
                    (column,),
                    (),
                    _missing_column_detail(column),
                )
            )
        elif len(positions) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    _ambiguous_column_detail(column),
                )
            )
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
            violations.append(
                Violation(
                    "missing_column",
                    (column,),
                    (),
                    _missing_column_detail(column),
                )
            )
        elif len(positions) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    _ambiguous_column_detail(column),
                )
            )
        else:
            row_positions = missing_value_positions(df.iloc[:, positions[0]])
            if row_positions:
                violations.append(
                    Violation(
                        "missing_value",
                        (column,),
                        row_positions,
                        _missing_detail((column,), row_positions),
                    )
                )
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
            violations.append(
                Violation(
                    "missing_column",
                    (column,),
                    (),
                    _missing_column_detail(column),
                )
            )
        elif len(matches) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    _ambiguous_column_detail(column),
                )
            )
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
        violations.append(
            Violation(
                "missing_value",
                rule.columns,
                missing_positions,
                _missing_detail(rule.columns, missing_positions),
            )
        )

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
                _incompatible_value_detail(
                    rule.columns,
                    tuple(incompatible),
                    expected="could not be hashed (unhashable key value)",
                ),
            )
        )
    if duplicates:
        violations.append(
            Violation(
                "duplicate_value",
                rule.columns,
                tuple(duplicates),
                _duplicate_detail(rule.columns, tuple(duplicates), df, positions),
            )
        )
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
        return (
            Violation(
                "missing_column",
                (column,),
                (),
                _missing_column_detail(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                _ambiguous_column_detail(column),
            ),
        )
    if len(df) == 0:
        return ()
    series = df.iloc[:, positions[0]]
    if not _is_supported_numeric_dtype(series.dtype):
        return (
            Violation(
                "incompatible_dtype",
                (column,),
                (),
                _wrong_dtype_detail(column, str(series.dtype), "a numeric dtype"),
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
        violations.append(
            Violation(
                "missing_value",
                (column,),
                missing,
                _missing_detail((column,), missing),
            )
        )
    if out_of_range:
        violations.append(
            Violation(
                "out_of_range",
                (column,),
                tuple(out_of_range),
                _out_of_range_detail(rule, df, positions[0], tuple(out_of_range)),
            )
        )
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
        return (
            Violation(
                "missing_column",
                (column,),
                (),
                _missing_column_detail(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                _ambiguous_column_detail(column),
            ),
        )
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
        violations.append(
            Violation(
                "missing_value",
                (column,),
                missing,
                _missing_detail((column,), missing),
            )
        )
    if incompatible:
        violations.append(
            Violation(
                "incompatible_value",
                (column,),
                tuple(incompatible),
                _incompatible_value_detail(
                    column,
                    tuple(incompatible),
                    expected="could not be compared with any allowed value",
                ),
            )
        )
    if not_allowed:
        violations.append(
            Violation(
                "not_allowed",
                (column,),
                tuple(not_allowed),
                _not_allowed_detail(rule, df, positions[0], tuple(not_allowed)),
            )
        )
    return tuple(violations)


def _dtype_matches(
    dtype: ExtensionDtype | np.dtype,
    series: pd.Series,
    kind: DTypeKind,
) -> bool:
    """Return whether a column dtype satisfies a ``DType`` kind.

    Args:
        dtype: The column dtype to inspect.
        series: The column values, used for the object/string exception.
        kind: The requested dtype kind.

    Returns:
        ``True`` when the dtype matches the kind. Booleans never count as
        numeric or integer. ``"string"`` accepts pandas string dtype or object
        dtype whose non-missing values are all strings; ``"datetime"`` accepts
        datetime64 (including timezone-aware) dtypes; ``"category"`` accepts
        categorical dtypes.
    """
    if kind == "numeric":
        return not pd.api.types.is_bool_dtype(dtype) and (
            pd.api.types.is_integer_dtype(dtype)
            or pd.api.types.is_float_dtype(dtype)
        )
    if kind == "integer":
        return pd.api.types.is_integer_dtype(dtype) and not pd.api.types.is_bool_dtype(
            dtype
        )
    if kind == "float":
        return pd.api.types.is_float_dtype(dtype)
    if kind == "bool":
        return pd.api.types.is_bool_dtype(dtype)
    if kind == "string":
        if isinstance(dtype, pd.StringDtype):
            return True
        if pd.api.types.is_object_dtype(dtype):
            return all(isinstance(value, str) for value in series.dropna())
        return False
    if kind == "datetime":
        return pd.api.types.is_datetime64_any_dtype(dtype)
    if kind == "category":
        return isinstance(dtype, pd.CategoricalDtype)
    return False


def _dtype_violations(rule: DType, df: pd.DataFrame) -> tuple[Violation, ...]:
    """Build dtype violations for one configured column.

    Args:
        rule: The dtype rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.

    Returns:
        One ``missing_column`` or ``ambiguous_column`` violation when the
        target cannot be resolved exactly once, with no positions. Otherwise,
        one ``wrong_dtype`` violation with no positions when the column dtype
        does not match the rule, or an empty tuple when it does. Empty frames
        are still dtype-checked.
    """
    column = rule.column
    positions = resolve_column_positions(df, column)
    if positions is None:
        return (
            Violation(
                "missing_column",
                (column,),
                (),
                _missing_column_detail(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                _ambiguous_column_detail(column),
            ),
        )
    series = df.iloc[:, positions[0]]
    if not _dtype_matches(series.dtype, series, rule.kind):
        return (
            Violation(
                "wrong_dtype",
                (column,),
                (),
                _wrong_dtype_detail(column, str(series.dtype), rule.kind),
            ),
        )
    return ()


def _matches_violations(rule: Matches, df: pd.DataFrame) -> tuple[Violation, ...]:
    """Build regex-match violations for one configured column.

    Args:
        rule: The regex rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.

    Returns:
        One ``missing_column`` or ``ambiguous_column`` violation when the
        target cannot be resolved exactly once, with no positions. Otherwise an
        empty frame passes vacuously. Missing rows are excluded from matching
        and, under ``"fail"``, reported as one ``missing_value`` violation.
        Non-string non-missing values produce one aggregated
        ``incompatible_value`` violation and are excluded from matching.
        String values that do not match produce one aggregated
        ``pattern_mismatch`` violation with ascending positions. Findings are
        ordered ``missing_value``, ``incompatible_value``,
        ``pattern_mismatch``.
    """
    column = rule.column
    positions = resolve_column_positions(df, column)
    if positions is None:
        return (
            Violation(
                "missing_column",
                (column,),
                (),
                _missing_column_detail(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                _ambiguous_column_detail(column),
            ),
        )
    if len(df) == 0:
        return ()

    series = df.iloc[:, positions[0]]
    missing = missing_value_positions(series)
    missing_set = set(missing)
    values = series.to_numpy(dtype=object)

    incompatible: list[int] = []
    mismatched: list[int] = []
    for row_position, value in enumerate(values):
        if row_position in missing_set:
            continue
        if not isinstance(value, str):
            incompatible.append(row_position)
            continue
        if rule.full:
            matched = rule._compiled.fullmatch(value) is not None
        else:
            matched = rule._compiled.search(value) is not None
        if not matched:
            mismatched.append(row_position)

    violations: list[Violation] = []
    if rule.missing_policy == "fail" and missing:
        violations.append(
            Violation(
                "missing_value",
                (column,),
                missing,
                _missing_detail((column,), missing),
            )
        )
    if incompatible:
        violations.append(
            Violation(
                "incompatible_value",
                (column,),
                tuple(incompatible),
                _incompatible_value_detail(
                    column,
                    tuple(incompatible),
                    expected="is not a string and cannot be matched",
                ),
            )
        )
    if mismatched:
        verb = "does not match" if len(mismatched) == 1 else "do not match"
        message = (
            f"{len(mismatched)} value"
            f"{'s' if len(mismatched) != 1 else ''} in {column!r} {verb} "
            "the configured pattern"
        )
        violations.append(
            Violation(
                "pattern_mismatch",
                (column,),
                tuple(mismatched),
                _one_line(
                    _with_examples(
                        message,
                        _examples(df, (positions[0],), tuple(mismatched)),
                    )
                ),
            )
        )
    return tuple(violations)


def _custom_violations(rule: Custom, df: pd.DataFrame) -> tuple[Violation, ...]:
    """Build custom-predicate violations for one configured rule.

    Args:
        rule: The custom rule whose predicate is evaluated.
        df: The DataFrame to check against; it is never modified.

    Returns:
        Missing/ambiguous column violations when any target cannot be resolved
        exactly once. Otherwise, under ``missing_policy="fail"``, one
        ``missing_value`` violation for rows missing any listed column (those
        rows are excluded from the predicate). If the predicate raises, returns
        a non-Series/non-array result, returns the wrong length, or returns any
        non-boolean value including NaN/NA, one ``custom_error`` violation with
        no positions is returned. Otherwise, rows the predicate marks false
        produce one violation using ``rule.reason`` with ascending positions.
        Row positions are mapped back to the full frame positionally, so a
        duplicate index cannot shift them.
    """
    positions: dict[str, int] = {}
    violations: list[Violation] = []
    for column in rule.columns:
        matches = resolve_column_positions(df, column)
        if matches is None:
            violations.append(
                Violation(
                    "missing_column",
                    (column,),
                    (),
                    _missing_column_detail(column),
                )
            )
        elif len(matches) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    _ambiguous_column_detail(column),
                )
            )
        else:
            positions[column] = matches[0]
    if violations:
        return tuple(violations)

    missing_mask = np.zeros(len(df), dtype=bool)
    for position in positions.values():
        missing_mask |= df.iloc[:, position].isna().to_numpy()
    missing_positions = tuple(int(position) for position in missing_mask.nonzero()[0])
    if rule.missing_policy == "fail" and missing_positions:
        violations.append(
            Violation(
                "missing_value",
                rule.columns,
                missing_positions,
                _missing_detail(rule.columns, missing_positions),
            )
        )

    valid_positions = tuple(int(position) for position in (~missing_mask).nonzero()[0])
    if not valid_positions:
        return tuple(violations)

    subset = df.iloc[list(valid_positions), list(positions.values())]
    function_argument = subset.iloc[:, 0] if len(rule.columns) == 1 else subset
    try:
        result = rule.func(function_argument)
    except Exception as exc:
        violations.append(
            Violation._trusted(
                "custom_error",
                rule.columns,
                (),
                _custom_error_detail(f"{type(exc).__name__}: {exc}"),
            )
        )
        return tuple(violations)

    if isinstance(result, pd.Series):
        values: np.ndarray | list[object] = result.to_numpy(dtype=object)
    elif isinstance(result, np.ndarray):
        values = result
    elif isinstance(result, (list, tuple)):
        values = list(result)
    else:
        violations.append(
            Violation._trusted(
                "custom_error",
                rule.columns,
                (),
                "Custom check error: func must return a boolean Series or array",
            )
        )
        return tuple(violations)

    try:
        length = len(values)
    except TypeError:
        violations.append(
            Violation._trusted(
                "custom_error",
                rule.columns,
                (),
                "Custom check error: func must return a boolean Series or array",
            )
        )
        return tuple(violations)

    if length != len(valid_positions):
        violations.append(
            Violation._trusted(
                "custom_error",
                rule.columns,
                (),
                f"Custom check error: func returned {length} values, "
                f"expected {len(valid_positions)}",
            )
        )
        return tuple(violations)

    if not all(isinstance(value, (bool, np.bool_)) for value in values):
        violations.append(
            Violation._trusted(
                "custom_error",
                rule.columns,
                (),
                "Custom check error: func returned non-boolean values "
                "(NaN or other types)",
            )
        )
        return tuple(violations)

    failed_positions = [
        valid_positions[index]
        for index, value in enumerate(values)
        if not bool(value)
    ]
    if failed_positions:
        violations.append(
            Violation._trusted(
                rule.reason,
                rule.columns,
                tuple(failed_positions),
                _custom_failed_detail(rule.reason, failed_positions),
            )
        )
    return tuple(violations)
