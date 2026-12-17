import pandas as pd
import pytest

from bynat.validation import Unique, validate

pytestmark = pytest.mark.unit


def test_composite_original_uses_full_key_not_individual_components():
    df = pd.DataFrame({
        "a": [1, 1, 2, 2, 1],
        "b": ["x", "y", "y", "x", "x"],
    })
    report = validate(df, [Unique(["a", "b"])])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 4]
    assert result["a"].tolist() == [1, 1]
    assert result["b"].tolist() == ["x", "x"]


def test_composite_missing_row_is_not_an_original_or_duplicate():
    df = pd.DataFrame({
        "a": [1, 1, None, 2, 2],
        "b": ["x", "y", "z", "x", "x"],
    })
    report = validate(df, [Unique(["a", "b"])])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [3, 4]
    assert 2 not in result.index


def test_missing_ignore_skips_missing_row_for_original_lookup():
    df = pd.DataFrame({"key": [1, None, 1, 2, 2]})
    report = validate(df, [Unique("key")])

    result = report.failed_rows(df, reason="duplicate_value", include_originals=True)

    assert result.index.tolist() == [0, 2, 3, 4]
    assert 1 not in result.index


def test_missing_fail_duplicate_positions_exclude_missing_rows():
    df = pd.DataFrame({"key": [1, None, 1, 2, 2]})
    report = validate(df, [Unique("key", missing_policy="fail")])
    violations = report.checks[0].violations

    duplicate = next(
        violation for violation in violations if violation.reason == "duplicate_value"
    )
    missing = next(
        violation for violation in violations if violation.reason == "missing_value"
    )

    assert duplicate.row_positions == (2, 4)
    assert missing.row_positions == (1,)


def test_incompatible_value_does_not_add_originals():
    df = pd.DataFrame({"row": [0, 1, 2, 3], "key": [[1], [1], 1, 1]})
    report = validate(df, [Unique("key")])

    result = report.failed_rows(df, reason="incompatible_value", include_originals=True)

    # The existing check-level reason filter still returns the check's other
    # violations; only the duplicate's original must not be added here.
    assert 0 in result.index
    assert 1 in result.index
    assert 3 in result.index
    assert 2 not in result.index


def test_composite_incompatible_components_do_not_add_originals():
    df = pd.DataFrame({
        "row": [0, 1, 2, 3],
        "a": [[1], [1], 2, 2],
        "b": ["x", "x", "x", "x"],
    })
    report = validate(df, [Unique(["a", "b"])])

    result = report.failed_rows(df, reason="incompatible_value", include_originals=True)

    assert 0 in result.index
    assert 1 in result.index
    assert 3 in result.index
    assert 2 not in result.index
