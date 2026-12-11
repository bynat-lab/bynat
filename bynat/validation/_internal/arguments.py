"""Column-target and missing-value-policy helpers."""


from collections.abc import Iterable, Mapping
from numbers import Real
from typing import Literal, TypeVar, cast

MissingPolicy = Literal["ignore", "fail"]


T = TypeVar("T")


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


__all__ = [
    "MissingPolicy",
    "ensure_tuple",
    "normalize_columns",
    "require_real",
    "validate_missing_policy",
]
