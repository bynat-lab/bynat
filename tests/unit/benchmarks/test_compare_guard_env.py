"""Unit tests for environment-aware guard comparison and provenance helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from benchmarks.compare import guard, record

pytestmark = pytest.mark.unit


def _baseline() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "baseline_release": "0.7.0",
        "environment_type": "windows-11-amd64-local",
        "fingerprint": {
            "environment_tag": "windows-11-amd64-local",
            "cpu_model": "Intel i5-12500H",
            "os_system": "Windows",
            "python_version": "3.14.5",
            "pandas_version": "3.1.2",
            "pyperf_config": {"processes": 5, "values": 5, "warmups": 2, "loops": 1, "affinity": "0"},
        },
        "cells": [
            {
                "workload": "grouped_outliers", "rows": 100_000, "library": "bynat",
                "median_seconds": 0.100, "replicate_count": 25, "raw_pyperf_file": None,
                "comparator_library": "pandas", "comparator_median_seconds": 0.120, "ratio": 0.100 / 0.120,
            },
            {
                "workload": "keyword_extraction", "rows": 100_000, "library": "bynat",
                "median_seconds": 0.200, "replicate_count": 25, "raw_pyperf_file": None,
                "comparator_library": "pandas", "comparator_median_seconds": 3.000, "ratio": 0.200 / 3.000,
            },
        ],
    }


def _current(
    *,
    g_bynat: float = 0.100,
    g_pandas: float = 0.120,
    k_bynat: float = 0.200,
    k_pandas: float = 3.000,
    env_tag: str = "linux-24.04-x86_64-ci",
    cpu_model: str = "AMD EPYC",
    os_system: str = "Linux",
    eq_passed: bool = True,
    include_comparator: bool = True,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = [
        {"workload": "grouped_outliers", "rows": 100_000, "library": "bynat", "equivalence_status": "reference", "timing_status": "recorded", "median_seconds": g_bynat, "replicate_count": 10, "raw_pyperf_file": None},
        {"workload": "keyword_extraction", "rows": 100_000, "library": "bynat", "equivalence_status": "reference", "timing_status": "recorded", "median_seconds": k_bynat, "replicate_count": 10, "raw_pyperf_file": None},
    ]
    if include_comparator:
        results.extend([
            {"workload": "grouped_outliers", "rows": 100_000, "library": "pandas", "equivalence_status": "passed", "timing_status": "recorded", "median_seconds": g_pandas, "replicate_count": 10, "raw_pyperf_file": None},
            {"workload": "keyword_extraction", "rows": 100_000, "library": "pandas", "equivalence_status": "passed", "timing_status": "recorded", "median_seconds": k_pandas, "replicate_count": 10, "raw_pyperf_file": None},
        ])
    return {
        "schema_version": 1,
        "equivalence_gate": {"passed": eq_passed, "failed_cells": []},
        "machine": {"cpu_model": cpu_model, "os_system": os_system},
        "software": {"python_version": "3.14.5", "pandas_version": "3.1.2"},
        "run": {
            "environment_tag": env_tag,
            "bynat_version": "0.7.0",
            "bynat_native_available": True,
            "pyperf_config": {"processes": 2, "values": 5, "warmups": 2, "loops": 1, "affinity": "0"},
        },
        "results": results,
    }


def test_cross_environment_unchanged_ratio_passes_with_60pct_abs_shift() -> None:
    cur = _current(g_bynat=0.160, g_pandas=0.192, k_bynat=0.320, k_pandas=4.800)
    report = guard.compare_against_baseline(_baseline(), cur)
    assert report["passed"] is True
    assert report["environment_match"] is False
    assert report["comparison_mode"] == "cross_environment"
    assert report["effective_threshold_pct"] == 50.0


def test_cross_environment_60pct_ratio_regression_fails() -> None:
    cur = _current(g_bynat=0.160, g_pandas=0.120)
    report = guard.compare_against_baseline(_baseline(), cur)
    assert report["passed"] is False
    assert report["comparison_mode"] == "cross_environment"
    assert report["failed_cells"][0]["status"] == "regressed"
    md = guard.format_markdown_report(report)
    assert "cross_environment" in md
    assert "AMD EPYC" in md


def test_missing_comparator_marks_cells_invalid_and_fails() -> None:
    cur = _current(include_comparator=False)
    report = guard.compare_against_baseline(_baseline(), cur)
    assert report["passed"] is False
    assert all(c["status"] == "invalid" for c in report["failed_cells"])

    bad_base = _baseline()
    del bad_base["cells"][0]["comparator_median_seconds"]
    bad_report = guard.compare_against_baseline(bad_base, _current())
    assert bad_report["passed"] is False
    assert bad_report["failed_cells"][0]["status"] == "invalid"


def test_unrelated_global_eq_failure_does_not_block_valid_cells(tmp_path: Path) -> None:
    cur = _current(eq_passed=False)
    report = guard.compare_against_baseline(_baseline(), cur)
    assert report["passed"] is True
    assert report["equivalence_ok"] is False

    cur_path = tmp_path / "cur.json"
    out_base = tmp_path / "base.json"
    cur_path.write_text(json.dumps(cur), encoding="utf-8")
    payload = guard.refresh_baseline(
        cur_path, out_base, release_version="0.7.0", provenance_note="t", allow_overwrite=True
    )
    assert payload["environment_type"] == "linux-24.04-x86_64-ci"
    assert payload["fingerprint"]["environment_tag"] == "linux-24.04-x86_64-ci"


def test_harness_source_hash_and_print_flag(capsys: pytest.CaptureFixture[str]) -> None:
    h1 = record.compute_harness_source_hash()
    h2 = record.compute_harness_source_hash()
    assert len(h1) == 64 and h1 == h2
    assert record.main(["--print-source-hash"]) == 0
    assert capsys.readouterr().out.strip() == h1
