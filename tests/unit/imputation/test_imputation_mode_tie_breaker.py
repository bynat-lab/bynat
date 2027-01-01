import pandas as pd
import pytest

from bynat.cleaning import BaseData, _stats

INVALID_TIE_BREAKERS = [
    pytest.param("last", ValueError, id="unknown-str"),
    pytest.param("", ValueError, id="empty-str"),
    pytest.param("FIRST", ValueError, id="uppercase-str"),
    pytest.param(None, TypeError, id="none"),
    pytest.param(123, TypeError, id="int"),
    pytest.param(True, TypeError, id="bool"),
]


def test_fill_missing_mode_tie_breaker_hierarchy_and_fallback_global(tmp_path):
    frame = pd.DataFrame(
        {
            "country": ["EG", "EG", "EG", "EG", "EG", "US"],
            "city": ["Cairo", "Cairo", "Alex", "Alex", "Cairo", "NYC"],
            "fruit": ["Banana", "Apple", "Banana", "Apple", None, None],
        }
    )
    original = frame.copy(deep=True)

    default_res = frame.bynat.fill_missing(
        "fruit", strategy="mode", hierarchy_cols=["country", "city"], min_samples=3, fallback_global=True
    )
    sorted_res = frame.bynat.fill_missing(
        "fruit", strategy="mode", hierarchy_cols=["country", "city"], min_samples=3, fallback_global=True, tie_breaker="sorted"
    )
    first_res = frame.bynat.fill_missing(
        "fruit", strategy="mode", hierarchy_cols=["country", "city"], min_samples=3, fallback_global=True, tie_breaker="first"
    )
    mod_first_res = frame.bynat.fill_missing(
        "fruit", strategy="mod", hierarchy_cols=["country", "city"], min_samples=3, fallback_global=True, tie_breaker="first"
    )

    assert default_res.loc[4, "fruit"] == "Apple"
    assert default_res.loc[5, "fruit"] == "Apple"
    pd.testing.assert_frame_equal(default_res, sorted_res)
    assert first_res.loc[4, "fruit"] == "Banana"
    assert first_res.loc[5, "fruit"] == "Banana"
    pd.testing.assert_frame_equal(mod_first_res, first_res)

    global_sorted = frame.bynat.fill_missing(
        "fruit", strategy="mode", fallback_global=True, tie_breaker="sorted"
    )
    global_first = frame.bynat.fill_missing(
        "fruit", strategy="mode", fallback_global=True, tie_breaker="first"
    )
    assert global_sorted.loc[4, "fruit"] == "Apple"
    assert global_first.loc[4, "fruit"] == "Banana"

    base = BaseData(frame, cache_dir=tmp_path)
    base_res, base_stats = base.fill_missing(
        "fruit", strategy="mode", hierarchy_cols=["country"], tie_breaker="first", get_hierarchical_stats=True
    )
    acc_copy = frame.copy(deep=True)
    acc_stats = acc_copy.bynat.fill_missing(
        "fruit", inplace=True, strategy="mode", hierarchy_cols=["country"], tie_breaker="first", get_hierarchical_stats=True
    )
    assert base_res.loc[4, "fruit"] == "Banana"
    assert acc_copy.loc[4, "fruit"] == "Banana"
    assert base_stats.loc[base_stats["group_key"] == ("EG",), "statistic"].tolist() == ["Banana"]
    pd.testing.assert_frame_equal(pd.DataFrame(base_stats), acc_stats)
    pd.testing.assert_frame_equal(frame, original)


def test_fill_missing_mode_tie_breaker_non_tie_matches():
    frame = pd.DataFrame(
        {"g": ["a", "a", "a", "a"], "fruit": ["Banana", "Apple", "Banana", None]}
    )

    sorted_res = _stats.fill_missing(
        frame, "fruit", strategy="mode", hierarchy_cols=["g"], tie_breaker="sorted"
    )
    first_res = _stats.fill_missing(
        frame, "fruit", strategy="mode", hierarchy_cols=["g"], tie_breaker="first"
    )

    assert sorted_res.loc[3, "fruit"] == "Banana"
    pd.testing.assert_frame_equal(sorted_res, first_res)


def test_fill_missing_from_mode_tie_breaker_and_match_cols(tmp_path):
    reference = pd.DataFrame(
        {
            "nation": ["EG", "EG", "EG", "EG"],
            "ref_fruit": ["Banana", "Apple", "Banana", "Apple"],
        }
    )
    target = pd.DataFrame(
        {
            "country": ["EG", "US"],
            "fruit": [None, None],
        }
    )
    ref_before = reference.copy(deep=True)
    tgt_before = target.copy(deep=True)

    sorted_res = target.bynat.fill_missing_from(
        reference,
        "fruit",
        match_cols={"country": "nation", "fruit": "ref_fruit"},
        strategy="mode",
        hierarchy_cols=["country"],
        fallback_global=True,
        tie_breaker="sorted",
    )
    first_res = target.bynat.fill_missing_from(
        reference,
        "fruit",
        match_cols={"country": "nation", "fruit": "ref_fruit"},
        strategy="mode",
        hierarchy_cols=["country"],
        fallback_global=True,
        tie_breaker="first",
    )
    assert sorted_res["fruit"].tolist() == ["Apple", "Apple"]
    assert first_res["fruit"].tolist() == ["Banana", "Banana"]

    base_target = BaseData(target, cache_dir=tmp_path)
    base_res, base_stats = base_target.fill_missing_from(
        reference,
        "fruit",
        match_cols={"country": "nation", "fruit": "ref_fruit"},
        strategy="mod",
        hierarchy_cols=["country"],
        tie_breaker="first",
        get_hierarchical_stats=True,
    )
    inplace_target = target.copy(deep=True)
    acc_stats = inplace_target.bynat.fill_missing_from(
        reference,
        "fruit",
        inplace=True,
        match_cols={"country": "nation", "fruit": "ref_fruit"},
        strategy="mod",
        hierarchy_cols=["country"],
        tie_breaker="first",
        get_hierarchical_stats=True,
    )

    assert base_res["fruit"].iloc[0] == "Banana"
    assert inplace_target["fruit"].iloc[0] == "Banana"
    assert base_stats["statistic"].tolist() == ["Banana"]
    pd.testing.assert_frame_equal(pd.DataFrame(base_stats), acc_stats)
    pd.testing.assert_frame_equal(reference, ref_before)
    pd.testing.assert_frame_equal(target, tgt_before)


def test_fill_missing_from_mode_tie_breaker_non_tie_matches():
    reference = pd.DataFrame({"g": ["a", "a", "a"], "fruit": ["Banana", "Apple", "Banana"]})
    target = pd.DataFrame({"g": ["a"], "fruit": [None]})

    sorted_res = _stats.fill_missing_from(
        target, reference, "fruit", strategy="mode", hierarchy_cols=["g"], tie_breaker="sorted"
    )
    first_res = _stats.fill_missing_from(
        target, reference, "fruit", strategy="mode", hierarchy_cols=["g"], tie_breaker="first"
    )

    assert sorted_res["fruit"].tolist() == ["Banana"]
    pd.testing.assert_frame_equal(sorted_res, first_res)


@pytest.mark.parametrize(("bad_value", "exc_type"), INVALID_TIE_BREAKERS)
def test_fill_missing_and_fill_missing_from_reject_invalid_tie_breaker_without_mutation(
    bad_value, exc_type
):
    frame = pd.DataFrame({"g": ["a", "a"], "v": [1.0, None]})
    reference = pd.DataFrame({"g": ["a", "a"], "v": [1.0, 2.0]})
    frame_before = frame.copy(deep=True)
    ref_before = reference.copy(deep=True)

    with pytest.raises(exc_type, match="tie_breaker"):
        frame.bynat.fill_missing(
            "v", inplace=True, strategy="median", hierarchy_cols=["g"], tie_breaker=bad_value
        )
    pd.testing.assert_frame_equal(frame, frame_before)

    with pytest.raises(exc_type, match="tie_breaker"):
        frame.bynat.fill_missing_from(
            reference, "v", inplace=True, strategy="median", hierarchy_cols=["g"], tie_breaker=bad_value
        )
    pd.testing.assert_frame_equal(frame, frame_before)
    pd.testing.assert_frame_equal(reference, ref_before)
