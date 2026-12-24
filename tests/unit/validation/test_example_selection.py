import pandas as pd
import pytest

from bynat.validation import AllowedValues, Matches, NumericRange, Unique, validate
from bynat.validation._internal import sample_cell_values

pytestmark = pytest.mark.unit


def _detail(rule, frame, **options):
    return validate(frame, [rule], **options).checks[0].violations[0].detail


def test_default_deduplicates_offending_values_in_first_appearance_order():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    detail = _detail(AllowedValues("x", [0]), frame)
    assert detail == "5 values in 'x' not in allowed values (e.g. 12, 16, 26)"


def test_legacy_mode_keeps_duplicates_and_uses_configured_maximum():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    detail = _detail(
        AllowedValues("x", [0]),
        frame,
        unique_examples=False,
        max_examples=3,
    )
    assert detail == "5 values in 'x' not in allowed values (e.g. 12, 12, 16)"


def test_max_examples_limits_distinct_values():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    detail = _detail(AllowedValues("x", [0]), frame, max_examples=2)
    assert detail == "5 values in 'x' not in allowed values (e.g. 12, 16)"


def test_max_examples_one():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    detail = _detail(AllowedValues("x", [0]), frame, max_examples=1)
    assert detail == "5 values in 'x' not in allowed values (e.g. 12)"


def test_max_examples_larger_than_distinct_values_does_not_pad():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    detail = _detail(AllowedValues("x", [0]), frame, max_examples=10)
    assert detail == "5 values in 'x' not in allowed values (e.g. 12, 16, 26)"


def test_unique_default_deduplicates_duplicate_keys():
    frame = pd.DataFrame({"x": [1, 1, 1, 2]})
    detail = _detail(Unique("x"), frame)
    assert detail == "2 duplicate values in 'x' (e.g. 1)"


def test_unique_legacy_keeps_duplicate_keys():
    frame = pd.DataFrame({"x": [1, 1, 1, 2]})
    detail = _detail(
        Unique("x"),
        frame,
        unique_examples=False,
        max_examples=3,
    )
    assert detail == "2 duplicate values in 'x' (e.g. 1, 1)"


def test_numeric_range_deduplicates_out_of_range_values():
    frame = pd.DataFrame({"x": [1, 1, 5, 6]})
    detail = _detail(NumericRange("x", 2, 4), frame)
    assert detail == "4 values in 'x' outside [2, 4] (e.g. 1, 5, 6)"


def test_numeric_range_legacy_uses_configured_maximum():
    frame = pd.DataFrame({"x": [1, 1, 5, 6]})
    detail = _detail(
        NumericRange("x", 2, 4),
        frame,
        unique_examples=False,
        max_examples=3,
    )
    assert detail == "4 values in 'x' outside [2, 4] (e.g. 1, 1, 5)"


def test_matches_deduplicates_mismatched_values():
    frame = pd.DataFrame({"x": ["a", "a", "b", "c"]})
    detail = _detail(Matches("x", r"^\d+$"), frame)
    assert detail == (
        "4 values in 'x' do not match the configured pattern (e.g. 'a', 'b', 'c')"
    )


def test_matches_legacy_uses_configured_maximum():
    frame = pd.DataFrame({"x": ["a", "a", "b", "c"]})
    detail = _detail(
        Matches("x", r"^\d+$"),
        frame,
        unique_examples=False,
        max_examples=3,
    )
    assert detail == (
        "4 values in 'x' do not match the configured pattern (e.g. 'a', 'a', 'b')"
    )


def test_unhashable_list_values_are_deduplicated_by_repr():
    frame = pd.DataFrame({"x": [[1, 2], [1, 2], [3, 4]]})
    detail = _detail(AllowedValues("x", [0]), frame)
    assert detail == "3 values in 'x' not in allowed values (e.g. [1, 2], [3, 4])"


def test_one_and_string_one_are_distinct_examples():
    frame = pd.DataFrame({"x": [1, "1", 1]})
    detail = _detail(AllowedValues("x", [2]), frame)
    assert detail == "3 values in 'x' not in allowed values (e.g. 1, '1')"


def test_deduplication_uses_original_repr_before_truncation():
    long_one = "a" * 40 + "1"
    long_two = "a" * 40 + "2"
    frame = pd.DataFrame({"x": [long_one, long_two]})
    detail = _detail(AllowedValues("x", [0]), frame)
    truncated = repr(long_one)[:40]
    assert detail.count(truncated) == 2


def test_example_options_do_not_change_reason_columns_or_positions():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    rule = AllowedValues("x", [0])
    default = validate(frame, [rule]).checks[0].violations[0]
    legacy = (
        validate(
            frame,
            [rule],
            unique_examples=False,
            max_examples=2,
        )
        .checks[0]
        .violations[0]
    )
    assert (default.reason, default.columns, default.row_positions) == (
        legacy.reason,
        legacy.columns,
        legacy.row_positions,
    )
    assert default.detail != legacy.detail


def test_schema_dictionary_uses_default_deduplication():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    schema = {"x": {"allowed": [0]}}
    detail = validate(frame, schema).checks[0].violations[0].detail
    assert detail == "5 values in 'x' not in allowed values (e.g. 12, 16, 26)"


def test_schema_dictionary_legacy_and_custom_maximum():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    schema = {"x": {"allowed": [0]}}
    legacy = (
        validate(
            frame,
            schema,
            unique_examples=False,
            max_examples=2,
        )
        .checks[0]
        .violations[0]
        .detail
    )
    limited = validate(frame, schema, max_examples=1).checks[0].violations[0].detail
    assert legacy == "5 values in 'x' not in allowed values (e.g. 12, 12)"
    assert limited == "5 values in 'x' not in allowed values (e.g. 12)"


def test_schema_report_equals_explicit_rule_report_with_options():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    schema = {"x": {"allowed": [0]}}
    rule = AllowedValues("x", [0])
    assert validate(
        frame,
        schema,
        unique_examples=False,
        max_examples=2,
    ) == validate(
        frame,
        [rule],
        unique_examples=False,
        max_examples=2,
    )


def test_sample_cell_values_large_input_threshold_and_rendering(monkeypatch):
    drop_calls = 0
    orig_drop_duplicates = pd.Series.drop_duplicates

    def tracked_drop_duplicates(self, *args, **kwargs):
        nonlocal drop_calls
        drop_calls += 1
        return orig_drop_duplicates(self, *args, **kwargs)

    monkeypatch.setattr(pd.Series, "drop_duplicates", tracked_drop_duplicates)

    small_values = ["dup_a"] * 61 + ["tail_b", "tail_b", "tail_c"]
    assert len(small_values) == 64
    small_frame = pd.DataFrame({"x": small_values})

    small_sample = sample_cell_values(small_frame, (0,), tuple(range(64)), limit=3)
    assert drop_calls == 0
    assert small_sample == ["'dup_a'", "'tail_b'", "'tail_c'"]

    large_values = ["dup_a"] * 64 + ["dup_a", "tail_b", "tail_b", "tail_c", "tail_d"]
    assert len(large_values) == 69
    large_frame = pd.DataFrame({"x": large_values})

    large_sample = sample_cell_values(large_frame, (0,), tuple(range(69)), limit=3)
    assert drop_calls == 1
    assert len(large_sample) == 3
    assert large_sample == ["'dup_a'", "'tail_b'", "'tail_c'"]

    rule = AllowedValues("x", ["ok"])
    drop_calls = 0
    small_report = validate(small_frame, [rule])
    assert drop_calls == 0
    large_report = validate(large_frame, [rule])
    assert drop_calls == 1

    small_detail = small_report.checks[0].violations[0].detail
    large_detail = large_report.checks[0].violations[0].detail
    assert small_detail == "64 values in 'x' not in allowed values (e.g. 'dup_a', 'tail_b', 'tail_c')"
    assert large_detail == "69 values in 'x' not in allowed values (e.g. 'dup_a', 'tail_b', 'tail_c')"
    assert large_detail.replace("69", "64") == small_detail
    assert (
        str(large_report)
        .replace("(+64 more)", "(+59 more)")
        .replace("69", "64")
        == str(small_report)
    )


def test_sample_cell_values_large_input_row_loop_fallbacks():
    unhashable_frame = pd.DataFrame(
        {"x": [[1]] * 64 + [[1], [2], [2], [3], [4]]}
    )
    unhashable_detail = _detail(AllowedValues("x", ["ok"]), unhashable_frame)
    assert (
        unhashable_detail
        == "69 values in 'x' not in allowed values (e.g. [1], [2], [3])"
    )

    multi_frame = pd.DataFrame(
        {
            "a": ["x"] * 65 + ["y", "y", "z", "z"],
            "b": [1] * 65 + [2, 2, 3, 3],
        }
    )
    multi_violation = validate(multi_frame, [Unique(["a", "b"])]).checks[0].violations[0]
    assert len(multi_violation.row_positions) == 66
    assert (
        multi_violation.detail
        == "66 duplicate values in ['a', 'b'] (e.g. ('x', 1), ('y', 2), ('z', 3))"
    )
