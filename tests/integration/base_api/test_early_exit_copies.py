import warnings

import pandas as pd
import pytest

from bynat.cleaning import BaseData


def _frame(tmp_path, data=None):
    return BaseData(
        data if data is not None else {"id": [1, 2], "latitude": [1.0, 2.0], "name": ["a", "b"]},
        cache_dir=tmp_path,
    )


EARLY_EXITS = {
    "drop_by_substring": lambda frame: frame.drop_by_substring("missing"),
    "drop_CLASS_columns": lambda frame: frame.drop_CLASS_columns(),
    "rename_by_substring": lambda frame: frame.rename_by_substring("missing", "x"),
    "rename_all_DOTS": lambda frame: frame.rename_all_DOTS(),
    "reorder_columns": lambda frame: frame.reorder_columns("missing"),
    "move_column": lambda frame: frame.move_column("missing", "id"),
    "align_lat_lng": lambda frame: frame.align_lat_lng(),
    "extract_keywords": lambda frame: frame.extract_keywords("missing", found=["a"]),
    "split_list_objects": lambda frame: frame.split_list_objects("missing"),
    "impute_by_language": lambda frame: frame.impute_by_language("missing"),
    "translate_conditional_column": lambda frame: frame.translate_conditional_column("missing", "id", "name"),
    "translate_categorical_column": lambda frame: frame.translate_categorical_column("missing"),
    "truncate_after_substring": lambda frame: frame.truncate_after_substring(),
    "fill_missing_coordinates": lambda frame: frame.fill_missing_coordinates(lat_col="missing", long_col="lng"),
    "convert_to_usd": lambda frame: frame.convert_to_usd("id", country_col="missing", year_col="year"),
    "handle_outliers": lambda frame: frame.handle_outliers(
        "id", hierarchy_cols=[], fallback_global=True
    ),
    "drop_outliers": lambda frame: frame.drop_outliers(
        "id", hierarchy_cols=[], fallback_global=True
    ),
    "fill_missing": lambda frame: frame.fill_missing("latitude", hierarchy_cols=["id"]),
    "fill_missing_from": lambda frame: frame.fill_missing_from(
        frame, "id", fallback_global=True
    ),
    "categorize_by_reference": lambda frame: frame.categorize_by_reference("missing", target_col="c", reference={}),
    "extract_entities_nlp": lambda frame: frame.extract_entities_nlp(
        "missing", lexicon_source={"skills": ["python"]}, skills="skills"
    ),
}


@pytest.mark.parametrize(
    "method_name",
    sorted(EARLY_EXITS),
    ids=[
        "align_lat_lng", "categorize_by_reference", "convert_to_usd", "drop_CLASS_columns",
        "drop_by_substring", "drop_outliers", "extract_entities_nlp", "extract_keywords",
        "fill_missing", "fill_missing_coordinates", "fill_missing_from", "handle_outliers",
        "impute_by_language", "move_column", "rename_all_DOTS", "rename_by_substring",
        "reorder_columns", "split_list_objects", "translate_categorical_column",
        "translate_conditional_column", "truncate_after_substring",
    ],
)
def test_early_exits_return_an_independent_copy(tmp_path, method_name):
    frame = _frame(tmp_path)
    original = frame.copy()

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        result = EARLY_EXITS[method_name](frame)

    assert result is not frame
    assert isinstance(result, BaseData)
    pd.testing.assert_frame_equal(pd.DataFrame(result), pd.DataFrame(original))

    result["id"] = [10, 20]
    assert frame["id"].tolist() == [1, 2]


def test_early_exit_with_stats_returns_a_copy(tmp_path):
    frame = _frame(tmp_path, {"g": ["a"] * 3, "v": [1.0, 2.0, 3.0]})

    result, stats = frame.handle_outliers("v", hierarchy_cols=[], fallback_global=True, get_hierarchical_stats=True)

    assert result is not frame
    assert type(result) is type(frame)
    pd.testing.assert_frame_equal(pd.DataFrame(result), pd.DataFrame(frame))
    assert stats.empty
