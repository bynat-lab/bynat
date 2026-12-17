"""Allowed-value validation helpers."""

from collections.abc import Collection, Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction

import numpy as np

__all__ = [
    "is_supported_allowed_value",
    "snapshot_allowed_values",
]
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


_EXCLUDED_NUMPY_SCALAR_TYPES: frozenset[type[object]] = frozenset(
    {
        np.generic,
        np.void,
        np.object_,
        np.number,
        np.inexact,
        np.integer,
        np.signedinteger,
        np.unsignedinteger,
        np.floating,
        np.complexfloating,
        np.flexible,
        np.character,
    }
)

_NUMPY_SCALAR_TYPES: tuple[type[object], ...] = tuple(
    scalar
    for scalar in vars(np).values()
    if isinstance(scalar, type)
    and issubclass(scalar, np.generic)
    and scalar not in _EXCLUDED_NUMPY_SCALAR_TYPES
)

_EXACT_ALLOWED_SCALAR_TYPES: frozenset[type[object]] = frozenset(
    {
        *_PYTHON_IMMUTABLE_SCALARS,
        date,
        datetime,
        time,
        timedelta,
        Decimal,
        Fraction,
        *_NUMPY_SCALAR_TYPES,
    }
)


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
    if type(value) in _EXACT_ALLOWED_SCALAR_TYPES:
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
        values: Candidate collection of allowed values. Strings, bytes,
            bytearrays, and mappings are rejected even though they are
            iterable or sized; any other ``collections.abc.Collection`` is
            accepted and consumed once in iteration order.

    Returns:
        A tuple containing the supplied values in their original iteration
        order.

    Raises:
        TypeError: If ``values`` is not a ``collections.abc.Collection`` (or
            is a string, bytes, bytearray, or mapping) or if any candidate is
            not an accepted immutable scalar or recursively immutable
            tuple/frozenset.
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
