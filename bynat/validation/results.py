"""Structured result types for DataFrame validation.

The models are frozen, immutable value objects with a deliberately small shape:
a violation carries a reason code, the columns and zero-based row positions
involved, and optional compact text detail. Check and report results compose
those violations without adding serialization or framework behavior.

Constructors accept tuples or lists for sequence-valued inputs and normalize
them once to tuples. Stored fields are tuple-only; the list forms are accepted
only at the constructor boundary.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, cast, get_args

import pandas as pd

from ._internal import (
    ensure_tuple,
    normalize_column_sequence,
    resolve_column_positions,
    unique_key_groups,
)
from ._types import ColumnLabel, ColumnLabelInput

__all__ = ["ViolationReason", "Violation", "CheckResult", "ValidationReport"]

ViolationReason = Literal[
    "missing_column",
    "ambiguous_column",
    "missing_value",
    "duplicate_value",
    "out_of_range",
    "not_allowed",
    "incompatible_dtype",
    "incompatible_value",
    "pattern_mismatch",
    "wrong_dtype",
    "custom_error",
]

_VIOLATION_REASONS = frozenset(get_args(ViolationReason))

_ColumnsInput = ColumnLabelInput | tuple[ColumnLabelInput, ...] | list[ColumnLabelInput]
_RowsInput = tuple[int, ...] | list[int]


@dataclass(frozen=True, slots=True, init=False)
class Violation:
    """A single validation violation.

    Reason codes are the finite :data:`ViolationReason` values:
    ``missing_column``, ``ambiguous_column``, ``missing_value``,
    ``duplicate_value``, ``out_of_range``, ``not_allowed``,
    ``incompatible_dtype``, and ``incompatible_value``.

    Attributes:
        reason: Stable reason code describing the violated check.
        columns: Column labels involved in the violation; stored as a tuple.
        row_positions: Zero-based row positions of the violating rows; stored
            as a tuple.
        detail: Optional compact human-readable detail; never a raw object.

    Constructor inputs:
        ``columns`` may be a single label or a tuple/list of labels, and
        ``row_positions`` may be a tuple or list; both are normalized once to
        tuples. Stored fields are tuple-only, so an already-constructed result
        never retains a caller-owned mutable list.
    """

    reason: ViolationReason
    columns: tuple[ColumnLabel, ...]
    row_positions: tuple[int, ...]
    detail: str | None = None

    def __init__(
        self,
        reason: ViolationReason,
        columns: _ColumnsInput,
        row_positions: _RowsInput,
        detail: str | None = None,
    ) -> None:
        """Create a violation, normalizing sequence inputs to tuples.

        Args:
            reason: Stable violation reason code.
            columns: Column labels as a single label or a tuple/list.
            row_positions: Zero-based row positions as a tuple or list.
            detail: Optional compact human-readable detail.

        Raises:
            ValueError: If the reason code is not a known ``ViolationReason``.
            TypeError: If ``columns`` is not a single label or tuple/list, or
                contains an element that is not a string or integer; if
                ``row_positions`` is not a tuple/list of integers.
        """
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "columns", columns)
        object.__setattr__(self, "row_positions", row_positions)
        object.__setattr__(self, "detail", detail)
        self.__post_init__()

    def __post_init__(self) -> None:
        """Validate the reason code and normalize tuple-valued fields.

        Raises:
            ValueError: If the reason code is not a known ``ViolationReason``.
            TypeError: If ``columns`` or ``row_positions`` is not a tuple/list
                or contains an element of the wrong type.
        """
        if self.reason not in _VIOLATION_REASONS:
            raise ValueError(f"unknown violation reason: {self.reason!r}")
        object.__setattr__(
            self, "columns", normalize_column_sequence(self.columns, "columns")
        )
        object.__setattr__(
            self,
            "row_positions",
            ensure_tuple(self.row_positions, "row_positions", int),
        )

    @classmethod
    def _trusted(
        cls,
        reason: str,
        columns: _ColumnsInput,
        row_positions: _RowsInput,
        detail: str | None = None,
    ) -> "Violation":
        """Create a violation with a caller-supplied snake_case reason.

        Internal helper for ``Custom``, whose ``reason`` is user-defined and
        therefore cannot be part of the fixed :data:`ViolationReason` literal.
        Sequence inputs are normalized and the reason is trusted to already be
        a valid snake_case identifier.

        Args:
            reason: The violation reason code.
            columns: Column labels as a tuple or list.
            row_positions: Zero-based row positions as a tuple or list.
            detail: Optional compact human-readable detail.

        Returns:
            The constructed :class:`Violation`.
        """
        violation = cls.__new__(cls)
        object.__setattr__(violation, "reason", reason)
        object.__setattr__(
            violation, "columns", normalize_column_sequence(columns, "columns")
        )
        object.__setattr__(
            violation,
            "row_positions",
            ensure_tuple(row_positions, "row_positions", int),
        )
        object.__setattr__(violation, "detail", detail)
        return violation


_ViolationsInput = tuple[Violation, ...] | list[Violation]

_FRAME_COLUMNS: tuple[str, ...] = (
    "rule_index",
    "rule_type",
    "columns",
    "reason",
    "row_positions",
    "n_rows",
    "detail",
)


@dataclass(frozen=True, slots=True, init=False)
class CheckResult:
    """Outcome of one configured rule.

    Attributes:
        rule_index: Zero-based position of the rule in the validated collection.
        rule_type: Class name of the rule that produced the result.
        columns: Column labels targeted by the rule; stored as a tuple.
        passed: Whether the rule produced no violations; must match
            ``len(violations) == 0``.
        violations: Violations detected by the rule, in a deterministic order;
            stored as a tuple.

    Constructor inputs:
        ``columns`` may be a single label or a tuple/list of labels, and
        ``violations`` may be a tuple or list; both are normalized once to
        tuples. Stored fields are tuple-only.
    """

    rule_index: int
    rule_type: str
    columns: tuple[ColumnLabel, ...]
    passed: bool
    violations: tuple[Violation, ...] = ()

    def __init__(
        self,
        rule_index: int,
        rule_type: str,
        columns: _ColumnsInput,
        passed: bool,
        violations: _ViolationsInput = (),
    ) -> None:
        """Create a check result, normalizing sequence inputs to tuples.

        Args:
            rule_index: Zero-based rule position.
            rule_type: Rule class name.
            columns: Target column labels as a tuple or list.
            passed: Whether the rule produced no violations.
            violations: Detected violations as a tuple or list.

        Raises:
            TypeError: If ``passed`` is not a bool or a tuple-valued field is
                not a tuple/list with valid elements.
            ValueError: If ``passed`` does not equal ``len(violations) == 0``.
        """
        object.__setattr__(self, "rule_index", rule_index)
        object.__setattr__(self, "rule_type", rule_type)
        object.__setattr__(self, "columns", columns)
        object.__setattr__(self, "passed", passed)
        object.__setattr__(self, "violations", violations)
        self.__post_init__()

    def __post_init__(self) -> None:
        """Validate pass/violations consistency and normalize tuple fields.

        Raises:
            TypeError: If ``passed`` is not a bool or a tuple-valued field is
                not a tuple/list with valid elements.
            ValueError: If ``passed`` does not equal ``len(violations) == 0``.
        """
        if not isinstance(self.passed, bool):
            raise TypeError("passed must be a bool")
        object.__setattr__(
            self, "columns", normalize_column_sequence(self.columns, "columns")
        )
        object.__setattr__(
            self,
            "violations",
            ensure_tuple(self.violations, "violations", Violation),
        )
        if self.passed != (len(self.violations) == 0):
            raise ValueError("passed must equal len(violations) == 0")


_ChecksInput = tuple[CheckResult, ...] | list[CheckResult]


def _rule_label(check: CheckResult) -> str:
    """Return the compact ``RuleType(columns)`` label for a check.

    Args:
        check: The check result to label.

    Returns:
        The rule class name followed by its target columns in parentheses.
    """
    return f"{check.rule_type}({', '.join(repr(column) for column in check.columns)})"


def _format_positions(positions: tuple[int, ...], max_rows: int = 5) -> str:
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


def _format_count_lines(passed: int, show_hint: bool) -> tuple[str, ...]:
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


@dataclass(frozen=True, slots=True, init=False)
class ValidationReport:
    """Aggregate result of validating a DataFrame against a rule collection.

    A report requires at least one check because an empty rule collection is
    rejected by the validation entry point; an empty report cannot express a
    meaningful pass.

    By default, :meth:`summary` focuses on failures and hides passing checks.
    When some checks pass, the count line includes a hint showing how to list
    them with ``summary(show_passed=True)``; pass ``show_hint=False`` to
    suppress the hint.

    Attributes:
        checks: Check results composing the report; stored as a tuple.

    Constructor inputs:
        ``checks`` may be a tuple or list; it is normalized once to a tuple.
        The stored field is tuple-only.
    """

    checks: tuple[CheckResult, ...]

    def __init__(self, checks: _ChecksInput) -> None:
        """Create a report, normalizing the check sequence to a tuple.

        Args:
            checks: Check results as a tuple or list.

        Raises:
            TypeError: If ``checks`` is not a tuple/list of ``CheckResult``.
            ValueError: If ``checks`` is empty.
        """
        object.__setattr__(self, "checks", checks)
        self.__post_init__()

    def __post_init__(self) -> None:
        """Normalize checks and reject an empty report.

        Raises:
            TypeError: If ``checks`` is not a tuple/list of ``CheckResult``.
            ValueError: If ``checks`` is empty.
        """
        checks = ensure_tuple(self.checks, "checks", CheckResult)
        if not checks:
            raise ValueError("checks must contain at least one check")
        object.__setattr__(self, "checks", checks)

    @property
    def passed(self) -> bool:
        """Whether every check passed."""
        return all(check.passed for check in self.checks)

    def summary(
        self,
        *,
        show_passed: bool = False,
        max_rows: int = 5,
        show_hint: bool = True,
    ) -> str:
        """Return a compact, failure-first summary of the report.

        By default, failed checks are listed in rule order and passing checks
        are hidden; when at least one check passes, a final count line reports
        how many passed. A fully passing report returns only
        ``Validation passed: N checks``. Pass ``show_passed=True`` to list
        every check, including passing ones, without an additional count line.
        Row positions are capped at ``max_rows`` entries per violation, with
        the remainder summarized as ``… (+K more)``.

        When the report fails and at least one passing check is hidden, the
        count line appends a hint showing how to list all checks. Pass
        ``show_hint=False`` to suppress the hint; the hint is omitted when
        ``show_passed=True`` or no passing checks are hidden.

        Args:
            show_passed: Whether to include passing checks in full output.
                Defaults to False, which hides them and appends a passing
                count when any pass.
            max_rows: Maximum number of row positions shown per violation.
                Defaults to 5. A bool is not accepted as an integer.
            show_hint: Whether to append the count-line hint pointing to the
                full listing. Defaults to True. Non-boolean values raise
                ``TypeError``.

        Returns:
            The summary text.

        Raises:
            TypeError: If ``show_passed`` or ``show_hint`` is not a bool.
            ValueError: If ``max_rows`` is not an integer greater than or
                equal to 1, or is a bool.
        """
        if not isinstance(show_passed, bool):
            raise TypeError(
                f"show_passed must be a bool, not {type(show_passed).__name__}"
            )
        if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1:
            raise ValueError("max_rows must be an integer greater than or equal to 1")
        if not isinstance(show_hint, bool):
            raise TypeError(f"show_hint must be a bool, not {type(show_hint).__name__}")

        total = len(self.checks)
        failed = sum(1 for check in self.checks if not check.passed)
        passed = total - failed

        if self.passed:
            if not show_passed:
                return f"Validation passed: {total} checks"
            lines = [f"Validation passed: {total} checks"]
        else:
            lines = [f"Validation failed: {failed} of {total} checks failed"]

        displayed = (
            self.checks
            if show_passed
            else tuple(check for check in self.checks if not check.passed)
        )
        labels = [_rule_label(check) for check in displayed]
        label_width = max((len(label) for label in labels), default=0)
        violations = [
            violation for check in displayed for violation in check.violations
        ]
        reason_width = max(
            (len(violation.reason) for violation in violations), default=0
        )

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

        if not self.passed and passed and not show_passed:
            lines.extend(_format_count_lines(passed, show_hint))

        return "\n".join(lines)

    def __str__(self) -> str:
        """Return a compact, failure-first summary of the report.

        This delegates to :meth:`summary` with default arguments, so passing
        checks are hidden and a passing count is appended when any check
        passes. When passing checks are hidden, the count line includes a
        hint showing how to list them; use ``report.summary(show_passed=True)``
        for the full listing or ``report.summary(show_hint=False)`` to suppress
        the hint.
        """
        return self.summary()

    def to_frame(self) -> pd.DataFrame:
        """Return one row per violation as a DataFrame.

        Returns:
            A DataFrame with columns ``rule_index``, ``rule_type``,
            ``columns``, ``reason``, ``row_positions``, ``n_rows``, and
            ``detail``. When the report has no violations, the frame is empty
            but keeps those columns and dtypes.
        """
        rows = [
            {
                "rule_index": check.rule_index,
                "rule_type": check.rule_type,
                "columns": violation.columns,
                "reason": violation.reason,
                "row_positions": violation.row_positions,
                "n_rows": len(violation.row_positions),
                "detail": violation.detail,
            }
            for check in self.checks
            for violation in check.violations
        ]
        frame = pd.DataFrame(rows, columns=_FRAME_COLUMNS)
        if frame.empty:
            return pd.DataFrame(
                {
                    "rule_index": pd.Series(dtype="int64"),
                    "rule_type": pd.Series(dtype="object"),
                    "columns": pd.Series(dtype="object"),
                    "reason": pd.Series(dtype="object"),
                    "row_positions": pd.Series(dtype="object"),
                    "n_rows": pd.Series(dtype="int64"),
                    "detail": pd.Series(dtype="object"),
                },
                columns=_FRAME_COLUMNS,
            )
        return frame

    def failed_rows(
        self,
        df: pd.DataFrame,
        *,
        rule_index: int | Iterable[int] | None = None,
        reason: str | Iterable[str] | None = None,
        include_originals: bool = False,
    ) -> pd.DataFrame:
        """Return the rows behind the report's violations by position.

        Args:
            df: The DataFrame that was validated. It is never modified.
            rule_index: A rule index or an iterable of rule indices to keep.
            reason: A violation reason or an iterable of reasons to keep.
            include_originals: Whether to include the first occurrence of each
                key associated with a ``duplicate_value`` violation that
                survives the filters. Defaults to False, which returns only
                the reported rows. Original rows are selected by zero-based
                position and appended to the selected positions; duplicate
                positions and originals are de-duplicated and sorted.
                Non-duplicate violations are unaffected.

        Returns:
            A new DataFrame with the selected rows in ascending positional
            order. Index labels are preserved; positions are zero-based row
            numbers, not labels. An empty frame with the same columns is
            returned when nothing matches.

        Raises:
            TypeError: If ``df`` is not a DataFrame, a filter value has the
                wrong type, or ``include_originals`` is not a bool.
            ValueError: If any row position is at or beyond ``len(df)``, which
                means the DataFrame does not match the validated one.
        """
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"df must be a pandas.DataFrame, got {type(df).__name__}")
        if not isinstance(include_originals, bool):
            raise TypeError(
                "include_originals must be a bool, "
                f"not {type(include_originals).__name__}"
            )
        positions = sorted({
            position
            for check in self.checks
            for violation in check.violations
            for position in violation.row_positions
        })
        if positions and max(positions) >= len(df):
            raise ValueError(
                "The DataFrame doesn't match the validated DataFrame: the report "
                f"references row position {max(positions)} but the DataFrame has "
                f"{len(df)} rows."
            )

        selected_checks: list[CheckResult] = list(self.checks)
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
                    key_positions: dict[ColumnLabel, int] = {}
                    resolved = True
                    for column in violation.columns:
                        matches = resolve_column_positions(df, column)
                        if matches is None or len(matches) != 1:
                            resolved = False
                            break
                        key_positions[column] = matches[0]
                    if not resolved:
                        continue
                    groups = unique_key_groups(df, key_positions)
                    for position in violation.row_positions:
                        original = groups.seen.get(tuple(groups.values[position]))
                        if original is not None:
                            originals.add(original)
            selected = sorted(set(selected) | originals)
        return df.iloc[selected]

    def raise_if_failed(self) -> "ValidationReport":
        """Raise :class:`ValidationError` when any check failed.

        Returns:
            This report when every check passed, so the call can be chained.

        Raises:
            ValidationError: If any check has at least one violation. The
                exception message is ``str(self)`` and its ``report`` attribute
                is this report.
        """
        if not self.passed:
            raise ValidationError(self)
        return self


class ValidationError(ValueError):
    """Raised by :meth:`ValidationReport.raise_if_failed` when a report fails.

    Attributes:
        report: The report that failed; its ``__str__`` is the exception
            message.
    """

    def __init__(self, report: "ValidationReport") -> None:
        """Create the error from a failed report.

        Args:
            report: The report whose violations should be surfaced.
        """
        super().__init__(str(report))
        self.report = report
