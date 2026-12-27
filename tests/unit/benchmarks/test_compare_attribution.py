"""Unit tests for grouped_outliers attribution adapter and sensitivity dataset."""

from __future__ import annotations

import pytest

from benchmarks.compare.adapters import (
    BynatAdapter,
    PandasAdapter,
    PandasLoopAdapter,
    PandasSinglePassAdapter,
    get_adapter,
)
from benchmarks.compare.check_equivalence import check_workload_equivalence
from benchmarks.compare.datasets import (
    generate_grouped_outliers,
    generate_keyword_extraction_long,
    load_fixture,
)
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


def test_pandas_single_pass_matches_pandas_and_passes_equivalence() -> None:
    assert isinstance(get_adapter("pandas_single_pass"), PandasSinglePassAdapter)
    df, _ = load_fixture("keyword_extraction", 10_000)
    ref = PandasAdapter().run("keyword_extraction", df)
    single = PandasSinglePassAdapter().run("keyword_extraction", df)
    assert ref.status == "ok" and single.status == "ok"
    for col in ("skill", "title", "body"):
        assert ref.output[col].equals(single.output[col]), f"Column mismatch: {col}"

    eq = check_workload_equivalence(
        "keyword_extraction",
        rows=10_000,
        libraries=["pandas_single_pass"],
        adapters={"bynat": BynatAdapter(), "pandas_single_pass": PandasSinglePassAdapter()},
    )
    assert len(eq) == 1 and eq[0].status == "passed", eq[0].details


def test_keyword_extraction_long_determinism_and_contract() -> None:
    contract = WORKLOAD_CONTRACTS["keyword_extraction_long"]
    assert contract.claim_status == "exploratory"
    assert set(contract.supported_libraries) == {"bynat", "pandas", "pandas_single_pass"}

    df1, h1 = generate_keyword_extraction_long(rows=10_000)
    df2, h2 = load_workload_input("keyword_extraction_long", rows=10_000)
    assert h1 == h2 and list(df1.columns) == ["title", "body"]
    assert min(len(str(v).split()) for v in df2["title"]) >= 20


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
