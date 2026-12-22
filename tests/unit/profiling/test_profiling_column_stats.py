import math

import numpy as np
import pandas as pd
import pytest

from bynat._internal.column_stats import (
    compute_categorical_stats,
    compute_duplicate_rows,
)
from bynat.profiling import profile

_SINGLE_TYPE_INFERRED_LABELS: set[str] = {
    "integer",
    "floating",
    "decimal",
    "complex",
    "string",
    "unicode",
    "bytes",
    "boolean",
    "datetime64",
    "datetime",
    "date",
    "timestamp",
    "timedelta64",
    "timedelta",
    "time",
    "period",
    "interval",
    "categorical",
    "empty",
}


def test_numeric_statistics():
    data = [10.0, 20.0, 20.0, 30.0, 0.0, 1000.0]
    df = pd.DataFrame({"num": data})
    rep = df.bynat.profile()
    col = rep.columns["num"]

    assert col.kind == "numeric"
    assert col.count == 6
    assert col.missing_count == 0
    assert col.distinct_count == 5
    assert not col.is_unique

    stats = col.stats
    assert stats["min"] == 0.0
    assert stats["max"] == 1000.0
    assert stats["zeros_count"] == 1
    assert pytest.approx(stats["zeros_proportion"]) == 1 / 6

    assert stats["mean"] == 180.0
    assert stats["median"] == 20.0
    assert stats["q25"] == 12.5
    assert stats["q75"] == 27.5
    assert stats["iqr"] == 15.0
    assert stats["std"] == pytest.approx(math.sqrt(161480.0), rel=1e-12)

    assert stats["outliers_count"] == 1


def test_categorical_and_text_statistics():
    df = pd.DataFrame(
        {
            "fruit": ["apple", "banana", "apple", "cherry", None],
        }
    )
    rep = df.bynat.profile()
    col = rep.columns["fruit"]

    assert col.kind == "categorical"
    assert col.count == 4
    assert col.missing_count == 1
    assert col.distinct_count == 3

    stats = col.stats
    assert stats["top"] == "apple"
    assert stats["top_frequency"] == 2
    assert stats["top_proportion"] == 0.5
    assert stats["min_length"] == 5
    assert stats["max_length"] == 6
    assert stats["mean_length"] == (5 + 6 + 5 + 6) / 4


def test_boolean_statistics():
    df = pd.DataFrame({"flag": [True, False, True, True, None]})
    rep = df.bynat.profile()
    col = rep.columns["flag"]

    assert col.kind == "boolean"
    assert col.count == 4
    assert col.missing_count == 1
    assert col.distinct_count == 2

    stats = col.stats
    assert stats["true_count"] == 3
    assert stats["false_count"] == 1
    assert stats["true_proportion"] == 0.75


def test_datetime_statistics():
    dates = pd.to_datetime(["2024-01-01 10:00:00", "2024-01-05 10:00:00", None])
    df = pd.DataFrame({"timestamp": dates})
    rep = df.bynat.profile()
    col = rep.columns["timestamp"]

    assert col.kind == "datetime"
    assert col.count == 2
    assert col.missing_count == 1
    assert col.distinct_count == 2

    stats = col.stats
    assert stats["min"] == "2024-01-01T10:00:00"
    assert stats["max"] == "2024-01-05T10:00:00"
    assert stats["range_days"] == pytest.approx(4.0)


def test_mixed_and_other_statistics():
    df = pd.DataFrame({"mixed": [1, "two", 3.0, "two"]})
    rep = df.bynat.profile()
    col = rep.columns["mixed"]

    assert col.kind == "other"
    assert isinstance(col.inferred_type, str)
    assert col.inferred_type not in _SINGLE_TYPE_INFERRED_LABELS
    assert col.count == 4
    assert col.distinct_count == 3

    stats = col.stats
    assert stats["top"] == "two"
    assert stats["top_frequency"] == 2
    assert stats["top_proportion"] == 0.5
    assert "min_length" not in stats or stats["min_length"] is None


def test_nullable_dtypes():
    df = pd.DataFrame(
        {
            "int_null": pd.Series([10, 20, None], dtype="Int64"),
            "float_null": pd.Series([1.5, None, 4.5], dtype="Float64"),
            "bool_null": pd.Series([True, False, None], dtype="boolean"),
            "str_null": pd.Series(["hello", "world", None], dtype="string"),
        }
    )
    rep = df.bynat.profile()

    assert rep.columns["int_null"].count == 2
    assert rep.columns["int_null"].missing_count == 1
    assert rep.columns["int_null"].stats["mean"] == 15.0

    assert rep.columns["float_null"].count == 2
    assert rep.columns["float_null"].missing_count == 1
    assert rep.columns["float_null"].stats["mean"] == 3.0

    assert rep.columns["bool_null"].count == 2
    assert rep.columns["bool_null"].missing_count == 1
    assert rep.columns["bool_null"].stats["true_count"] == 1

    assert rep.columns["str_null"].count == 2
    assert rep.columns["str_null"].missing_count == 1
    assert rep.columns["str_null"].stats["top_frequency"] == 1


def test_high_cardinality_string_lengths():
    values = [f"v_{i}" + ("x" * (i % 7)) for i in range(500)]
    df = pd.DataFrame({"high_card": pd.Series(values, dtype="object")})
    original = df.copy(deep=True)

    rep = profile(df)
    col = rep.columns["high_card"]
    expected_lengths = [len(v) for v in values]

    assert col.kind == "categorical"
    assert col.count == 500
    assert col.distinct_count == 500
    assert col.stats["min_length"] == min(expected_lengths)
    assert col.stats["max_length"] == max(expected_lengths)
    assert col.stats["mean_length"] == pytest.approx(
        sum(expected_lengths) / len(expected_lengths)
    )
    pd.testing.assert_frame_equal(df, original)


def test_low_cardinality_string_weighted_mean_length():
    # "a" (len 1) appears 9 times, "bbbbbb" (len 6) appears 1 time -> mean = 1.5
    values = ["a"] * 9 + ["bbbbbb"]
    df = pd.DataFrame({"low_card": pd.Series(values, dtype="object")})
    rep = profile(df)
    col = rep.columns["low_card"]

    assert col.kind == "categorical"
    assert col.count == 10
    assert col.distinct_count == 2
    assert col.stats["min_length"] == 1
    assert col.stats["max_length"] == 6
    assert col.stats["mean_length"] == pytest.approx(1.5)


def test_string_column_with_nulls_and_empty_string():
    values = ["", "abc", None, np.nan, pd.NA, "de"]
    df = pd.DataFrame({"text": pd.Series(values, dtype="object")})
    rep = profile(df)
    col = rep.columns["text"]

    assert col.kind == "categorical"
    assert col.count == 3
    assert col.missing_count == 3
    assert col.stats["min_length"] == 0
    assert col.stats["max_length"] == 3
    assert col.stats["mean_length"] == pytest.approx((0 + 3 + 2) / 3)


def test_empty_and_all_null_string_columns():
    empty_obj = pd.Series([], dtype="object")
    all_null_obj = pd.Series([None, np.nan, pd.NA], dtype="object")
    for s in (empty_obj, all_null_obj):
        stats = compute_categorical_stats(s)
        assert stats["min_length"] is None
        assert stats["max_length"] is None
        assert stats["mean_length"] is None

    df = pd.DataFrame(
        {
            "empty_str": pd.Series([], dtype=pd.StringDtype()),
            "all_null_str": pd.Series([None, pd.NA], dtype=pd.StringDtype()),
        }
    )
    rep = profile(df)
    for col_name in ("empty_str", "all_null_str"):
        col = rep.columns[col_name]
        assert col.count == 0
        assert col.stats.get("min_length") is None
        assert col.stats.get("max_length") is None
        assert col.stats.get("mean_length") is None


def test_mixed_type_object_column_length_stats_are_none():
    series = pd.Series(["a", 1, "bb"], dtype="object")
    stats = compute_categorical_stats(series)

    assert stats["min_length"] is None
    assert stats["max_length"] is None
    assert stats["mean_length"] is None


def test_categorical_with_unused_long_category():
    cat = pd.Categorical(
        ["hi", "there", "hi"],
        categories=["hi", "there", "unused_very_long_category_name"],
    )
    df = pd.DataFrame({"cat": cat})
    rep = profile(df)
    col = rep.columns["cat"]

    assert col.kind == "categorical"
    assert col.dtype == "category"
    assert col.stats["min_length"] == 2
    assert col.stats["max_length"] == 5
    assert col.stats["mean_length"] == pytest.approx((2 + 5 + 2) / 3)


def test_string_dtype_column_profile_and_immutability():
    df = pd.DataFrame(
        {"s": pd.Series(["alpha", "b", "gamma", None, "b"], dtype=pd.StringDtype())}
    )
    original = df.copy(deep=True)

    rep = profile(df)
    col = rep.columns["s"]

    assert col.kind == "categorical"
    assert col.dtype == str(pd.StringDtype())
    assert col.count == 4
    assert col.missing_count == 1
    assert col.distinct_count == 3
    assert col.stats["top"] == "b"
    assert col.stats["top_frequency"] == 2
    assert col.stats["top_proportion"] == pytest.approx(0.5)
    assert col.stats["min_length"] == 1
    assert col.stats["max_length"] == 5
    assert col.stats["mean_length"] == pytest.approx((5 + 1 + 5 + 1) / 4)
    pd.testing.assert_frame_equal(df, original)


def _assert_memory_and_immutability(
    df: pd.DataFrame, categorical_cols: list[str]
) -> None:
    original = df.copy(deep=True)
    expected_total_memory = int(df.memory_usage(deep=True).sum())
    before_col_memory = {
        col: int(df[col].memory_usage(deep=True)) for col in categorical_cols
    }

    rep = profile(df)

    after_total_memory = int(df.memory_usage(deep=True).sum())
    assert rep.dataset.memory_bytes == expected_total_memory
    assert after_total_memory == expected_total_memory
    for col in categorical_cols:
        assert int(df[col].memory_usage(deep=True)) == before_col_memory[col]
    pd.testing.assert_frame_equal(df, original)


def test_categorical_memory_and_immutability_unused_categories_5k_rows():
    values = ["alpha", "beta", "gamma"] * 1666 + ["alpha", "beta"]
    cat = pd.Categorical(
        values,
        categories=["alpha", "beta", "gamma", "unused_one", "unused_two"],
    )
    df = pd.DataFrame({"cat": cat})

    _assert_memory_and_immutability(df, ["cat"])


def test_categorical_memory_and_immutability_all_categories_unused():
    cat = pd.Categorical(
        [None, None, None, None],
        categories=["unused_a", "unused_b", "unused_c"],
    )
    df = pd.DataFrame({"cat": cat})

    _assert_memory_and_immutability(df, ["cat"])


def test_categorical_memory_and_immutability_mixed_columns():
    df = pd.DataFrame(
        {
            "int_col": [1, 2, 3, 4, 5],
            "float_col": [1.5, 2.5, 3.5, np.nan, 5.5],
            "str_col": pd.Series(["one", "two", "three", "four", "five"], dtype="string"),
            "cat_unordered": pd.Categorical(
                ["a", "b", "a", "c", "b"],
                categories=["a", "b", "c", "unused_u"],
                ordered=False,
            ),
            "cat_ordered": pd.Categorical(
                ["low", "mid", "high", "mid", "low"],
                categories=["low", "mid", "high", "unused_o"],
                ordered=True,
            ),
        }
    )

    _assert_memory_and_immutability(df, ["cat_unordered", "cat_ordered"])


def test_categorical_memory_and_immutability_ordered_categorical():
    cat = pd.Categorical(
        ["small", "medium", "large", "small"],
        categories=["small", "medium", "large", "xlarge"],
        ordered=True,
    )
    df = pd.DataFrame({"size": cat})

    _assert_memory_and_immutability(df, ["size"])


def test_categorical_memory_and_immutability_single_row():
    cat = pd.Categorical(
        ["only"],
        categories=["only", "unused"],
    )
    df = pd.DataFrame({"cat": cat})

    _assert_memory_and_immutability(df, ["cat"])


def test_categorical_memory_and_immutability_empty_frame():
    cat = pd.Categorical(
        [],
        categories=["a", "b", "c"],
    )
    df = pd.DataFrame({"cat": cat})
    original = df.copy(deep=True)
    expected_total_memory = int(df.memory_usage(deep=True).sum())
    expected_col_memory = int(df["cat"].memory_usage(deep=True))

    rep = profile(df)

    assert rep.dataset.memory_bytes == 0
    assert int(df.memory_usage(deep=True).sum()) == expected_total_memory
    assert int(df["cat"].memory_usage(deep=True)) == expected_col_memory
    pd.testing.assert_frame_equal(df, original)


def test_duplicate_rows_is_independent_of_column_count():
    values = [[1], [1.0], [1], [True]]
    single_column = pd.DataFrame({"values": values})
    with_constant_column = pd.DataFrame({"values": values, "context": ["x"] * 4})

    assert compute_duplicate_rows(single_column) == 3
    assert compute_duplicate_rows(with_constant_column) == 3
    assert int(single_column.duplicated().sum()) == 3


def test_duplicate_rows_treats_int_and_float_inside_lists_as_equal():
    df = pd.DataFrame({"values": [[1], [1.0], [1], [True]]})

    assert compute_duplicate_rows(df) == 3


def test_duplicate_rows_keeps_lists_and_tuples_apart():
    df = pd.DataFrame({"values": [[1], (1,), [1]]})

    assert compute_duplicate_rows(df) == 1


def test_duplicate_rows_counts_repeated_lists_and_dicts():
    df = pd.DataFrame(
        {
            "values": [{"a": 1, "b": [2]}, {"b": [2.0], "a": 1.0}],
            "context": ["same", "same"],
        }
    )

    assert compute_duplicate_rows(df) == 1


def test_duplicate_rows_treats_nan_inside_lists_as_equal():
    df = pd.DataFrame({"values": [[1], [np.nan], [1], [np.nan]]})

    assert compute_duplicate_rows(df) == 2


def test_duplicate_rows_keeps_nan_and_none_inside_lists_apart():
    df = pd.DataFrame({"values": [[np.nan], [None], [np.nan]]})

    assert compute_duplicate_rows(df) == 1


def test_duplicate_rows_handles_ndarray_cells():
    df = pd.DataFrame({"values": [np.array([1]), np.array([1.0])]})

    assert compute_duplicate_rows(df) == 1


def test_duplicate_rows_handles_unhashable_cells_without_a_known_kind():
    class UnhashableCell:
        __hash__ = None

        def __repr__(self) -> str:
            return "same-cell"

    df = pd.DataFrame(
        {"values": [UnhashableCell(), UnhashableCell()], "context": ["x", "x"]}
    )

    assert compute_duplicate_rows(df) == 1


def test_duplicate_rows_matches_pandas_for_hashable_frames():
    df = pd.DataFrame(
        {
            "numbers": pd.Series([1, 1.0, True, 2], dtype=object),
            "labels": ["same", "same", "same", "other"],
        }
    )

    assert compute_duplicate_rows(df) == int(df.duplicated().sum())


def test_duplicate_rows_leaves_the_input_frame_unchanged():
    values = [[1], [1.0], [True]]
    df = pd.DataFrame({"values": values, "context": ["x", "x", "x"]})

    assert compute_duplicate_rows(df) == 2
    assert df["values"].tolist() == values


def test_duplicate_rows_falls_back_when_the_probe_reports_hashable(monkeypatch):
    from bynat._internal import column_stats

    df = pd.DataFrame({"values": [[1], [1.0], [True]], "context": ["x"] * 3})
    monkeypatch.setattr(column_stats, "_unhashable_object_positions", lambda *_: [])

    assert compute_duplicate_rows(df) == 2


def test_duplicate_rows_matches_single_column_profile_when_unhashable():
    df = pd.DataFrame({"tags": [[1], [1.0], [True]], "other": ["same"] * 3})

    assert profile(df, ["tags"]).dataset.duplicate_rows == profile(df).dataset.duplicate_rows
