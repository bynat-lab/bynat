import datetime
from collections.abc import Collection
from decimal import Decimal
from fractions import Fraction
from typing import cast

import numpy as np
import pytest

from bynat.validation import AllowedValues

pytestmark = pytest.mark.unit


class _MutableHashable:
    """Hashable container with mutable state, used as an unsupported candidate."""

    def __init__(self) -> None:
        self.values: list[int] = [1]

    def __hash__(self) -> int:
        return hash(tuple(self.values))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _MutableHashable) and self.values == other.values


class _MutableDate(datetime.date):
    """Mutable date subclass whose hash/equality depend on mutable state."""

    def __new__(cls, year, month, day, state="initial"):
        obj = super().__new__(cls, year, month, day)
        obj.state = state
        return obj

    def __hash__(self) -> int:
        return hash((datetime.date.__hash__(self), self.state))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _MutableDate) and self.state == other.state

    def mutate(self) -> None:
        self.state = "mutated"


class _MutableNumpyInt(np.int64):
    """Mutable NumPy integer subclass with hash/equality tied to state."""

    def __new__(cls, value, state="initial"):
        obj = super().__new__(cls, value)
        obj.state = state
        return obj

    def __hash__(self) -> int:
        return hash((int(self), self.state))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _MutableNumpyInt) and self.state == other.state

    def mutate(self) -> None:
        self.state = "mutated"


def test_allowed_values_stores_immutable_snapshot():
    values = ["a", "b"]
    rule = AllowedValues("status", values)
    assert rule.allowed_values == ("a", "b")
    values.append("c")
    assert rule.allowed_values == ("a", "b")


def test_allowed_values_rejects_mutable_or_unhashable_candidates():
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [["a"]])
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [(1, [2])])


def test_allowed_values_rejects_custom_hashable_mutable_candidate():
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [_MutableHashable()])
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [(1, _MutableHashable())])


def test_allowed_values_rejects_hash_changing_date_subclass():
    value = _MutableDate(2024, 1, 2)
    initial_hash = hash(value)
    value.mutate()
    assert hash(value) != initial_hash
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [value])
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [(value,)])


def test_allowed_values_rejects_hash_changing_numpy_scalar_subclass():
    value = _MutableNumpyInt(3)
    initial_hash = hash(value)
    assert value == _MutableNumpyInt(3)
    value.mutate()
    assert hash(value) != initial_hash
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [value])
    with pytest.raises(TypeError, match="immutable scalars or recursively immutable"):
        AllowedValues("status", [(value,)])


def test_allowed_values_accepts_supported_immutable_scalars_and_containers():
    values = [
        None,
        True,
        1,
        2.5,
        1 + 2j,
        "text",
        b"bytes",
        datetime.date(2024, 1, 2),
        datetime.datetime(2024, 1, 2, 3, 4, 5),
        datetime.time(3, 4, 5),
        datetime.timedelta(hours=1),
        Decimal("1.5"),
        Fraction(1, 2),
        np.int64(3),
        np.float64(4.5),
        (1, (2, 3)),
        frozenset({"a", "b"}),
    ]
    rule = AllowedValues("status", values)
    assert rule.allowed_values == tuple(values)


def test_allowed_values_accepts_empty_collection_and_set_input():
    assert AllowedValues("status", []).allowed_values == ()
    rule = AllowedValues("status", {"a", "b"})
    assert isinstance(rule.allowed_values, tuple)
    assert set(rule.allowed_values) == {"a", "b"}


def test_allowed_values_rejects_invalid_collections():
    for invalid in ("abc", b"abc", {"a": 1}, None, (value for value in ["a"])):
        with pytest.raises(TypeError, match="allowed_values must be"):
            AllowedValues("status", cast(Collection[object], invalid))
