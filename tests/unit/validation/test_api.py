import importlib
import inspect

import pandas as pd
import pytest

import bynat.validation as validation_package
from bynat.validation import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    results,
    rules,
    validate,
)

validate_module = importlib.import_module("bynat.validation.validate")
core_module = importlib.import_module("bynat.validation._core")
internal_module = importlib.import_module("bynat.validation._internal")

pytestmark = pytest.mark.unit


def test_validation_package_exports_exact_public_all():
    assert rules.__all__ == [
        "RequiredColumns",
        "NotNull",
        "Unique",
        "NumericRange",
        "AllowedValues",
        "AllowedValue",
    ]
    assert validate_module.__all__ == ["validate"]
    assert core_module.__all__ == ["validate"]
    assert internal_module.__all__ == [
        "normalize_columns",
        "validate_missing_policy",
        "require_real",
        "snapshot_allowed_values",
        "is_supported_allowed_value",
        "ensure_tuple",
    ]
    helper_names = set(internal_module.__all__)
    assert not helper_names & set(validation_package.__all__)
    assert not helper_names & set(rules.__all__)
    assert not helper_names & set(results.__all__)
    assert results.__all__ == [
        "ViolationReason",
        "Violation",
        "CheckResult",
        "ValidationReport",
    ]


def test_rules_module_exports_allowed_value_alias():
    assert "AllowedValue" in rules.__all__


def test_validate_public_signature():
    signature = inspect.signature(validate)
    assert list(signature.parameters) == ["df", "rules"]
    assert signature.parameters["df"].annotation is pd.DataFrame
    assert signature.parameters["rules"].annotation is not inspect.Parameter.empty
    assert signature.return_annotation is results.ValidationReport
    assert validate.__module__ == "bynat.validation.validate"
    assert core_module.validate.__module__ == "bynat.validation._core"


def test_validate_facade_delegates_to_private_core(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(validate_module, "_validate", lambda df, rules: sentinel)
    assert validate(object(), []) is sentinel


@pytest.fixture
def frame() -> pd.DataFrame:
    return pd.DataFrame({"id": [1, 2], "value": [1.0, 2.0], "status": ["a", "b"]})


def test_validate_rejects_non_dataframe(frame):
    with pytest.raises(TypeError, match="df must be a pandas.DataFrame"):
        validate([1, 2], [RequiredColumns("id")])


def test_validate_rejects_non_iterable_rules(frame):
    with pytest.raises(TypeError, match="rules must be an iterable"):
        validate(frame, 42)


def test_validate_rejects_string_rules(frame):
    with pytest.raises(TypeError, match="not a string"):
        validate(frame, "RequiredColumns")


def test_validate_rejects_single_rule(frame):
    with pytest.raises(TypeError, match="not a single rule"):
        validate(frame, RequiredColumns("id"))


def test_validate_rejects_empty_rule_collection(frame):
    with pytest.raises(ValueError, match="at least one rule"):
        validate(frame, [])


def test_validate_rejects_non_rule_element(frame):
    with pytest.raises(TypeError, match=r"rules\[1\] must be a rule object"):
        validate(frame, [RequiredColumns("id"), "not-a-rule"])


def test_validate_raises_not_implemented_for_valid_inputs(frame):
    rules = [
        RequiredColumns("id"),
        NotNull("value"),
        Unique("id"),
        NumericRange("value", minimum=0, maximum=10),
        AllowedValues("status", ["a", "b"]),
    ]
    with pytest.raises(NotImplementedError, match="Phase 3"):
        validate(frame, rules)


def test_validate_accepts_rule_generators_but_still_requires_evaluation(frame):
    rule = RequiredColumns("id")
    with pytest.raises(NotImplementedError, match="Phase 3"):
        validate(frame, (rule for rule in [rule]))
