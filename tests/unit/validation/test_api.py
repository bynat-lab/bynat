import importlib
import inspect
import typing

import pandas as pd
import pytest

import bynat.validation as validation_package
from bynat.validation import (
    RequiredColumns,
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
        "Matches",
        "DType",
        "Custom",
        "Rule",
    ]
    assert validate_module.__all__ == ["validate"]
    assert core_module.__all__ == ["run_validation"]
    assert internal_module.__all__ == [
        "ExampleOptions",
        "any_missing_mask",
        "append_examples",
        "collapse_whitespace",
        "collect_distinct_values",
        "describe_ambiguous_column",
        "describe_custom_error",
        "describe_custom_failed",
        "describe_duplicates",
        "describe_incompatible",
        "describe_missing",
        "describe_missing_column",
        "describe_wrong_dtype",
        "ensure_tuple",
        "has_unrepresentable_values",
        "infer_dtype_rule",
        "is_hashable_series",
        "is_real_numeric_dtype",
        "is_supported_allowed_value",
        "locate_single_column",
        "matches_dtype_kind",
        "missing_value_positions",
        "normalize_column_label",
        "normalize_column_sequence",
        "normalize_columns",
        "require_real",
        "resolve_column_positions",
        "sample_cell_values",
        "snapshot_allowed_values",
        "sort_distinct_values",
        "supports_allowed_rule",
        "unique_key_groups",
        "unique_violation_positions",
        "validate_frame_labels",
        "validate_missing_policy",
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
        "ValidationError",
    ]


def test_rules_module_does_not_export_allowed_value_alias():
    # AllowedValue is defined in _types and imported by rules for annotations;
    # it must not appear in rules.__all__ (only locally defined names).
    assert "AllowedValue" not in rules.__all__
    from bynat.validation._types import AllowedValue

    assert rules.AllowedValue is AllowedValue


def test_public_max_examples_default_matches_constant():
    from bynat.validation._types import (
        DEFAULT_MAX_ALLOWED_VALUES,
        DEFAULT_MAX_EXAMPLES,
        DEFAULT_MAX_ROWS,
    )

    assert (
        inspect.signature(validate).parameters["max_examples"].default
        == DEFAULT_MAX_EXAMPLES
    )
    assert (
        inspect.signature(validation_package.ValidationReport.summary)
        .parameters["max_rows"]
        .default
        == DEFAULT_MAX_ROWS
    )
    assert (
        inspect.signature(validation_package.suggest_rules)
        .parameters["max_allowed_values"]
        .default
        == DEFAULT_MAX_ALLOWED_VALUES
    )


def test_validate_public_signature():
    signature = inspect.signature(validate)
    assert list(signature.parameters) == [
        "df",
        "rules",
        "unique_examples",
        "max_examples",
    ]
    assert signature.parameters["df"].annotation is pd.DataFrame
    assert signature.parameters["rules"].annotation is not inspect.Parameter.empty
    assert (
        signature.parameters["unique_examples"].kind is inspect.Parameter.KEYWORD_ONLY
    )
    assert signature.parameters["unique_examples"].default is True
    assert signature.parameters["max_examples"].kind is inspect.Parameter.KEYWORD_ONLY
    assert signature.parameters["max_examples"].default == 3
    assert signature.return_annotation is results.ValidationReport
    assert validate.__module__ == "bynat.validation.validate"
    assert core_module.run_validation.__module__ == "bynat.validation._core"


def test_validate_facade_delegates_to_private_core(monkeypatch):
    sentinel = object()
    received = {}

    def fake_run_validation(df, rules, **kwargs):
        received.update(kwargs)
        return sentinel

    monkeypatch.setattr(core_module, "run_validation", fake_run_validation)
    assert validate(object(), [], unique_examples=False, max_examples=2) is sentinel
    assert received == {"unique_examples": False, "max_examples": 2}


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


def test_validate_accepts_rule_generators_for_supported_rules(frame):
    rule = RequiredColumns("id")
    report = validate(frame, (rule for rule in [rule]))
    assert report.passed is True
    assert [check.rule_type for check in report.checks] == ["RequiredColumns"]


def test_validate_module_does_not_expose_private_type_aliases():
    for alias in (
        "AllowedValue",
        "RuleArgs",
        "RuleSpec",
        "RuleKey",
        "AllowedScalar",
        "NumericBound",
    ):
        assert not hasattr(validate_module, alias)


def test_public_validation_functions_resolve_type_hints():
    validate_hints = typing.get_type_hints(validate_module.validate)
    suggest_hints = typing.get_type_hints(validation_package.suggest_rules)
    assert "return" in validate_hints
    assert "return" in suggest_hints
