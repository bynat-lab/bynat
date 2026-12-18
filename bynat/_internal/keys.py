"""Key normalization and lookup helpers shared across bynat packages."""

import json
import math
from typing import Any

import numpy as np
import pandas as pd

__all__ = [
    'dedupe_key',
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


def _lookup_raw_key(cache: dict, value: Any) -> tuple[bool, Any]:
    """Look up a raw legacy key in an in-memory cache without type cross-matching.

    Prevents Python's numeric/boolean equality (e.g., ``1 == 1.0 == True``) from
    matching a raw key of an incompatible category.

    Args:
        cache (dict): Cache bucket to inspect.
        value (Any): Raw lookup value.

    Returns:
        tuple[bool, Any]: A ``(found, cached_value)`` pair.
    """
    try:
        cached = cache[value]
    except (KeyError, TypeError):
        return False, None

    if isinstance(value, (bool, np.bool_)):
        allowed_types: tuple[type[Any], ...] = (bool, np.bool_)
        disallowed_types: tuple[type[Any], ...] = ()
    elif isinstance(value, (int, np.integer)):
        allowed_types = (int, np.integer)
        disallowed_types = (bool, np.bool_)
    elif isinstance(value, (float, np.floating)):
        allowed_types = (float, np.floating)
        disallowed_types = ()
    else:
        return True, cached

    for raw_key, raw_val in cache.items():
        if isinstance(raw_key, allowed_types) and not isinstance(raw_key, disallowed_types):
            if raw_key is value or raw_key == value:
                return True, raw_val
    return False, None


def cache_has_value(cache: dict, value: Any) -> bool:
    """Check whether a cache holds a value under either key form.

    The normalized key is tested first, so a value written by a previous run
    is found; the raw key is a fallback for caches written in memory by an
    older version. Unhashable values simply count as absent.

    Args:
        cache (dict): Cache bucket to inspect.
        value (Any): Value to look up.

    Returns:
        bool: True when either key is present.
    """
    if cache_value_key(value) in cache:
        return True

    found, _ = _lookup_raw_key(cache, value)
    return found


def cache_lookup_value(cache: dict, value: Any) -> Any:
    """Return a cached value, falling back to legacy in-memory keys.

    Args:
        cache (dict): Cache bucket to read.
        value (Any): Value to look up.

    Returns:
        Any: The cached value, or `value` unchanged when the key is absent.
    """
    normalized_key = cache_value_key(value)

    if normalized_key in cache:
        return cache[normalized_key]

    found, cached = _lookup_raw_key(cache, value)
    return cached if found else value
