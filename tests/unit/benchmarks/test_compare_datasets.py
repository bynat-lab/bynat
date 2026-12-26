"""Unit tests for deterministic benchmark dataset generation and hashing."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from benchmarks.compare.datasets import (
    DEFAULT_SEED,
    KEYWORD_DISTINCT_TEXTS,
    KEYWORD_FILLER_WORDS,
    KEYWORD_LIST,
    KEYWORD_MAX_WORDS,
    KEYWORD_MIN_WORDS,
    WORKLOAD_GENERATORS,
    WORKLOAD_SPECS,
    _portable_exp,
    _portable_log,
    generate_dataset,
    hash_dataframe,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("workload", list(WORKLOAD_GENERATORS.keys()))
def test_deterministic_generation_and_hashes(workload: str) -> None:
    df1, hash1 = generate_dataset(workload, rows=10_000, seed=DEFAULT_SEED)
    df2, hash2 = generate_dataset(workload, rows=10_000, seed=DEFAULT_SEED)

    assert len(hash1) == 64
    assert hash1 == hash2
    pd.testing.assert_frame_equal(
        df1,
        df2,
        check_exact=True,
        check_dtype=True,
        check_categorical=True,
    )


def test_distinct_hashes_across_row_counts() -> None:
    for workload in WORKLOAD_GENERATORS:
        _, h10k = generate_dataset(workload, rows=10_000, seed=DEFAULT_SEED)
        _, h100k = generate_dataset(workload, rows=100_000, seed=DEFAULT_SEED)
        assert h10k != h100k

    for workload in ("grouped_outliers", "keyword_extraction"):
        _, h100k = generate_dataset(workload, rows=100_000, seed=DEFAULT_SEED)
        _, h1m = generate_dataset(workload, rows=1_000_000, seed=DEFAULT_SEED)
        assert h100k != h1m


@pytest.mark.parametrize("workload", list(WORKLOAD_GENERATORS.keys()))
def test_schemas_dtypes_null_rates_and_cardinalities(workload: str) -> None:
    df, _ = generate_dataset(workload, rows=10_000, seed=DEFAULT_SEED)
    spec = WORKLOAD_SPECS[workload]

    assert list(df.columns) == [col.name for col in spec.columns]
    assert isinstance(df.index, pd.RangeIndex)
    assert len(df) == 10_000

    for col in spec.columns:
        series = df[col.name]
        if col.dtype == "category":
            assert isinstance(series.dtype, pd.CategoricalDtype)
        elif col.dtype == "datetime64[ns]":
            assert series.dtype == np.dtype("datetime64[ns]")
        else:
            assert str(series.dtype) == col.dtype

        actual_null_rate = float(series.isna().mean())
        if col.null_rate == 0.0:
            assert actual_null_rate == 0.0
        else:
            assert abs(actual_null_rate - col.null_rate) < 0.02

        if col.cardinality is not None:
            nunique = int(series.nunique(dropna=True))
            assert 1 <= nunique <= col.cardinality


def test_keyword_extraction_pool_constraints() -> None:
    assert len(KEYWORD_LIST) == 15
    df, _ = generate_dataset("keyword_extraction", rows=100_000, seed=DEFAULT_SEED)

    combined = set(df["title"].tolist()) | set(df["body"].dropna().tolist())
    assert len(combined) == KEYWORD_DISTINCT_TEXTS

    allowed_tokens = {
        tok for phrase in (KEYWORD_LIST + KEYWORD_FILLER_WORDS) for tok in phrase.split()
    }
    sample_texts = list(combined)[:500]
    for text in sample_texts:
        tokens = text.split()
        assert KEYWORD_MIN_WORDS <= len(tokens) <= 2 * KEYWORD_MAX_WORDS
        assert set(tokens).issubset(allowed_tokens)


def test_hash_dataframe_sensitivity_and_normalization() -> None:
    base = pd.DataFrame(
        {
            "a": pd.Series([1, 2, 3], dtype="int64"),
            "b": pd.Series([0.0, np.nan, 2.5], dtype="float64"),
            "c": pd.Series(["x", None, "z"], dtype="object"),
        },
        index=pd.RangeIndex(3),
    )
    base_hash = hash_dataframe(base)

    # Column order sensitivity
    assert hash_dataframe(base[["b", "a", "c"]]) != base_hash
    # Column name sensitivity
    assert hash_dataframe(base.rename(columns={"a": "a_renamed"})) != base_hash
    # Dtype sensitivity
    dtype_changed = base.copy()
    dtype_changed["a"] = dtype_changed["a"].astype("float64")
    assert hash_dataframe(dtype_changed) != base_hash
    # Index sensitivity
    idx_changed = base.copy()
    idx_changed.index = pd.RangeIndex(1, 4)
    assert hash_dataframe(idx_changed) != base_hash
    # Value sensitivity
    val_changed = base.copy()
    val_changed.loc[0, "a"] = 99
    assert hash_dataframe(val_changed) != base_hash

    # -0.0 / +0.0 and NaN / None canonicalization
    canonical = pd.DataFrame(
        {
            "a": pd.Series([1, 2, 3], dtype="int64"),
            "b": pd.Series([-0.0, float("nan"), 2.5], dtype="float64"),
            "c": pd.Series(["x", np.nan, "z"], dtype="object"),
        },
        index=pd.RangeIndex(3),
    )
    assert hash_dataframe(canonical) == base_hash


@pytest.mark.parametrize("bad_rows", [0, -1, 500, 50_000, True, False])
def test_unsupported_row_counts_raise_value_error(bad_rows: int) -> None:
    with pytest.raises(ValueError, match="Unsupported row count"):
        generate_dataset("grouped_outliers", rows=bad_rows)


def test_unknown_workload_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unknown workload"):
        generate_dataset("nonexistent_workload", rows=10_000)


def test_hash_dataframe_categorical_datetime_and_string_distinctions() -> None:
    cat_ordered = pd.DataFrame(
        {"c": pd.Categorical(["a", "b", None], categories=["a", "b"], ordered=True)}
    )
    cat_unordered = pd.DataFrame(
        {"c": pd.Categorical(["a", "b", None], categories=["a", "b"], ordered=False)}
    )
    cat_reordered = pd.DataFrame(
        {"c": pd.Categorical(["a", "b", None], categories=["b", "a"], ordered=True)}
    )
    assert hash_dataframe(cat_ordered) != hash_dataframe(cat_unordered)
    assert hash_dataframe(cat_ordered) != hash_dataframe(cat_reordered)

    dt_nat = pd.DataFrame(
        {"t": pd.Series([pd.Timestamp("2022-01-01"), pd.NaT], dtype="datetime64[ns]")}
    )
    dt_non_null = pd.DataFrame(
        {
            "t": pd.Series(
                [pd.Timestamp("2022-01-01"), pd.Timestamp("2022-01-02")],
                dtype="datetime64[ns]",
            )
        }
    )
    dt_utc = pd.DataFrame(
        {"t": dt_nat["t"].dt.tz_localize("UTC")}
    )
    assert hash_dataframe(dt_nat) != hash_dataframe(dt_non_null)
    assert hash_dataframe(dt_nat) != hash_dataframe(dt_utc)

    obj_none = pd.DataFrame({"s": pd.Series(["x", None], dtype="object")})
    obj_nan = pd.DataFrame({"s": pd.Series(["x", np.nan], dtype="object")})
    obj_na = pd.DataFrame({"s": pd.Series(["x", pd.NA], dtype="object")})
    str_col = pd.DataFrame({"s": pd.Series(["x", pd.NA], dtype="string")})
    assert hash_dataframe(obj_none) == hash_dataframe(obj_nan)
    assert hash_dataframe(obj_none) == hash_dataframe(obj_na)
    assert hash_dataframe(obj_none) != hash_dataframe(str_col)


def test_portable_math_matches_numpy_precision() -> None:
    xs = np.linspace(-20.0, 20.0, 1000)
    assert np.allclose(_portable_exp(xs), np.exp(xs), rtol=1e-12, atol=0.0)
    us = np.linspace(1e-12, 1.0, 1000)
    assert np.allclose(_portable_log(us), np.log(us), rtol=0.0, atol=2e-12)
