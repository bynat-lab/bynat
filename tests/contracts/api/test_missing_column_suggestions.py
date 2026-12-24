"""Contract: missing-column messages suggest nearby names on every surface."""

import logging

import pandas as pd
import pytest

from bynat.analytics import Analyzer
from bynat.cleaning import BaseData
from bynat.profiling import profile

pytestmark = pytest.mark.unit

FRAME = pd.DataFrame({"address": ["Cairo"], "city": ["Cairo"]})


def test_profile_missing_column_suggests_on_every_surface():
    for call in (
        lambda: profile(FRAME, "adress"),
        lambda: BaseData(FRAME).profile("adress"),
        lambda: FRAME.copy().bynat.profile("adress"),
    ):
        with pytest.raises(KeyError, match="Did you mean 'address'?"):
            call()


def test_melt_transform_pivot_missing_id_vars_suggests_on_every_surface():
    for call in (
        lambda: BaseData(FRAME).melt_transform_pivot("adress"),
        lambda: FRAME.copy().bynat.melt_transform_pivot("adress"),
    ):
        with pytest.raises(ValueError, match="Did you mean 'address'?"):
            call()


def test_analytics_missing_column_warns_with_suggestion_without_raising(caplog):
    with caplog.at_level(logging.WARNING, logger="bynat.analytics._insights"):
        result = Analyzer(FRAME).get_kpi_value("adress", agg_func="sum")

    assert result == {"data": None, "title": "adress"}
    assert "Did you mean 'address'?" in caplog.text


def test_analytics_missing_column_keeps_degraded_empty_data(caplog):
    with caplog.at_level(logging.WARNING, logger="bynat.analytics._insights"):
        result = Analyzer(FRAME).get_categorical_distribution("adress")

    assert result == {"data": []}
    assert "Did you mean 'address'?" in caplog.text
