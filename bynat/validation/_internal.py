"""Private validation helpers shared by the public rule and result modules.

This module is internal to :mod:`bynat.validation` and is intentionally not
part of the package's public surface.
"""

from collections.abc import Collection, Iterable, Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from numbers import Real
from typing import Literal, TypeVar, cast

import numpy as np

__all__ = [
    "normalize_columns",
    "validate_missing_policy",
    "require_real",
    "snapshot_allowed_values",
    "is_supported_allowed_value",
    "ensure_tuple",
]

MissingPolicy = Literal["ignore", "fail"]

T = TypeVar("T")

_PYTHON_IMMUTABLE_SCALARS: tuple[type[object], ...] = (
    type(None),
    bool,
    int,
    float,
    complex,
    str,
    bytes,
)

# Concrete NumPy scalar types (including platform-specific aliases). Custom
# subclasses are deliberately absent so they cannot retain mutable state.
_NUMPY_SCALAR_TYPES: tuple[type[object], ...] = tuple(
    scalar
    for scalar in vars(np).values()
    if isinstance(scalar, type)
    and issubclass(scalar, np.generic)
    and scalar is not np.generic
)


def normalize_columns(
    value: str | Iterable[str],
    *,
    allow_multiple: bool,
) -> tuple[str, ...]:
    """Normalize a column target into a non-empty tuple of strings.

    Args:
        value: A single column name or an iterable of column names.
        allow_multiple: Whether more than one column is permitted.

    Returns:
        The normalized, immutable column tuple. Set and frozenset targets are
        sorted for deterministic order; ordered iterables preserve their order.

    Raises:
        TypeError: If ``value`` is not a string or an iterable of strings.
        ValueError: If the target is empty or multiple columns are not allowed.
    """
    if isinstance(value, str):
        columns: tuple[str, ...] = (value,)
    elif isinstance(value, Mapping) or not isinstance(value, Iterable):
        raise TypeError("columns must be a string or an iterable of strings")
    else:
        columns = tuple(value)

    if not columns:
        raise ValueError("at least one column is required")
    if not all(isinstance(column, str) for column in columns):
        raise TypeError("column names must be strings")
    if isinstance(value, (set, frozenset)):
        columns = tuple(sorted(columns))
    if not allow_multiple and len(columns) != 1:
        raise ValueError("this rule accepts exactly one column")
    return columns


def validate_missing_policy(policy: object) -> MissingPolicy:
    """Validate a missing-value policy.

    Args:
        policy: Candidate policy value.

    Returns:
        The validated policy as a :data:`MissingPolicy` value.

    Raises:
        TypeError: If ``policy`` is not a string.
        ValueError: If ``policy`` is not ``"ignore"`` or ``"fail"``.
    """
    if not isinstance(policy, str):
        raise TypeError("missing_policy must be a string: 'ignore' or 'fail'")
    if policy not in {"ignore", "fail"}:
        raise ValueError("missing_policy must be 'ignore' or 'fail'")
    return cast(MissingPolicy, policy)


def require_real(value: object, name: str) -> None:
    """Validate that a value is a real, non-boolean number.

    Args:
        value: Candidate bound value.
        name: Field name used in the error message.

    Raises:
        TypeError: If ``value`` is a bool or not a real number.
    """
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a real number, not {type(value).__name__}")


def is_supported_allowed_value(value: object) -> bool:
    """Return whether a value is an accepted allowed-value candidate.

    Accepted candidates are ``None``, Python immutable scalars (``bool``,
    ``int``, ``float``, ``complex``, ``str``, ``bytes``), date/time/timedelta
    values, ``Decimal``, ``Fraction``, NumPy scalars, and tuples/frozensets
    whose elements are recursively accepted. Only exact built-in and NumPy
    scalar types are accepted; subclasses with mutable state or custom
    hash/equality are rejected, as are custom objects.

    Args:
        value: Candidate allowed value.

    Returns:
        ``True`` when the value is an accepted immutable candidate or a
        recursively immutable tuple/frozenset of accepted candidates.
    """
    if type(value) in _PYTHON_IMMUTABLE_SCALARS:
        return True
    if type(value) in (date, datetime, time, timedelta):
        return True
    if type(value) in (Decimal, Fraction):
        return True
    if type(value) in _NUMPY_SCALAR_TYPES:
        return True
    if isinstance(value, tuple):
        return all(is_supported_allowed_value(item) for item in value)
    if isinstance(value, frozenset):
        return all(is_supported_allowed_value(item) for item in value)
    return False


def snapshot_allowed_values(values: object) -> tuple[object, ...]:
    """Return an immutable snapshot of allowed values.

    Accepted candidates are ``None``, Python immutable scalars (``bool``,
        ``int``, ``float``, ``complex``, ``str``, ``bytes``), date/time/timedelta
        values, ``Decimal``, ``Fraction``, NumPy scalars, and tuples/frozensets
        whose elements are recursively accepted. Only exact built-in and NumPy
        scalar types are accepted; subclasses with mutable state or custom
        hash/equality are rejected, as are custom hashable mutable objects.

    Args:
        values: Candidate collection of allowed values.

    Returns:
        A tuple containing the supplied values in their original order.

    Raises:
        TypeError: If ``values`` is not a list, tuple, set, or frozenset, or if
            any candidate is not an accepted immutable scalar or recursively
            immutable tuple/frozenset.
    """
    if isinstance(values, (str, bytes, bytearray, Mapping)) or not isinstance(
        values, Collection
    ):
        raise TypeError("allowed_values must be a list, tuple, set, or frozenset")
    snapshot = tuple(values)
    for value in snapshot:
        if not is_supported_allowed_value(value):
            raise TypeError(
                "allowed_values must contain only immutable scalars or "
                "recursively immutable tuples/frozensets"
            )
    return snapshot


def ensure_tuple(
    value: object, name: str, item_type: type[T]
) -> tuple[T, ...]:
    """Return ``value`` as a tuple, validating each element's type.

    Args:
        value: Candidate tuple or list.
        name: Field name used in the error message.
        item_type: Required element type.

    Returns:
        A tuple of the supplied values.

    Raises:
        TypeError: If ``value`` is not a tuple or list, or an element is not of
            ``item_type``.
    """
    if isinstance(value, tuple):
        items = value
    elif isinstance(value, list):
        items = tuple(value)
    else:
        raise TypeError(f"{name} must be a tuple or list")
    for item in items:
        if not isinstance(item, item_type):
            raise TypeError(f"{name} must contain only {item_type.__name__} values")
    return cast(tuple[T, ...], items)
