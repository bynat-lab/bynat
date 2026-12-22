from datetime import date
from typing import Any, cast

import pandas as pd
import pytest

from bynat.cleaning import BaseData
from bynat.validation import suggest_rules, validate

pytestmark = pytest.mark.unit


def _assert_plain_types(value):
    if isinstance(value, dict):
        for item in value.values():
            _assert_plain_types(item)
    elif isinstance(value, list):
        for item in value:
            _assert_plain_types(item)
    else:
        assert value is None or isinstance(value, (str, int, float, bool))


def _assert_schema_contract(schema, df):
    assert list(schema) == list(df.columns)
    for column_rules in schema.values():
        assert list(column_rules)[0] == "required"
        assert "matches" not in column_rules
        assert "custom" not in column_rules
        _assert_plain_types(column_rules)


def test_suggest_rules_round_trips_on_several_frames():
    frames = [
        pd.DataFrame({
            "id": [1, 2, 3],
            "name": ["a", "b", "c"],
            "score": [1.0, 2.0, 3.0],
            "flag": [True, False, True],
            "when": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "cat": pd.Categorical(["a", "b", "a"]),
            "note": pd.array(["x", "y", None], dtype="string"),
            "nullable_int": pd.array([1, None, 3], dtype="Int64"),
            "nullable_float": pd.array([1.5, None, 3.5], dtype="Float64"),
        }),
        pd.DataFrame({"a": [1, 2, None], "b": ["x", "x", "y"]}),
        pd.DataFrame({"empty": pd.Series([], dtype="int64")}),
    ]
    for df in frames:
        schema = suggest_rules(df)
        _assert_schema_contract(schema, df)
        assert validate(df, schema).passed is True


def test_suggest_rules_rule_order_and_required_dtype_not_null():
    df = pd.DataFrame({
        "id": [1, 2, 3],
        "note": ["a", "a", "b"],
        "score": [1.0, 2.0, 3.0],
    })
    schema = suggest_rules(df)

    assert list(schema["id"]) == ["required", "dtype", "not_null", "unique", "range"]
    assert schema["id"]["dtype"] == "integer"
    assert schema["id"]["range"] == {"minimum": 1, "maximum": 3}

    assert list(schema["note"]) == ["required", "dtype", "not_null"]
    assert schema["note"]["dtype"] == "string"

    assert list(schema["score"]) == ["required", "dtype", "not_null", "range"]
    assert schema["score"]["dtype"] == "float"


def test_suggest_rules_allowed_threshold_edges():
    three = pd.DataFrame({"status": ["a", "a", "b", "b", "c", "c", "a"]})
    four = pd.DataFrame({"status": ["a", "a", "b", "b", "c", "c", "d"]})

    three_schema = suggest_rules(three)
    assert "allowed" in three_schema["status"]
    assert three_schema["status"]["allowed"] == ["a", "b", "c"]

    four_schema = suggest_rules(four)
    assert "allowed" not in four_schema["status"]

    capped_three = suggest_rules(three, max_allowed_values=3)
    assert "allowed" in capped_three["status"]
    capped_four = suggest_rules(four, max_allowed_values=3)
    assert "allowed" not in capped_four["status"]
    assert "allowed" not in suggest_rules(three, max_allowed_values=0)["status"]


def test_suggest_rules_unique_float_exception_and_minimum_size():
    distinct_int = pd.DataFrame({"value": [1, 2, 3]})
    distinct_float = pd.DataFrame({"value": [1.5, 2.5, 3.5]})
    one_value = pd.DataFrame({"value": [5, None, None]})
    with_missing = pd.DataFrame({"value": pd.array([1, 2, None], dtype="Int64")})

    assert "unique" in suggest_rules(distinct_int)["value"]
    assert "unique" not in suggest_rules(distinct_float)["value"]
    assert "unique" not in suggest_rules(one_value)["value"]
    assert "unique" in suggest_rules(with_missing)["value"]


def test_suggest_rules_unique_unhashable_values_are_not_unique():
    df = pd.DataFrame({"value": [[1], [2], [3]]})

    assert "unique" not in suggest_rules(df)["value"]


def test_suggest_rules_defers_cleaning_high_cardinality_object_values(monkeypatch):
    from bynat.validation import _suggestions

    df = pd.DataFrame({"value": pd.Series([f"value-{index}" for index in range(100)], dtype=object)})

    def fail_cleaning(value):
        raise AssertionError(f"clean_scalar called for {value!r}")

    monkeypatch.setattr(_suggestions, "clean_scalar", fail_cleaning)
    assert suggest_rules(df, max_allowed_values=10) == {
        "value": {
            "required": True,
            "dtype": "string",
            "not_null": True,
            "unique": True,
        }
    }


def test_suggest_rules_omits_allowed_when_cleaning_raises_type_error():
    class UnconvertibleInt(int):
        """An int subclass whose ``__int__`` conversion always fails."""

        def __int__(self) -> int:
            raise TypeError("cannot convert to int")

    df = pd.DataFrame({"value": pd.Series([UnconvertibleInt(1)] * 3, dtype=object)})

    assert suggest_rules(df) == {"value": {"required": True, "not_null": True}}


def test_suggest_rules_range_numeric_non_bool():
    df = pd.DataFrame({
        "integer": [1, 2, 3],
        "float": [1.5, 2.5, 3.5],
        "boolean": [True, False, True],
    })
    schema = suggest_rules(df)
    assert schema["integer"]["range"] == {"minimum": 1, "maximum": 3}
    assert schema["float"]["range"] == {"minimum": 1.5, "maximum": 3.5}
    assert "range" not in schema["boolean"]


def test_suggest_rules_dtype_mappings():
    df = pd.DataFrame({
        "bool": [True, False],
        "nullable_int": pd.array([1, None], dtype="Int64"),
        "nullable_float": pd.array([1.5, None], dtype="Float64"),
        "string": pd.array(["a", "b"], dtype="string"),
        "category": pd.Categorical(["a", "b"]),
        "when": pd.to_datetime(["2024-01-01", "2024-01-02"]),
        "object_strings": ["a", "b"],
        "mixed": [1, "x"],
    })
    schema = suggest_rules(df)
    assert schema["bool"]["dtype"] == "bool"
    assert schema["nullable_int"]["dtype"] == "integer"
    assert schema["nullable_float"]["dtype"] == "float"
    assert schema["string"]["dtype"] == "string"
    assert schema["category"]["dtype"] == "category"
    assert schema["when"]["dtype"] == "datetime"
    assert schema["object_strings"]["dtype"] == "string"
    assert "dtype" not in schema["mixed"]
    assert validate(df, schema).passed is True


def test_suggest_rules_empty_rows_only_required_and_dtype():
    df = pd.DataFrame({
        "integer": pd.Series([], dtype="int64"),
        "text": pd.Series([], dtype="string"),
        "object_empty": pd.Series([], dtype=object),
    })
    schema = suggest_rules(df)
    assert list(schema["integer"]) == ["required", "dtype"]
    assert schema["integer"]["dtype"] == "integer"
    assert list(schema["text"]) == ["required", "dtype"]
    assert schema["text"]["dtype"] == "string"
    assert list(schema["object_empty"]) == ["required", "dtype"]
    assert schema["object_empty"]["dtype"] == "string"
    assert validate(df, schema).passed is True


def test_suggest_rules_all_missing_object_typed_string():
    df = pd.DataFrame({"value": pd.Series([None, None], dtype=object)})
    schema = suggest_rules(df)
    assert schema["value"]["dtype"] == "string"
    assert "not_null" not in schema["value"]
    assert "unique" not in schema["value"]
    assert "allowed" not in schema["value"]
    assert validate(df, schema).passed is True


def test_suggest_rules_allows_mixed_object_column():
    df = pd.DataFrame({
        "value": pd.Series([1, "a", 1, "a", 1, "a", None], dtype=object)
    })
    schema = suggest_rules(df)
    assert "allowed" in schema["value"]
    assert schema["value"]["allowed"] == [1, "a"]
    assert validate(df, schema).passed is True


def test_suggest_rules_skips_allowed_for_object_dates():
    df = pd.DataFrame({
        "value": pd.Series([date(2024, 1, 1), date(2024, 1, 2)] * 3, dtype=object)
    })
    schema = suggest_rules(df)
    assert "allowed" not in schema["value"]
    assert validate(df, schema).passed is True


def test_suggest_rules_accepts_integer_columns():
    df = pd.DataFrame([[1, 2], [3, 4]], columns=[0, 1])
    schema = suggest_rules(df)
    assert list(schema) == [0, 1]
    assert validate(df, schema).passed is True


def test_suggest_rules_rejects_unsupported_column_labels():
    for columns in ([True], [1.5], [("a",)], [float("nan")]):
        df = pd.DataFrame([[1]], columns=columns)
        with pytest.raises(TypeError, match="column label must be str or int"):
            suggest_rules(df)


def test_suggest_rules_empty_frame_without_columns():
    assert suggest_rules(pd.DataFrame()) == {}


def test_suggest_rules_deterministic_and_non_mutating():
    df = pd.DataFrame({
        "id": [1, 2, 3],
        "status": ["a", "b", "a"],
        "score": [1.5, 2.5, 3.5],
    })
    before = df.copy(deep=True)
    first = suggest_rules(df)
    second = suggest_rules(df)
    assert first == second
    pd.testing.assert_frame_equal(df, before)


def test_suggest_rules_duplicate_columns_invalid():
    df = pd.DataFrame([[1, 2]], columns=["id", "id"])
    with pytest.raises(ValueError, match="duplicate column names"):
        suggest_rules(df)


def test_suggest_rules_invalid_options():
    df = pd.DataFrame({"id": [1]})
    with pytest.raises(TypeError, match="max_allowed_values"):
        suggest_rules(df, max_allowed_values=cast(Any, "20"))
    with pytest.raises(ValueError, match="non-negative"):
        suggest_rules(df, max_allowed_values=-1)


def test_suggest_rules_three_entry_points_equal():
    df = pd.DataFrame({
        "id": [1, 2, 3],
        "status": ["a", "b", "a"],
        "score": [1.5, 2.5, 3.5],
    })
    assert suggest_rules(df) == BaseData(df).suggest_rules()
    assert suggest_rules(df) == df.bynat.suggest_rules()
    assert validate(df, suggest_rules(df)).passed is True


def test_suggest_rules_no_matches_or_custom():
    df = pd.DataFrame({"code": ["a1", "b2", "c3"], "value": [1, 2, 3]})
    schema = suggest_rules(df)
    for column_rules in schema.values():
        assert "matches" not in column_rules
        assert "custom" not in column_rules


def test_suggest_rules_allowed_values_sorted_and_plain():
    df = pd.DataFrame({"status": ["b", "a", "c", "a", "b", "c", "a", "b"]})
    allowed = suggest_rules(df)["status"]["allowed"]
    assert allowed == ["a", "b", "c"]
    _assert_plain_types(allowed)
