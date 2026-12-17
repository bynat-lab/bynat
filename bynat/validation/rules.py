"""Immutable rule configurations for declarative DataFrame validation.

Each rule is a frozen value object describing one check. Constructors normalize
column targets and reject invalid configurations early; evaluation is handled by
the private validation core.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from numbers import Real
from typing import cast, get_args, overload

import pandas as pd

from ._internal import (
    normalize_columns,
    require_real,
    snapshot_allowed_values,
    validate_missing_policy,
)
from ._types import (
    AllowedValue,
    ColumnLabel,
    ColumnLabelInput,
    DTypeKind,
    MissingPolicy,
    NumericBound,
)

__all__ = [
    "RequiredColumns",
    "NotNull",
    "Unique",
    "NumericRange",
    "AllowedValues",
    "Matches",
    "DType",
    "Custom",
    "Rule",
]


@dataclass(frozen=True, slots=True)
class RequiredColumns:
    """Require that named columns exist in a DataFrame.

    Attributes:
        columns: Column labels that must be present, normalized to a tuple.

    Returns:
        A frozen :class:`RequiredColumns` instance.

    Raises:
        TypeError: If ``columns`` is not a string/integer or an iterable of strings/integers.
        ValueError: If ``columns`` is empty.

    Example:
        ``RequiredColumns("id")`` or ``RequiredColumns(["id", "name"])``.
    """

    columns: tuple[ColumnLabel, ...]

    def __init__(self, columns: ColumnLabelInput | Iterable[ColumnLabelInput]) -> None:
        """Create a required-columns rule.

        Args:
            columns: A column label or an iterable of column labels.

        Raises:
            TypeError: If ``columns`` is not a string/integer or an iterable of strings/integers.
            ValueError: If ``columns`` is empty.
        """
        object.__setattr__(
            self, "columns", normalize_columns(columns, allow_multiple=True)
        )


@dataclass(frozen=True, slots=True)
class NotNull:
    """Require that named columns contain no missing values.

    Attributes:
        columns: Column labels to check, normalized to a tuple.

    Returns:
        A frozen :class:`NotNull` instance.

    Raises:
        TypeError: If ``columns`` is not a string/integer or an iterable of strings/integers.
        ValueError: If ``columns`` is empty.

    Example:
        ``NotNull("email")`` or ``NotNull(["user_id", "email"])``.
    """

    columns: tuple[ColumnLabel, ...]

    def __init__(self, columns: ColumnLabelInput | Iterable[ColumnLabelInput]) -> None:
        """Create a not-null rule.

        Args:
            columns: A column label or an iterable of column labels.

        Raises:
            TypeError: If ``columns`` is not a string/integer or an iterable of strings/integers.
            ValueError: If ``columns`` is empty.
        """
        object.__setattr__(
            self, "columns", normalize_columns(columns, allow_multiple=True)
        )


@dataclass(frozen=True, slots=True)
class Unique:
    """Require that configured columns form a unique key.

    A single column is a one-column key; multiple columns form a composite key
    whose full combination must be unique. The first complete occurrence of a
    key is the reference, and later occurrences are reported as
    ``duplicate_value`` violations using zero-based row positions (never index
    labels). Rows with any missing key component are skipped under
    ``"ignore"`` and reported as one ``missing_value`` violation covering the
    key columns and every affected row under ``"fail"``; missing rows are
    excluded from duplicate detection either way. Rows whose key contains an
    unhashable value (for example a list or dict) are reported as an
    ``incompatible_value`` violation with the affected positions and are also
    excluded from duplicate detection.

    Attributes:
        columns: Key columns in configured order, normalized to a tuple.
        missing_policy: Missing-value policy; ``"ignore"`` (default) skips
            incomplete keys, ``"fail"`` reports them.

    Returns:
        A frozen :class:`Unique` instance.

    Raises:
        TypeError: If ``columns`` is not a string/integer or an iterable of strings/integers, or
            if ``missing_policy`` is not a string.
        ValueError: If ``columns`` is empty or ``missing_policy`` is invalid.

    Example:
        ``Unique(["customer_id", "day"], missing_policy="fail")``.
    """

    columns: tuple[ColumnLabel, ...]
    missing_policy: MissingPolicy = "ignore"

    def __init__(
        self,
        columns: ColumnLabelInput | Iterable[ColumnLabelInput],
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create a uniqueness rule.

        Args:
            columns: A column label or an iterable of column labels forming a
                single-column or composite key.
            missing_policy: Missing-value policy (default ``"ignore"``);
                ``"ignore"`` skips rows with any missing key component and
                ``"fail"`` reports them as one ``missing_value`` violation
                covering the key columns and every affected row.

        Raises:
            TypeError: If ``columns`` is not a string/integer or an iterable of strings/integers,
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

    The rule targets one column and evaluates it with dtype-compatible numeric
    comparisons only. Real numeric pandas dtypes are supported, including
    nullable ``Int64``/``Float64`` columns; boolean and complex dtypes are
    incompatible, as are text/object columns that are not coerced. Values are
    compared against the exact configured bounds without casting integers or
    bounds to float, so large integers retain precision. Bounds may be open-ended
    and infinities are valid; ``NaN`` bounds are rejected because comparisons
    are undefined. Inclusive flags mean a bound is violated only by values on
    the wrong side (``minimum`` inclusive fails values ``< minimum``;
    ``minimum`` exclusive fails values ``<= minimum``, and similarly for the
    upper bound). Missing values are skipped under ``"ignore"`` (the default)
    and reported as one ``missing_value`` finding with sorted row positions
    under ``"fail"``; missing rows are excluded from range comparison either
    way. ``out_of_range`` reports all violating positions in one finding in
    ascending zero-based order (never index labels); ``incompatible_dtype``
    reports one finding with no positions when the target dtype is not a
    supported numeric dtype. With ``missing_policy="fail"`` and range
    violations, findings are ordered ``missing_value`` then ``out_of_range``.
    Empty frames pass vacuously when the target exists uniquely, even if its
    dtype is object.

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
            ``column`` is not a string/integer or one-element iterable.
        ValueError: If no bound is supplied, a bound is NaN, ``minimum``
            exceeds ``maximum``, or multiple columns are supplied.

    Example:
        ``NumericRange("age", minimum=0, maximum=120)``.
    """

    column: ColumnLabel
    minimum: NumericBound | None
    maximum: NumericBound | None
    inclusive_minimum: bool
    inclusive_maximum: bool
    missing_policy: MissingPolicy

    def __init__(
        self,
        column: ColumnLabelInput | Iterable[ColumnLabelInput],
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
                or ``column`` is not a string/integer or one-element iterable.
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

    Membership uses the supplied tuple and normal Python equality with no
    implicit conversion, so ``1`` and ``"1"`` remain distinct candidates and a
    text value never matches a numeric candidate. A row equal to a candidate is
    valid. Missing values follow ``missing_policy``: ``"ignore"`` (default)
    skips them and ``"fail"`` reports one ``missing_value`` finding with sorted
    zero-based positions; missing rows never enter membership checks and a
    configured ``None`` candidate does not override the policy. An empty
    ``allowed_values`` collection is valid and allows no non-missing value.
    Rows whose equality with a candidate raises or returns a
    non-scalar/non-boolean result are ``incompatible_value`` unless a later
    candidate produces a valid match; a value that compares cleanly false to
    every candidate is ``not_allowed``. When both occur, findings are ordered
    ``missing_value``, ``incompatible_value``, then ``not_allowed``, one
    aggregated finding per category with ascending zero-based row positions,
    and incompatible details never expose raw object data.

    Returns:
        A frozen :class:`AllowedValues` instance.

    Raises:
        TypeError: If ``column`` is not a string/integer or one-element iterable, if
            ``allowed_values`` is not a ``collections.abc.Collection`` or is a
            string, bytes, bytearray, or mapping, or if a candidate is not an
            AllowedValue.
        ValueError: If multiple columns are supplied.

    Example:
        ``AllowedValues("status", {"a", "b"})``; an empty collection is valid
        and permits no non-missing value.
    """

    column: ColumnLabel
    allowed_values: tuple[AllowedValue, ...]
    missing_policy: MissingPolicy

    def __init__(
        self,
        column: ColumnLabelInput | Iterable[ColumnLabelInput],
        allowed_values: Collection[AllowedValue],
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create an allowed-values rule.

        Args:
            column: The single column to check.
            allowed_values: Collection of AllowedValue candidates; strings,
                bytes, bytearrays, and mappings are rejected as containers,
                other ``collections.abc.Collection`` instances are accepted,
                and the candidates are snapshotted in iteration order.
            missing_policy: Missing-value policy (default ``"ignore"``).

        Raises:
            TypeError: If ``column`` is not a string/integer or one-element iterable,
                if ``allowed_values`` is not a ``collections.abc.Collection``
                or is a string, bytes, bytearray, or mapping, or if a candidate
                is not an AllowedValue.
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


_DTYPE_KINDS: tuple[DTypeKind, ...] = get_args(DTypeKind)

_SNAKE_CASE = re.compile(r"[a-z][a-z0-9_]*\Z")


@dataclass(frozen=True, slots=True)
class Matches:
    r"""Require that non-missing values in one column match a regular expression.

    The pattern is compiled in the constructor, so an invalid regular expression
    raises ``ValueError`` before any validation runs. With ``full=True`` (the
    default) every value must match the whole pattern; with ``full=False`` the
    pattern is searched anywhere in the value. ``case=False`` compiles the
    pattern with ``re.IGNORECASE``.

    There is no implicit conversion, matching ``AllowedValues``: non-string,
    non-missing values produce one aggregated ``incompatible_value`` violation
    and are excluded from the match check. Missing values follow
    ``missing_policy``: ``"ignore"`` (default) skips them and ``"fail"`` reports
    one ``missing_value`` violation with sorted zero-based positions. Matching
    failures produce one aggregated ``pattern_mismatch`` violation listing every
    offending position in ascending order. Missing/ambiguous column targets
    produce ``missing_column``/``ambiguous_column`` with no positions, and an
    empty frame passes vacuously.

    Attributes:
        column: The single column to check.
        pattern: The regular-expression source string.
        full: Whether to fullmatch every value (default True) or search.
        case: Whether matching is case-sensitive (default True).
        missing_policy: Missing-value policy (default ``"ignore"``).

    Returns:
        A frozen :class:`Matches` instance.

    Raises:
        TypeError: If ``pattern`` is not a string, ``full``/``case`` are not
            bools, or ``column`` is not a string/integer or one-element iterable.
        ValueError: If the pattern is not a valid regular expression or
            ``missing_policy`` is invalid.

    Example:
        ``Matches("code", r"^\\d{5}$")``; use ``full=False`` for a search and
        ``case=False`` for case-insensitive matching.
    """

    column: ColumnLabel
    pattern: str
    full: bool
    case: bool
    missing_policy: MissingPolicy

    def __init__(
        self,
        column: ColumnLabelInput | Iterable[ColumnLabelInput],
        pattern: str,
        *,
        full: bool = True,
        case: bool = True,
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create a regex-match rule.

        Args:
            column: The single column to check.
            pattern: The regular-expression source string, compiled now.
            full: Whether to fullmatch every value (default True) or search.
            case: Whether matching is case-sensitive (default True).
            missing_policy: Missing-value policy (default ``"ignore"``).

        Raises:
            TypeError: If ``pattern`` is not a string, ``full``/``case`` are
                not bools, or ``column`` is not a string/integer or one-element
                iterable.
            ValueError: If the pattern is not a valid regular expression or
                ``missing_policy`` is invalid.
        """
        columns = normalize_columns(column, allow_multiple=False)
        if not isinstance(pattern, str):
            raise TypeError("pattern must be a string")
        if not isinstance(full, bool):
            raise TypeError("full must be a bool")
        if not isinstance(case, bool):
            raise TypeError("case must be a bool")
        try:
            _ = re.compile(pattern, 0 if case else re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"Invalid regex pattern {pattern!r}: {exc}") from exc

        object.__setattr__(self, "column", columns[0])
        object.__setattr__(self, "pattern", pattern)
        object.__setattr__(self, "full", full)
        object.__setattr__(self, "case", case)
        object.__setattr__(
            self, "missing_policy", validate_missing_policy(missing_policy)
        )


@dataclass(frozen=True, slots=True)
class DType:
    """Require that one column has a supported data type.

    ``kind`` is one of ``"numeric"``, ``"integer"``, ``"float"``, ``"bool"``,
    ``"string"``, ``"datetime"``, or ``"category"``. Anything else raises
    ``ValueError`` listing the valid kinds. Booleans do not count as numeric or
    integer. ``"string"`` accepts pandas string dtype, or object dtype where
    every non-missing value is a ``str``. A failure is one ``wrong_dtype``
    violation with no row positions and a detail naming the actual dtype.

    Attributes:
        column: The single column to check.
        kind: The required dtype kind.

    Returns:
        A frozen :class:`DType` instance.

    Raises:
        ValueError: If ``kind`` is not one of the supported dtype kinds.
        TypeError: If ``column`` is not a string/integer or one-element iterable.

    Example:
        ``DType("age", "integer")``.
    """

    column: ColumnLabel
    kind: DTypeKind

    def __init__(
        self,
        column: ColumnLabelInput | Iterable[ColumnLabelInput],
        kind: DTypeKind,
    ) -> None:
        """Create a dtype rule.

        Args:
            column: The single column to check.
            kind: The required dtype kind.

        Raises:
            ValueError: If ``kind`` is not one of the supported dtype kinds.
            TypeError: If ``column`` is not a string/integer or one-element iterable.
        """
        columns = normalize_columns(column, allow_multiple=False)
        if not isinstance(kind, str) or kind not in _DTYPE_KINDS:
            valid = ", ".join(_DTYPE_KINDS)
            raise ValueError(f"kind must be one of: {valid}")
        object.__setattr__(self, "column", columns[0])
        object.__setattr__(self, "kind", kind)


@dataclass(frozen=True, slots=True)
class Custom:
    """Apply a user-supplied predicate to one or more columns.

    ``func`` receives a :class:`pandas.Series` for one column or a
    :class:`pandas.DataFrame` for several, with the original index preserved,
    and returns a boolean Series/array of the same length where ``True`` means
    the row is valid. A :class:`pandas.Series` return is matched by index
    (aligned via ``reindex`` for unique reordered indexes; exact order required
    when duplicate index labels are present), and a mismatched, subset, or
    ambiguous duplicate index produces a ``custom_error`` violation rather than
    falling back to positional matching. A plain NumPy array, list, or tuple
    return has no index and is matched by position. Under
    ``missing_policy="ignore"`` (default), rows missing a value in any listed
    column are excluded before ``func`` is called. ``"fail"`` reports one
    ``missing_value`` violation for those rows and still excludes them from the
    predicate, matching the other rules.

    A predicate that raises, returns a non-boolean/array-like result, returns a
    different length, or contains NaN/NA produces one ``custom_error``
    violation with the exception type/message or the shape problem in its
    detail; validation continues. Rows the predicate marks false produce one
    violation using the snake_case ``reason`` code.

    Attributes:
        columns: Target column(s), normalized to a tuple.
        func: The predicate described above.
        reason: Snake_case reason code used for false rows.
        missing_policy: Missing-value policy (default ``"ignore"``).

    Returns:
        A frozen :class:`Custom` instance.

    Raises:
        TypeError: If ``columns`` is not a string/integer or iterable of strings/integers, if
            ``func`` is not callable, or if ``missing_policy`` is not a string.
        ValueError: If ``columns`` is empty, ``reason`` is not a snake_case
            identifier, or ``missing_policy`` is invalid.

    Example:
        ``Custom("age", lambda s: s >= 18, reason = "age_too_young")``.
    """

    columns: tuple[ColumnLabel, ...]
    func: Callable[[pd.Series], object] | Callable[[pd.DataFrame], object]
    reason: str
    missing_policy: MissingPolicy

    @overload
    def __init__(
        self,
        columns: ColumnLabelInput,
        func: Callable[[pd.Series], object],
        *,
        reason: str = "custom_failed",
        missing_policy: MissingPolicy = "ignore",
    ) -> None: ...

    @overload
    def __init__(
        self,
        columns: Iterable[ColumnLabelInput],
        func: Callable[[pd.DataFrame], object] | Callable[[pd.Series], object],
        *,
        reason: str = "custom_failed",
        missing_policy: MissingPolicy = "ignore",
    ) -> None: ...

    def __init__(
        self,
        columns: ColumnLabelInput | Iterable[ColumnLabelInput],
        func: Callable[[pd.Series], object] | Callable[[pd.DataFrame], object],
        *,
        reason: str = "custom_failed",
        missing_policy: MissingPolicy = "ignore",
    ) -> None:
        """Create a custom predicate rule.

        Args:
            columns: A column label or an iterable of column labels.
            func: Predicate receiving one Series or one DataFrame.
            reason: Snake_case reason code for rows the predicate marks false.
            missing_policy: Missing-value policy (default ``"ignore"``).

        Raises:
            TypeError: If ``columns`` is not a string/integer or iterable of strings/integers,
                if ``func`` is not callable, or if ``missing_policy`` is not
                a string.
            ValueError: If ``columns`` is empty, ``reason`` is not a snake_case
                identifier, or ``missing_policy`` is invalid.
        """
        columns_tuple = normalize_columns(columns, allow_multiple=True)
        if not callable(func):
            raise TypeError("func must be callable")
        if not isinstance(reason, str) or _SNAKE_CASE.fullmatch(reason) is None:
            raise ValueError(
                "reason must be a snake_case identifier, for example 'custom_failed'"
            )
        object.__setattr__(self, "columns", columns_tuple)
        object.__setattr__(self, "func", func)
        object.__setattr__(self, "reason", reason)
        object.__setattr__(
            self, "missing_policy", validate_missing_policy(missing_policy)
        )


Rule = (
    RequiredColumns
    | NotNull
    | Unique
    | NumericRange
    | AllowedValues
    | Matches
    | DType
    | Custom
)
