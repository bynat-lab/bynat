"""Unit tests for the accessor's private inplace-rejection guard."""

import pytest

from bynat._accessors._binding import _reject_inplace


def test_reject_inplace_is_silent_without_the_keyword():
    assert _reject_inplace("get_bins", {"bins": 2}) is None


def test_reject_inplace_raises_the_pinned_type_error():
    with pytest.raises(TypeError) as excinfo:
        _reject_inplace("get_kpi_value", {"inplace": True})

    assert str(excinfo.value) == (
        "get_kpi_value() got an unexpected keyword argument 'inplace'"
    )
