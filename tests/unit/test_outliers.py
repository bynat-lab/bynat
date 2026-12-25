import pandas as pd
import pytest

from bynat.cleaning import _stats

INVALID_MIN_SAMPLES = [
    pytest.param(True, id="bool-true"),
    pytest.param(False, id="bool-false"),
    pytest.param(0, id="zero"),
    pytest.param(-1, id="negative"),
    pytest.param(2.5, id="float"),
    pytest.param("5", id="string"),
]


def _small_groups_frame():
    return pd.DataFrame(
        {
            "g": ["a"] * 4 + ["b"] * 4,
            "v": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 100.0],
        }
    )


@pytest.mark.parametrize(
    ("min_samples", "evaluated"),
    [
        pytest.param(6, True, id="exactly-min_samples"),
        pytest.param(7, False, id="above-min_samples"),
    ],
)
def test_handle_outliers_min_samples_boundary(min_samples, evaluated):
    frame = pd.DataFrame({"g": ["a"] * 6, "v": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]})
    result = _stats.handle_outliers(frame, "v", hierarchy_cols=["g"], min_samples=min_samples)
    assert bool(result["v"].isna().iloc[-1]) is evaluated


def test_min_samples_counts_only_non_null_observations():
    frame = pd.DataFrame({"g": ["a", "a", "a", "b", "b"], "v": [1.0, 3.0, None, 10.0, None]})
    result = _stats.fill_missing(frame, "v", hierarchy_cols=["g"], min_samples=2)
    assert result.loc[2, "v"] == 2.0
    assert pd.isna(result.loc[4, "v"])


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_methods_require_nonempty_hierarchy_or_global_fallback(method_name):
    frame = pd.DataFrame({"g": ["a"] * 6, "v": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]})
    method = getattr(_stats, method_name)
    for hierarchy_cols in ([], None):
        with pytest.raises(ValueError, match="No hierarchy columns provided"):
            method(frame, "v", hierarchy_cols=hierarchy_cols)
    result = method(frame, "v", hierarchy_cols=[], min_samples=6, fallback_global=True)
    if method_name == "handle_outliers":
        assert pd.isna(result.loc[5, "v"])
    else:
        assert 5 not in result.index


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_methods_validate_missing_hierarchy_with_suggestion(method_name):
    frame = pd.DataFrame({"group": ["a"] * 6, "v": [1, 2, 3, 4, 5, 100]})
    with pytest.raises(ValueError, match=r"grop.*Did you mean 'group'"):
        getattr(_stats, method_name)(frame, "v", hierarchy_cols=["grop"])


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_methods_warn_and_continue_with_valid_target(method_name):
    frame = pd.DataFrame({"g": ["a"] * 6, "v": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]})
    with pytest.warns(UserWarning, match=r"vv.*Did you mean 'v'") as caught:
        result = getattr(_stats, method_name)(
            frame, "v", "vv", hierarchy_cols=["g"], min_samples=6
        )
    assert len(caught) == 1
    if method_name == "handle_outliers":
        assert pd.isna(result.loc[5, "v"])
    else:
        assert 5 not in result.index


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_methods_raise_when_no_target_is_valid(method_name):
    frame = pd.DataFrame({"g": ["a"] * 6, "v": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]})
    with pytest.raises(ValueError, match="missing"):
        getattr(_stats, method_name)(frame, "missing", hierarchy_cols=["g"])
    with pytest.raises(ValueError, match="none supplied"):
        getattr(_stats, method_name)(frame, hierarchy_cols=["g"])


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_global_fallback_flags_empty_hierarchy_column_wide_outlier(method_name):
    frame = pd.DataFrame({"v": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]})
    result = getattr(_stats, method_name)(
        frame, "v", hierarchy_cols=[], min_samples=6, fallback_global=True
    )
    if method_name == "handle_outliers":
        assert pd.isna(result.loc[5, "v"])
    else:
        assert list(result.index) == [0, 1, 2, 3, 4]


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_global_fallback_flags_groups_too_small_for_hierarchy(method_name):
    frame = _small_groups_frame()
    result = getattr(_stats, method_name)(
        frame, "v", hierarchy_cols=["g"], min_samples=5, fallback_global=True
    )
    if method_name == "handle_outliers":
        assert pd.isna(result.loc[7, "v"])
        assert result.loc[:6, "v"].notna().all()
    else:
        assert 7 not in result.index
        assert list(result.index) == list(range(7))


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
def test_outlier_global_fallback_false_preserves_small_group_results(method_name):
    frame = _small_groups_frame()
    result = getattr(_stats, method_name)(
        frame, "v", hierarchy_cols=["g"], min_samples=5, fallback_global=False
    )
    pd.testing.assert_frame_equal(result, frame)


@pytest.mark.parametrize("method_name", ["handle_outliers", "drop_outliers"])
@pytest.mark.parametrize("value", INVALID_MIN_SAMPLES)
def test_outlier_methods_reject_invalid_min_samples(method_name, value):
    frame = pd.DataFrame({"g": ["a"] * 6, "v": [1, 2, 3, 4, 5, 100]})
    with pytest.raises(ValueError, match="min_samples"):
        getattr(_stats, method_name)(frame, "v", hierarchy_cols=["g"], min_samples=value)


@pytest.mark.parametrize("bad_target", [True, 123], ids=["bool-true", "int"])
def test_resolve_and_validate_rejects_non_string_target_names(bad_target):
    frame = pd.DataFrame({"g": ["a"] * 6, "v": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]})
    reference = pd.DataFrame({"g": ["a", "b"], "v": [1.0, 2.0]})

    for fn, args in (
        (_stats.fill_missing, (frame, "v", bad_target)),
        (_stats.fill_missing_from, (frame, reference, "v", bad_target)),
        (_stats.handle_outliers, (frame, "v", bad_target)),
        (_stats.drop_outliers, (frame, "v", bad_target)),
    ):
        with pytest.raises(TypeError, match=str(bad_target)):
            fn(*args, hierarchy_cols=["g"])
