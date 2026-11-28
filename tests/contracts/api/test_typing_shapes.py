"""Contract tests for public TypedDict shapes and unchanged runtime mappings."""

import pandas as pd
import pytest

from bynat.cleaning import BaseData
from bynat.cleaning._stats import HierarchicalStatsDict
from bynat.profiling import profile
from bynat.profiling.report import (
    ColumnProfileDict,
    DatasetProfileDict,
    ProfileReportDict,
)

pytestmark = pytest.mark.integration


def _report():
    return profile(pd.DataFrame({"value": [1, 2, 3], "city": ["a", "b", "a"]}))


@pytest.mark.parametrize(
    ("typed_dict", "payload_name"),
    [
        (DatasetProfileDict, "dataset"),
        (ColumnProfileDict, "column"),
        (ProfileReportDict, "report"),
    ],
)
def test_typeddict_keys_match_real_to_dict_output(typed_dict, payload_name):
    report = _report()
    payloads = {
        "dataset": report.dataset.to_dict(),
        "column": report.columns["value"].to_dict(),
        "report": report.to_dict(),
    }
    payload = payloads[payload_name]

    assert type(payload) is dict
    assert set(typed_dict.__annotations__) == set(payload)
    assert set(typed_dict.__required_keys__) == set(payload)


def test_profile_reportdict_nested_shapes_are_real():
    payload = _report().to_dict()

    assert set(payload) == {"dataset", "columns"}
    assert set(payload["dataset"]) == set(DatasetProfileDict.__annotations__)
    assert all(set(column) == set(ColumnProfileDict.__annotations__) for column in payload["columns"].values())


def test_hierarchical_stats_typeddict_matches_dict_output():
    frame = BaseData(pd.DataFrame({"value": [1, 2, 3], "city": ["a", "b", "a"]}))
    payload = frame.get_hierarchical_stats("value", hierarchy_cols=["city"], output_type=dict)

    assert type(payload) is dict
    assert set(HierarchicalStatsDict.__annotations__) == set(payload)
    assert set(HierarchicalStatsDict.__required_keys__) == set(payload)


def test_report_getitem_runtime_contract_is_unchanged():
    report = _report()

    assert report["dataset"] is report.dataset
    assert report["columns"] is report.columns
    assert report.dataset["row_count"] == 3
    assert report.columns["value"]["dtype"] == report.columns["value"].dtype

    # Wrong keys are intentionally checked at runtime; the typed overloads flag
    # them statically, so route these negative checks through getattr.
    with pytest.raises(KeyError):
        getattr(report, "__getitem__")("missing")
    with pytest.raises(KeyError):
        getattr(report.dataset, "__getitem__")("missing")
    with pytest.raises(KeyError):
        getattr(report.columns["value"], "__getitem__")("missing")
