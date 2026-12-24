import numpy as np
import pandas as pd
import pytest

from bynat.cleaning import BaseData, _stats

INVALID_MIN_SAMPLES = [
    pytest.param(True, id="bool-true"),
    pytest.param(False, id="bool-false"),
    pytest.param(0, id="zero"),
    pytest.param(-1, id="negative"),
    pytest.param(2.5, id="float"),
    pytest.param("5", id="string"),
]


@pytest.mark.parametrize("value", INVALID_MIN_SAMPLES)
def test_fill_missing_and_fill_missing_from_reject_invalid_min_samples(value):
    frame = pd.DataFrame({"g": ["a", "a"], "v": [1.0, None]})
    reference = pd.DataFrame({"g": ["a", "a"], "v": [1.0, 2.0]})

    with pytest.raises(ValueError, match="min_samples must be an integer"):
        _stats.fill_missing(frame, "v", hierarchy_cols="g", min_samples=value)

    with pytest.raises(ValueError, match="min_samples must be an integer"):
        _stats.fill_missing_from(frame, reference, "v", hierarchy_cols="g", min_samples=value)


def test_fill_missing_non_numeric_target_with_hierarchy_raises_typeerror():
    frame = pd.DataFrame({"g": ["a", "a", "b"], "label": ["x", None, "y"]})

    with pytest.raises(TypeError):
        _stats.fill_missing(frame, "label", strategy="median", hierarchy_cols=["g"])


def test_fill_missing_non_numeric_target_with_fallback_global_raises_typeerror():
    frame = pd.DataFrame({"g": ["a", "a", "b"], "label": ["x", None, "y"]})

    with pytest.raises(TypeError):
        _stats.fill_missing(frame, "label", strategy="median", fallback_global=True)


def test_fill_missing_non_numeric_target_without_source_raises_value_error():
    frame = pd.DataFrame({"g": ["a", "a", "b"], "label": ["x", None, "y"]})
    original = frame.copy(deep=True)

    with pytest.raises(ValueError, match="No imputation source configured"):
        _stats.fill_missing(frame, "label", strategy="median")

    pd.testing.assert_frame_equal(frame, original)


def test_fill_missing_non_numeric_all_nan_target_does_not_raise():
    frame = pd.DataFrame({"g": ["a", "a"], "label": [None, None]})

    result = _stats.fill_missing(frame, "label", strategy="median", hierarchy_cols=["g"])

    assert result["label"].isna().all()


def test_fill_missing_nonexistent_target_raises_value_error_with_suggestion():
    frame = pd.DataFrame({"g": ["a", "a"], "salary": [1.0, None], "w": [None, None]})
    original = frame.copy(deep=True)

    with pytest.raises(
        ValueError,
        match=r"Target column 'salery' does not exist in dataframe\. Did you mean 'salary'\?",
    ):
        _stats.fill_missing(frame, "salary", "salery", hierarchy_cols=["g"])

    with pytest.raises(
        ValueError,
        match=r"Target column 'salery' does not exist in dataframe\. Did you mean 'salary'\?",
    ):
        _stats.fill_missing(
            frame, "salery", hierarchy_cols=["g"], get_hierarchical_stats=True
        )

    pd.testing.assert_frame_equal(frame, original)


def test_fill_missing_empty_target_cols_warns_and_returns_unchanged_copy(caplog):
    frame = pd.DataFrame({"g": ["a", "a"], "v": [1.0, np.nan]})
    original = frame.copy(deep=True)

    with caplog.at_level("WARNING", logger="bynat.cleaning._stats"):
        result = _stats.fill_missing(frame, hierarchy_cols="g")

    assert result is not frame
    pd.testing.assert_frame_equal(result, original)
    assert "No valid target columns found for imputation." in caplog.text

    caplog.clear()
    with caplog.at_level("WARNING", logger="bynat.cleaning._stats"):
        result_with_stats, stats_df = _stats.fill_missing(
            frame, hierarchy_cols="g", get_hierarchical_stats=True
        )

    assert result_with_stats is not frame
    pd.testing.assert_frame_equal(result_with_stats, original)
    assert stats_df.empty
    assert "No valid target columns found for imputation." in caplog.text


def test_fill_missing_validation_order():
    frame = pd.DataFrame({"g": ["a", "a"], "v": [1.0, np.nan]})

    # 1. strategy before missing hierarchy_cols
    with pytest.raises(ValueError, match="Invalid strategy 'bogus'"):
        _stats.fill_missing(frame, "missing_t", strategy="bogus", hierarchy_cols="missing_h")

    # 2. missing hierarchy_cols before missing target
    with pytest.raises(ValueError, match="Hierarchy column 'missing_h' does not exist"):
        _stats.fill_missing(frame, "missing_t", hierarchy_cols="missing_h")

    # 3. missing imputation source before missing target (and before empty-target early return)
    with pytest.raises(ValueError, match="No imputation source configured"):
        _stats.fill_missing(frame, "missing_t")
    with pytest.raises(ValueError, match="No imputation source configured"):
        _stats.fill_missing(frame)

    # 4. missing target after imputation source
    with pytest.raises(ValueError, match="Target column 'missing_t' does not exist"):
        _stats.fill_missing(frame, "missing_t", fallback_global=True)


def test_fill_missing_rejects_unknown_strategy(tmp_path):
    frame = BaseData({"g": ["a", "a"], "v": [1.0, None]}, cache_dir=tmp_path)

    with pytest.raises(ValueError, match="Invalid strategy 'sum'"):
        frame.fill_missing("v", strategy="sum", hierarchy_cols="g")


def test_fill_missing_validates_min_samples(tmp_path):
    frame = BaseData({"g": ["a", "a"], "v": [1.0, None]}, cache_dir=tmp_path)

    with pytest.raises(ValueError, match="min_samples must be an integer greater than or equal to 1"):
        frame.fill_missing("v", hierarchy_cols="g", min_samples=0)

    with pytest.raises(ValueError, match="min_samples must be an integer greater than or equal to 1"):
        frame.fill_missing("v", hierarchy_cols="g", min_samples=-3)

    with pytest.raises(ValueError, match="min_samples must be an integer greater than or equal to 1"):
        frame.fill_missing("v", hierarchy_cols="g", min_samples=True)

    with pytest.raises(ValueError, match="min_samples must be an integer greater than or equal to 1"):
        frame.fill_missing("v", hierarchy_cols="g", min_samples="2")


@pytest.mark.parametrize("hierarchy_cols", [None, []], ids=["none", "empty-list"])
def test_fill_missing_without_imputation_source_raises_value_error(tmp_path, hierarchy_cols):
    for frame_data in (
        {"g": ["a", "a"], "v": [1.0, np.nan]},
        {"g": ["a", "a"], "v": [1.0, 2.0]},
    ):
        df = pd.DataFrame(frame_data)
        before = df.copy(deep=True)

        with pytest.raises(ValueError, match="No imputation source configured"):
            _stats.fill_missing(df, "v", hierarchy_cols=hierarchy_cols)

        with pytest.raises(ValueError, match="No imputation source configured"):
            df.bynat.fill_missing("v", hierarchy_cols=hierarchy_cols)

        base = BaseData(df, cache_dir=tmp_path)
        with pytest.raises(ValueError, match="No imputation source configured"):
            base.fill_missing("v", hierarchy_cols=hierarchy_cols)

        pd.testing.assert_frame_equal(df, before)


def test_fill_missing_empty_hierarchy_with_fallback_global_succeeds():
    df = pd.DataFrame({"g": ["a", "a"], "v": [10.0, np.nan]})
    result = df.bynat.fill_missing("v", hierarchy_cols=[], fallback_global=True)
    assert result["v"].tolist() == [10.0, 10.0]


@pytest.mark.parametrize(
    ("hierarchy_cols", "missing_name"),
    [
        pytest.param("missing_h", "missing_h", id="single-string"),
        pytest.param(["missing_h"], "missing_h", id="single-list"),
        pytest.param(["g", "missing_h"], "missing_h", id="partial-list"),
    ],
)
@pytest.mark.parametrize("fallback_global", [False, True], ids=["no-global", "with-global"])
def test_fill_missing_missing_hierarchy_column_raises_value_error(
    hierarchy_cols, missing_name, fallback_global
):
    df = pd.DataFrame({"g": ["a", "a"], "v": [1.0, np.nan]})
    before = df.copy(deep=True)

    with pytest.raises(ValueError, match=f"Hierarchy column '{missing_name}' does not exist"):
        _stats.fill_missing(
            df,
            "v",
            hierarchy_cols=hierarchy_cols,
            fallback_global=fallback_global,
        )

    pd.testing.assert_frame_equal(df, before)


def test_fill_missing_overlapping_target_and_hierarchy_raises_value_error():
    df = pd.DataFrame({"g": ["a", "a"], "v": [1.0, np.nan]})

    with pytest.raises(ValueError, match="target columns cannot overlap hierarchy columns"):
        _stats.fill_missing(df, "g", hierarchy_cols=["g"])
