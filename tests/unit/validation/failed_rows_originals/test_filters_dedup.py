import pandas as pd
import pytest

from bynat.validation import Unique, validate

pytestmark = pytest.mark.unit


def test_rule_index_filter_limits_originals():
    df = pd.DataFrame({"id": [1, 1, 2, 3], "grp": ["a", "b", "b", "c"]})
    report = validate(df, [Unique("id"), Unique("grp")])

    id_result = report.failed_rows(df, rule_index=0, include_originals=True)
    grp_result = report.failed_rows(df, rule_index=1, include_originals=True)

    assert id_result.index.tolist() == [0, 1]
    assert grp_result.index.tolist() == [1, 2]
    assert report.failed_rows(
        df, rule_index=[0, 1], include_originals=True
    ).index.tolist() == [0, 1, 2]


def test_reason_filter_limits_originals():
    df = pd.DataFrame({"id": [1, 1, 2, 3], "grp": ["a", "b", "b", "c"]})
    report = validate(df, [Unique("id"), Unique("grp")])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 1, 2]


def test_rule_index_and_reason_filters_together():
    df = pd.DataFrame({"id": [1, 1, 2, 3], "grp": ["a", "b", "b", "c"]})
    report = validate(df, [Unique("id"), Unique("grp")])

    assert report.failed_rows(
        df, rule_index=0, reason="duplicate_value", include_originals=True
    ).index.tolist() == [0, 1]
    assert report.failed_rows(
        df, rule_index=1, reason="duplicate_value", include_originals=True
    ).index.tolist() == [1, 2]


def test_non_duplicate_reason_does_not_add_originals():
    df = pd.DataFrame({"id": [1, None, 1, 2]})
    report = validate(df, [Unique("id", missing_policy="fail")])

    result = report.failed_rows(df, reason="missing_value", include_originals=True)

    # The existing check-level result still contains the missing and duplicate
    # rows; the duplicate's original must not be added when filtering by the
    # missing reason.
    assert 0 not in result.index
    assert 1 in result.index
    assert 2 in result.index


def test_duplicate_reason_on_mixed_check_keeps_other_rows_and_adds_original():
    df = pd.DataFrame({"id": [1, None, 1, 2]})
    report = validate(df, [Unique("id", missing_policy="fail")])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 1, 2]


def test_originals_deduplicate_across_rules_and_rows():
    df = pd.DataFrame({"a": [1, 1, 1], "b": [2, 3, 3]})
    report = validate(df, [Unique("a"), Unique("b")])

    result = report.failed_rows(df, include_originals=True)

    assert result.index.tolist() == [0, 1, 2]
    assert result.index.duplicated().sum() == 0


@pytest.mark.parametrize(
    "value",
    [None, 1, 0, "yes", 1.0],
    ids=["none", "int-one", "int-zero", "string", "float"],
)
def test_include_originals_rejects_non_bool(value):
    df = pd.DataFrame({"id": [1, 1, 2]})
    report = validate(df, [Unique("id")])

    with pytest.raises(TypeError, match="include_originals"):
        report.failed_rows(df, include_originals=value)


def test_include_originals_accepts_bools():
    df = pd.DataFrame({"id": [1, 1, 2]})
    report = validate(df, [Unique("id")])

    assert report.failed_rows(df, include_originals=False).index.tolist() == [1]
    assert report.failed_rows(df, include_originals=True).index.tolist() == [0, 1]
