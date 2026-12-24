"""Contract: fixed-choice parameters expose the same Literal set on every surface."""

import inspect
from pathlib import Path
from typing import get_args

import pytest

from bynat._accessors import dataframe as dataframe_module
from bynat._accessors.dataframe import BynatAccessor
from bynat.analytics import Analyzer
from bynat.cleaning import BaseData, _stats

pytestmark = pytest.mark.unit

STUB = Path(dataframe_module.__file__).with_suffix(".pyi")


def _annotation(callable_, parameter):
    return inspect.signature(callable_).parameters[parameter].annotation


def test_fill_missing_strategy_is_literal_on_every_surface():
    expected = ("median", "mean", "mode", "mod")
    for callable_ in (
        _stats.fill_missing,
        _stats.fill_missing_from,
        BaseData.fill_missing,
        BaseData.fill_missing_from,
        BynatAccessor.fill_missing,
        BynatAccessor.fill_missing_from,
    ):
        assert get_args(_annotation(callable_, "strategy")) == expected
    assert "Literal['median', 'mean', 'mode', 'mod']" in STUB.read_text(encoding="utf-8")


def test_mode_tie_breaker_is_literal_on_every_surface():
    expected = ("sorted", "first")
    for callable_ in (
        _stats.fill_missing,
        _stats.fill_missing_from,
        _stats.get_hierarchical_stats,
        BaseData.fill_missing,
        BaseData.fill_missing_from,
        BaseData.get_hierarchical_stats,
        BynatAccessor.fill_missing,
        BynatAccessor.fill_missing_from,
        BynatAccessor.get_hierarchical_stats,
    ):
        assert get_args(_annotation(callable_, "tie_breaker")) == expected
    assert "Literal['sorted', 'first']" in STUB.read_text(encoding="utf-8")


def test_move_column_position_is_literal_on_every_surface():
    expected = ("before", "after")
    for callable_ in (BaseData.move_column, BynatAccessor.move_column):
        assert get_args(_annotation(callable_, "position")) == expected
    assert "Literal['before', 'after']" in STUB.read_text(encoding="utf-8")


def test_analytics_orient_is_literal_on_every_surface():
    expected = ("dict", "list", "series", "split", "tight", "records", "index")
    for callable_ in (
        Analyzer.get_categorical_distribution,
        Analyzer.get_numerical_aggregation,
        Analyzer.get_time_series,
        Analyzer.get_bins,
        BynatAccessor.get_categorical_distribution,
        BynatAccessor.get_numerical_aggregation,
        BynatAccessor.get_time_series,
        BynatAccessor.get_bins,
    ):
        assert get_args(_annotation(callable_, "orient")) == expected
    assert "Literal['dict', 'list', 'series', 'split', 'tight', 'records', 'index']" in STUB.read_text(encoding="utf-8")


def test_json_and_sql_choice_parameters_use_existing_aliases():
    assert get_args(_annotation(BaseData.save_to_json, "orient")) == (
        "split", "records", "index", "columns", "values", "table",
    )
    assert get_args(_annotation(BaseData.save_to_sql, "if_exists")) == (
        "fail", "replace", "append",
    )


def test_agg_func_remains_an_open_string_with_documented_examples():
    for callable_ in (
        Analyzer.get_numerical_aggregation,
        Analyzer.get_time_series,
        Analyzer.get_kpi_value,
        BynatAccessor.get_numerical_aggregation,
    ):
        assert _annotation(callable_, "agg_func") is str
    doc = inspect.getdoc(Analyzer.get_kpi_value) or ""
    assert "mean" in doc and "sum" in doc and "count" in doc
