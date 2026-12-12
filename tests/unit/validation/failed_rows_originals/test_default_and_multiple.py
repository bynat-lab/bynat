import pandas as pd
import pytest

from bynat.validation import NotNull, Unique, validate

pytestmark = pytest.mark.unit


def test_include_originals_default_is_false():
    df = pd.DataFrame({"id": [1, 2, 1, 1]})
    report = validate(df, [Unique("id")])

    default = report.failed_rows(df, reason="duplicate_value")
    explicit = report.failed_rows(df, reason="duplicate_value", include_originals=False)

    pd.testing.assert_frame_equal(default, explicit)
    assert default.index.tolist() == [2, 3]


def test_include_originals_adds_first_occurrence():
    df = pd.DataFrame({"id": [1, 2, 1, 1]})
    report = validate(df, [Unique("id")])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 2, 3]
    assert result["id"].tolist() == [1, 1, 1]


def test_duplicate_index_labels_use_positions_not_labels():
    df = pd.DataFrame({"id": [1, 1, 2, 3]}, index=["a", "a", "b", "c"])
    report = validate(df, [Unique("id")])

    default = report.failed_rows(df, reason="duplicate_value")
    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert default.index.tolist() == ["a"]
    assert result.index.tolist() == ["a", "a"]
    assert result["id"].tolist() == [1, 1]


def test_multiple_duplicate_groups_include_each_original_once():
    df = pd.DataFrame({"key": ["A", "B", "A", "C", "B", "A"]})
    report = validate(df, [Unique("key")])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 1, 2, 4, 5]
    assert result["key"].tolist() == ["A", "B", "A", "B", "A"]


def test_three_copies_include_original_once():
    df = pd.DataFrame({"key": [1, 1, 1, 2, 2]})
    report = validate(df, [Unique("key")])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 1, 2, 3, 4]
    assert result["key"].tolist() == [1, 1, 1, 2, 2]
    assert result.index.tolist().count(0) == 1


def test_include_originals_without_duplicates_returns_empty():
    df = pd.DataFrame({"id": [1, 2, 3]})
    report = validate(df, [Unique("id")])

    result = report.failed_rows(df, include_originals=True)

    assert result.empty
    assert list(result.columns) == list(df.columns)


def test_include_originals_does_not_mutate_frame():
    df = pd.DataFrame(
        {"id": [1, 1, 2], "value": [10, 20, 30]},
        index=[5, 5, 7],
    )
    before = df.copy(deep=True)
    report = validate(df, [Unique("id")])

    report.failed_rows(df, include_originals=True)

    pd.testing.assert_frame_equal(df, before)


def test_include_originals_preserves_size_mismatch():
    df = pd.DataFrame({"id": [1, 1, 2, 3], "value": [1, 2, 3, None]})
    report = validate(df, [Unique("id"), NotNull("value")])

    with pytest.raises(ValueError, match="doesn't match"):
        report.failed_rows(df.iloc[:3], include_originals=True)
