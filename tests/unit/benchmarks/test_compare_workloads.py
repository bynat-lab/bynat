"""Unit tests for Phase 3 benchmark workload contracts and adapters."""

from __future__ import annotations

import pytest

from benchmarks.compare.adapters import (
    _POLARS_KEYWORD_CAVEAT,
    ADAPTERS,
    BenchmarkAdapter,
    BynatAdapter,
    get_adapter,
)
from benchmarks.compare.datasets import WORKLOAD_SPECS, load_fixture
from benchmarks.compare.workloads import (
    ALL_LIBRARIES,
    WORKLOAD_CONTRACTS,
    get_workload_contract,
    load_workload_input,
)

pytestmark = pytest.mark.unit


def test_workload_contracts_match_dataset_specs() -> None:
    expected = set(WORKLOAD_SPECS.keys()) | {
        "grouped_outliers_200",
        "keyword_extraction_long",
    }
    assert set(WORKLOAD_CONTRACTS.keys()) == expected
    assert len(WORKLOAD_CONTRACTS) == 8


def test_claim_status_discipline() -> None:
    claim_workloads = {
        name for name, c in WORKLOAD_CONTRACTS.items() if c.claim_status == "claim"
    }
    exploratory_workloads = {
        name
        for name, c in WORKLOAD_CONTRACTS.items()
        if c.claim_status == "exploratory"
    }
    assert claim_workloads == {"grouped_outliers", "keyword_extraction"}
    assert exploratory_workloads == {
        "grouped_outliers_200",
        "keyword_extraction_long",
        "grouped_mode_imputation",
        "profiling",
        "six_rule_validation",
        "missing_value_report",
    }


def test_contracts_partition_all_libraries() -> None:
    all_libs = set(ALL_LIBRARIES)
    for name, contract in WORKLOAD_CONTRACTS.items():
        supported = set(contract.supported_libraries)
        unsupported = set(contract.unsupported_reasons.keys())
        assert supported.isdisjoint(unsupported), name
        assert supported | unsupported == all_libs, name
        for lib, reason in contract.unsupported_reasons.items():
            assert reason.strip(), f"{name}:{lib} has empty unsupported reason"


def test_load_workload_input_fixture_and_generated() -> None:
    fix_df, fix_hash = load_workload_input("profiling", rows=10_000, use_fixture=True)
    expected_df, expected_hash = load_fixture("profiling", 10_000)
    assert fix_hash == expected_hash
    assert fix_df.shape == expected_df.shape

    gen_df, gen_hash = load_workload_input("profiling", rows=10_000, use_fixture=False)
    assert gen_hash == expected_hash
    assert gen_df.shape == expected_df.shape


def test_adapter_registry_and_unknown_lookups() -> None:
    assert set(ADAPTERS.keys()) == set(ALL_LIBRARIES)
    assert isinstance(get_adapter("bynat"), BynatAdapter)
    with pytest.raises(KeyError, match="Unknown adapter"):
        get_adapter("does-not-exist")
    with pytest.raises(KeyError, match="Unknown workload"):
        get_workload_contract("does-not-exist")


def test_bynat_run_drop_outliers_drops_rows() -> None:
    df, _ = load_workload_input("grouped_outliers", rows=10_000)
    adapter = BynatAdapter()
    out = adapter.run_drop_outliers(df)
    assert len(out) < len(df)
    assert list(out.columns) == list(df.columns)


@pytest.mark.parametrize("library", ["skrub", "feature-engine", "missingno"])
def test_always_unsupported_libraries_report_reason(library: str) -> None:
    df, _ = load_workload_input("profiling", rows=10_000)
    adapter = get_adapter(library)
    for workload in WORKLOAD_CONTRACTS:
        result = adapter.run(workload, df)
        assert result.status == "unsupported"
        assert result.reason and result.reason.strip()


def test_missing_dependency_status_for_supported_workload() -> None:
    class _MissingAdapter(BenchmarkAdapter):
        name = "pandas"
        package_name = "__nonexistent_pkg_bynat_test__"

    df, _ = load_workload_input("profiling", rows=10_000)
    result = _MissingAdapter().run("profiling", df)
    assert result.status == "missing_dependency"
    assert "__nonexistent_pkg_bynat_test__" in (result.reason or "")


def test_polars_keyword_caveat_documents_regex_limitation() -> None:
    assert r"\b" in _POLARS_KEYWORD_CAVEAT
    assert "look-around" in _POLARS_KEYWORD_CAVEAT.lower()
