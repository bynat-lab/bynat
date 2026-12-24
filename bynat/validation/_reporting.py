"""Reporting helpers for validation results.

This module holds the summary formatting and row-selection logic used by the
public models in :mod:`bynat.validation.results`. The models themselves stay
there; this module imports them only for type checking so the two modules do
not import each other at runtime.
"""

from collections.abc import Iterable
from typing import TYPE_CHECKING, cast

import pandas as pd

from ._internal import locate_single_column, unique_key_groups
from ._types import DEFAULT_MAX_ROWS

if TYPE_CHECKING:
    from .results import CheckResult, ValidationReport

__all__ = ["format_passed_count_lines", "render_summary", "select_failed_rows"]


def _rule_label(check: "CheckResult") -> str:
    """Return the compact ``RuleType(columns)`` label for a check.

    Args:
        check: The check result to label.

    Returns:
        The rule class name followed by its target columns in parentheses.
    """
    return f"{check.rule_type}({', '.join(repr(column) for column in check.columns)})"


def _format_positions(
    positions: tuple[int, ...], max_rows: int = DEFAULT_MAX_ROWS
) -> str:
    """Format row positions for a report line, capping the display.

    Args:
        positions: Zero-based row positions, typically already sorted.
        max_rows: Maximum number of positions to show before summarizing the
            remainder. Defaults to 5.

    Returns:
        A bracketed list of at most ``max_rows`` positions followed by
        “… (+K more)” when additional positions exist.
    """
    shown = ", ".join(str(position) for position in positions[:max_rows])
    text = f"[{shown}]"
    if len(positions) > max_rows:
        text += f" … (+{len(positions) - max_rows} more)"
    return text


def format_passed_count_lines(passed: int, show_hint: bool) -> tuple[str, ...]:
    """Format the hidden-passing count line, optionally with its hint.

    Args:
        passed: Number of passing checks hidden from the default output.
        show_hint: Whether to append the hint pointing to the full listing.

    Returns:
        One count line, or the count line plus an indented hint line when the
        combined line would exceed 100 columns.
    """
    count = f"✓ {passed} other check{'s' if passed != 1 else ''} passed"
    if not show_hint:
        return (count,)
    hint = f" (list {'it' if passed == 1 else 'them'} with .summary(show_passed=True))"
    if len(count) + len(hint) <= 100:
        return (count + hint,)
    return (count, f"  {hint.strip()}")


def _filter_values(value: object, name: str, expected: type) -> list[object]:
    """Return a filter value as a list, validating its element type.

    Args:
        value: A single value or an iterable of values.
        name: Filter parameter name used in error messages.
        expected: Required element type.

    Returns:
        A one-element list for a single value, otherwise the materialized
        iterable.

    Raises:
        TypeError: If the value or any element is not of ``expected`` type,
            including a bool where an int is expected.
    """
    if isinstance(value, expected):
        if expected is int and isinstance(value, bool):
            raise TypeError(f"{name} must be an int or an iterable of ints, not bool")
        return [value]
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise TypeError(
            f"{name} must be a {expected.__name__} or an iterable of "
            f"{expected.__name__} values"
        )
    values = list(value)
    for item in values:
        if expected is int and isinstance(item, bool):
            raise TypeError(f"{name} must contain only ints, not bool")
        if not isinstance(item, expected):
            raise TypeError(f"{name} must contain only {expected.__name__} values")
    return values


def render_summary(
    report: "ValidationReport",
    *,
    show_passed: bool,
    max_rows: int,
    show_hint: bool,
) -> str:
    """Render a compact, failure-first summary of a report.

    Args:
        report: The report to summarize.
        show_passed: Whether to include passing checks in full output.
        max_rows: Maximum number of row positions shown per violation.
        show_hint: Whether to append the count-line hint pointing to the full
            listing.

    Returns:
        The summary text.
    """
    total = len(report.checks)
    failed = sum(1 for check in report.checks if not check.passed)
    passed = total - failed

    if report.passed:
        if not show_passed:
            return f"Validation passed: {total} checks"
        lines = [f"Validation passed: {total} checks"]
    else:
        lines = [f"Validation failed: {failed} of {total} checks failed"]

    displayed = (
        report.checks
        if show_passed
        else tuple(check for check in report.checks if not check.passed)
    )
    labels = [_rule_label(check) for check in displayed]
    label_width = max((len(label) for label in labels), default=0)
    violations = [violation for check in displayed for violation in check.violations]
    reason_width = max((len(violation.reason) for violation in violations), default=0)

    for check, label in zip(displayed, labels):
        if check.passed:
            lines.append(f"  ✓ {label}")
            continue
        line_limit = 100
        for offset, violation in enumerate(check.violations):
            mark = "✗ " if offset == 0 else "  "
            padding = label if offset == 0 else " " * label_width
            if violation.row_positions:
                count = len(violation.row_positions)
                word = "row" if count == 1 else "rows"
                line = (
                    f"  {mark}{padding:<{label_width}}  "
                    f"{violation.reason:<{reason_width}}  "
                    f"{count} {word}   "
                    f"{_format_positions(violation.row_positions, max_rows)}"
                )
                detail = " ".join((violation.detail or "").split())
                if detail:
                    suffix = f"  | {detail}"
                    if len(line) + len(suffix) <= line_limit:
                        line += suffix
                    else:
                        line += f"\n    {detail}"
                lines.append(line)
            else:
                lines.append(
                    f"  {mark}{padding:<{label_width}}  "
                    f"{violation.reason:<{reason_width}}  "
                    f"{violation.detail or '(no rows)'}"
                )

    if not report.passed and passed and not show_passed:
        lines.extend(format_passed_count_lines(passed, show_hint))

    return "\n".join(lines)


def select_failed_rows(
    report: "ValidationReport",
    df: pd.DataFrame,
    *,
    rule_index: int | Iterable[int] | None,
    reason: str | Iterable[str] | None,
    include_originals: bool,
) -> pd.DataFrame:
    """Return the rows behind a report's violations by position.

    Args:
        report: The report whose violations select rows.
        df: The DataFrame that was validated. It is never modified.
        rule_index: A rule index or an iterable of rule indices to keep.
        reason: A violation reason or an iterable of reasons to keep.
        include_originals: Whether to include the first occurrence of each key
            associated with a ``duplicate_value`` violation that survives the
            filters.

    Returns:
        A new DataFrame with the selected rows in ascending positional order.

    Raises:
        ValueError: If any row position is at or beyond ``len(df)``, which
            means the DataFrame does not match the validated one.
    """
    positions = sorted({
        position
        for check in report.checks
        for violation in check.violations
        for position in violation.row_positions
    })
    if positions and min(positions) < 0:
        raise ValueError("row_positions must be non-negative integers")
    if positions and max(positions) >= len(df):
        raise ValueError(
            "The DataFrame doesn't match the validated DataFrame: the report "
            f"references row position {max(positions)} but the DataFrame has "
            f"{len(df)} rows."
        )

    selected_checks: list[CheckResult] = list(report.checks)
    selected_reasons: set[str] | None = None
    if rule_index is not None:
        indices = cast("list[int]", _filter_values(rule_index, "rule_index", int))
        selected_checks = [
            check for check in selected_checks if check.rule_index in indices
        ]
    if reason is not None:
        reasons = cast("list[str]", _filter_values(reason, "reason", str))
        selected_reasons = set(reasons)
        selected_checks = [
            check
            for check in selected_checks
            if any(violation.reason in reasons for violation in check.violations)
        ]

    selected = sorted({
        position
        for check in selected_checks
        for violation in check.violations
        for position in violation.row_positions
    })
    if include_originals:
        originals: set[int] = set()
        for check in selected_checks:
            for violation in check.violations:
                if violation.reason != "duplicate_value":
                    continue
                if (
                    selected_reasons is not None
                    and violation.reason not in selected_reasons
                ):
                    continue
                key_positions: list[int] = []
                resolved = True
                for column in violation.columns:
                    col_position, col_reason = locate_single_column(df, column)
                    if col_reason is not None or col_position is None:
                        resolved = False
                        break
                    key_positions.append(col_position)
                if not resolved:
                    continue
                groups = unique_key_groups(df, key_positions)
                for position in violation.row_positions:
                    try:
                        original = groups.seen.get(tuple(groups.values[position]))
                    except TypeError:
                        continue
                    if original is not None:
                        originals.add(original)
        selected = sorted(set(selected) | originals)
    return df.iloc[selected]
