"""Unit tests for the never-raising column-name suggestion helper."""

import pytest

from bynat._internal.suggestions import suggest_closest


def test_suggest_closest_finds_a_nearby_column():
    assert suggest_closest("adress", ["address", "city"]) == " Did you mean 'address'?"


def test_suggest_closest_returns_empty_for_an_unrelated_name():
    assert suggest_closest("zzzz", ["address", "city"]) == ""


def test_suggest_closest_returns_empty_for_invalid_names():
    assert suggest_closest(None, ["address"]) == ""
    assert suggest_closest(7, ["address"]) == ""
    assert suggest_closest("", ["address"]) == ""


def test_suggest_closest_returns_empty_for_invalid_column_containers():
    assert suggest_closest("adress", None) == ""
    assert suggest_closest("adress", "address") == ""
    assert suggest_closest("adress", []) == ""


def test_suggest_closest_ignores_non_string_column_labels():
    assert suggest_closest("adress", [1, 2, ("a", "b")]) == ""
    assert suggest_closest("adress", ["address", 1, ("a", "b")]) == " Did you mean 'address'?"


def test_suggest_closest_never_raises_for_a_broken_container():
    class Broken:
        def __iter__(self):
            raise RuntimeError("broken")

    assert suggest_closest("adress", Broken()) == ""


@pytest.mark.parametrize("cutoff", [0.0, 1.0])
def test_suggest_closest_honors_the_cutoff(cutoff):
    result = suggest_closest("adress", ["address"], cutoff=cutoff)
    assert result == (" Did you mean 'address'?" if cutoff == 0.0 else "")
