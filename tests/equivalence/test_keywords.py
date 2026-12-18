import numpy as np
import pandas as pd
import pytest

import bynat  # noqa: F401
from bynat.cleaning import BaseData, _text
from bynat.cleaning._internal import matching
from tests.equivalence._bench_refs import _legacy_extract_keywords

pytestmark = pytest.mark.integration


_WORDS = ["red", "blue", "c++", ".net", "data", "data analyst", "analyst", "Ünïcode", "x_y", "big data"]


def _random_texts(rng, size):
    pool = _WORDS + ["the", "and", "reddish", "blues", "nets", "Data-Analyst", "RED", "BLUE", "ünïcode"]
    texts = []

    for _ in range(size):
        if rng.random() < 0.1:
            texts.append(None)
            continue

        words = rng.choice(pool, size=rng.integers(1, 6))
        separators = rng.choice([" ", ", ", "-", "/", "_"], size=len(words))
        texts.append("".join(f"{word}{sep}" for word, sep in zip(words, separators)).strip())

    return texts


@pytest.fixture(params=[0, 1, 2])
def keyword_frame(request):
    rng = np.random.default_rng(request.param)
    return pd.DataFrame(
        {
            "title": _random_texts(rng, 300),
            "body": _random_texts(rng, 300),
            "existing": rng.choice([None, "kept", "Other"], size=300),
        }
    )


@pytest.mark.parametrize("remove_extracted", [False, True], ids=["keep-extracted", "remove-extracted"])
@pytest.mark.parametrize(
    "keywords",
    [
        pytest.param(["data", "data analyst", "analyst"], id="overlapping-substrings"),
        pytest.param(["analyst", "data analyst", "data"], id="reordered-overlap"),
        pytest.param(["c++", ".net", "x_y", "Ünïcode"], id="special-chars-and-unicode"),
        pytest.param(["RED", "red", "blue", "big data"], id="case-variants"),
    ],
)
def test_extract_keywords_literal_matches_legacy(keyword_frame, keywords, remove_extracted):
    original = keyword_frame.copy(deep=True)
    expected = _legacy_extract_keywords(
        keyword_frame, "title", "body", remove_extracted=remove_extracted, found=keywords
    )
    actual = _text.extract_keywords(keyword_frame, "title", "body", remove_extracted=remove_extracted, found=keywords)

    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_frame_equal(keyword_frame, original)


@pytest.mark.parametrize("remove_extracted", [False, True], ids=["keep-extracted", "remove-extracted"])
@pytest.mark.parametrize(
    "patterns",
    [
        pytest.param([r"(?i)(\bdata\b)", r"analyst"], id="word-boundary-and-plain"),
        pytest.param([r"(red|blue)", r"(?P<lang>c\+\+|\.net)"], id="alternation-and-named-group"),
        pytest.param([r"b(lue)?", r"(?i)x_(y)"], id="optional-group-and-ignorecase"),
    ],
)
def test_extract_keywords_regex_matches_legacy(keyword_frame, patterns, remove_extracted):
    original = keyword_frame.copy(deep=True)
    expected = _legacy_extract_keywords(
        keyword_frame, "title", "body", remove_extracted=remove_extracted, use_regex=True, found=patterns
    )
    actual = _text.extract_keywords(
        keyword_frame, "title", "body", remove_extracted=remove_extracted, use_regex=True, found=patterns
    )

    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_frame_equal(keyword_frame, original)


@pytest.mark.parametrize("use_regex", [False, True], ids=["literal", "regex"])
def test_extract_keywords_repeated_calls_into_existing_column_match_legacy(keyword_frame, use_regex):
    original = keyword_frame.copy(deep=True)
    first = ["blue"] if not use_regex else [r"(blue)"]
    second = ["red", "blue"] if not use_regex else [r"(red)", r"(blue)"]

    expected = _legacy_extract_keywords(keyword_frame, "title", use_regex=use_regex, existing=first)
    expected = _legacy_extract_keywords(expected, "body", use_regex=use_regex, existing=second)

    actual = _text.extract_keywords(keyword_frame, "title", use_regex=use_regex, existing=first)
    actual = _text.extract_keywords(actual, "body", use_regex=use_regex, existing=second)

    null_mask = keyword_frame["existing"].isna()
    non_null_mask = keyword_frame["existing"].notna()

    pd.testing.assert_frame_equal(actual.loc[null_mask], expected.loc[null_mask])
    pd.testing.assert_frame_equal(actual.loc[non_null_mask], keyword_frame.loc[non_null_mask], check_dtype=False)
    pd.testing.assert_frame_equal(keyword_frame, original)


@pytest.mark.extras
def test_extract_keywords_aho_corasick_and_regex_paths_agree(monkeypatch, keyword_frame):
    pytest.importorskip("ahocorasick")
    original = keyword_frame.copy(deep=True)
    keywords = ["data", "data analyst", "analyst", "c++", ".net", "x_y", "red"]

    with_automaton = _text.extract_keywords(keyword_frame, "title", "body", found=keywords)
    original_try_import = matching.try_import
    monkeypatch.setattr(
        matching,
        "try_import",
        lambda module_name: None if module_name == "ahocorasick" else original_try_import(module_name),
    )
    regex_only = _text.extract_keywords(keyword_frame, "title", "body", found=keywords)

    pd.testing.assert_frame_equal(with_automaton, regex_only)
    pd.testing.assert_frame_equal(keyword_frame, original)


def test_extract_keywords_overlapping_keywords_respect_priority():
    frame = pd.DataFrame({"text": ["x ab c", "ab c x", "x ab"]})
    original = frame.copy(deep=True)

    result = _text.extract_keywords(frame, "text", found=["ab c", "x ab"])

    assert result["found"].tolist() == ["Ab C", "Ab C", "X Ab"]
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize("use_regex", [False, True], ids=["literal", "regex"])
def test_extract_keywords_preserves_existing_uppercase_and_mixed_case(use_regex):
    upper_frame = pd.DataFrame({"text": ["blue sky"], "existing": ["USA HQ"]})
    upper_original = upper_frame.copy(deep=True)
    keywords = [r"(blue)"] if use_regex else ["blue"]

    upper_result = _text.extract_keywords(upper_frame, "text", use_regex=use_regex, existing=keywords)
    assert upper_result["existing"].tolist() == ["USA HQ"]
    pd.testing.assert_frame_equal(upper_frame, upper_original)

    mixed_frame = pd.DataFrame(
        {
            "text": ["red car", "blue sky", "red house"],
            "existing": ["iPhone", "McDonald's", None],
        }
    )
    mixed_original = mixed_frame.copy(deep=True)
    mixed_keywords = [r"(red)"] if use_regex else ["red"]

    mixed_result = _text.extract_keywords(mixed_frame, "text", use_regex=use_regex, existing=mixed_keywords)
    assert mixed_result["existing"].tolist() == ["iPhone", "McDonald's", "Red"]
    pd.testing.assert_frame_equal(mixed_frame, mixed_original)


@pytest.mark.parametrize("use_regex", [False, True], ids=["literal", "regex"])
def test_extract_keywords_repeated_calls_preserve_existing_and_earlier_values(use_regex):
    frame = pd.DataFrame(
        {
            "source_a": ["red", "blue", "red", "green", "blue"],
            "source_b": ["green", "red", "blue", "blue", "red"],
            "existing": ["USA HQ", "iPhone", None, None, "McDonald's"],
        }
    )
    original = frame.copy(deep=True)

    first_kw = [r"(red)"] if use_regex else ["red"]
    second_kw = [r"(blue)", r"(red)"] if use_regex else ["blue", "red"]

    step1 = _text.extract_keywords(frame, "source_a", use_regex=use_regex, existing=first_kw)
    pd.testing.assert_series_equal(
        step1["existing"],
        pd.Series(["USA HQ", "iPhone", "Red", np.nan, "McDonald's"], name="existing", dtype=object),
        check_dtype=False,
    )
    pd.testing.assert_frame_equal(frame, original)

    step2 = _text.extract_keywords(step1, "source_b", use_regex=use_regex, existing=second_kw)
    assert step2["existing"].tolist() == ["USA HQ", "iPhone", "Red", "Blue", "McDonald's"]
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize("use_regex", [False, True], ids=["literal", "regex"])
def test_extract_keywords_entry_point_parity_and_immutability(use_regex):
    frame = pd.DataFrame(
        {
            "text": ["red car", "blue sky", "red house"],
            "existing": ["iPhone", "USA HQ", None],
        }
    )
    original = frame.copy(deep=True)
    keywords = [r"(red)"] if use_regex else ["red"]

    func_result = _text.extract_keywords(frame, "text", use_regex=use_regex, existing=keywords)
    pd.testing.assert_frame_equal(frame, original)

    bd_input = BaseData(frame.copy(deep=True))
    bd_result = bd_input.extract_keywords("text", use_regex=use_regex, existing=keywords, inplace=False)
    pd.testing.assert_frame_equal(pd.DataFrame(bd_result), func_result)
    pd.testing.assert_frame_equal(pd.DataFrame(bd_input), original)

    bd_inplace = BaseData(frame.copy(deep=True))
    ret_bd = bd_inplace.extract_keywords("text", use_regex=use_regex, existing=keywords, inplace=True)
    assert ret_bd is None
    pd.testing.assert_frame_equal(pd.DataFrame(bd_inplace), func_result)

    acc_result = frame.bynat.extract_keywords("text", use_regex=use_regex, existing=keywords, inplace=False)
    pd.testing.assert_frame_equal(acc_result, func_result)
    pd.testing.assert_frame_equal(frame, original)

    acc_inplace_df = frame.copy(deep=True)
    ret_acc = acc_inplace_df.bynat.extract_keywords("text", use_regex=use_regex, existing=keywords, inplace=True)
    assert ret_acc is None
    pd.testing.assert_frame_equal(acc_inplace_df, func_result)
