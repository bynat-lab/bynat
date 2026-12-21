import os
import warnings

import numpy as np
import pandas as pd
import pytest

from bynat._internal import (
    NATIVE_AVAILABLE,
    compute_numeric_stats,
    native_kernels,
)
from bynat.cleaning._internal.hierarchy import hierarchical_outlier_masks
from bynat.cleaning._stats import fill_missing, get_hierarchical_stats
from bynat.cleaning._text import extract_keywords
from bynat.validation import NumericRange, validate

pytestmark = pytest.mark.unit


def test_native_extension_flag_matches_loaded_state():
    assert isinstance(NATIVE_AVAILABLE, bool)
    assert (native_kernels._native_ext is not None) is NATIVE_AVAILABLE
    expected_status = "loaded" if NATIVE_AVAILABLE else "unavailable"
    assert native_kernels.NATIVE_LOAD_STATUS == expected_status
    assert native_kernels.NATIVE_LOAD_ERROR is None
    if os.environ.get("BYNAT_VERIFY_FALLBACK") == "1":
        assert NATIVE_AVAILABLE is False
        assert native_kernels.NATIVE_LOAD_STATUS == "unavailable"
    elif os.environ.get("BYNAT_VERIFY_SITE_PACKAGES"):
        assert NATIVE_AVAILABLE is True
        assert native_kernels.NATIVE_LOAD_STATUS == "loaded"


def test_native_wrappers_return_none_when_extension_unavailable(monkeypatch):
    monkeypatch.setattr(native_kernels, "_native_ext", None)
    assert native_kernels.native_numeric_stats(np.array([1.0, 2.0])) is None
    assert (
        native_kernels.native_grouped_iqr_outliers(
            np.array([0, 0], dtype=np.int64),
            np.array([1.0, 2.0]),
            np.array([True, True]),
            1,
            1,
        )
        is None
    )
    assert native_kernels.native_first_literal_matches(["abc"], ["abc"]) is None
    assert native_kernels.native_remove_literal_keywords(["abc"], [["abc"]]) is None
    assert (
        native_kernels.native_hierarchical_modes(
            np.array([[0], [0]], dtype=np.int64),
            np.array([0, 0], dtype=np.int64),
            1,
            False,
        )
        is None
    )
    assert (
        native_kernels.native_numeric_range_scan(
            np.array([1.0, 2.0]),
            np.array([False, False]),
            0.0,
            True,
            5.0,
            True,
        )
        is None
    )


def test_compute_numeric_stats_matches_fallback(monkeypatch):
    frames = [
        pd.Series([1, 2, 0, 4, 100, 3, 2, 1], dtype=np.int64),
        pd.Series([1.5, np.nan, 0.0, 2.5, 3.5, 100.0, -50.0, 2.0], dtype=np.float64),
        pd.Series([1.0, 2.0, 3.0], dtype=np.float64),
        pd.Series([1.0, np.inf, 2.0, 3.0, 4.0], dtype=np.float64),
        pd.Series([np.nan, np.nan], dtype=np.float64),
    ]
    for series in frames:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            native_stats = compute_numeric_stats(series)
            with monkeypatch.context() as patch:
                patch.setattr(native_kernels, "_native_ext", None)
                py_stats = compute_numeric_stats(series)
        assert set(native_stats.keys()) == set(py_stats.keys())
        for key in native_stats:
            n_val = native_stats[key]
            p_val = py_stats[key]
            if isinstance(p_val, float):
                if np.isnan(p_val):
                    assert np.isnan(n_val)
                elif np.isinf(p_val):
                    assert n_val == p_val
                else:
                    assert n_val == pytest.approx(p_val, rel=1e-12, abs=1e-12)
            else:
                assert type(n_val) is type(p_val)
                assert n_val == p_val


def test_hierarchical_outlier_masks_matches_fallback(monkeypatch):
    rng = np.random.default_rng(7)
    values = rng.normal(loc=10.0, scale=1.0, size=60)
    values[0] = 100.0
    values[15] = -80.0
    values[30] = np.nan
    df = pd.DataFrame({
        "g1": ["A"] * 30 + ["B"] * 30,
        "g2": ["X"] * 15 + ["Y"] * 15 + ["X"] * 20 + [None] * 10,
        "val": values,
    })

    native_masks = list(hierarchical_outlier_masks(df, ["val"], ["g1", "g2"], min_samples=5))
    with monkeypatch.context() as patch:
        patch.setattr(native_kernels, "_native_ext", None)
        py_masks = list(hierarchical_outlier_masks(df, ["val"], ["g1", "g2"], min_samples=5))

    assert len(native_masks) == len(py_masks)
    for (n_col, n_mask), (p_col, p_mask) in zip(native_masks, py_masks):
        assert n_col == p_col
        np.testing.assert_array_equal(n_mask, p_mask)


def test_extract_keywords_literal_and_removal_matches_fallback(monkeypatch):
    df = pd.DataFrame({
        "text": [
            "Senior C++ and .NET Developer",
            "Cat and caterpillar toys",
            "Café latte with python",
            "BLUE suede shoes",
            None,
        ]
    })
    kwargs = {
        "lang": ["c++", ".net", "python"],
        "item": ["caterpillar", "cat", "blue"],
    }

    native_df = extract_keywords(df, "text", remove_extracted=True, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(native_kernels, "_native_ext", None)
        py_df = extract_keywords(df, "text", remove_extracted=True, **kwargs)

    pd.testing.assert_frame_equal(native_df, py_df)


@pytest.mark.parametrize("tie_breaker", ["sorted", "first"])
def test_hierarchical_mode_matches_fallback(monkeypatch, tie_breaker):
    df = pd.DataFrame({
        "region": ["North", "North", "North", "North", "South", "South", "South", None],
        "city": ["A", "A", "B", "B", "C", "C", "D", None],
        "cat": ["z", "a", "m", None, "b", "a", "x", "y"],
    })

    native_filled = fill_missing(
        df,
        "cat",
        strategy="mode",
        hierarchy_cols=["region", "city"],
        min_samples=2,
        tie_breaker=tie_breaker,
    )
    native_stats = get_hierarchical_stats(
        df,
        "cat",
        strategy="mode",
        hierarchy_cols=["region", "city"],
        tie_breaker=tie_breaker,
    )
    with monkeypatch.context() as patch:
        patch.setattr(native_kernels, "_native_ext", None)
        py_filled = fill_missing(
            df,
            "cat",
            strategy="mode",
            hierarchy_cols=["region", "city"],
            min_samples=2,
            tie_breaker=tie_breaker,
        )
        py_stats = get_hierarchical_stats(
            df,
            "cat",
            strategy="mode",
            hierarchy_cols=["region", "city"],
            tie_breaker=tie_breaker,
        )

    pd.testing.assert_frame_equal(native_filled, py_filled)
    pd.testing.assert_frame_equal(native_stats, py_stats)


def test_numeric_range_validation_matches_fallback(monkeypatch):
    df = pd.DataFrame({
        "f": [1.0, 2.0, 3.0, np.nan, -5.0, 10.0],
        "big": np.array(
            [0, (1 << 53) + 1, (1 << 53) + 2, 10, (1 << 53) + 1, 5],
            dtype=np.int64,
        ),
    })
    rules = [
        NumericRange("f", minimum=1.0, maximum=5.0, inclusive_minimum=False, inclusive_maximum=True),
        NumericRange("f", minimum=0.0, maximum=8.0, missing_policy="fail"),
        NumericRange("big", minimum=(1 << 53) + 1, maximum=(1 << 53) + 1),
    ]

    native_report = validate(df, rules=rules)
    with monkeypatch.context() as patch:
        patch.setattr(native_kernels, "_native_ext", None)
        py_report = validate(df, rules=rules)

    assert native_report == py_report
