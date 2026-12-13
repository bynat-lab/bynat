"""Column-target and missing-value-policy helpers."""

from collections.abc import Iterable, Mapping
from numbers import Real
from typing import TypeVar, cast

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
    if isinstance(value, bool) or isinstance(value, np.bool_):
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
    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"column label must be str or int, not bool: {value!r}")
    if isinstance(value, (bytes, bytearray, memoryview, np.bytes_)):
        raise TypeError(
            f"column label must be str or int, got {value!r} ({type(value).__name__})"
        )
    if isinstance(value, (str, int, np.integer)):
        columns: tuple[ColumnLabel, ...] = (normalize_column_label(value),)
    elif isinstance(value, Mapping) or not isinstance(value, Iterable):
        raise TypeError(
            f"column label must be str or int, got {value!r} ({type(value).__name__})"
        )
    else:
        columns = tuple(normalize_column_label(item) for item in value)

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
    if len(df.columns):
        normalize_columns(df.columns, allow_multiple=True)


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
    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"{name} must be str or int, not bool: {value!r}")
    if isinstance(value, (bytes, bytearray, memoryview, np.bytes_)):
        raise TypeError(
            f"{name} must be str or int, got {value!r} ({type(value).__name__})"
        )
    if isinstance(value, (str, int, np.integer)):
        return (normalize_column_label(value),)
    if isinstance(value, Mapping) or not isinstance(value, Iterable):
        raise TypeError(
            f"{name} must be str or int, or an iterable of labels; "
            f"got {value!r} ({type(value).__name__})"
        )
    return tuple(normalize_column_label(item) for item in value)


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
        if not isinstance(item, item_type):
            raise TypeError(f"{name} must contain only {item_type.__name__} values")
    return cast(tuple[T, ...], items)
