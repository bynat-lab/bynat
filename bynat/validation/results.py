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

import numpy as np
import pandas as pd

from ._internal import ensure_tuple, normalize_column_sequence
from ._reporting import render_summary, select_failed_rows
from ._types import ColumnLabel, ColumnLabelInput

__all__ = [
    "ViolationReason",
    "Violation",
    "CheckResult",
    "ValidationReport",
    "ValidationError",
]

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
    ``incompatible_dtype``, ``incompatible_value``, ``pattern_mismatch``,
    ``wrong_dtype``, and ``custom_error``.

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
            ValueError: If the reason code is not a known ``ViolationReason``
                or any entry in ``row_positions`` is negative.
            TypeError: If ``columns`` is not a single label or tuple/list, or
                contains an element that is not a string or integer; if
                ``row_positions`` is not a tuple/list of integers; or if
                ``detail`` is not a ``str`` or ``None``.
        """
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "columns", columns)
        object.__setattr__(self, "row_positions", row_positions)
        object.__setattr__(self, "detail", detail)
        self.__post_init__()

    @staticmethod
    def _normalize_fields(
        columns: _ColumnsInput,
        row_positions: _RowsInput,
        detail: str | None,
    ) -> tuple[tuple[ColumnLabel, ...], tuple[int, ...], str | None]:
        """Validate and normalize sequence and detail fields for a violation.

        Args:
            columns: Column labels as a single label or a tuple/list.
            row_positions: Zero-based row positions as a tuple or list.
            detail: Optional compact human-readable detail.

        Returns:
            Tuple of ``(normalized_columns, normalized_positions, detail)``.

        Raises:
            TypeError: If ``columns`` or ``row_positions`` has an invalid type
                or element type, or if ``detail`` is not a ``str`` or ``None``.
            ValueError: If any entry in ``row_positions`` is negative.
        """
        if detail is not None and not isinstance(detail, str):
            raise TypeError(
                f"detail must be a str or None, not {type(detail).__name__}"
            )
        if isinstance(columns, tuple) and all(
            isinstance(item, str)
            or (isinstance(item, int) and not isinstance(item, bool))
            for item in columns
        ):
            normalized_columns = cast(tuple[ColumnLabel, ...], columns)
        else:
            normalized_columns = normalize_column_sequence(columns, "columns")

        if isinstance(row_positions, tuple):
            normalized_positions = row_positions
        elif isinstance(row_positions, list):
            normalized_positions = tuple(row_positions)
        else:
            raise TypeError("row_positions must be a tuple or list")

        has_negative = False
        for pos in normalized_positions:
            if isinstance(pos, bool):
                raise TypeError("row_positions must contain only int values, not bool")
            if not isinstance(pos, int):
                raise TypeError("row_positions must contain only int values")
            if pos < 0:
                has_negative = True
        if has_negative:
            raise ValueError("row_positions must be non-negative integers")
        return normalized_columns, normalized_positions, detail

    @classmethod
    def _allocate(
        cls,
        reason: str,
        columns: tuple[ColumnLabel, ...],
        row_positions: tuple[int, ...],
        detail: str | None = None,
    ) -> "Violation":
        """Allocate a Violation directly from already-validated fields.

        Args:
            reason: Stable or custom violation reason code.
            columns: Normalized tuple of column labels involved in the violation.
            row_positions: Tuple of non-negative zero-based row positions.
            detail: Optional compact human-readable detail.

        Returns:
            The constructed :class:`Violation`.
        """
        violation = cls.__new__(cls)
        object.__setattr__(violation, "reason", reason)
        object.__setattr__(violation, "columns", columns)
        object.__setattr__(violation, "row_positions", row_positions)
        object.__setattr__(violation, "detail", detail)
        return violation

    @classmethod
    def _trusted(
        cls,
        reason: str,
        columns: _ColumnsInput,
        row_positions: _RowsInput,
        detail: str | None = None,
    ) -> "Violation":
        """Create a Violation allowing custom reason codes while normalizing fields.

        Args:
            reason: Stable or custom violation reason code.
            columns: Column labels as a single label or a tuple/list.
            row_positions: Zero-based row positions as a tuple or list.
            detail: Optional compact human-readable detail.

        Returns:
            The constructed :class:`Violation`.

        Raises:
            TypeError: If ``columns`` or ``row_positions`` has an invalid type
                or element type, or if ``detail`` is not a ``str`` or ``None``.
            ValueError: If any entry in ``row_positions`` is negative.
        """
        normalized_columns, normalized_positions, validated_detail = (
            cls._normalize_fields(columns, row_positions, detail)
        )
        return cls._allocate(
            reason, normalized_columns, normalized_positions, validated_detail
        )

    @classmethod
    def _from_position_array(
        cls,
        reason: str,
        columns: _ColumnsInput,
        row_positions: np.ndarray,
        detail: str | None = None,
        *,
        allow_custom_reason: bool = False,
    ) -> "Violation":
        """Create a Violation from a validated 1-D integer NumPy position array.

        Args:
            reason: Stable or custom violation reason code.
            columns: Column labels as a single label or a tuple/list.
            row_positions: One-dimensional integer NumPy array of zero-based
                row positions.
            detail: Optional compact human-readable detail.
            allow_custom_reason: When True, allow reason codes outside
                :data:`ViolationReason`. Defaults to False.

        Returns:
            The constructed :class:`Violation`.

        Raises:
            ValueError: If ``reason`` is not a known ``ViolationReason`` (when
                ``allow_custom_reason`` is False) or any entry in
                ``row_positions`` is negative.
            TypeError: If ``columns`` or ``detail`` has an invalid type, or if
                ``row_positions`` is not a 1-D integer NumPy array.
        """
        if not allow_custom_reason and reason not in _VIOLATION_REASONS:
            raise ValueError(f"unknown violation reason: {reason!r}")
        if detail is not None and not isinstance(detail, str):
            raise TypeError(
                f"detail must be a str or None, not {type(detail).__name__}"
            )
        if isinstance(columns, tuple) and all(
            isinstance(item, str)
            or (isinstance(item, int) and not isinstance(item, bool))
            for item in columns
        ):
            normalized_columns = cast(tuple[ColumnLabel, ...], columns)
        else:
            normalized_columns = normalize_column_sequence(columns, "columns")
        if (
            not isinstance(row_positions, np.ndarray)
            or row_positions.ndim != 1
            or not np.issubdtype(row_positions.dtype, np.integer)
        ):
            raise TypeError("row_positions must be a 1-D integer numpy ndarray")
        if row_positions.size > 0 and int(row_positions.min()) < 0:
            raise ValueError("row_positions must be non-negative integers")
        return cls._allocate(
            reason,
            normalized_columns,
            tuple(row_positions.tolist()),
            detail,
        )

    @classmethod
    def _from_trusted_positions(
        cls,
        reason: ViolationReason,
        columns: _ColumnsInput,
        row_positions: _RowsInput,
        detail: str | None = None,
    ) -> "Violation":
        """Create a Violation from evaluator fields, enforcing standard invariants.

        Args:
            reason: Stable violation reason code.
            columns: Column labels as a single label or a tuple/list.
            row_positions: Zero-based row positions as a tuple or list.
            detail: Optional compact human-readable detail.

        Returns:
            The constructed :class:`Violation`.

        Raises:
            ValueError: If ``reason`` is not a known ``ViolationReason`` or any
                entry in ``row_positions`` is negative.
            TypeError: If ``columns`` or ``row_positions`` has an invalid type
                or element type, or if ``detail`` is not a ``str`` or ``None``.
        """
        if reason not in _VIOLATION_REASONS:
            raise ValueError(f"unknown violation reason: {reason!r}")
        return cls._trusted(reason, columns, row_positions, detail)

    def __post_init__(self) -> None:
        """Validate the reason code and normalize tuple-valued fields.

        Raises:
            ValueError: If the reason code is not a known ``ViolationReason``
                or any entry in ``row_positions`` is negative.
            TypeError: If ``columns`` or ``row_positions`` is not a tuple/list
                or contains an element of the wrong type, or if ``detail`` is
                not a ``str`` or ``None``.
        """
        if self.reason not in _VIOLATION_REASONS:
            raise ValueError(f"unknown violation reason: {self.reason!r}")
        normalized_columns, normalized_positions, _ = self._normalize_fields(
            self.columns, self.row_positions, self.detail
        )
        object.__setattr__(self, "columns", normalized_columns)
        object.__setattr__(self, "row_positions", normalized_positions)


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
            columns: Target column labels as a single label or a tuple/list.
            passed: Whether the rule produced no violations.
            violations: Detected violations as a tuple or list.

        Raises:
            TypeError: If ``rule_index`` is not an int, ``rule_type`` is not a
                str, ``passed`` is not a bool, or a tuple-valued field is not
                a tuple/list with valid elements.
            ValueError: If ``rule_index`` is negative or ``passed`` does not
                equal ``len(violations) == 0``.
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
            TypeError: If ``rule_index`` is not an int, ``rule_type`` is not a
                str, ``passed`` is not a bool, or a tuple-valued field is not
                a tuple/list with valid elements.
            ValueError: If ``rule_index`` is negative or ``passed`` does not
                equal ``len(violations) == 0``.
        """
        if isinstance(self.rule_index, bool) or not isinstance(self.rule_index, int):
            raise TypeError("rule_index must be an int")
        if self.rule_index < 0:
            raise ValueError("rule_index must be non-negative")
        if not isinstance(self.rule_type, str):
            raise TypeError("rule_type must be a str")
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

        return render_summary(
            self,
            show_passed=show_passed,
            max_rows=max_rows,
            show_hint=show_hint,
        )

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
        if not rows:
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
        return pd.DataFrame(rows, columns=_FRAME_COLUMNS)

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
        return select_failed_rows(
            self,
            df,
            rule_index=rule_index,
            reason=reason,
            include_originals=include_originals,
        )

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
