"""Column-target and missing-value-policy helpers."""

from collections.abc import Iterable, Mapping
from numbers import Real
from typing import TypeVar, cast, get_args

import numpy as np
import pandas as pd

from .._types import ColumnLabel, ColumnLabelInput, MissingPolicy

__all__ = [
    "ensure_tuple",
    "normalize_column_label",
    "normalize_column_sequence",
    "normalize_columns",
    "require_real",
    "validate_frame_labels",
    "validate_missing_policy",
]

T = TypeVar("T")
_MISSING_POLICIES: frozenset[str] = frozenset(get_args(MissingPolicy))


def normalize_column_label(value: object) -> ColumnLabel:
    """Validate and normalize one DataFrame column label.

    Args:
        value: Candidate column label.

    Returns:
        The original string, or a plain Python int for integer and NumPy
        integer labels.

    Raises:
        TypeError: If the value is a bool/NumPy bool, a float, a tuple, NaN,
            or any other type that is not a string or integer.
    """
    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"column label must be str or int, not bool: {value!r}")
    if isinstance(value, str):
        return value
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, int):
        return value
    raise TypeError(
        f"column label must be str or int, got {value!r} ({type(value).__name__})"
    )


def _normalize_label_iterable(
    value: object,
    *,
    name: str,
    iterable_hint: bool = False,
) -> tuple[ColumnLabel, ...]:
    """Validate and normalize a single column label or iterable of labels.

    Args:
        value: A single label or an iterable of labels.
        name: Field name used in error messages.
        iterable_hint: Whether the non-iterable error message mentions
            ``or an iterable of labels``.

    Returns:
        A tuple of normalized column labels.

    Raises:
        TypeError: If ``value`` is a bool, bytes-like, mapping, non-iterable,
            or contains an unsupported label.
    """
    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"{name} must be str or int, not bool: {value!r}")
    if isinstance(value, (bytes, bytearray, memoryview, np.bytes_)):
        raise TypeError(
            f"{name} must be str or int, got {value!r} ({type(value).__name__})"
        )
    if isinstance(value, (str, int, np.integer)):
        return (normalize_column_label(value),)
    if isinstance(value, Mapping) or not isinstance(value, Iterable):
        if iterable_hint:
            raise TypeError(
                f"{name} must be str or int, or an iterable of labels; "
                f"got {value!r} ({type(value).__name__})"
            )
        raise TypeError(
            f"{name} must be str or int, got {value!r} ({type(value).__name__})"
        )
    return tuple(normalize_column_label(item) for item in value)


def normalize_columns(
    value: ColumnLabelInput | Iterable[ColumnLabelInput],
    *,
    allow_multiple: bool,
) -> tuple[ColumnLabel, ...]:
    """Normalize a column target into a non-empty tuple of labels.

    Args:
        value: A single string or integer label, or an iterable of labels.
        allow_multiple: Whether more than one column is permitted.

    Returns:
        The normalized, immutable column tuple. Set and frozenset targets are
        sorted for deterministic order when their labels share a type; ordered
        iterables preserve their order. NumPy integer labels become plain ints.

    Raises:
        TypeError: If ``value`` is not a string/integer or an iterable of
            strings/integers, or any element is unsupported.
        ValueError: If the target is empty or multiple columns are not allowed.
    """
    columns = _normalize_label_iterable(value, name="column label")

    if not columns:
        raise ValueError("at least one column is required")
    if isinstance(value, (set, frozenset)):
        if all(isinstance(column, str) for column in columns) or all(
            isinstance(column, int) for column in columns
        ):
            columns = tuple(sorted(columns))
    if not allow_multiple and len(columns) != 1:
        raise ValueError("this rule accepts exactly one column")
    return columns


def validate_frame_labels(df: pd.DataFrame) -> None:
    """Check that a DataFrame's column labels are all supported.

    This is a label check only: labels are not rewritten and the frame is
    not modified.

    Args:
        df: The DataFrame whose column labels are inspected.

    Raises:
        TypeError: If a column label is a bool, float, tuple, NaN, or other
            type that is not a string or integer.
    """
    for column in df.columns:
        normalize_column_label(column)


def normalize_column_sequence(
    value: ColumnLabelInput | Iterable[ColumnLabelInput],
    name: str = "columns",
) -> tuple[ColumnLabel, ...]:
    """Normalize a column target without requiring a tuple or list.

    Args:
        value: A single string/integer label or an iterable of labels.
        name: Field name used in error messages.

    Returns:
        The validated labels as a tuple, preserving order.

    Raises:
        TypeError: If ``value`` is not a string/integer or an iterable of
            supported labels.
    """
    return _normalize_label_iterable(value, name=name, iterable_hint=True)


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
    if policy not in _MISSING_POLICIES:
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
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a real number, not {type(value).__name__}")


def ensure_tuple(value: object, name: str, item_type: type[T]) -> tuple[T, ...]:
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
        if item_type is int and isinstance(item, bool):
            raise TypeError(f"{name} must contain only int values, not bool")
        if not isinstance(item, item_type):
            raise TypeError(f"{name} must contain only {item_type.__name__} values")
    return cast(tuple[T, ...], items)
