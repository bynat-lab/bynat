import typing
import warnings

import numpy as np
import pandas as pd
import pytest

from bynat._accessors.dataframe import BynatAccessor
from bynat.cleaning.base import BaseData
from bynat.validation import (
    AllowedValues,
    CheckResult,
    Custom,
    Unique,
    Violation,
    suggest_rules,
    validate,
)
from bynat.validation._types import ColumnRuleMap

pytestmark = pytest.mark.unit


def _rule_keys(spec: object) -> set[str]:
    if isinstance(spec, str):
        return {spec}
    if isinstance(spec, dict):
        return set(spec)
    keys: set[str] = set()
    if isinstance(spec, (list, tuple)):
        for item in spec:
            if isinstance(item, str):
                keys.add(item)
            elif isinstance(item, dict):
                keys.update(item)
    return keys


def test_suggest_rules_complex128_omits_range_without_complex_warning():
    df = pd.DataFrame({"z": np.array([1 + 2j, 3 + 4j, 5 + 6j], dtype=np.complex128)})
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = suggest_rules(df)

    complex_warnings = [w for w in caught if "ComplexWarning" in type(w.message).__name__]
    assert complex_warnings == []
    assert "range" not in _rule_keys(schema["z"])
    assert validate(df, schema).passed is True


def test_suggest_rules_unhashable_object_column_omits_unique():
    df = pd.DataFrame({"items": [[1], [2], [3]]})
    schema = suggest_rules(df)
    assert "unique" not in _rule_keys(schema["items"])
    assert validate(df, schema).passed is True


def test_suggest_rules_object_column_with_infinities_omits_allowed():
    df = pd.DataFrame({"vals": pd.Series([float("inf"), float("-inf"), 1.0], dtype=object)})
    schema = suggest_rules(df)
    assert "allowed" not in _rule_keys(schema["vals"])
    assert validate(df, schema).passed is True


def test_suggest_rules_bool_and_int_columns_raises_type_error():
    df = pd.DataFrame([[10, 30], [20, 40]], columns=[1, True])
    with pytest.raises(TypeError, match="column label must be str or int"):
        suggest_rules(df)


def test_composite_unique_integer_columns_formats_examples_without_np_int64():
    df = pd.DataFrame({"a": [1, 1, 2], "b": [10, 10, 20]})
    report = validate(df, [Unique(["a", "b"])])
    assert report.passed is False
    detail = report.checks[0].violations[0].detail
    assert detail is not None
    assert "np.int64" not in detail
    assert "(1, 10)" in detail


def test_violation_and_check_result_reject_invalid_field_types():
    with pytest.raises(TypeError):
        Violation("missing_value", ["a"], [True])
    with pytest.raises(ValueError):
        Violation("missing_value", ["a"], [-1])
    with pytest.raises(TypeError):
        Violation("missing_value", ["a"], [0], detail=123)

    with pytest.raises(TypeError):
        CheckResult(True, "NotNull", ["a"], True, [])
    with pytest.raises(ValueError):
        CheckResult(-1, "NotNull", ["a"], True, [])
    with pytest.raises(TypeError):
        CheckResult(0, 123, ["a"], True, [])


def test_failed_rows_include_originals_handles_unhashable_rows():
    report = validate(pd.DataFrame({"a": [1, 1, 2]}), [Unique("a")])
    unhashable_df = pd.DataFrame({"a": [[1], [1], 2]})
    failed = report.failed_rows(unhashable_df, include_originals=True)
    assert len(failed) == 1
    assert failed["a"].tolist() == [[1]]


def test_allowed_values_rejects_mutable_np_void_scalar():
    with pytest.raises(TypeError):
        AllowedValues("col", [np.void(b"ab")])


def test_repeated_column_targets_in_unique_and_custom():
    df = pd.DataFrame({"a": [1, 1, 2]})

    unique_rule = Unique(["a", "a"])
    assert unique_rule.columns == ("a", "a")
    unique_report = validate(df, [unique_rule])
    assert unique_report.passed is False

    custom_rule = Custom(["a", "a"], lambda d: d.iloc[:, 0] > 1)
    assert custom_rule.columns == ("a", "a")
    custom_report = validate(df, [custom_rule])
    assert custom_report.passed is False


def test_validation_overloads_and_type_hints_resolve():
    assert len(typing.get_overloads(validate)) == 3
    assert len(typing.get_overloads(BaseData.validate)) == 3

    for target in (
        validate,
        suggest_rules,
        BaseData.validate,
        BaseData.suggest_rules,
        BynatAccessor.validate,
        BynatAccessor.suggest_rules,
        ColumnRuleMap,
    ):
        hints = typing.get_type_hints(target)
        assert hints
