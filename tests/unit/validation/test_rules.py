from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from bynat.validation import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
)
from bynat.validation.rules import NumericBound

pytestmark = pytest.mark.unit


def test_required_columns_normalizes_single_and_multiple_targets():
    assert RequiredColumns("id").columns == ("id",)
    assert RequiredColumns(["id", "name"]).columns == ("id", "name")
    assert RequiredColumns(("id", "name")).columns == ("id", "name")
    assert set(RequiredColumns({"id", "name"}).columns) == {"id", "name"}


def test_unordered_column_targets_are_sorted_for_deterministic_order():
    assert RequiredColumns({"b", "a"}).columns == ("a", "b")
    assert NotNull(frozenset({"d", "c"})).columns == ("c", "d")
    assert Unique({"b", "a"}).columns == ("a", "b")


def test_ordered_column_targets_preserve_order():
    assert RequiredColumns(["b", "a"]).columns == ("b", "a")
    assert Unique(("b", "a")).columns == ("b", "a")


def test_not_null_and_unique_normalize_targets():
    assert NotNull(["a", "b"]).columns == ("a", "b")
    assert Unique("id").columns == ("id",)
    assert Unique(["a", "b"], missing_policy="fail").missing_policy == "fail"


def test_rule_targets_are_immutable():
    rule = RequiredColumns(["a"])
    with pytest.raises(FrozenInstanceError):
        rule.columns = ("b",)


def test_empty_targets_are_rejected():
    for factory in (RequiredColumns, NotNull, Unique):
        with pytest.raises(ValueError, match="at least one column"):
            factory([])


def test_integer_targets_are_accepted() -> None:
    assert RequiredColumns(0).columns == (0,)
    assert RequiredColumns([0, "category"]).columns == (0, "category")
    assert NotNull(1).columns == (1,)
    assert Unique([0, "category"]).columns == (0, "category")


def test_rule_targets_reject_unsupported_labels() -> None:
    for value in (True, 1.5, float("nan")):
        with pytest.raises(TypeError, match="column label must be str or int"):
            RequiredColumns(cast(Any, value))


def test_numeric_range_stores_bounds_and_flags():
    rule = NumericRange("value", minimum=0, maximum=10)
    assert rule.column == "value"
    assert rule.minimum == 0.0
    assert rule.maximum == 10.0
    assert rule.inclusive_minimum is True
    assert rule.inclusive_maximum is True
    assert rule.missing_policy == "ignore"


def test_numeric_range_preserves_large_integer_bounds_exactly():
    minimum = 2**53 + 1
    maximum = 2**60
    rule = NumericRange("value", minimum=minimum, maximum=maximum)
    assert rule.minimum == minimum
    assert rule.maximum == maximum
    assert isinstance(rule.minimum, int)
    assert isinstance(rule.maximum, int)


def test_numeric_range_preserves_float_bounds():
    rule = NumericRange("value", minimum=0.5, maximum=1.25)
    assert rule.minimum == 0.5
    assert rule.maximum == 1.25
    assert isinstance(rule.minimum, float)
    assert isinstance(rule.maximum, float)


def test_numeric_range_rejects_nan_bounds():
    with pytest.raises(ValueError, match="minimum must not be NaN"):
        NumericRange("value", minimum=float("nan"))
    with pytest.raises(ValueError, match="maximum must not be NaN"):
        NumericRange("value", maximum=float("nan"))


def test_numeric_range_keeps_infinite_bounds():
    rule = NumericRange("value", minimum=float("-inf"), maximum=float("inf"))
    assert rule.minimum == float("-inf")
    assert rule.maximum == float("inf")


def test_numeric_range_accepts_open_ended_and_exclusive_bounds():
    rule = NumericRange(
        "value",
        maximum=10,
        inclusive_minimum=False,
        inclusive_maximum=False,
        missing_policy="fail",
    )
    assert rule.minimum is None
    assert rule.maximum == 10.0
    assert rule.inclusive_minimum is False
    assert rule.inclusive_maximum is False
    assert rule.missing_policy == "fail"


def test_numeric_range_requires_at_least_one_bound():
    with pytest.raises(ValueError, match="at least one of minimum or maximum"):
        NumericRange("value")


def test_numeric_range_rejects_reversed_bounds():
    with pytest.raises(ValueError, match="minimum must not be greater"):
        NumericRange("value", minimum=10, maximum=0)


def test_numeric_range_rejects_non_real_or_boolean_bounds():
    with pytest.raises(TypeError, match="minimum must be a real number"):
        NumericRange("value", minimum=True)
    with pytest.raises(TypeError, match="maximum must be a real number"):
        NumericRange("value", maximum=cast(NumericBound, "10"))


def test_numeric_range_rejects_non_boolean_flags_and_multiple_columns():
    with pytest.raises(TypeError, match="inclusive_minimum must be a bool"):
        NumericRange("value", minimum=0, inclusive_minimum=0)
    with pytest.raises(ValueError, match="exactly one column"):
        NumericRange(["a", "b"], minimum=0)


def test_missing_policy_is_validated_where_supported():
    assert Unique("id", missing_policy="fail").missing_policy == "fail"
    assert (
        NumericRange("value", minimum=0, missing_policy="fail").missing_policy == "fail"
    )
    assert (
        AllowedValues("status", ["a"], missing_policy="fail").missing_policy == "fail"
    )
    with pytest.raises(ValueError, match="missing_policy"):
        Unique("id", missing_policy="skip")
    with pytest.raises(TypeError, match="missing_policy must be a string"):
        Unique("id", missing_policy=1)


def test_required_columns_and_not_null_have_no_missing_policy():
    with pytest.raises(TypeError):
        RequiredColumns("id", missing_policy="ignore")
    with pytest.raises(TypeError):
        NotNull("id", missing_policy="ignore")


def test_rules_are_frozen_value_objects():
    assert RequiredColumns("a") == RequiredColumns(["a"])
    assert hash(RequiredColumns("a")) == hash(RequiredColumns("a"))
    assert NumericRange("a", minimum=0) == NumericRange("a", minimum=0.0)
