"""Rule-specific evaluators that turn one rule and a DataFrame into violations."""

import re
import warnings
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from numbers import Real
from typing import cast

import numpy as np
import pandas as pd

from bynat._internal import native_numeric_range_scan

from ._internal import (
    ExampleOptions,
    ValidationFrameCache,
    any_missing_mask,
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
    locate_single_column,
    matches_dtype_kind,
    sample_cell_values,
    unique_violation_arrays,
)
from ._types import ColumnLabel
from .results import Violation
from .rules import AllowedValues, Custom, DType, Matches, NumericRange, Unique

_FAST_ALLOWED_ROW_TYPES: frozenset[type[object]] = frozenset(
    {
        str,
        bytes,
        int,
        float,
        bool,
        complex,
        Decimal,
        Fraction,
        date,
        datetime,
        time,
        timedelta,
    }
)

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


def _resolve_single_column(
    df: pd.DataFrame,
    column: ColumnLabel,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[int | None, Violation | None]:
    """Resolve one column label to a positional index or a resolution violation.

    Args:
        df: The DataFrame to inspect.
        column: The target column label.
        frame_cache: Optional per-validation cache for column lookups.

    Returns:
        ``(position, None)`` when ``column`` appears exactly once, otherwise
        ``(None, violation)`` with a ``missing_column`` or
        ``ambiguous_column`` violation.
    """
    position, reason = (
        frame_cache.locate_single_column(column)
        if frame_cache is not None
        else locate_single_column(df, column)
    )
    if reason == "missing_column":
        return None, Violation._from_trusted_positions(
            "missing_column",
            (column,),
            (),
            describe_missing_column(column),
        )
    if reason is not None:
        return None, Violation._from_trusted_positions(
            "ambiguous_column",
            (column,),
            (),
            describe_ambiguous_column(column),
        )
    assert position is not None
    return position, None


def _resolve_multi_columns(
    df: pd.DataFrame,
    columns: tuple[ColumnLabel, ...],
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[tuple[int, ...], tuple[Violation, ...]]:
    """Resolve a tuple of column labels in configured order.

    Args:
        df: The DataFrame to inspect.
        columns: Target column labels in configured order.
        frame_cache: Optional per-validation cache for column lookups.

    Returns:
        ``(positions, ())`` when every label resolves uniquely, otherwise
        ``((), violations)`` containing one ``missing_column`` or
        ``ambiguous_column`` violation per unresolvable label.
    """
    positions: list[int] = []
    violations: list[Violation] = []
    for column in columns:
        position, violation = _resolve_single_column(df, column, frame_cache)
        if violation is not None:
            violations.append(violation)
        else:
            assert position is not None
            positions.append(position)
    if violations:
        return (), tuple(violations)
    return tuple(positions), ()


def missing_column_violations(
    columns: tuple[ColumnLabel, ...],
    df: pd.DataFrame,
    *,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build one missing/ambiguous violation per unresolvable target.

    Args:
        columns: Target column labels in configured order.
        df: The DataFrame to check.
        frame_cache: Optional per-validation cache for column lookups.

    Returns:
        Violations for absent or duplicated labels; present labels produce no
        violation because column presence is independent of values.
    """
    _, violations = _resolve_multi_columns(df, columns, frame_cache)
    return violations


def missing_value_violations(
    columns: tuple[ColumnLabel, ...],
    df: pd.DataFrame,
    *,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build one missing-value violation per target containing nulls.

    Args:
        columns: Target column labels in configured order.
        df: The DataFrame to check.
        frame_cache: Optional per-validation cache for column lookups and
            missing masks.

    Returns:
        Findings in configured target order: for each target in order, a
        ``missing_column`` or ``ambiguous_column`` violation when the label is
        absent or duplicated, otherwise a ``missing_value`` violation listing
        its zero-based row positions when the column contains nulls. Row
        positions are in ascending positional order within each target.
    """
    violations: list[Violation] = []
    for column in columns:
        position, violation = _resolve_single_column(df, column, frame_cache)
        if violation is not None:
            violations.append(violation)
        else:
            assert position is not None
            mask = (
                frame_cache.missing_mask(position)
                if frame_cache is not None
                else df.iloc[:, position].isna().to_numpy(dtype=bool, na_value=True)
            )
            missing_arr = mask.nonzero()[0]
            if missing_arr.size > 0:
                violations.append(
                    Violation._from_position_array(
                        "missing_value",
                        (column,),
                        missing_arr,
                        describe_missing((column,), missing_arr),
                    )
                )
    return tuple(violations)


def unique_violations(
    rule: Unique,
    df: pd.DataFrame,
    *,
    options: ExampleOptions,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build uniqueness violations for one configured key.

    Args:
        rule: The uniqueness rule whose columns form the key.
        df: The DataFrame to check against; it is never modified.
        options: Bundled example-selection options.
        frame_cache: Optional per-validation cache for column lookups, missing
            masks, and inferred dtypes.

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
    column_positions, resolution_violations = _resolve_multi_columns(
        df, rule.columns, frame_cache
    )
    if resolution_violations:
        return resolution_violations

    violations: list[Violation] = []
    need_missing = rule.missing_policy == "fail"
    missing_arr, incompatible_arr, duplicates_arr = unique_violation_arrays(
        df,
        column_positions,
        need_missing_positions=need_missing,
        frame_cache=frame_cache,
    )
    if need_missing and missing_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "missing_value",
                rule.columns,
                missing_arr,
                describe_missing(rule.columns, missing_arr),
            )
        )

    if incompatible_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "incompatible_value",
                rule.columns,
                incompatible_arr,
                describe_incompatible(
                    rule.columns,
                    incompatible_arr,
                    expected="could not be hashed (unhashable key value)",
                ),
            )
        )
    if duplicates_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "duplicate_value",
                rule.columns,
                duplicates_arr,
                describe_duplicates(
                    rule.columns,
                    duplicates_arr,
                    df,
                    dict(zip(rule.columns, column_positions)),
                    unique_examples=options.unique_examples,
                    max_examples=options.max_examples,
                ),
            )
        )
    return tuple(violations)


def numeric_range_violations(
    rule: NumericRange,
    df: pd.DataFrame,
    *,
    options: ExampleOptions,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build range violations for one configured numeric column.

    Args:
        rule: The numeric-range rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        options: Bundled example-selection options.
        frame_cache: Optional per-validation cache for column lookups and
            missing masks.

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
    position, resolution_violation = _resolve_single_column(df, column, frame_cache)
    if resolution_violation is not None:
        return (resolution_violation,)
    assert position is not None
    if len(df) == 0:
        return ()
    series = df.iloc[:, position]
    if not is_real_numeric_dtype(series.dtype):
        return (
            Violation._from_trusted_positions(
                "incompatible_dtype",
                (column,),
                (),
                describe_wrong_dtype(column, str(series.dtype), "a numeric dtype"),
            ),
        )
    missing_mask = (
        frame_cache.missing_mask(position)
        if frame_cache is not None
        else series.isna().to_numpy(dtype=bool, na_value=True)
    )
    native_scan = _try_native_numeric_range_scan(series, missing_mask, rule)
    if native_scan is not None:
        has_below, has_above, out_arr = native_scan
    else:
        below_mask, above_mask = _numeric_range_masks(series, missing_mask, rule)
        out_mask = below_mask | above_mask
        out_arr = out_mask.nonzero()[0]
        has_below = bool(below_mask.any()) if out_arr.size > 0 else False
        has_above = bool((above_mask & ~below_mask).any()) if out_arr.size > 0 else False
    violations: list[Violation] = []
    if rule.missing_policy == "fail":
        missing_arr = missing_mask.nonzero()[0]
        if missing_arr.size > 0:
            violations.append(
                Violation._from_position_array(
                    "missing_value",
                    (column,),
                    missing_arr,
                    describe_missing((column,), missing_arr),
                )
            )
    if out_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "out_of_range",
                (column,),
                out_arr,
                _out_of_range_detail(
                    rule,
                    df,
                    position,
                    out_arr,
                    has_below=has_below,
                    has_above=has_above,
                    options=options,
                ),
            )
        )
    return tuple(violations)


def allowed_values_violations(
    rule: AllowedValues,
    df: pd.DataFrame,
    *,
    options: ExampleOptions,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build allowed-value violations for one configured column.

    Args:
        rule: The allowed-values rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        options: Bundled example-selection options.
        frame_cache: Optional per-validation cache for column lookups, missing
            masks, and inferred dtypes.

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
        Incompatible-value details never contain raw cell values;
        disallowed-value details include example values.
    """
    column = rule.column
    position, resolution_violation = _resolve_single_column(df, column, frame_cache)
    if resolution_violation is not None:
        return (resolution_violation,)
    assert position is not None
    if len(df) == 0:
        return ()

    series = df.iloc[:, position]
    missing_mask = (
        frame_cache.missing_mask(position)
        if frame_cache is not None
        else series.isna().to_numpy(dtype=bool, na_value=True)
    )

    incompatible_arr: np.ndarray
    not_allowed_arr: np.ndarray
    use_fast_path = series.dtype != object or (
        frame_cache.inferred_dtype(position)
        if frame_cache is not None
        else pd.api.types.infer_dtype(series, skipna=True)
    ) in ("string", "bytes", "integer", "floating", "boolean", "empty")
    fast_done = False
    if use_fast_path:
        try:
            matched = series.isin(rule.allowed_values).to_numpy(
                dtype=bool, na_value=False
            )
        except (TypeError, OverflowError):
            fast_done = False
        else:
            not_allowed_arr = (~missing_mask & ~matched).nonzero()[0]
            incompatible_arr = np.empty(0, dtype=np.intp)
            fast_done = True

    if not fast_done:
        values = series.to_numpy(dtype=object)
        allowed_set = set(rule.allowed_values)
        incompatible_list: list[int] = []
        not_allowed_list: list[int] = []
        for row_position, value in enumerate(values):
            if missing_mask[row_position]:
                continue
            if type(value) in _FAST_ALLOWED_ROW_TYPES or isinstance(value, np.generic):
                try:
                    in_allowed = value in allowed_set
                except Exception:
                    in_allowed = None
                if in_allowed is True:
                    continue
                if in_allowed is False:
                    not_allowed_list.append(row_position)
                    continue
            matched_row = False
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
                    matched_row = True
                    break
            if matched_row:
                continue
            if has_incomparable_comparison:
                incompatible_list.append(row_position)
            else:
                not_allowed_list.append(row_position)
        incompatible_arr = np.asarray(incompatible_list, dtype=np.intp)
        not_allowed_arr = np.asarray(not_allowed_list, dtype=np.intp)

    violations: list[Violation] = []
    if rule.missing_policy == "fail":
        missing_arr = missing_mask.nonzero()[0]
        if missing_arr.size > 0:
            violations.append(
                Violation._from_position_array(
                    "missing_value",
                    (column,),
                    missing_arr,
                    describe_missing((column,), missing_arr),
                )
            )
    if incompatible_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "incompatible_value",
                (column,),
                incompatible_arr,
                describe_incompatible(
                    column,
                    incompatible_arr,
                    expected="could not be compared with any allowed value",
                ),
            )
        )
    if not_allowed_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "not_allowed",
                (column,),
                not_allowed_arr,
                _not_allowed_detail(
                    rule,
                    df,
                    position,
                    not_allowed_arr,
                    options=options,
                ),
            )
        )
    return tuple(violations)


def dtype_violations(
    rule: DType,
    df: pd.DataFrame,
    *,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build dtype violations for one configured column.

    Args:
        rule: The dtype rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        frame_cache: Optional per-validation cache for column lookups.

    Returns:
        One ``missing_column`` or ``ambiguous_column`` violation when the
        target cannot be resolved exactly once, with no positions. Otherwise,
        one ``wrong_dtype`` violation with no positions when the column dtype
        does not match the rule, or an empty tuple when it does. Empty frames
        are still dtype-checked.
    """
    column = rule.column
    position, resolution_violation = _resolve_single_column(df, column, frame_cache)
    if resolution_violation is not None:
        return (resolution_violation,)
    assert position is not None
    series = df.iloc[:, position]
    if not matches_dtype_kind(series.dtype, series, rule.kind):
        return (
            Violation._from_trusted_positions(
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
    options: ExampleOptions,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build regex-match violations for one configured column.

    Args:
        rule: The regex rule whose single column is checked.
        df: The DataFrame to check against; it is never modified.
        options: Bundled example-selection options.
        frame_cache: Optional per-validation cache for column lookups, missing
            masks, and inferred dtypes.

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
    position, resolution_violation = _resolve_single_column(df, column, frame_cache)
    if resolution_violation is not None:
        return (resolution_violation,)
    assert position is not None
    if len(df) == 0:
        return ()

    series = df.iloc[:, position]
    missing_mask = (
        frame_cache.missing_mask(position)
        if frame_cache is not None
        else series.isna().to_numpy(dtype=bool, na_value=True)
    )

    incompatible_arr: np.ndarray
    mismatched_arr: np.ndarray
    is_vectorized_string = (
        isinstance(series.dtype, pd.StringDtype)
        or (
            series.dtype == object
            and (
                frame_cache.inferred_dtype(position)
                if frame_cache is not None
                else pd.api.types.infer_dtype(series, skipna=True)
            )
            in ("string", "empty")
        )
        or (
            isinstance(series.dtype, pd.CategoricalDtype)
            and pd.api.types.infer_dtype(series.cat.categories, skipna=True)
            in ("string", "empty")
        )
    )
    compiled = re.compile(rule.pattern, 0 if rule.case else re.IGNORECASE)
    if is_vectorized_string:
        incompatible_arr = np.empty(0, dtype=np.intp)
        if rule.full:
            matched_mask = series.str.fullmatch(compiled, na=False).to_numpy(
                dtype=bool, na_value=False
            )
        else:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message="This pattern is interpreted as a regular expression",
                    category=UserWarning,
                )
                matched_mask = series.str.contains(
                    compiled, regex=True, na=False
                ).to_numpy(dtype=bool, na_value=False)
        mismatched_arr = (~missing_mask & ~matched_mask).nonzero()[0]
    elif series.dtype != object and not isinstance(
        series.dtype, (pd.StringDtype, pd.CategoricalDtype)
    ):
        incompatible_arr = (~missing_mask).nonzero()[0]
        mismatched_arr = np.empty(0, dtype=np.intp)
    else:
        values = series.to_numpy(dtype=object)
        incompatible_list: list[int] = []
        mismatched_list: list[int] = []
        for row_position, value in enumerate(values):
            if missing_mask[row_position]:
                continue
            if not isinstance(value, str):
                incompatible_list.append(row_position)
                continue
            if rule.full:
                matched = compiled.fullmatch(value) is not None
            else:
                matched = compiled.search(value) is not None
            if not matched:
                mismatched_list.append(row_position)
        incompatible_arr = np.asarray(incompatible_list, dtype=np.intp)
        mismatched_arr = np.asarray(mismatched_list, dtype=np.intp)

    violations: list[Violation] = []
    if rule.missing_policy == "fail":
        missing_arr = missing_mask.nonzero()[0]
        if missing_arr.size > 0:
            violations.append(
                Violation._from_position_array(
                    "missing_value",
                    (column,),
                    missing_arr,
                    describe_missing((column,), missing_arr),
                )
            )
    if incompatible_arr.size > 0:
        violations.append(
            Violation._from_position_array(
                "incompatible_value",
                (column,),
                incompatible_arr,
                describe_incompatible(
                    column,
                    incompatible_arr,
                    expected="is not a string and cannot be matched",
                ),
            )
        )
    if mismatched_arr.size > 0:
        count = int(mismatched_arr.size)
        verb = "does not match" if count == 1 else "do not match"
        message = (
            f"{count} value"
            f"{'s' if count != 1 else ''} in {column!r} {verb} "
            "the configured pattern"
        )
        violations.append(
            Violation._from_position_array(
                "pattern_mismatch",
                (column,),
                mismatched_arr,
                collapse_whitespace(
                    append_examples(
                        message,
                        sample_cell_values(
                            df,
                            (position,),
                            mismatched_arr,
                            limit=options.max_examples,
                            unique_examples=options.unique_examples,
                        ),
                    )
                ),
            )
        )
    return tuple(violations)


def _align_custom_series(
    result: pd.Series, expected_index: pd.Index
) -> tuple[pd.Series | None, str | None]:
    """Align a custom predicate's Series return to the expected input index.

    Args:
        result: The Series returned by the custom predicate.
        expected_index: The index of the DataFrame or Series passed to ``func``.

    Returns:
        A tuple ``(aligned_series, error_message)``. When alignment succeeds,
        ``aligned_series`` is ordered to match ``expected_index`` and
        ``error_message`` is ``None``. Otherwise, ``aligned_series`` is
        ``None`` and ``error_message`` describes why alignment failed.
    """
    if len(result) != len(expected_index):
        return (None, f"func returned {len(result)} values, expected {len(expected_index)}")
    if result.index.equals(expected_index):
        return (result, None)
    if not expected_index.is_unique or not result.index.is_unique:
        return (
            None,
            "func returned a Series with duplicate index labels that cannot be unambiguously aligned",
        )
    try:
        indexer = result.index.get_indexer(expected_index)
    except (TypeError, ValueError):
        return (None, "func returned a Series whose index does not match the input index")
    if (indexer < 0).any():
        return (None, "func returned a Series whose index does not match the input index")
    try:
        aligned = result.reindex(expected_index)
    except (TypeError, ValueError):
        return (None, "func returned a Series whose index does not match the input index")
    if aligned.isna().any() and not result.isna().any():
        return (None, "func returned a Series whose index does not match the input index")
    return (aligned, None)


def custom_violations(
    rule: Custom,
    df: pd.DataFrame,
    *,
    frame_cache: ValidationFrameCache | None = None,
) -> tuple[Violation, ...]:
    """Build custom-predicate violations for one configured rule.

    Args:
        rule: The custom rule whose predicate is evaluated.
        df: The DataFrame to check against; it is never modified.
        frame_cache: Optional per-validation cache for column lookups and
            missing masks.

    Returns:
        Missing/ambiguous column violations when any target cannot be resolved
        exactly once. Otherwise, under ``missing_policy="fail"``, one
        ``missing_value`` violation for rows missing any listed column (those
        rows are excluded from the predicate). When ``func`` returns a
        ``pandas.Series``, it is aligned by index to ``function_argument.index``
        (never falling back to positional matching); a mismatched, subset, or
        ambiguously reordered duplicate index produces one ``custom_error``
        violation with no positions. Plain NumPy array, list, or tuple returns
        have no index and are matched positionally. If the predicate raises,
        returns a non-Series/non-array result, returns the wrong length, or
        returns any non-boolean value including NaN/NA, one ``custom_error``
        violation with no positions is returned. Otherwise, rows the predicate
        marks false produce one violation using ``rule.reason`` with ascending
        positions mapped back to the full frame positionally.
    """
    column_positions, resolution_violations = _resolve_multi_columns(
        df, rule.columns, frame_cache
    )
    if resolution_violations:
        return resolution_violations

    violations: list[Violation] = []

    def _custom_error(message: str) -> tuple[Violation, ...]:
        """Append one ``custom_error`` violation and return all findings.

        Args:
            message: The human-readable error message.

        Returns:
            All accumulated violations including the new ``custom_error``.
        """
        violations.append(
            Violation._from_trusted_positions(
                "custom_error",
                rule.columns,
                (),
                describe_custom_error(message),
            )
        )
        return tuple(violations)

    missing_mask = any_missing_mask(df, column_positions, frame_cache=frame_cache)
    has_missing = bool(missing_mask.any())
    if rule.missing_policy == "fail" and has_missing:
        missing_arr = missing_mask.nonzero()[0]
        violations.append(
            Violation._from_position_array(
                "missing_value",
                rule.columns,
                missing_arr,
                describe_missing(rule.columns, missing_arr),
            )
        )

    if not has_missing:
        valid_positions_arr: np.ndarray | None = None
        expected_len = len(df)
        if expected_len == 0:
            return tuple(violations)
        subset = df.iloc[:, list(column_positions)]
    else:
        valid_positions_arr = (~missing_mask).nonzero()[0]
        expected_len = int(valid_positions_arr.size)
        if expected_len == 0:
            return tuple(violations)
        sliced = df.iloc[valid_positions_arr, list(column_positions)]
        assert isinstance(sliced, pd.DataFrame)
        subset = sliced

    function_argument = subset.iloc[:, 0] if len(rule.columns) == 1 else subset
    try:
        result = cast(
            Callable[[pd.Series | pd.DataFrame], object], rule.func
        )(function_argument)
    except Exception as exc:
        return _custom_error(f"{type(exc).__name__}: {exc}")

    bool_fast_arr: np.ndarray | None = None
    values: np.ndarray | list[object] = []
    if isinstance(result, pd.Series):
        aligned, alignment_error = _align_custom_series(
            result, function_argument.index
        )
        if alignment_error is not None or aligned is None:
            return _custom_error(
                alignment_error
                or "func returned a Series whose index does not match the input index"
            )
        if aligned.dtype == np.bool_:
            bool_fast_arr = aligned.to_numpy(dtype=bool, copy=False)
        elif isinstance(aligned.dtype, pd.BooleanDtype) and not aligned.isna().any():
            bool_fast_arr = aligned.to_numpy(dtype=bool, na_value=False)
        else:
            values = aligned.to_numpy(dtype=object)
    elif isinstance(result, np.ndarray):
        if result.ndim == 1 and result.dtype == np.bool_:
            bool_fast_arr = result
        else:
            values = result
    elif isinstance(result, (list, tuple)):
        values = list(result)
    else:
        return _custom_error("func must return a boolean Series or array")

    if bool_fast_arr is not None:
        if bool_fast_arr.size != expected_len:
            return _custom_error(
                f"func returned {bool_fast_arr.size} values, expected {expected_len}"
            )
        failed_local = (~bool_fast_arr).nonzero()[0]
        if failed_local.size > 0:
            failed_arr = (
                failed_local
                if valid_positions_arr is None
                else valid_positions_arr[failed_local]
            )
            violations.append(
                Violation._from_position_array(
                    rule.reason,
                    rule.columns,
                    failed_arr,
                    describe_custom_failed(rule.reason, failed_arr),
                    allow_custom_reason=True,
                )
            )
        return tuple(violations)

    try:
        length = len(values)
    except TypeError:
        return _custom_error("func must return a boolean Series or array")

    if length != expected_len:
        return _custom_error(
            f"func returned {length} values, expected {expected_len}"
        )

    if not all(isinstance(value, (bool, np.bool_)) for value in values):
        return _custom_error("func returned non-boolean values (NaN or other types)")

    if valid_positions_arr is None:
        failed_positions = [
            index for index, value in enumerate(values) if not bool(value)
        ]
    else:
        failed_positions = [
            int(valid_positions_arr[index])
            for index, value in enumerate(values)
            if not bool(value)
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


def _is_fast_bound(bound: object) -> bool:
    """Return whether a numeric bound can be compared with vectorized NumPy.

    Args:
        bound: Configured minimum or maximum bound.

    Returns:
        ``True`` for ``None`` or non-boolean Python/NumPy int or float bounds.
    """
    return bound is None or (
        isinstance(bound, (int, float, np.integer, np.floating))
        and not isinstance(bound, bool)
    )


def _is_below(value: Real, rule: NumericRange) -> bool:
    """Return whether a non-missing value violates the lower bound.

    Args:
        value: A non-missing numeric value, compared without casting.
        rule: The numeric-range rule whose minimum bound applies.

    Returns:
        ``True`` when the value is below (or equal to an exclusive) minimum.
    """
    if rule.minimum is None:
        return False
    minimum = cast(Real, rule.minimum)
    if rule.inclusive_minimum:
        return bool(value < minimum)
    return bool(value <= minimum)


def _is_above(value: Real, rule: NumericRange) -> bool:
    """Return whether a non-missing value violates the upper bound.

    Args:
        value: A non-missing numeric value, compared without casting.
        rule: The numeric-range rule whose maximum bound applies.

    Returns:
        ``True`` when the value is above (or equal to an exclusive) maximum.
    """
    if rule.maximum is None:
        return False
    maximum = cast(Real, rule.maximum)
    if rule.inclusive_maximum:
        return bool(value > maximum)
    return bool(value >= maximum)


_EXACT_FLOAT64_INT_LIMIT = 1 << 53


def _try_native_numeric_range_scan(
    series: pd.Series,
    missing_mask: np.ndarray,
    rule: NumericRange,
) -> tuple[bool, bool, np.ndarray] | None:
    """Attempt single-pass native range scanning when float64 conversion is exact.

    Args:
        series: Single real-numeric DataFrame column.
        missing_mask: Boolean mask of missing rows aligned with ``series``.
        rule: Configured numeric-range rule.

    Returns:
        ``(has_below, has_above, out_of_range_positions)`` when handled by the
        native kernel, otherwise ``None`` to use the NumPy/object fallback.
    """
    if isinstance(series.dtype, pd.api.extensions.ExtensionDtype):
        return None
    if not (_is_fast_bound(rule.minimum) and _is_fast_bound(rule.maximum)):
        return None
    if rule.minimum is not None and abs(float(rule.minimum)) >= _EXACT_FLOAT64_INT_LIMIT:
        return None
    if rule.maximum is not None and abs(float(rule.maximum)) >= _EXACT_FLOAT64_INT_LIMIT:
        return None
    if pd.api.types.is_integer_dtype(series.dtype):
        if series.dtype.itemsize > 4:
            raw = series.to_numpy(copy=False)
            if raw.size > 0 and (
                int(raw.min()) <= -_EXACT_FLOAT64_INT_LIMIT
                or int(raw.max()) >= _EXACT_FLOAT64_INT_LIMIT
            ):
                return None
    elif not pd.api.types.is_float_dtype(series.dtype):
        return None
    values = series.to_numpy(dtype=np.float64, na_value=np.nan, copy=False)
    min_val = None if rule.minimum is None else float(rule.minimum)
    max_val = None if rule.maximum is None else float(rule.maximum)
    return native_numeric_range_scan(
        values,
        missing_mask,
        min_val,
        rule.inclusive_minimum,
        max_val,
        rule.inclusive_maximum,
    )


def _numeric_range_masks(
    series: pd.Series,
    missing_mask: np.ndarray,
    rule: NumericRange,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute boolean masks for values below minimum and above maximum.

    Args:
        series: A single numeric DataFrame column.
        missing_mask: Boolean mask of missing values in ``series``.
        rule: The numeric-range rule whose bounds and inclusivity flags apply.

    Returns:
        ``(below_mask, above_mask)`` boolean NumPy arrays aligned with ``series``.
    """
    if _is_fast_bound(rule.minimum) and _is_fast_bound(rule.maximum):
        if isinstance(series.dtype, pd.api.extensions.ExtensionDtype):
            if pd.api.types.is_integer_dtype(series.dtype):
                numpy_dtype = getattr(series.dtype, "numpy_dtype", np.int64)
                arr = series.fillna(0).to_numpy(dtype=numpy_dtype)
            else:
                arr = series.to_numpy(dtype=np.float64, na_value=np.nan)
        else:
            arr = series.to_numpy()
        has_float_bound = isinstance(rule.minimum, (float, np.floating)) or isinstance(
            rule.maximum, (float, np.floating)
        )
        unsafe_large_int = False
        if np.issubdtype(arr.dtype, np.integer) and arr.dtype.itemsize > 4 and has_float_bound:
            if arr.size > 0 and (
                (
                    np.issubdtype(arr.dtype, np.signedinteger)
                    and (
                        int(arr.min()) <= -_EXACT_FLOAT64_INT_LIMIT
                        or int(arr.max()) >= _EXACT_FLOAT64_INT_LIMIT
                    )
                )
                or (
                    np.issubdtype(arr.dtype, np.unsignedinteger)
                    and int(arr.max()) >= _EXACT_FLOAT64_INT_LIMIT
                )
            ):
                unsafe_large_int = True
        elif has_float_bound and arr.dtype == np.float32:
            arr = arr.astype(np.float64)
        if not unsafe_large_int:
            try:
                non_missing = ~missing_mask
                if rule.minimum is None:
                    below_mask = np.zeros(len(series), dtype=bool)
                elif rule.inclusive_minimum:
                    below_mask = non_missing & (arr < rule.minimum)
                else:
                    below_mask = non_missing & (arr <= rule.minimum)
                if rule.maximum is None:
                    above_mask = np.zeros(len(series), dtype=bool)
                elif rule.inclusive_maximum:
                    above_mask = non_missing & (arr > rule.maximum)
                else:
                    above_mask = non_missing & (arr >= rule.maximum)
                return below_mask, above_mask
            except (TypeError, OverflowError):
                pass

    values = series.to_numpy(dtype=object)
    n = len(values)
    below_list = [False] * n
    above_list = [False] * n
    for row_position, value in enumerate(values):
        if missing_mask[row_position]:
            continue
        numeric_value = cast(Real, value)
        if _is_below(numeric_value, rule):
            below_list[row_position] = True
        if _is_above(numeric_value, rule):
            above_list[row_position] = True
    return np.asarray(below_list, dtype=bool), np.asarray(above_list, dtype=bool)


def _out_of_range_detail(
    rule: NumericRange,
    df: pd.DataFrame,
    column_position: int,
    row_positions: tuple[int, ...] | np.ndarray,
    *,
    has_below: bool,
    has_above: bool,
    options: ExampleOptions,
) -> str:
    """Describe range violations with example values and the failing bound.

    Args:
        rule: The numeric-range rule whose bounds are reported.
        df: The frame being validated; it is never modified.
        column_position: Zero-based position of the offending column.
        row_positions: Zero-based row positions of the violations.
        has_below: Whether any violating row failed the lower bound.
        has_above: Whether any violating row failed only the upper bound.
        options: Bundled example-selection options.

    Returns:
        A single-line message with the count, the failing bound, and up to
        ``max_examples`` example values.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    if has_below and not has_above:
        message = f"{count} {noun} in {rule.column!r} below minimum {rule.minimum}"
    elif has_above and not has_below:
        message = f"{count} {noun} in {rule.column!r} above maximum {rule.maximum}"
    elif has_below and has_above:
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
                limit=options.max_examples,
                unique_examples=options.unique_examples,
            ),
        )
    )


def _not_allowed_detail(
    rule: AllowedValues,
    df: pd.DataFrame,
    column_position: int,
    row_positions: tuple[int, ...] | np.ndarray,
    *,
    options: ExampleOptions,
) -> str:
    """Describe disallowed values with example values.

    Args:
        rule: The allowed-values rule whose values are reported.
        df: The frame being validated; it is never modified.
        column_position: Zero-based position of the offending column.
        row_positions: Zero-based row positions of the violations.
        options: Bundled example-selection options.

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
                limit=options.max_examples,
                unique_examples=options.unique_examples,
            ),
        )
    )
