from typing import Any, cast

import pandas as pd
import pytest

import bynat  # noqa: F401  registers the df.bynat accessor
from bynat.cleaning import BaseData
from bynat.validation import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    validate,
)
from bynat.validation._schema import compile_schema

pytestmark = pytest.mark.unit


def test_compiles_each_key():
    assert compile_schema({"id": "required"}) == [RequiredColumns("id")]
    assert compile_schema({"id": "not_null"}) == [NotNull("id")]
    assert compile_schema({"id": "unique"}) == [Unique("id")]
    assert compile_schema({"age": {"range": (18, 99)}}) == [
        NumericRange("age", minimum=18, maximum=99)
    ]
    assert compile_schema({"status": {"allowed": ["active", "paused"]}}) == [
        AllowedValues("status", ["active", "paused"])
    ]


def test_accepts_true_and_none_arguments():
    assert compile_schema({"id": {"required": True, "not_null": None}}) == [
        RequiredColumns("id"),
        NotNull("id"),
    ]


def test_kwargs_passthrough():
    rules = compile_schema({
        "id": {"unique": {"missing_policy": "fail"}},
        "age": {
            "range": {
                "minimum": 18,
                "maximum": 99,
                "inclusive_minimum": False,
                "missing_policy": "fail",
            }
        },
        "status": {
            "allowed": {
                "values": ["active", "paused"],
                "missing_policy": "fail",
            }
        },
    })

    assert rules == [
        Unique("id", missing_policy="fail"),
        NumericRange(
            "age",
            minimum=18,
            maximum=99,
            inclusive_minimum=False,
            missing_policy="fail",
        ),
        AllowedValues(
            "status",
            ["active", "paused"],
            missing_policy="fail",
        ),
    ]


def test_range_tuple_with_none_bounds():
    assert compile_schema({"age": {"range": (None, 99)}}) == [
        NumericRange("age", maximum=99)
    ]
    assert compile_schema({"age": {"range": (18, None)}}) == [
        NumericRange("age", minimum=18)
    ]


def test_allowed_container_and_range_kwargs_variants():
    assert compile_schema({"status": {"allowed": ("active", "paused")}}) == [
        AllowedValues("status", ["active", "paused"])
    ]
    set_rule = compile_schema({"status": {"allowed": {"active", "paused"}}})[0]
    assert isinstance(set_rule, AllowedValues)
    assert set_rule.column == "status"
    assert len(set_rule.allowed_values) == 2
    assert set(set_rule.allowed_values) == {"active", "paused"}
    assert compile_schema({"age": {"range": {"maximum": 99}}}) == [
        NumericRange("age", maximum=99)
    ]
    assert compile_schema({
        "age": {"range": {"minimum": 18, "maximum": 99, "inclusive_maximum": False}}
    }) == [
        NumericRange(
            "age",
            minimum=18,
            maximum=99,
            inclusive_maximum=False,
        )
    ]


def test_order_follows_schema_and_specification():
    schema = {
        "id": ["unique", "not_null"],
        "age": {"range": (0, 120)},
        "status": {"allowed": ["active", "paused"]},
    }

    rules = compile_schema(schema)

    assert rules == [
        Unique("id"),
        NotNull("id"),
        NumericRange("age", minimum=0, maximum=120),
        AllowedValues("status", ["active", "paused"]),
    ]


def test_multi_key_dict_and_list_mixing():
    schema = {
        "id": {"unique": True, "not_null": True},
        "age": ["not_null", {"range": (0, 120)}],
    }

    assert compile_schema(schema) == [
        Unique("id"),
        NotNull("id"),
        NotNull("age"),
        NumericRange("age", minimum=0, maximum=120),
    ]


def test_schema_matches_explicit_rules_all_entry_points():
    frame = pd.DataFrame(
        {
            "id": [1, 1, 2, 3],
            "age": [17.0, 34.0, 41.0, None],
            "status": ["active", "paused", "unknown", "active"],
        },
        index=["a", "a", "b", "c"],
    )
    schema = {
        "id": ["required", "unique"],
        "age": ["not_null", {"range": (18, 99)}],
        "status": {"allowed": ["active", "paused"]},
    }
    explicit = [
        RequiredColumns("id"),
        Unique("id"),
        NotNull("age"),
        NumericRange("age", minimum=18, maximum=99),
        AllowedValues("status", ["active", "paused"]),
    ]

    expected = validate(frame, explicit)

    assert validate(frame, schema) == expected
    assert BaseData(frame).validate(schema) == expected
    assert frame.bynat.validate(schema) == expected
    assert frame.bynat.validate(explicit) == expected

    clean = pd.DataFrame({
        "id": [1, 2],
        "age": [30.0, 40.0],
        "status": ["active", "paused"],
    })
    assert validate(clean, schema) == validate(clean, explicit)


def test_unknown_key_suggests_closest():
    with pytest.raises(ValueError) as excinfo:
        compile_schema({"id": "uniqe"})

    message = str(excinfo.value)
    assert "Unknown rule 'uniqe' for column 'id'." in message
    assert "Did you mean 'unique'?" in message
    assert "Valid rule keys:" in message
    for key in ("required", "not_null", "unique", "range", "allowed"):
        assert key in message


def test_unknown_key_without_suggestion_lists_keys():
    with pytest.raises(ValueError) as excinfo:
        compile_schema({"id": "xyz"})

    message = str(excinfo.value)
    assert "Did you mean" not in message
    assert "Valid rule keys:" in message


def test_bad_range_args_name_column_and_key():
    with pytest.raises(TypeError, match="rule 'range' on column 'age'"):
        compile_schema({"age": {"range": 5}})


def test_empty_schema_raises():
    with pytest.raises(ValueError, match="at least one rule"):
        compile_schema({})


def test_column_without_rules_raises():
    with pytest.raises(ValueError, match="at least one rule"):
        compile_schema({"id": []})

    with pytest.raises(ValueError, match="at least one rule"):
        compile_schema({"id": {}})


def test_composite_unique_out_of_scope():
    with pytest.raises(ValueError, match="Composite keys are not supported"):
        compile_schema({"id": {"unique": ["a", "b"]}})


def test_allowed_mapping_requires_values():
    with pytest.raises(ValueError, match="'values'"):
        compile_schema({"status": {"allowed": {}}})


def test_compile_schema_rejects_non_mapping():
    with pytest.raises(TypeError, match="schema must be a mapping"):
        compile_schema(cast("Any", [RequiredColumns("id")]))


def test_compile_schema_accepts_integer_column_key():
    assert compile_schema({1: "required"}) == [RequiredColumns(1)]


def test_compile_schema_rejects_unsupported_column_key():
    for key in (True, 1.5, ("a",), float("nan")):
        with pytest.raises(TypeError, match="column label must be str or int"):
            compile_schema(cast("Any", {key: "required"}))


def test_compile_schema_rejects_bad_spec_item():
    with pytest.raises(TypeError, match="Invalid rule specification"):
        compile_schema({"id": [1, 2]})


def test_compile_schema_rejects_non_string_rule_key():
    with pytest.raises(TypeError, match="Rule keys must be strings"):
        compile_schema(cast("Any", {"id": {1: True}}))


def test_validate_still_rejects_single_rule_and_empty_collections():
    frame = pd.DataFrame({"id": [1]})

    with pytest.raises(TypeError, match="not a single rule"):
        validate(frame, cast("Any", RequiredColumns("id")))

    with pytest.raises(ValueError, match="at least one rule"):
        validate(frame, [])

    with pytest.raises(ValueError, match="at least one rule"):
        validate(frame, {})


def test_facades_accept_schema():
    frame = pd.DataFrame({"id": [1, 1], "age": [1.0, 2.0]})

    assert frame.bynat.validate({"id": "unique"}).passed is False
    assert BaseData(frame).validate({"id": "unique"}).passed is False
