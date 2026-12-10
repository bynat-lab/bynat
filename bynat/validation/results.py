"""Structured result types for DataFrame validation.

The models are frozen, immutable value objects with a deliberately small shape:
a violation carries a reason code, the columns and zero-based row positions
involved, and optional compact text detail. Check and report results compose
those violations without adding serialization or framework behavior.

Constructors accept tuples or lists for sequence-valued inputs and normalize
them once to tuples. Stored fields are tuple-only; the list forms are accepted
only at the constructor boundary.
"""

from dataclasses import dataclass
from typing import Literal, get_args

from ._internal import ensure_tuple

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
]

_VIOLATION_REASONS = frozenset(get_args(ViolationReason))

_ColumnsInput = tuple[str, ...] | list[str]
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
        columns: Columns involved in the violation; stored as a tuple.
        row_positions: Zero-based row positions of the violating rows; stored
            as a tuple.
        detail: Optional compact human-readable detail; never a raw object.

    Constructor inputs:
        ``columns`` and ``row_positions`` may be tuples or lists; both are
        normalized once to tuples. Stored fields are tuple-only, so an
        already-constructed result never retains a caller-owned mutable list.
    """

    reason: ViolationReason
    columns: tuple[str, ...]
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
            columns: Column names as a tuple or list.
            row_positions: Zero-based row positions as a tuple or list.
            detail: Optional compact human-readable detail.

        Raises:
            ValueError: If the reason code is not a known ``ViolationReason``.
            TypeError: If ``columns`` or ``row_positions`` is not a tuple/list
                or contains an element of the wrong type.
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
        object.__setattr__(self, "columns", ensure_tuple(self.columns, "columns", str))
        object.__setattr__(
            self,
            "row_positions",
            ensure_tuple(self.row_positions, "row_positions", int),
        )


_ViolationsInput = tuple[Violation, ...] | list[Violation]


@dataclass(frozen=True, slots=True, init=False)
class CheckResult:
    """Outcome of one configured rule.

    Attributes:
        rule_index: Zero-based position of the rule in the validated collection.
        rule_type: Class name of the rule that produced the result.
        columns: Columns targeted by the rule; stored as a tuple.
        passed: Whether the rule produced no violations; must match
            ``len(violations) == 0``.
        violations: Violations detected by the rule, in a deterministic order;
            stored as a tuple.

    Constructor inputs:
        ``columns`` and ``violations`` may be tuples or lists; both are
        normalized once to tuples. Stored fields are tuple-only.
    """

    rule_index: int
    rule_type: str
    columns: tuple[str, ...]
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
            columns: Target columns as a tuple or list.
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
        object.__setattr__(self, "columns", ensure_tuple(self.columns, "columns", str))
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
