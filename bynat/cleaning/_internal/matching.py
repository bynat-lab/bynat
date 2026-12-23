"""Keyword and pattern matching helpers for the text cleaning functions."""

import re
from collections.abc import Sequence
from typing import cast

import numpy as np
import pandas as pd

from bynat._internal import (
    native_first_literal_matches,
    native_remove_literal_keywords,
)

from .optional import try_import

__all__ = [
    "apply_literal_removals",
    "apply_removal_patterns",
    "first_literal_matches",
    "first_regex_matches",
]

_WHITESPACE = re.compile(r'\s+')


def is_ascii_word_char(char: str) -> bool:
    r"""Match `\w` for an ASCII character.

    Args:
        char (str): Single character to test.

    Returns:
        bool: True for an ASCII letter, digit, or underscore.
    """
    return char.isalnum() or char == '_'


def first_literal_matches(texts: pd.Index | np.ndarray, keywords: Sequence[str]) -> list[int | None]:
    """Return each text's highest-priority whole-word keyword index.

    One zero-width alternation finds every candidate start position, so
    overlapping keywords are all seen while each text is scanned once. Pure
    ASCII texts use an Aho-Corasick automaton instead when the optional
    `pyahocorasick` dependency is installed and every keyword is ASCII; both
    paths give the same result.
    """
    pattern: re.Pattern | None = None
    all_ascii_keywords = all(word.isascii() for word in keywords)

    if all_ascii_keywords and len(texts) > 0:
        text_list = [str(text) for text in texts]
        native_codes = native_first_literal_matches(text_list, [str(word) for word in keywords])
        if native_codes is not None:
            results: list[int | None] = []
            for idx, code in enumerate(native_codes.tolist()):
                if code >= 0:
                    results.append(int(code))
                elif code == -1:
                    results.append(None)
                else:
                    if pattern is None:
                        pattern = re.compile(
                            r"(?=(?<!\w)(?:" + "|".join(f"({re.escape(word)})" for word in keywords) + r")(?!\w))",
                            re.IGNORECASE,
                        )
                    fallback_best: int | None = None
                    for match in pattern.finditer(text_list[idx]):
                        priority = cast(int, match.lastindex) - 1
                        if fallback_best is None or priority < fallback_best:
                            fallback_best = priority
                            if fallback_best == 0:
                                break
                    results.append(fallback_best)
            return results

    automaton = None
    ahocorasick = try_import("ahocorasick") if all_ascii_keywords else None

    if ahocorasick is not None:
        automaton = ahocorasick.Automaton()
        priorities: dict[str, int] = {}

        for priority, word in enumerate(keywords):
            priorities.setdefault(word.lower(), priority)

        for word_lower, priority in priorities.items():
            automaton.add_word(word_lower, (len(word_lower), priority))

        automaton.make_automaton()

    matches: list[int | None] = []

    for text in texts:
        best: int | None = None

        if automaton is not None and text.isascii():
            text_lower = text.lower()
            text_len = len(text_lower)

            for end_index, (word_len, priority) in automaton.iter(text_lower):
                if best is not None and priority >= best:
                    continue

                start_index = end_index - word_len + 1

                if start_index > 0 and is_ascii_word_char(text_lower[start_index - 1]):
                    continue

                if end_index + 1 < text_len and is_ascii_word_char(text_lower[end_index + 1]):
                    continue

                best = priority

        else:
            if pattern is None:
                pattern = re.compile(
                    r"(?=(?<!\w)(?:" + "|".join(f"({re.escape(word)})" for word in keywords) + r")(?!\w))",
                    re.IGNORECASE,
                )
            for match in pattern.finditer(text):
                priority = cast(int, match.lastindex) - 1

                if best is None or priority < best:
                    best = priority

                    if best == 0:
                        break

        matches.append(best)

    return matches


def first_regex_matches(texts: pd.Index | np.ndarray, patterns: Sequence[re.Pattern]) -> pd.Series:
    """Return the first capture group of each text's best pattern."""
    found = pd.Series(np.nan, index = range(len(texts)), dtype = object)
    unresolved = pd.Series(texts, dtype = object)

    for compiled in patterns:
        if unresolved.empty:
            break

        extracted_match = unresolved.str.extract(compiled, expand = True)

        if extracted_match.empty:
            continue

        match_col = extracted_match.iloc[:, 0]
        hit = match_col.notna()

        found.loc[match_col.index[hit]] = match_col[hit]
        unresolved = unresolved[~hit]

    return found


def apply_removal_patterns(series: pd.Series, patterns: Sequence[re.Pattern]) -> pd.Series:
    """Return `series` with every pattern match replaced by None.

    Args:
        series (pd.Series): Text values to filter.
        patterns (Sequence[re.Pattern]): Compiled patterns; a match marks a value
            for removal.

    Returns:
        pd.Series: The input values with matched entries set to None.
    """
    text = series.astype(str)
    uniques = text.unique()
    cleaned = {}

    for value in uniques:
        stripped = value

        for idx, compiled in enumerate(patterns):
            stripped = compiled.sub('', stripped)
            if idx + 1 < len(patterns):
                stripped = _WHITESPACE.sub(' ', stripped).strip()

        cleaned[value] = _WHITESPACE.sub(' ', stripped).strip()

    return text.map(cleaned)


def apply_literal_removals(
    series: pd.Series,
    keyword_groups: Sequence[Sequence[str]],
) -> pd.Series:
    """Remove ordered literal keyword groups from ``series``.

    Uses the native C++20 Aho-Corasick kernel when available and all keywords
    are ASCII, falling back to compiled regex replacement for non-ASCII texts
    or when the native module is absent.

    Args:
        series (pd.Series): Text values to filter.
        keyword_groups (Sequence[Sequence[str]]): Ordered literal keyword
            groups to remove sequentially.

    Returns:
        pd.Series: The input values with matched keywords removed and
        whitespace collapsed.
    """
    text = series.astype(str)
    uniques = text.unique()
    unique_list = [str(value) for value in uniques]
    groups_list = [[str(word) for word in group] for group in keyword_groups]

    if unique_list and all(
        word.isascii() for group in groups_list for word in group
    ):
        native_result = native_remove_literal_keywords(unique_list, groups_list)
        if native_result is not None:
            cleaned_list, fallback_indices = native_result
            if fallback_indices:
                compiled_patterns = [
                    re.compile(
                        rf"(?<!\w)({'|'.join(re.escape(word) for word in group)})(?!\w)",
                        re.IGNORECASE,
                    )
                    for group in groups_list
                ]
                for idx in fallback_indices:
                    stripped = unique_list[idx]
                    for g_idx, compiled in enumerate(compiled_patterns):
                        stripped = compiled.sub('', stripped)
                        if g_idx + 1 < len(compiled_patterns):
                            stripped = _WHITESPACE.sub(' ', stripped).strip()
                    cleaned_list[idx] = _WHITESPACE.sub(' ', stripped).strip()
            return text.map(dict(zip(uniques, cleaned_list)))

    compiled_patterns = [
        re.compile(
            rf"(?<!\w)({'|'.join(re.escape(word) for word in group)})(?!\w)",
            re.IGNORECASE,
        )
        for group in groups_list
    ]
    return apply_removal_patterns(text, compiled_patterns)
