"""Key normalization and lookup helpers shared across bynat packages."""

import json
import math
from typing import Any

import numpy as np
import pandas as pd

__all__ = [
    'dedupe_key',
    'equality_key',
    'missing_kind',
    'cache_value_key',
    'cache_has_value',
    'cache_lookup_value',
]

_KEY_TAG = "\x1f"


def dedupe_key(value: Any) -> Any:
    """Return a hashable stand-in for unhashable values such as lists and dicts.

    Sets are sorted by their string form, NumPy arrays become lists, and
    lists/dicts/tuples are serialized with `json.dumps(sort_keys=True,
    default=str)`. Other values are returned unchanged.

    Args:
        value (Any): Value to normalize.

    Returns:
        Any: A hashable value usable in a `set` or `groupby` key.
    """
    if isinstance(value, set):
        value = sorted(value, key = str)
    elif isinstance(value, np.ndarray):
        value = value.tolist()

    if isinstance(value, (list, dict, tuple)):
        return json.dumps(value, sort_keys = True, default = str)

    return value


_IDENTITY_TAG = object()
_LIST_TAG = object()
_TUPLE_TAG = object()
_SET_TAG = object()
_FROZENSET_TAG = object()
_DICT_TAG = object()
_OPAQUE_TAG = object()
_NONE_KEY = object()
_NAN_KEY = object()
_NA_KEY = object()
_NAT_KEY = object()


def missing_kind(value: Any) -> str | None:
    """Return which kind of missing value ``value`` is, or ``None`` if not missing.

    Args:
        value (Any): The value to classify.

    Returns:
        str | None: ``"none"``, ``"nan"``, ``"na"``, ``"nat"``, or ``None``.
    """
    if value is None:
        return "none"
    if value is pd.NA:
        return "na"
    if value is pd.NaT:
        return "nat"
    if isinstance(value, (float, np.floating)) and value != value:
        return "nan"
    if isinstance(value, (np.datetime64, np.timedelta64)) and np.isnat(value):
        return "nat"
    return None


_MISSING_KEYS = {
    "none": _NONE_KEY,
    "nan": _NAN_KEY,
    "na": _NA_KEY,
    "nat": _NAT_KEY,
}


def equality_key(value: Any, *, nested: bool = False) -> Any:
    """Return a hashable stand-in that keeps Python's ``==`` semantics.

    A value that is not equal to itself (``NaN``, ``NaT``, ``pd.NA``) is keyed
    by identity inside containers, because Python compares container elements
    with an identity check before equality. At the top level it is keyed by
    missing kind, so ``NaN`` matches ``NaN`` while other missing kinds stay
    distinct. Container kinds have separate tags. An otherwise unhashable
    opaque value falls back to its type name and ``repr``.

    Args:
        value (Any): Value to normalize.
        nested (bool): Whether the value sits inside a container. Defaults to False.

    Returns:
        Any: A hashable value whose ``==`` matches Python's ``==`` on the inputs.
    """
    kind = missing_kind(value)
    if kind is not None:
        if nested:
            return (_IDENTITY_TAG, id(value))
        return _MISSING_KEYS[kind]
    if isinstance(value, np.ndarray):
        if value.ndim == 0:
            return equality_key(value.item(), nested = nested)
        return (
            _LIST_TAG,
            tuple(equality_key(item, nested = True) for item in value.tolist()),
        )
    if isinstance(value, list):
        return (
            _LIST_TAG,
            tuple(equality_key(item, nested = True) for item in value),
        )
    if isinstance(value, tuple):
        return (
            _TUPLE_TAG,
            tuple(equality_key(item, nested = True) for item in value),
        )
    if isinstance(value, set):
        return (_SET_TAG, frozenset(equality_key(item, nested = True) for item in value))
    if isinstance(value, frozenset):
        return (
            _FROZENSET_TAG,
            frozenset(equality_key(item, nested = True) for item in value),
        )
    if isinstance(value, dict):
        items = [
            (equality_key(key, nested = True), equality_key(item, nested = True))
            for key, item in value.items()
        ]
        try:
            return (_DICT_TAG, frozenset(items))
        except TypeError:
            return (_DICT_TAG, tuple(sorted(items, key = repr)))
    try:
        hash(value)
    except TypeError:
        return (_OPAQUE_TAG, type(value).__qualname__, repr(value))
    return value


def cache_value_key(value: Any) -> str:
    """Convert a cache lookup value into a collision-free JSON object key.

    Plain strings that do not begin with the internal tag prefix are returned
    unchanged to preserve compatibility with string-keyed caches. All other
    types (booleans, integers, floats, null sentinels, bytes, containers, and
    arbitrary objects) are prefixed with a type tag so semantically distinct
    values such as ``1``, ``1.0``, ``"1"``, and ``True`` never collide.

    Args:
        value (Any): Value to normalize.

    Returns:
        str: The normalized collision-free key.
    """
    if isinstance(value, str):
        if value.startswith(_KEY_TAG):
            return f"{_KEY_TAG}str:{value}"
        return value

    if value is None:
        return f"{_KEY_TAG}none"

    if value is pd.NA:
        return f"{_KEY_TAG}pd_na"

    if value is pd.NaT:
        return f"{_KEY_TAG}pd_nat"

    if isinstance(value, (bool, np.bool_)):
        return f"{_KEY_TAG}bool:{'1' if bool(value) else '0'}"

    if isinstance(value, (int, np.integer)):
        return f"{_KEY_TAG}int:{int(value)}"

    if isinstance(value, (float, np.floating)):
        fval = float(value)
        if math.isnan(fval):
            return f"{_KEY_TAG}float:nan"
        if math.isinf(fval):
            return f"{_KEY_TAG}float:inf" if fval > 0 else f"{_KEY_TAG}float:-inf"
        if fval == 0.0:
            fval = 0.0
        return f"{_KEY_TAG}float:{repr(fval)}"

    if isinstance(value, bytes):
        return f"{_KEY_TAG}bytes:{value.hex()}"

    if isinstance(value, tuple):
        return f"{_KEY_TAG}tuple:" + json.dumps([cache_value_key(v) for v in value])

    if isinstance(value, list):
        return f"{_KEY_TAG}list:" + json.dumps([cache_value_key(v) for v in value])

    if isinstance(value, np.ndarray):
        return f"{_KEY_TAG}ndarray:" + json.dumps([cache_value_key(v) for v in value.tolist()])

    if isinstance(value, set):
        return f"{_KEY_TAG}set:" + json.dumps(sorted(cache_value_key(v) for v in value))

    if isinstance(value, frozenset):
        return f"{_KEY_TAG}frozenset:" + json.dumps(sorted(cache_value_key(v) for v in value))

    if isinstance(value, dict):
        return f"{_KEY_TAG}dict:" + json.dumps(
            sorted([cache_value_key(k), cache_value_key(v)] for k, v in value.items())
        )

    return f"{_KEY_TAG}obj:{type(value).__module__}.{type(value).__qualname__}:{repr(value)}"


def _same_numeric_family(a: Any, b: Any) -> bool:
    """Return True when ``a`` and ``b`` have the same type or numeric family.

    Distinguishes booleans, integers, and floats so Python's cross-type
    equality (``1 == 1.0 == True``) never merges distinct cache entries.

    Args:
        a (Any): First key to compare.
        b (Any): Second key to compare.

    Returns:
        bool: True when both values share the same type or numeric family.
    """
    if type(a) is type(b):
        return True
    if isinstance(a, (bool, np.bool_)):
        return isinstance(b, (bool, np.bool_))
    if isinstance(a, (int, np.integer)):
        return isinstance(b, (int, np.integer)) and not isinstance(b, (bool, np.bool_))
    if isinstance(a, (float, np.floating)):
        return isinstance(b, (float, np.floating))
    return False


class _TypedKey:
    """Hash-equivalent probe that enforces numeric-family matching on dict lookup."""

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        """Wrap a lookup value for type-safe raw dictionary probing.

        Args:
            value (Any): Lookup value to wrap.
        """
        self.value = value

    def __hash__(self) -> int:
        """Return the wrapped value's hash so dict lookup hits the same bucket.

        Returns:
            int: Hash of the wrapped value.
        """
        return hash(self.value)

    def __eq__(self, other: object) -> bool:
        """Match only keys of the same type or numeric family.

        Args:
            other (object): Candidate dictionary key.

        Returns:
            bool: True when ``other`` matches in type/family and value.
        """
        return _same_numeric_family(self.value, other) and (
            self.value is other or self.value == other
        )


def _lookup_raw_key(cache: dict, value: Any) -> tuple[bool, Any]:
    """Look up a raw legacy key in an in-memory cache in O(1) without cross-matching.

    Args:
        cache (dict): Cache bucket to inspect.
        value (Any): Raw lookup value.

    Returns:
        tuple[bool, Any]: A ``(found, cached_value)`` pair.
    """
    if isinstance(value, str) and value.startswith(_KEY_TAG):
        return False, None

    try:
        return True, cache[_TypedKey(value)]
    except (KeyError, TypeError):
        return False, None


def _lookup_cache(cache: dict, value: Any) -> tuple[bool, Any]:
    """Look up a value in a cache using tagged, raw, and legacy string keys.

    Checks the collision-free tagged key from :func:`cache_value_key` first,
    then checks raw in-memory keys without cross-type matching, and finally
    falls back to the legacy ``str(value)`` key (read-only, for non-string
    values).

    Args:
        cache (dict): Cache bucket to inspect.
        value (Any): Value to look up.

    Returns:
        tuple[bool, Any]: A ``(found, cached_value)`` pair.
    """
    normalized_key = cache_value_key(value)
    if normalized_key in cache:
        return True, cache[normalized_key]

    found, cached = _lookup_raw_key(cache, value)
    if found:
        return True, cached

    if not isinstance(value, str):
        legacy_key = str(value)
        if legacy_key != normalized_key and legacy_key in cache:
            return True, cache[legacy_key]

    return False, None


def cache_has_value(cache: dict, value: Any) -> bool:
    """Check whether a cache holds a value under any supported key form.

    Lookup order is:

    1. Tagged key from :func:`cache_value_key`.
    2. Raw in-memory key without cross-type matching.
    3. Legacy ``str(value)`` key (read-only, for non-string values).

    Unhashable values simply count as absent for raw-key lookup.

    Args:
        cache (dict): Cache bucket to inspect.
        value (Any): Value to look up.

    Returns:
        bool: True when any supported key form is present.
    """
    found, _ = _lookup_cache(cache, value)
    return found


def cache_lookup_value(cache: dict, value: Any) -> Any:
    """Return a cached value, or ``value`` unchanged when absent.

    Lookup order is:

    1. Tagged key from :func:`cache_value_key`.
    2. Raw in-memory key without cross-type matching.
    3. Legacy ``str(value)`` key (read-only, for non-string values).

    Args:
        cache (dict): Cache bucket to read.
        value (Any): Value to look up.

    Returns:
        Any: The cached value, or ``value`` unchanged when the key is absent.
    """
    found, cached = _lookup_cache(cache, value)
    return cached if found else value
