"""Unit tests for benchmarks.compare.guard (Phase 6 CI regression guard)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from benchmarks.compare import guard

pytestmark = pytest.mark.unit


def _repo_root() -> Path:
    env_root = os.environ.get("BYNAT_VERIFY_REPO_ROOT")
    return Path(env_root) if env_root else Path(__file__).resolve().parents[3]


def _make_baseline(release: str = "0.7.0") -> dict[str, Any]:
    return {
        "schema_version": 1,
        "baseline_release": release,
        "cells": [
            {"workload": "grouped_outliers", "rows": 100_000, "library": "bynat", "median_seconds": 0.100, "replicate_count": 10, "raw_pyperf_file": None},
            {"workload": "keyword_extraction", "rows": 100_000, "library": "bynat", "median_seconds": 0.200, "replicate_count": 10, "raw_pyperf_file": None},
        ],
    }


def _make_current(
    *,
    grouped_median: float | None = 0.100,
    keyword_median: float | None = 0.200,
    eq_passed: bool = True,
    grouped_eq: str = "reference",
    grouped_timing: str = "recorded",
    native_available: bool = True,
    version: str = "0.7.0",
    include_keyword: bool = True,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = [
        {
            "workload": "grouped_outliers",
            "rows": 100_000,
            "library": "bynat",
            "dataset_hash": "hash-g",
            "equivalence_status": grouped_eq,
            "timing_status": grouped_timing,
            "median_seconds": grouped_median,
            "replicate_count": 10,
            "iqr_seconds": 0.001,
            "min_seconds": grouped_median,
            "raw_pyperf_file": None,
        }
    ]
    if include_keyword:
        results.append(
            {
                "workload": "keyword_extraction",
                "rows": 100_000,
                "library": "bynat",
                "dataset_hash": "hash-k",
                "equivalence_status": "reference",
                "timing_status": "recorded",
                "median_seconds": keyword_median,
                "replicate_count": 10,
                "iqr_seconds": 0.002,
                "min_seconds": keyword_median,
                "raw_pyperf_file": None,
            }
        )
    return {
        "schema_version": 1,
        "equivalence_gate": {"passed": eq_passed},
        "run": {"bynat_version": version, "bynat_native_available": native_available},
        "results": results,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_deliberate_30_percent_slowdown_fails_and_reports_cell(tmp_path: Path) -> None:
    base = _write_json(tmp_path / "base.json", _make_baseline())
    cur = _write_json(tmp_path / "cur.json", _make_current(keyword_median=0.260))
    md = tmp_path / "summary.md"

    code = guard.main(["--compare", str(cur), "--baseline", str(base), "--markdown-out", str(md)])
    text = md.read_text(encoding="utf-8")

    assert code == 1
    assert "FAIL" in text
    assert "keyword_extraction" in text
    assert "+30.00%" in text
    assert "200.00" in text
    assert "260.00" in text
    assert "regressed" in text.lower()


def test_stable_and_within_threshold_passes(tmp_path: Path) -> None:
    base = _write_json(tmp_path / "base.json", _make_baseline())
    cur = _write_json(tmp_path / "cur.json", _make_current(grouped_median=0.100, keyword_median=0.220))
    md = tmp_path / "summary.md"

    code = guard.main(["--compare", str(cur), "--baseline", str(base), "--markdown-out", str(md)])
    assert code == 0
    assert "PASS" in md.read_text(encoding="utf-8")


def test_missing_or_invalid_benchmark_data_fails() -> None:
    base = _make_baseline()
    missing = guard.compare_against_baseline(base, _make_current(include_keyword=False))
    zero_med = guard.compare_against_baseline(base, _make_current(grouped_median=0.0))
    none_med = guard.compare_against_baseline(base, _make_current(grouped_median=None))

    assert missing["passed"] is False and missing["failed_cells"][0]["status"] == "missing"
    assert zero_med["passed"] is False and zero_med["failed_cells"][0]["status"] == "invalid"
    assert none_med["passed"] is False and none_med["failed_cells"][0]["status"] == "invalid"


def test_equivalence_failure_prevents_timing_comparison(tmp_path: Path) -> None:
    base = _write_json(tmp_path / "base.json", _make_baseline())
    cur_payload = _make_current(
        grouped_median=0.050, eq_passed=False, grouped_eq="failed", grouped_timing="skipped_equivalence_failed"
    )
    cur = _write_json(tmp_path / "cur.json", cur_payload)

    report = guard.compare_against_baseline(_make_baseline(), cur_payload)
    assert report["passed"] is False
    assert report["failed_cells"][0]["status"] == "equivalence_failed"
    assert report["failed_cells"][0]["pct_change"] is None
    assert guard.main(["--compare", str(cur), "--baseline", str(base)]) == 1


def test_stale_baseline_detection() -> None:
    releases = ["0.5.0", "0.6.0", "0.7.0", "0.8.0"]
    stale_age = guard.check_baseline_age("0.5.0", "0.8.0", max_release_age=2, releases=releases)
    fresh_age = guard.check_baseline_age("0.6.0", "0.8.0", max_release_age=2, releases=releases)
    report = guard.compare_against_baseline(_make_baseline("0.5.0"), _make_current(version="0.8.0"), releases=releases)

    assert stale_age["stale"] is True and stale_age["releases_behind"] == 3
    assert fresh_age["stale"] is False and fresh_age["releases_behind"] == 2
    assert report["passed"] is False and report["baseline_age"]["stale"] is True


def test_refresh_baseline_requires_explicit_confirmation_and_valid_native_data(tmp_path: Path) -> None:
    base = _write_json(tmp_path / "baseline.json", _make_baseline())
    valid_cur = _write_json(tmp_path / "valid.json", _make_current())
    no_native = _write_json(tmp_path / "no_native.json", _make_current(native_available=False))
    bad_eq = _write_json(tmp_path / "bad_eq.json", _make_current(eq_passed=False))

    with pytest.raises(RuntimeError):
        guard.refresh_baseline(valid_cur, base, release_version="0.7.0", provenance_note="t", allow_overwrite=False)
    assert guard.main(["--refresh-baseline", str(valid_cur), "--baseline", str(base), "--release", "0.7.0"]) == 2

    with pytest.raises(ValueError):
        guard.refresh_baseline(no_native, base, release_version="0.7.0", provenance_note="t", allow_overwrite=True)
    with pytest.raises(ValueError):
        guard.refresh_baseline(bad_eq, base, release_version="0.7.0", provenance_note="t", allow_overwrite=True)

    assert guard.main(["--refresh-baseline", str(valid_cur), "--baseline", str(base), "--confirm-refresh", "--release", "0.7.0"]) == 0
    refreshed = json.loads(base.read_text(encoding="utf-8"))
    assert refreshed["schema_version"] == 1 and len(refreshed["cells"]) == 2


def test_committed_baseline_file_is_valid() -> None:
    payload = json.loads((_repo_root() / "benchmarks" / "results" / "baseline.json").read_text(encoding="utf-8"))
    keys = {(c["workload"], c["rows"], c["library"]) for c in payload["cells"]}

    assert payload["schema_version"] == 1
    assert ("grouped_outliers", 100_000, "bynat") in keys
    assert ("keyword_extraction", 100_000, "bynat") in keys
    assert payload["claim_verdicts"]["grouped_outliers"] == "NOT_ESTABLISHED"


def test_bench_workflow_uses_isolated_pep517_build() -> None:
    text = (_repo_root() / ".github" / "workflows" / "bench.yml").read_text(encoding="utf-8")
    assert "--no-build-isolation" not in text
    assert "--no-editable" not in text
    assert 'pip install --no-deps "$GITHUB_WORKSPACE"' in text
    assert "\n  push:" not in text
