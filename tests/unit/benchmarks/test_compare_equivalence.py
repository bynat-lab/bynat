"""Unit tests for Phase 3 benchmark output equivalence checking."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.compare import check_equivalence
from benchmarks.compare.adapters import ADAPTERS, BenchmarkAdapter
from benchmarks.compare.check_equivalence import (
    check_workload_equivalence,
    main,
    run_equivalence_suite,
)
from benchmarks.compare.workloads import WORKLOAD_CONTRACTS

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("workload", list(WORKLOAD_CONTRACTS.keys()))
def test_bynat_vs_pandas_equivalence_10k(workload: str) -> None:
    results = check_workload_equivalence(
        workload,
        rows=10_000,
        libraries=["pandas"],
    )
    assert len(results) == 1
    res = results[0]
    assert res.status == "passed"
    assert res.details == ()
    assert res.reference_library == "bynat"
    assert res.candidate_library == "pandas"


def test_run_equivalence_suite_json_serializable_and_separates_statuses() -> None:
    report = run_equivalence_suite(rows=10_000)
    serialized = json.dumps(report)
    parsed = json.loads(serialized)

    assert parsed["passed"] is True
    counts = parsed["counts"]
    assert counts["failed"] == 0
    assert counts["passed"] >= 6
    assert counts["unsupported"] == 51
    assert counts["passed"] + counts["unsupported"] + counts["missing_dependency"] == len(
        parsed["results"]
    )
    for item in parsed["results"]:
        if item["candidate_library"] in {"skrub", "feature-engine", "missingno"}:
            assert item["status"] == "unsupported"


def test_cli_pandas_writes_valid_json_and_exits_zero(tmp_path: Path) -> None:
    out_json = tmp_path / "eq_report.json"
    exit_code = main(
        ["--rows", "10000", "--libraries", "pandas", "--json-out", str(out_json)]
    )
    assert exit_code == 0
    assert out_json.is_file()
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["passed"] is True
    assert report["counts"]["passed"] == 8
    assert report["counts"]["failed"] == 0


def test_cli_fail_on_missing_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _UnavailableProfiler(BenchmarkAdapter):
        name = "ydata-profiling"
        package_name = "__nonexistent_ydata_pkg_bynat__"

    patched = dict(ADAPTERS)
    patched["ydata-profiling"] = _UnavailableProfiler()
    monkeypatch.setattr(check_equivalence, "ADAPTERS", patched)

    exit_code = main(
        [
            "--workloads",
            "profiling",
            "--libraries",
            "ydata-profiling",
            "--rows",
            "10000",
            "--fail-on-missing-dependency",
        ]
    )
    assert exit_code == 1
