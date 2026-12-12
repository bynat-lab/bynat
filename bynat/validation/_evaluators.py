"""Rule-specific evaluators that turn one rule and a DataFrame into violations."""

from numbers import Real
from typing import cast

import numpy as np
import pandas as pd

from ._internal import (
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
    is_real_numeric_dtype,
    matches_dtype_kind,
    missing_value_positions,
    resolve_column_positions,
    sample_cell_values,
)
from .results import Violation
from .rules import AllowedValues, Custom, DType, Matches, NumericRange, Unique

__all__ = [
    "allowed_values_violations",
    "custom_violations",
    "dtype_violations",
    "matches_violations",
    "missing_column_violations",
    "missing_value_violations",
    "numeric_range_violations",
    "unique_violations",
]


def missing_column_violations(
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
                    describe_missing_column(column),
                )
            )
        elif len(positions) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    describe_ambiguous_column(column),
                )
            )
    return tuple(violations)


def missing_value_violations(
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
                    describe_missing_column(column),
                )
            )
        elif len(positions) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    describe_ambiguous_column(column),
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
                        describe_missing((column,), row_positions),
                    )
                )
    return tuple(violations)


def unique_violations(
    rule: Unique,
    df: pd.DataFrame,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> tuple[Violation, ...]:
    """Build uniqueness violations for one configured key.

    Args:
        rule: The uniqueness rule whose columns form the key.
        df: The DataFrame to check against; it is never modified.
        unique_examples: Whether to select distinct duplicate key values by
            repr before applying ``max_examples``.
        max_examples: Maximum number of duplicate key examples.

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
                    describe_missing_column(column),
                )
            )
        elif len(matches) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    describe_ambiguous_column(column),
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
                describe_missing(rule.columns, missing_positions),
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
                describe_incompatible(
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
                describe_duplicates(
                    rule.columns,
                    tuple(duplicates),
                    df,
                    positions,
                    unique_examples=unique_examples,
                    max_examples=max_examples,
                ),
            )
        )
    return tuple(violations)


def numeric_range_violations(
    rule: NumericRange,
    df: pd.DataFrame,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> tuple[Violation, ...]:
    """Build range violations for one configured numeric column.

    Args:
        rule: The numeric-range rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        unique_examples: Whether to select distinct out-of-range values by repr
            before applying ``max_examples``.
        max_examples: Maximum number of out-of-range examples.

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
                describe_missing_column(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                describe_ambiguous_column(column),
            ),
        )
    if len(df) == 0:
        return ()
    series = df.iloc[:, positions[0]]
    if not is_real_numeric_dtype(series.dtype):
        return (
            Violation(
                "incompatible_dtype",
                (column,),
                (),
                describe_wrong_dtype(column, str(series.dtype), "a numeric dtype"),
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
                describe_missing((column,), missing),
            )
        )
    if out_of_range:
        violations.append(
            Violation(
                "out_of_range",
                (column,),
                tuple(out_of_range),
                _out_of_range_detail(
                    rule,
                    df,
                    positions[0],
                    tuple(out_of_range),
                    unique_examples=unique_examples,
                    max_examples=max_examples,
                ),
            )
        )
    return tuple(violations)


def allowed_values_violations(
    rule: AllowedValues,
    df: pd.DataFrame,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> tuple[Violation, ...]:
    """Build allowed-value violations for one configured column.

    Args:
        rule: The allowed-values rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        unique_examples: Whether to select distinct disallowed values by repr
            before applying ``max_examples``.
        max_examples: Maximum number of disallowed examples.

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
                describe_missing_column(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                describe_ambiguous_column(column),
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
                describe_missing((column,), missing),
            )
        )
    if incompatible:
        violations.append(
            Violation(
                "incompatible_value",
                (column,),
                tuple(incompatible),
                describe_incompatible(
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
                _not_allowed_detail(
                    rule,
                    df,
                    positions[0],
                    tuple(not_allowed),
                    unique_examples=unique_examples,
                    max_examples=max_examples,
                ),
            )
        )
    return tuple(violations)


def dtype_violations(rule: DType, df: pd.DataFrame) -> tuple[Violation, ...]:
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
                describe_missing_column(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                describe_ambiguous_column(column),
            ),
        )
    series = df.iloc[:, positions[0]]
    if not matches_dtype_kind(series.dtype, series, rule.kind):
        return (
            Violation(
                "wrong_dtype",
                (column,),
                (),
                describe_wrong_dtype(column, str(series.dtype), rule.kind),
            ),
        )
    return ()


def matches_violations(
    rule: Matches,
    df: pd.DataFrame,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> tuple[Violation, ...]:
    """Build regex-match violations for one configured column.

    Args:
        rule: The regex rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        unique_examples: Whether to select distinct mismatching values by repr
            before applying ``max_examples``.
        max_examples: Maximum number of mismatching examples.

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
                describe_missing_column(column),
            ),
        )
    if len(positions) > 1:
        return (
            Violation(
                "ambiguous_column",
                (column,),
                (),
                describe_ambiguous_column(column),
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
                describe_missing((column,), missing),
            )
        )
    if incompatible:
        violations.append(
            Violation(
                "incompatible_value",
                (column,),
                tuple(incompatible),
                describe_incompatible(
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
                collapse_whitespace(
                    append_examples(
                        message,
                        sample_cell_values(
                            df,
                            (positions[0],),
                            tuple(mismatched),
                            limit=max_examples,
                            unique_examples=unique_examples,
                        ),
                    )
                ),
            )
        )
    return tuple(violations)


def custom_violations(rule: Custom, df: pd.DataFrame) -> tuple[Violation, ...]:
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
                    describe_missing_column(column),
                )
            )
        elif len(matches) > 1:
            violations.append(
                Violation(
                    "ambiguous_column",
                    (column,),
                    (),
                    describe_ambiguous_column(column),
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
                describe_missing(rule.columns, missing_positions),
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
                describe_custom_error(f"{type(exc).__name__}: {exc}"),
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
        valid_positions[index] for index, value in enumerate(values) if not bool(value)
    ]
    if failed_positions:
        violations.append(
            Violation._trusted(
                rule.reason,
                rule.columns,
                tuple(failed_positions),
                describe_custom_failed(rule.reason, failed_positions),
            )
        )
    return tuple(violations)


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


def _out_of_range_detail(
    rule: NumericRange,
    df: pd.DataFrame,
    column_position: int,
    row_positions: tuple[int, ...],
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> str:
    """Describe range violations with example values and the failing bound.

    Args:
        rule: The numeric-range rule whose bounds are reported.
        df: The frame being validated; it is never modified.
        column_position: Zero-based position of the offending column.
        row_positions: Zero-based row positions of the violations.
        unique_examples: Whether to select distinct out-of-range values by repr
            before applying ``max_examples``.
        max_examples: Maximum number of out-of-range examples.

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
    return collapse_whitespace(
        append_examples(
            message,
            sample_cell_values(
                df,
                (column_position,),
                row_positions,
                limit=max_examples,
                unique_examples=unique_examples,
            ),
        )
    )


def _not_allowed_detail(
    rule: AllowedValues,
    df: pd.DataFrame,
    column_position: int,
    row_positions: tuple[int, ...],
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> str:
    """Describe disallowed values with example values.

    Args:
        rule: The allowed-values rule whose values are reported.
        df: The frame being validated; it is never modified.
        column_position: Zero-based position of the offending column.
        row_positions: Zero-based row positions of the violations.
        unique_examples: Whether to select distinct disallowed values by repr
            before applying ``max_examples``.
        max_examples: Maximum number of disallowed examples.

    Returns:
        A single-line message with the count and up to ``max_examples``
        example values.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    message = f"{count} {noun} in {rule.column!r} not in allowed values"
    return collapse_whitespace(
        append_examples(
            message,
            sample_cell_values(
                df,
                (column_position,),
                row_positions,
                limit=max_examples,
                unique_examples=unique_examples,
            ),
        )
    )
