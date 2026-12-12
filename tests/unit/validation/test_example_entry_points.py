import pandas as pd
import pytest

import bynat  # noqa: F401 registers the df.bynat accessor
from bynat.cleaning import BaseData
from bynat.validation import AllowedValues, NumericRange, Unique, validate

pytestmark = pytest.mark.unit


def _entry(api, frame, rules, **options):
    if api == "function":
        return validate(frame, rules, **options)
    if api == "basedata":
        return BaseData(frame).validate(rules, **options)
    return frame.bynat.validate(rules, **options)


@pytest.mark.parametrize("api", ["function", "basedata", "accessor"])
@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, "12, 16, 26"),
        ({"unique_examples": False, "max_examples": 3}, "12, 12, 16"),
        ({"max_examples": 1}, "12"),
        ({"unique_examples": False, "max_examples": 2}, "12, 12"),
    ],
)
def test_three_entry_points_agree(api, options, expected):
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    report = _entry(api, frame, [AllowedValues("x", [0])], **options)
    detail = report.checks[0].violations[0].detail
    assert f"(e.g. {expected})" in detail


@pytest.mark.parametrize(
    "options",
    [{}, {"unique_examples": False, "max_examples": 2}],
)
def test_three_entry_points_return_equal_reports(options):
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    rule = AllowedValues("x", [0])
    expected = validate(frame, [rule], **options)
    assert BaseData(frame).validate([rule], **options) == expected
    assert frame.bynat.validate([rule], **options) == expected


def test_schema_dictionary_matches_explicit_rule_report_across_entry_points():
    frame = pd.DataFrame({"x": [12, 12, 16, 26, 26]})
    schema = {"x": {"allowed": [0]}}
    rule = AllowedValues("x", [0])
    expected = validate(
        frame,
        [rule],
        unique_examples=False,
        max_examples=2,
    )
    assert validate(frame, schema, unique_examples=False, max_examples=2) == expected
    assert (
        BaseData(frame).validate(schema, unique_examples=False, max_examples=2)
        == expected
    )
    assert (
        frame.bynat.validate(schema, unique_examples=False, max_examples=2) == expected
    )


@pytest.mark.parametrize("api", ["function", "basedata", "accessor"])
@pytest.mark.parametrize("bad", [1, 0, "yes", None, 1.0])
def test_unique_examples_must_be_bool(api, bad):
    frame = pd.DataFrame({"x": [1]})
    with pytest.raises(TypeError):
        _entry(api, frame, [AllowedValues("x", [0])], unique_examples=bad)


@pytest.mark.parametrize("api", ["function", "basedata", "accessor"])
@pytest.mark.parametrize("bad", [0, -1, 2.5, "3", True, False, None])
def test_max_examples_must_be_non_negative_int(api, bad):
    frame = pd.DataFrame({"x": [1]})
    with pytest.raises(ValueError):
        _entry(api, frame, [AllowedValues("x", [0])], max_examples=bad)


def test_rule_constructors_do_not_accept_example_options():
    with pytest.raises(TypeError):
        Unique("x", unique_examples=False)
    with pytest.raises(TypeError):
        NumericRange("x", 0, 10, max_examples=2)
