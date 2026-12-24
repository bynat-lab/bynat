import numpy as np
import pandas as pd
import pytest

from bynat.cleaning import BaseData, _columns


def test_split_list_objects_remove_source_col_drops_the_original_column():
    frame = pd.DataFrame(
        {"id": [1, 2], "items": [["a", "b", "c"], ["x", "y"]]},
        index=pd.Index([4, 5], name="row"),
    )
    before = frame.copy(deep=True)

    result = frame.bynat.split_list_objects(
        "items", remove_source_col=True, first=0, pair=[0, 1]
    )

    index = pd.Index([4, 5], name="row")
    expected = pd.DataFrame(
        {
            "id": pd.Series([1, 2], index=index),
            "first": pd.Series(["a", "x"], index=index),
            "pair": pd.Series(["a, b", "x, y"], index=index),
        }
    )
    pd.testing.assert_frame_equal(result, expected, check_dtype=False)
    assert result is not frame
    pd.testing.assert_frame_equal(frame, before)


def test_split_list_objects_joined_extraction_ignores_missing_elements():
    frame = pd.DataFrame({"items": [["a", None, "c"], [None, None, None], ["x"]]})
    before = frame.copy(deep=True)

    joined = frame.bynat.split_list_objects("items", joined=[0, 1, 2])
    assert joined["joined"].tolist() == ["a, c", "", "x"]

    single = frame.bynat.split_list_objects("items", first=0)
    assert single["first"].tolist() == ["a", None, "x"]

    out_of_range = frame.bynat.split_list_objects("items", first=5)
    assert out_of_range["first"].isna().tolist() == [True, True, True]

    pd.testing.assert_frame_equal(frame, before)


def test_split_list_objects_parallel_explode_resets_the_index():
    frame = pd.DataFrame({"id": [1, 2], "items": [["a", "b", "c"], ["x", "y", "z"]]})
    before = frame.copy(deep=True)

    result = frame.bynat.split_list_objects(
        "items", explode_rows=True, first=[0, 1], second=[1, 2]
    )

    expected = pd.DataFrame(
        {
            "id": [1, 1, 2, 2],
            "items": [
                ["a", "b", "c"],
                ["a", "b", "c"],
                ["x", "y", "z"],
                ["x", "y", "z"],
            ],
            "first": ["a", "b", "x", "y"],
            "second": ["b", "c", "y", "z"],
        },
        index=pd.RangeIndex(4),
    )
    pd.testing.assert_frame_equal(result, expected)
    assert result is not frame
    pd.testing.assert_frame_equal(frame, before)


def test_split_list_objects_cartesian_explode_builds_the_cross_product():
    frame = pd.DataFrame({"id": [1], "items": [["a", "b", "c"]]})
    before = frame.copy(deep=True)

    result = frame.bynat.split_list_objects(
        "items", explode_rows=True, cartesian_explode=True, first=[0, 1], second=[1, 2]
    )

    expected = pd.DataFrame(
        {
            "id": [1, 1, 1, 1],
            "items": [["a", "b", "c"]] * 4,
            "first": ["a", "a", "b", "b"],
            "second": ["b", "c", "b", "c"],
        },
        index=pd.RangeIndex(4),
    )
    pd.testing.assert_frame_equal(result, expected)
    assert result is not frame
    pd.testing.assert_frame_equal(frame, before)


@pytest.mark.parametrize("index", [None, "all"], ids=["none", "all"])
def test_split_list_objects_all_index_copies_the_source_list(index):
    frame = pd.DataFrame({"id": [1], "items": [["a", "b"]]})
    before = frame.copy(deep=True)

    result = frame.bynat.split_list_objects("items", everything=index)

    assert result["everything"].tolist() == [["a", "b"]]
    assert "everything" in result.columns
    pd.testing.assert_frame_equal(frame, before)


def test_basedata_split_list_objects_and_melt_transform_pivot_helpers(tmp_path):
    frame = BaseData(
        {
            "id": [1, 2],
            "description": ["Blue shoes", "red shirt"],
            "items": [["A", "B"], ["C", "D"]],
            "group": ["x", "x"],
            "score": [1, None],
            "left": ["a", "b"],
            "right": ["c", "d"],
        },
        cache_dir=tmp_path,
    )
    original = frame.copy(deep=True)

    split = frame.split_list_objects("items", first=0, pair=[0, 1])
    assert split["first"].tolist() == ["A", "C"]
    assert split["pair"].tolist() == ["A, B", "C, D"]

    reshaped = frame.melt_transform_pivot(
        id_vars="id", value_vars=["left", "right"], transform_func=lambda values: values.str.upper()
    )
    assert reshaped[["left", "right"]].to_dict("list") == {
        "left": ["A", "B"],
        "right": ["C", "D"],
    }

    pd.testing.assert_frame_equal(frame, original)


def test_split_list_objects_nested_lists_across_modes():
    frame = pd.DataFrame(
        {"items": [[["a", "b"], "c"], [["x"], ["y", "z"]]]},
        index=pd.Index(["r1", "r2"], name="row_id"),
    )
    before = frame.copy(deep=True)

    scalar_result = frame.bynat.split_list_objects("items", first=0)
    assert scalar_result["first"].tolist() == [["a", "b"], ["x"]]
    assert scalar_result.index.equals(frame.index)
    assert scalar_result["first"].dtype == object

    join_result = frame.bynat.split_list_objects("items", joined=[0, 1])
    assert join_result["joined"].tolist() == ["['a', 'b'], c", "['x'], ['y', 'z']"]
    assert join_result.index.equals(frame.index)
    assert join_result["joined"].dtype == object or pd.api.types.is_string_dtype(join_result["joined"].dtype)

    parallel_explode = frame.bynat.split_list_objects(
        "items", explode_rows=True, first=[0, 1], second=[1, 0]
    )
    assert parallel_explode["first"].tolist() == [["a", "b"], "c", ["x"], ["y", "z"]]
    assert parallel_explode["second"].tolist() == ["c", ["a", "b"], ["y", "z"], ["x"]]
    assert parallel_explode.index.equals(pd.RangeIndex(4))

    cartesian_explode = frame.bynat.split_list_objects(
        "items",
        explode_rows=True,
        cartesian_explode=True,
        first=[0, 1],
        second=[0, 1],
    )
    assert cartesian_explode["first"].tolist() == [
        ["a", "b"],
        ["a", "b"],
        "c",
        "c",
        ["x"],
        ["x"],
        ["y", "z"],
        ["y", "z"],
    ]
    assert cartesian_explode["second"].tolist() == [
        ["a", "b"],
        "c",
        ["a", "b"],
        "c",
        ["x"],
        ["y", "z"],
        ["x"],
        ["y", "z"],
    ]
    assert cartesian_explode.index.equals(pd.RangeIndex(8))

    pd.testing.assert_frame_equal(frame, before)


def test_split_list_objects_empty_nested_and_empty_outer_lists():
    nested_empty = pd.DataFrame({"items": [[[], "c"]]})
    before_nested = nested_empty.copy(deep=True)

    assert nested_empty.bynat.split_list_objects("items", first=0)["first"].tolist() == [[]]
    assert nested_empty.bynat.split_list_objects("items", joined=[0, 1])["joined"].tolist() == ["[], c"]
    assert nested_empty.bynat.split_list_objects("items", explode_rows=True, exploded=[0, 1])[
        "exploded"
    ].tolist() == [[], "c"]
    pd.testing.assert_frame_equal(nested_empty, before_nested)

    outer_empty = pd.DataFrame({"items": [[]]})
    before_outer = outer_empty.copy(deep=True)

    scalar_empty = outer_empty.bynat.split_list_objects("items", first=0)
    assert scalar_empty["first"].isna().tolist() == [True]
    assert outer_empty.bynat.split_list_objects("items", joined=[0, 1])["joined"].tolist() == [""]
    exploded_empty = outer_empty.bynat.split_list_objects("items", explode_rows=True, exploded=[0, 1])
    assert exploded_empty["exploded"].isna().tolist() == [True]
    assert exploded_empty.index.equals(pd.RangeIndex(1))
    pd.testing.assert_frame_equal(outer_empty, before_outer)


def test_split_list_objects_null_values_and_nested_none():
    frame = pd.DataFrame(
        {
            "items": [
                [None, np.nan, pd.NA, "ok"],
                [[None], "c", None, pd.NA],
                None,
                np.nan,
            ]
        },
        index=pd.Index([10, 20, 30, 40], name="idx"),
    )
    before = frame.copy(deep=True)

    join_result = frame.bynat.split_list_objects("items", joined=[0, 1, 2, 3])
    assert join_result["joined"].tolist() == ["ok", "[None], c", "", ""]
    assert join_result.index.equals(frame.index)

    explode_result = frame.bynat.split_list_objects("items", explode_rows=True, exploded=[0, 1, 2, 3])
    assert explode_result["exploded"].iloc[:3].tolist() == ["ok", [None], "c"]
    assert pd.isna(explode_result["exploded"].iloc[3])
    assert pd.isna(explode_result["exploded"].iloc[4])
    assert explode_result.index.equals(pd.RangeIndex(5))

    pd.testing.assert_frame_equal(frame, before)


def test_split_list_objects_mixed_containers_and_scalars_without_truthiness_error():
    arr = np.array([1, 2])
    frame = pd.DataFrame({"items": [[arr, {"k": 1}, 123, True]]})
    before = frame.copy(deep=True)

    join_result = frame.bynat.split_list_objects("items", joined=[0, 1, 2, 3])
    assert join_result["joined"].tolist() == [f"{arr!s}, {{'k': 1}}, 123, True"]

    explode_result = frame.bynat.split_list_objects("items", explode_rows=True, exploded=[0, 1, 2, 3])
    exploded_values = explode_result["exploded"].tolist()
    assert np.array_equal(exploded_values[0], arr)
    assert exploded_values[1:] == [{"k": 1}, 123, True]
    assert explode_result.index.equals(pd.RangeIndex(4))

    pd.testing.assert_frame_equal(frame, before)


def test_split_list_objects_entry_point_parity(tmp_path):
    data = {"id": [1, 2], "items": [[["a", "b"], None], [[], "c"]]}
    index = pd.Index(["a", "b"], name="k")

    df = pd.DataFrame(data, index=index)
    base = BaseData(data, index=index, cache_dir=tmp_path)

    res_func_join = _columns.split_list_objects(df, "items", joined=[0, 1])
    res_acc_join = df.bynat.split_list_objects("items", joined=[0, 1])
    res_base_join = base.split_list_objects("items", joined=[0, 1])

    pd.testing.assert_frame_equal(res_func_join, res_acc_join)
    pd.testing.assert_frame_equal(res_func_join, pd.DataFrame(res_base_join))

    res_func_exp = _columns.split_list_objects(df, "items", explode_rows=True, exploded=[0, 1])
    res_acc_exp = df.bynat.split_list_objects("items", explode_rows=True, exploded=[0, 1])
    res_base_exp = base.split_list_objects("items", explode_rows=True, exploded=[0, 1])

    pd.testing.assert_frame_equal(res_func_exp, res_acc_exp)
    pd.testing.assert_frame_equal(res_func_exp, pd.DataFrame(res_base_exp))
