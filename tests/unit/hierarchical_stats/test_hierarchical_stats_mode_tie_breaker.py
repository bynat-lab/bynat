import pandas as pd
import pytest

from bynat.cleaning import BaseData, _stats


def test_get_hierarchical_stats_mode_tie_breaker_default_sorted_and_first(tmp_path):
    frame = BaseData(
        {
            "group": ["x", "x", "x", "x", "x"],
            "label": ["Cherry", "Banana", "Apple", "Banana", "Apple"],
        },
        cache_dir=tmp_path,
    )
    before = frame.copy(deep=True)

    default_res = frame.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group"
    )
    sorted_res = frame.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group", tie_breaker="sorted"
    )
    first_res = frame.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group", tie_breaker="first"
    )
    mod_first_res = frame.get_hierarchical_stats(
        "label", strategy="mod", hierarchy_cols="group", tie_breaker="first"
    )

    assert default_res["statistic"].tolist() == ["Apple"]
    assert sorted_res["statistic"].tolist() == ["Apple"]
    assert first_res["statistic"].tolist() == ["Banana"]
    pd.testing.assert_frame_equal(default_res, sorted_res)
    pd.testing.assert_frame_equal(mod_first_res, first_res)
    pd.testing.assert_frame_equal(frame, before)


def test_get_hierarchical_stats_mode_tie_breaker_matches_on_non_tie():
    frame = pd.DataFrame(
        {
            "group": ["x", "x", "x", "y", "y", "y"],
            "label": ["Banana", "Apple", "Banana", "Z", "A", "A"],
        }
    )

    sorted_res = frame.bynat.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group", tie_breaker="sorted"
    )
    first_res = frame.bynat.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group", tie_breaker="first"
    )

    assert sorted_res["statistic"].tolist() == ["Banana", "A"]
    pd.testing.assert_frame_equal(sorted_res, first_res)


def test_get_hierarchical_stats_mode_tie_breaker_numeric_multilevel_and_null_group():
    frame = pd.DataFrame(
        {
            "region": ["b", "b", "a", "a", None, None],
            "sub": ["s1", "s1", "s1", "s1", "s2", "s2"],
            "val": [20, 10, 20, 10, 20, 10],
        }
    )

    sorted_res = _stats.get_hierarchical_stats(
        frame,
        "val",
        strategy=["median", "mode"],
        hierarchy_cols=["region", "sub"],
        tie_breaker="sorted",
    )
    first_res = _stats.get_hierarchical_stats(
        frame,
        "val",
        strategy=["median", "mode"],
        hierarchy_cols=["region", "sub"],
        tie_breaker="first",
    )

    sorted_modes = sorted_res.loc[sorted_res["strategy"] == "mode", "statistic"].tolist()
    first_modes = first_res.loc[first_res["strategy"] == "mode", "statistic"].tolist()
    assert sorted_modes == [10, 10, 10, 10, 10, 10]
    assert first_modes == [20, 20, 20, 20, 20, 20]

    sorted_medians = sorted_res.loc[sorted_res["strategy"] == "median"]
    first_medians = first_res.loc[first_res["strategy"] == "median"]
    pd.testing.assert_frame_equal(sorted_medians, first_medians)


def test_get_hierarchical_stats_mode_tie_breaker_categorical_order():
    frame = pd.DataFrame(
        {
            "group": ["x", "x", "x", "x"],
            "label": pd.Categorical(
                ["A", "Z", "A", "Z"],
                categories=["Z", "A"],
                ordered=True,
            ),
        }
    )

    sorted_res = frame.bynat.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group", tie_breaker="sorted"
    )
    first_res = frame.bynat.get_hierarchical_stats(
        "label", strategy="mode", hierarchy_cols="group", tie_breaker="first"
    )

    assert sorted_res["statistic"].tolist() == ["Z"]
    assert first_res["statistic"].tolist() == ["A"]


def test_get_hierarchical_stats_mode_tie_breaker_parity_across_surfaces(tmp_path):
    data = {
        "group": ["x", "x", "x", "x"],
        "label": ["Banana", "Apple", "Banana", "Apple"],
    }
    plain = pd.DataFrame(data)
    base = BaseData(data, cache_dir=tmp_path)

    for tie_breaker, expected in (("sorted", ["Apple"]), ("first", ["Banana"])):
        fn_res = _stats.get_hierarchical_stats(
            plain, "label", strategy="mode", hierarchy_cols="group", tie_breaker=tie_breaker
        )
        base_res = base.get_hierarchical_stats(
            "label", strategy="mode", hierarchy_cols="group", tie_breaker=tie_breaker
        )
        acc_res = plain.bynat.get_hierarchical_stats(
            "label", strategy="mode", hierarchy_cols="group", tie_breaker=tie_breaker
        )
        dict_res = plain.bynat.get_hierarchical_stats(
            "label",
            strategy="mode",
            hierarchy_cols="group",
            tie_breaker=tie_breaker,
            output_type=dict,
        )

        pd.testing.assert_frame_equal(fn_res, acc_res)
        pd.testing.assert_frame_equal(pd.DataFrame(base_res), acc_res)
        assert acc_res["statistic"].tolist() == expected
        assert dict_res["statistic"] == expected


@pytest.mark.parametrize(
    ("bad_value", "exc_type"),
    [
        pytest.param("last", ValueError, id="unknown-str"),
        pytest.param("", ValueError, id="empty-str"),
        pytest.param("FIRST", ValueError, id="uppercase-str"),
        pytest.param("sorted ", ValueError, id="trailing-space"),
        pytest.param(None, TypeError, id="none"),
        pytest.param(123, TypeError, id="int"),
        pytest.param(True, TypeError, id="bool"),
        pytest.param(["first"], TypeError, id="list"),
    ],
)
def test_get_hierarchical_stats_rejects_invalid_tie_breaker_before_groupby(
    monkeypatch, bad_value, exc_type
):
    frame = pd.DataFrame({"group": ["x", "x"], "value": [1.0, 2.0]})

    def unexpected_groupby(*args, **kwargs):
        pytest.fail("groupby must not run before tie_breaker validation")

    monkeypatch.setattr(pd.DataFrame, "groupby", unexpected_groupby)

    with pytest.raises(exc_type, match="tie_breaker"):
        _stats.get_hierarchical_stats(
            frame,
            "value",
            strategy="median",
            hierarchy_cols="group",
            tie_breaker=bad_value,
        )
