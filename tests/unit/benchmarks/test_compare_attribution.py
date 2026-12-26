"""Unit tests for grouped_outliers attribution adapter and sensitivity dataset."""

from __future__ import annotations

import pytest

from benchmarks.compare.adapters import BynatAdapter, PandasLoopAdapter, get_adapter
from benchmarks.compare.check_equivalence import check_workload_equivalence
from benchmarks.compare.datasets import generate_grouped_outliers, load_fixture
from benchmarks.compare.workloads import WORKLOAD_CONTRACTS, load_workload_input

pytestmark = pytest.mark.unit


def test_grouped_outliers_default_matches_committed_fixture() -> None:
    _, fix_hash_10k = load_fixture("grouped_outliers", 10_000)
    _, gen_hash_10k = generate_grouped_outliers(rows=10_000)
    assert gen_hash_10k == fix_hash_10k

    _, fix_hash_100k = load_fixture("grouped_outliers", 100_000)
    _, gen_hash_100k = generate_grouped_outliers(rows=100_000)
    assert gen_hash_100k == fix_hash_100k


def test_grouped_outliers_200_cardinality_and_non_claim_contract() -> None:
    contract = WORKLOAD_CONTRACTS["grouped_outliers_200"]
    assert contract.claim_status == "exploratory"
    assert contract.parameters["company_cardinality"] == 200
    assert "pandas_loop" in contract.supported_libraries

    df_default, _ = generate_grouped_outliers(rows=10_000)
    df_200, _ = load_workload_input("grouped_outliers_200", rows=10_000)
    assert list(df_200.columns) == list(df_default.columns)
    assert dict(df_200.dtypes) == dict(df_default.dtypes)
    assert df_200["country"].nunique() == df_default["country"].nunique()
    assert df_200["title"].nunique() == df_default["title"].nunique()
    assert df_200["company"].nunique() <= 200
    assert df_default["company"].nunique() > 200


def test_pandas_loop_registered_only_for_grouped_outliers() -> None:
    assert isinstance(get_adapter("pandas_loop"), PandasLoopAdapter)
    for name, contract in WORKLOAD_CONTRACTS.items():
        if name in ("grouped_outliers", "grouped_outliers_200"):
            assert "pandas_loop" in contract.supported_libraries
        else:
            assert "pandas_loop" not in contract.supported_libraries
            assert "pandas_loop" in contract.unsupported_reasons


@pytest.mark.parametrize("workload", ["grouped_outliers", "grouped_outliers_200"])
def test_pandas_loop_passes_equivalence_against_bynat(workload: str) -> None:
    results = check_workload_equivalence(
        workload,
        rows=10_000,
        libraries=["pandas_loop"],
        adapters={"bynat": BynatAdapter(), "pandas_loop": PandasLoopAdapter()},
    )
    assert len(results) == 1
    assert results[0].status == "passed", results[0].details
