"""Immutable rule configurations for declarative DataFrame validation.

Each rule is a frozen value object describing one check. Constructors normalize
column targets and reject invalid configurations early; evaluation is handled by
the private validation core.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from fractions import Fraction
from numbers import Real
from typing import TypeAlias, cast

import numpy as np

from ._internal import (
    MissingPolicy,
    normalize_columns,
    require_real,
    snapshot_allowed_values,
    validate_missing_policy,
)

__all__ = [
    "RequiredColumns",
    "NotNull",
    "Unique",
    "NumericRange",
    "AllowedValues",
    "AllowedValue",
]

# ``Real`` covers ``numbers.Real`` implementations; the explicit int/float
# members keep numeric literals assignable in type checkers that do not model
# virtual subclass registration.
NumericBound = int | float | Real

# AllowedValue is the finite immutable candidate shape accepted by
# AllowedValues. It includes Python immutable scalars, date/time/timedelta
# values, Decimal/Fraction, NumPy scalars, and recursively immutable tuples/
# frozensets. Custom hashable mutable objects are intentionally excluded.
AllowedScalar: TypeAlias = (
    None
    | bool
    | int
    | float
    | complex
    | str
    | bytes
    | date
    | time
    | timedelta
    | Decimal
    | Fraction
    | np.generic
)

AllowedValue: TypeAlias = (
    AllowedScalar
    | tuple["AllowedValue", ...]
    | frozenset["AllowedValue"]
)


@dataclass(frozen=True, slots=True)
class RequiredColumns:
    """Require that named columns exist in a DataFrame.

    Attributes:
        columns: Column names that must be present, normalized to a tuple.

    Returns:
        A frozen :class:`RequiredColumns` instance.

    Raises:
        TypeError: If ``columns`` is not a string or an iterable of strings.
        ValueError: If ``columns`` is empty.

    Example:
        ``RequiredColumns("id")`` or ``RequiredColumns(["id", "name"])``.
    """

    columns: tuple[str, ...]

    def __init__(self, columns: str | Iterable[str]) -> None:
        """Create a required-columns rule.

        Args:
            columns: A column name or an iterable of column names.

        Raises:
            TypeError: If ``columns`` is not a string or an iterable of strings.
            ValueError: If ``columns`` is empty.
        """
        object.__setattr__(
            self, "columns", normalize_columns(columns, allow_multiple=True)
        )


@dataclass(frozen=True, slots=True)
class NotNull:
    """Require that named columns contain no missing values.

    Attributes:
        columns: Column names to check, normalized to a tuple.

    Returns:
        A frozen :class:`NotNull` instance.

    Raises:
        TypeError: If ``columns`` is not a string or an iterable of strings.
        ValueError: If ``columns`` is empty.

    Example:
        ``NotNull("email")`` or ``NotNull(["user_id", "email"])``.
    """

    columns: tuple[str, ...]

    def __init__(self, columns: str | Iterable[str]) -> None:
        """Create a not-null rule.

        Args:
            columns: A column name or an iterable of column names.

        Raises:
            TypeError: If ``columns`` is not a string or an iterable of strings.
            ValueError: If ``columns`` is empty.
        """
        object.__setattr__(
            self, "columns", normalize_columns(columns, allow_multiple=True)
        )


@dataclass(frozen=True, slots=True)
class Unique:
    """Require that column combinations are unique.

    Attributes:
        columns: Column combination that must be unique, normalized to a tuple.
        missing_policy: Missing-value policy (default ``"ignore"``).

    Returns:
        A frozen :class:`Unique` instance.

    Raises:
        TypeError: If ``columns`` is not a string or an iterable of strings, or
            if ``missing_policy`` is not a string.
        ValueError: If ``columns`` is empty or ``missing_policy`` is invalid.

    Example:
        ``Unique(["customer_id", "day"], missing_policy="fail")``.
    """

    columns: tuple[str, ...]
    missing_policy: MissingPolicy = "ignore"

    def __init__(
        self,
        columns: str | Iterable[str],
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create a uniqueness rule.

        Args:
            columns: A column name or an iterable of column names.
            missing_policy: Missing-value policy (default ``"ignore"``).

        Raises:
            TypeError: If ``columns`` is not a string or an iterable of strings,
                or if ``missing_policy`` is not a string.
            ValueError: If ``columns`` is empty or ``missing_policy`` is invalid.
        """
        object.__setattr__(
            self, "columns", normalize_columns(columns, allow_multiple=True)
        )
        object.__setattr__(
            self, "missing_policy", validate_missing_policy(missing_policy)
        )


@dataclass(frozen=True, slots=True)
class NumericRange:
    """Require that one numeric column falls within a configured range.

    Attributes:
        column: The single numeric column to check.
        minimum: Optional lower bound, retained exactly as supplied.
        maximum: Optional upper bound, retained exactly as supplied.
        inclusive_minimum: Whether ``minimum`` is inclusive (default True).
        inclusive_maximum: Whether ``maximum`` is inclusive (default True).
        missing_policy: Missing-value policy (default ``"ignore"``).

    Infinities are valid bounds; NaN is rejected because it makes comparisons
    undefined.

    Returns:
        A frozen :class:`NumericRange` instance.

    Raises:
        TypeError: If a bound is not a real number, a flag is not a bool, or
            ``column`` is not a string or one-element iterable.
        ValueError: If no bound is supplied, a bound is NaN, ``minimum``
            exceeds ``maximum``, or multiple columns are supplied.

    Example:
        ``NumericRange("age", minimum=0, maximum=120)``.
    """

    column: str
    minimum: NumericBound | None
    maximum: NumericBound | None
    inclusive_minimum: bool
    inclusive_maximum: bool
    missing_policy: MissingPolicy

    def __init__(
        self,
        column: str | Iterable[str],
        minimum: NumericBound | None = None,
        maximum: NumericBound | None = None,
        inclusive_minimum: bool = True,
        inclusive_maximum: bool = True,
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create a numeric-range rule.

        Args:
            column: The single numeric column to check.
            minimum: Optional lower bound; at least one of minimum/maximum
                must be supplied.
            maximum: Optional upper bound.
            inclusive_minimum: Whether ``minimum`` is inclusive (default True).
            inclusive_maximum: Whether ``maximum`` is inclusive (default True).
            missing_policy: Missing-value policy (default ``"ignore"``).

        Raises:
            TypeError: If a bound is not a real number, a flag is not a bool,
                or ``column`` is not a string or one-element iterable.
            ValueError: If no bound is supplied, a bound is NaN, ``minimum``
                exceeds ``maximum``, or multiple columns are supplied.
        """
        columns = normalize_columns(column, allow_multiple=False)
        if minimum is None and maximum is None:
            raise ValueError("at least one of minimum or maximum is required")
        if minimum is not None:
            require_real(minimum, "minimum")
            if minimum != minimum:
                raise ValueError("minimum must not be NaN")
        if maximum is not None:
            require_real(maximum, "maximum")
            if maximum != maximum:
                raise ValueError("maximum must not be NaN")
        if minimum is not None and maximum is not None:
            if cast(Real, minimum) > cast(Real, maximum):
                raise ValueError("minimum must not be greater than maximum")
        if not isinstance(inclusive_minimum, bool):
            raise TypeError("inclusive_minimum must be a bool")
        if not isinstance(inclusive_maximum, bool):
            raise TypeError("inclusive_maximum must be a bool")

        object.__setattr__(self, "column", columns[0])
        object.__setattr__(self, "minimum", minimum)
        object.__setattr__(self, "maximum", maximum)
        object.__setattr__(self, "inclusive_minimum", inclusive_minimum)
        object.__setattr__(self, "inclusive_maximum", inclusive_maximum)
        object.__setattr__(
            self, "missing_policy", validate_missing_policy(missing_policy)
        )


@dataclass(frozen=True, slots=True)
class AllowedValues:
    """Require that one column's non-missing values are in an allowed set.

    Attributes:
        column: The single column to check.
        allowed_values: Immutable tuple snapshot of AllowedValue candidates.
        missing_policy: Missing-value policy (default ``"ignore"``).

    AllowedValue is a recursive alias for immutable scalars (including
    date/time/timedelta, Decimal, Fraction, and NumPy scalars) and recursively
    immutable tuples/frozensets of AllowedValue. Custom hashable mutable
    objects are rejected at construction.

    Returns:
        A frozen :class:`AllowedValues` instance.

    Raises:
        TypeError: If ``column`` is not a string or one-element iterable, if
            ``allowed_values`` is not a list, tuple, set, or frozenset, or if a
            candidate is not an AllowedValue.
        ValueError: If multiple columns are supplied.

    Example:
        ``AllowedValues("status", {"a", "b"})``; an empty collection is valid
        and permits no non-missing value.
    """

    column: str
    allowed_values: tuple[AllowedValue, ...]
    missing_policy: MissingPolicy

    def __init__(
        self,
        column: str | Iterable[str],
        allowed_values: Collection[AllowedValue],
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create an allowed-values rule.

        Args:
            column: The single column to check.
            allowed_values: Collection of AllowedValue candidates; stored as a
                tuple in its original order.
            missing_policy: Missing-value policy (default ``"ignore"``).

        Raises:
            TypeError: If ``column`` is not a string or one-element iterable,
                if ``allowed_values`` is not a list, tuple, set, or frozenset,
                or if a candidate is not an AllowedValue.
            ValueError: If multiple columns are supplied.
        """
        columns = normalize_columns(column, allow_multiple=False)
        object.__setattr__(self, "column", columns[0])
        object.__setattr__(
            self,
            "allowed_values",
            cast(tuple[AllowedValue, ...], snapshot_allowed_values(allowed_values)),
        )
        object.__setattr__(
            self, "missing_policy", validate_missing_policy(missing_policy)
        )


Rule = RequiredColumns | NotNull | Unique | NumericRange | AllowedValues
