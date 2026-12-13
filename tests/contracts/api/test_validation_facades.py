"""Contract tests for the validation facades on `BaseData` and `df.bynat`.

These tests cover facade parity and argument contracts only. The rule-family
evaluator behavior itself is covered by the validation unit/integration tests;
the five-family multi-rule integration cases are intentionally not duplicated
here.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Iterable
from typing import Any, cast, get_type_hints

import pandas as pd
import pytest

import bynat  # noqa: F401  registers the `df.bynat` accessor
from bynat._accessors import BynatAccessor
from bynat.cleaning import BaseData
from bynat.validation import (
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    ValidationReport,
    suggest_rules,
    validate,
)

pytestmark = pytest.mark.integration

ValidationRule = RequiredColumns | NotNull | Unique | NumericRange | AllowedValues

RULES: list[ValidationRule] = [
    RequiredColumns("id"),
    NotNull("age"),
    Unique("id"),
    NumericRange("age", minimum=18, maximum=99),
    AllowedValues("status", ["active", "paused"]),
]

# Duplicate index labels and a missing age value: reports must use positional
# row numbers, and the frame must not be modified by any facade.
FRAME = pd.DataFrame(
    {
        "id": [1, 1, 2, 3],
        "age": [17.0, 34.0, 41.0, None],
        "status": ["active", "paused", "unknown", "active"],
    },
    index=["a", "a", "b", "c"],
)


def base_validate(frame: pd.DataFrame, rules: Iterable[ValidationRule]) -> ValidationReport:
    return BaseData(frame).validate(rules)


def accessor_validate(frame: pd.DataFrame, rules: Iterable[ValidationRule]) -> ValidationReport:
    return frame.bynat.validate(rules)


def test_base_data_validate_matches_public_facade() -> None:
    expected = validate(FRAME, RULES)

    actual = base_validate(FRAME, RULES)

    assert isinstance(actual, ValidationReport)
    assert actual == expected
    assert [check.rule_index for check in actual.checks] == list(range(len(RULES)))


def test_accessor_validate_matches_public_facade() -> None:
    expected = validate(FRAME, RULES)

    actual = accessor_validate(FRAME, RULES)

    assert isinstance(actual, ValidationReport)
    assert actual == expected
    assert [check.rule_index for check in actual.checks] == list(range(len(RULES)))


def test_both_facades_agree_with_each_other() -> None:
    assert base_validate(FRAME, RULES) == accessor_validate(FRAME, RULES)


def test_duplicate_index_frame_is_unchanged_by_all_facades() -> None:
    before = FRAME.copy(deep = True)

    base_validate(FRAME, RULES)
    accessor_validate(FRAME, RULES)
    validate(FRAME, RULES)

    pd.testing.assert_frame_equal(FRAME, before)


def test_duplicate_index_report_uses_zero_based_positions() -> None:
    report = base_validate(FRAME, RULES)
    unique_check = next(check for check in report.checks if check.rule_type == "Unique")

    assert unique_check.passed is False
    assert tuple(unique_check.violations[0].row_positions) == (1,)
    assert unique_check.violations[0].row_positions != ("a",)
    assert all(isinstance(position, int) for position in unique_check.violations[0].row_positions)


def test_empty_rules_raise_the_public_function_errors() -> None:
    expected = _expect_error(validate, FRAME, [])

    with pytest.raises(type(expected), match=re.escape(str(expected))):
        base_validate(FRAME, [])


def test_non_rule_elements_raise_the_public_function_errors() -> None:
    invalid = cast(Iterable[ValidationRule], [RequiredColumns("id"), "not-a-rule"])
    expected = _expect_error(validate, FRAME, invalid)

    with pytest.raises(type(expected), match=re.escape(str(expected))):
        base_validate(FRAME, invalid)


def test_non_iterable_rules_raise_the_public_function_errors() -> None:
    invalid = cast(Any, RequiredColumns("id"))
    expected = _expect_error(validate, FRAME, invalid)

    with pytest.raises(type(expected), match=re.escape(str(expected))):
        base_validate(FRAME, invalid)


def test_invalid_rules_raise_the_same_error_through_both_facades() -> None:
    for bad in (
        [],
        [RequiredColumns("id"), "not-a-rule"],
        RequiredColumns("id"),
    ):
        bad_arg = cast(Any, bad)

        with pytest.raises(Exception) as public_error:
            validate(FRAME, bad_arg)
        with pytest.raises(Exception) as base_error:
            base_validate(FRAME, cast(Iterable[ValidationRule], bad_arg))
        with pytest.raises(Exception) as accessor_error:
            accessor_validate(FRAME, cast(Iterable[ValidationRule], bad_arg))

        assert type(public_error.value) is type(base_error.value)
        assert type(public_error.value) is type(accessor_error.value)
        assert str(public_error.value) == str(base_error.value)
        assert str(public_error.value) == str(accessor_error.value)


def _expect_error(func: Any, frame: Any, rules: Any) -> Exception:
    with pytest.raises(Exception) as error:
        func(frame, rules)
    return error.value


def test_inplace_is_rejected_on_both_facades() -> None:
    with pytest.raises(TypeError, match="unexpected keyword argument 'inplace'"):
        BaseData(FRAME).validate(RULES, inplace = True)  # type: ignore[call-overload]

    with pytest.raises(TypeError, match="unexpected keyword argument 'inplace'"):
        FRAME.bynat.validate(RULES, inplace = True)


def _assert_example_options(signature: inspect.Signature) -> None:
    for name, default in (("unique_examples", True), ("max_examples", 3)):
        parameter = signature.parameters[name]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        assert parameter.default is default


def test_facade_signatures_expose_rules_options_and_return_validation_report() -> None:
    public_signature = inspect.signature(validate)
    assert list(public_signature.parameters) == [
        "df",
        "rules",
        "unique_examples",
        "max_examples",
    ]
    assert "inplace" not in public_signature.parameters
    _assert_example_options(public_signature)
    assert get_type_hints(validate)["return"] is ValidationReport

    base_signature = inspect.signature(BaseData.validate)
    assert list(base_signature.parameters) == [
        "self",
        "rules",
        "unique_examples",
        "max_examples",
    ]
    assert "inplace" not in base_signature.parameters
    _assert_example_options(base_signature)

    accessor_signature = inspect.signature(BynatAccessor.validate)
    assert list(accessor_signature.parameters) == [
        "self",
        "rules",
        "unique_examples",
        "max_examples",
    ]
    assert "inplace" not in accessor_signature.parameters
    _assert_example_options(accessor_signature)

    base_hints = get_type_hints(BaseData.validate)
    public_hints = get_type_hints(validate)
    assert base_hints["return"] is ValidationReport
    assert base_hints["rules"] == public_hints["rules"]
    assert base_hints["rules"].__args__[0] == Iterable[
        RequiredColumns
        | NotNull
        | Unique
        | NumericRange
        | AllowedValues
        | Matches
        | DType
        | Custom
    ]
    assert get_type_hints(BaseData.suggest_rules)["return"] == get_type_hints(suggest_rules)["return"]

    from bynat.validation import _core

    accessor_wrapped = getattr(BynatAccessor.validate, "__wrapped__", None)
    assert accessor_wrapped is _core.run_validation
    assert list(inspect.signature(accessor_wrapped).parameters) == [
        "df",
        "rules",
        "unique_examples",
        "max_examples",
    ]
