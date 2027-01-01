"""Regression tests for audit fixes (BRK-001..006, BRK-009)."""

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import pytest

from bynat._internal import native_kernels
from bynat.cleaning._stats import fill_missing, get_hierarchical_stats
from bynat.cleaning._text import extract_keywords
from bynat.profiling import profile
from bynat.validation import NumericRange, validate
from bynat.validation._internal.details import sample_cell_values

pytestmark = pytest.mark.unit


def _run_modes(monkeypatch: pytest.MonkeyPatch, fn: Callable[[], Any]) -> tuple[Any, Any]:
    """Run ``fn()`` with the current native state and with native disabled."""
    native_result = fn() if native_kernels.NATIVE_AVAILABLE else None
    with monkeypatch.context() as mp:
        mp.setattr(native_kernels, "_native_ext", None)
        fallback_result = fn()
    return native_result, fallback_result


def test_brk001_hierarchical_mode_with_null_groups_preserves_na_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    df = pd.DataFrame(
        {
            "region": ["A", "A", None, None, "B", "B"],
            "sub": [None, None, "X", "X", "Y", None],
            "cat": ["foo", "foo", "bar", "bar", "baz", None],
        }
    )

    def _run():
        stats = get_hierarchical_stats(
            df,
            "cat",
            strategy="mode",
            hierarchy_cols=["region", "sub"],
        )
        filled = fill_missing(
            df,
            "cat",
            strategy="mode",
            hierarchy_cols=["region", "sub"],
        )
        return stats, filled

    native_out, fallback_out = _run_modes(monkeypatch, _run)
    for stats, filled in [out for out in (native_out, fallback_out) if out is not None]:
        level1 = stats.loc[stats["hierarchy_level"] == 1]
        assert any(pd.isna(key[0]) for key in level1["group_key"])
        assert filled.loc[5, "cat"] == "baz"
    if native_out is not None:
        pd.testing.assert_frame_equal(native_out[0], fallback_out[0])
        pd.testing.assert_frame_equal(native_out[1], fallback_out[1])


def test_brk002_numeric_range_int64_above_float64_precision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    df = pd.DataFrame(
        {
            "x": np.array(
                [9007199254740991, 9007199254740992, 9007199254740993],
                dtype=np.int64,
            )
        }
    )
    rule = NumericRange(
        "x",
        minimum=9007199254740992.0,
        maximum=9007199254740993.0,
        inclusive_minimum=True,
    )

    native_out, fallback_out = _run_modes(
        monkeypatch,
        lambda: validate(df, [rule]),
    )
    assert fallback_out.checks[0].violations[0].row_positions == (0, 2)
    if native_out is not None:
        assert native_out.checks[0].violations[0].row_positions == (0, 2)


def test_brk003_extract_keywords_collapses_spaces_between_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    df = pd.DataFrame({"text": ["bar foo baz"]})

    native_out, fallback_out = _run_modes(
        monkeypatch,
        lambda: extract_keywords(
            df,
            "text",
            remove_extracted=True,
            t1=["foo"],
            t2=["bar baz"],
        ),
    )
    assert fallback_out.loc[0, "text"] == ""
    if native_out is not None:
        assert native_out.loc[0, "text"] == ""
        pd.testing.assert_frame_equal(native_out, fallback_out)


def test_brk004_profile_median_with_infinities(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    df_sym = pd.DataFrame(
        {"sym": np.array([-np.inf, -np.inf, 0.0, np.inf, np.inf], dtype=np.float64)}
    )
    df_asym = pd.DataFrame(
        {"asym": np.array([-373.5, 2.5, np.inf], dtype=np.float64)}
    )

    native_sym, fallback_sym = _run_modes(monkeypatch, lambda: profile(df_sym))
    native_asym, fallback_asym = _run_modes(monkeypatch, lambda: profile(df_asym))
    assert fallback_sym.columns["sym"].stats["median"] == 0.0
    assert fallback_asym.columns["asym"].stats["median"] == 2.5
    if native_sym is not None:
        assert native_sym.columns["sym"].stats["median"] == 0.0
    if native_asym is not None:
        assert native_asym.columns["asym"].stats["median"] == 2.5


def test_brk005_numeric_range_float32_fallback_matches_native(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    df = pd.DataFrame({"x": np.array([0.1, 0.2, 0.3, 1.0, np.nan], dtype=np.float32)})
    rule = NumericRange("x", minimum=0.1, maximum=0.3)

    native_out, fallback_out = _run_modes(
        monkeypatch,
        lambda: validate(df, [rule]),
    )
    assert fallback_out.checks[0].violations[0].row_positions == (2, 3)
    if native_out is not None:
        assert native_out.checks[0].violations[0].row_positions == (2, 3)


def test_brk006_sample_cell_values_preserves_distinct_tail_objects() -> None:
    values = ["a"] * 64 + [1, 1.0, True, -0.0, 0.0]
    df = pd.DataFrame({"x": pd.Series(values, dtype=object)})
    row_positions = np.arange(len(values), dtype=np.intp)

    examples = sample_cell_values(df, (0,), row_positions, limit=5)

    assert examples == ["'a'", "1", "1.0", "True", "-0.0"]


def test_brk009_numeric_range_equal_exclusive_bounds_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    df = pd.DataFrame({"x": [5.0]})
    rule = NumericRange(
        "x",
        minimum=5,
        maximum=5,
        inclusive_minimum=False,
        inclusive_maximum=False,
    )

    native_out, fallback_out = _run_modes(
        monkeypatch,
        lambda: validate(df, [rule]),
    )
    assert "below minimum 5" in fallback_out.checks[0].violations[0].detail
    if native_out is not None:
        assert "below minimum 5" in native_out.checks[0].violations[0].detail
