"""Unit tests for Phase 4 benchmark recorder and equivalence gating."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from benchmarks.compare import record as record_mod
from benchmarks.compare.adapters import AdapterResult, BenchmarkAdapter, get_adapter
from benchmarks.compare.record import (
    RESULT_SCHEMA_VERSION,
    _extract_pyperf_values,
    collect_machine_metadata,
    collect_software_metadata,
    compute_timing_summary,
    record_benchmarks,
)

pytestmark = pytest.mark.unit


def test_compute_timing_summary_exact_stats_and_validation() -> None:
    stats = compute_timing_summary([0.10, 0.20, 0.30, 0.40, 0.50])
    assert stats["replicate_count"] == 5
    assert stats["min_seconds"] == pytest.approx(0.10)
    assert stats["p25_seconds"] == pytest.approx(0.20)
    assert stats["median_seconds"] == pytest.approx(0.30)
    assert stats["p75_seconds"] == pytest.approx(0.40)
    assert stats["iqr_seconds"] == pytest.approx(0.20)
    assert stats["replicates_seconds"] == [0.10, 0.20, 0.30, 0.40, 0.50]

    for bad in ([], [-0.1], [float("nan")], [float("inf")]):
        with pytest.raises(ValueError):
            compute_timing_summary(bad)


def test_record_benchmarks_schema_metadata_and_deterministic_json(tmp_path: Path) -> None:
    sample_reps = [0.010, 0.012, 0.014, 0.016, 0.018]

    def fake_timer(_w: str, _rows: int, _lib: str, raw_path: Path) -> list[float]:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(
            json.dumps({"benchmarks": [{"runs": [{"values": sample_reps}]}]}),
            encoding="utf-8",
        )
        return list(sample_reps)

    report = record_benchmarks(
        workloads=["grouped_outliers"],
        row_counts=[10_000],
        libraries=["pandas"],
        output_dir=tmp_path,
        time_cell_fn=fake_timer,
    )
    results_path = tmp_path / "results.json"
    assert results_path.is_file()
    parsed = json.loads(results_path.read_text(encoding="utf-8"))

    assert parsed["schema_version"] == RESULT_SCHEMA_VERSION
    assert set(("harness_git_sha", "bynat_version", "bynat_native_available", "pyperf_config")) <= set(
        parsed["run"].keys()
    )
    machine_keys = {
        "cpu_model", "physical_cores", "logical_cores", "ram_bytes", "ram_gb",
        "os_system", "os_platform", "power_plan_or_governor", "polars_max_threads", "omp_num_threads",
    }
    assert machine_keys <= set(parsed["machine"].keys())
    sw_keys = {"python_version", "numpy_version", "pandas_version", "polars_version", "pyperf_version"}
    assert sw_keys <= set(parsed["software"].keys())

    assert parsed["equivalence_gate"]["passed"] is True
    cells = {c["library"]: c for c in parsed["results"]}
    assert set(cells.keys()) == {"bynat", "pandas"}
    assert cells["bynat"]["equivalence_status"] == "reference"
    assert cells["pandas"]["equivalence_status"] == "passed"
    assert cells["bynat"]["dataset_hash"] == cells["pandas"]["dataset_hash"]
    for lib in ("bynat", "pandas"):
        cell = cells[lib]
        assert cell["timing_status"] == "recorded"
        assert cell["replicate_count"] == 5
        assert cell["median_seconds"] == pytest.approx(0.014)
        assert cell["iqr_seconds"] == pytest.approx(0.004)
        assert cell["min_seconds"] == pytest.approx(0.010)
        assert cell["raw_pyperf_file"] == f"raw/grouped_outliers_10000_{lib}.pyperf.json"
    assert report["timing_counts"]["recorded"] == 2


def test_record_benchmarks_equivalence_gate_blocks_failed_unsupported_and_missing(
    tmp_path: Path,
) -> None:
    real_pandas = get_adapter("pandas")

    class _BrokenPandas(BenchmarkAdapter):
        name = "pandas"
        package_name = "pandas"

        def run(self, workload: str, df: pd.DataFrame) -> AdapterResult:
            res = real_pandas.run(workload, df)
            if workload == "grouped_outliers" and res.status == "ok":
                out: Any = res.output.copy()
                idx = int(np.flatnonzero(out["salary"].notna().to_numpy())[0])
                out.iloc[idx, out.columns.get_loc("salary")] = float(out.iloc[idx]["salary"]) + 99.0
                return AdapterResult(library="pandas", workload=workload, status="ok", output=out)
            return res

    class _MissingPolars(BenchmarkAdapter):
        name = "polars"
        package_name = "__nonexistent_polars_pkg__"

    adapters = {
        "bynat": get_adapter("bynat"),
        "pandas": _BrokenPandas(),
        "skrub": get_adapter("skrub"),
        "polars": _MissingPolars(),
    }
    timed_calls: list[tuple[str, int, str]] = []

    def tracking_timer(w: str, rows: int, lib: str, _raw_path: Path) -> list[float]:
        timed_calls.append((w, rows, lib))
        return [0.02, 0.03, 0.04]

    report = record_benchmarks(
        workloads=["grouped_outliers"],
        row_counts=[10_000],
        libraries=["pandas", "skrub", "polars"],
        output_dir=tmp_path,
        adapters=adapters,
        time_cell_fn=tracking_timer,
    )

    assert timed_calls == [("grouped_outliers", 10_000, "bynat")]
    assert report["equivalence_gate"]["passed"] is False
    assert report["equivalence_gate"]["counts"]["failed"] == 1

    cells = {c["library"]: c for c in report["results"]}
    assert cells["pandas"]["timing_status"] == "skipped_equivalence_failed"
    assert cells["pandas"]["reason"]
    assert cells["skrub"]["timing_status"] == "skipped_unsupported"
    assert cells["polars"]["timing_status"] == "skipped_missing_dependency"
    for skipped in ("pandas", "skrub", "polars"):
        cell = cells[skipped]
        assert cell["replicates_seconds"] == []
        assert cell["replicate_count"] == 0
        assert cell["median_seconds"] is None
        assert cell["iqr_seconds"] is None
        assert cell["min_seconds"] is None
        assert cell["raw_pyperf_file"] is None


def test_unavailable_machine_and_software_metadata_explicit_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(record_mod, "_read_cpu_model", lambda: None)
    monkeypatch.setattr(record_mod, "_read_physical_cores", lambda: None)
    monkeypatch.setattr(record_mod, "_read_ram_bytes", lambda: None)
    monkeypatch.setattr(record_mod, "_read_power_plan_or_governor", lambda: None)
    monkeypatch.setattr(record_mod, "_safe_package_version", lambda _name: None)
    monkeypatch.delenv("POLARS_MAX_THREADS", raising=False)
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)

    machine = collect_machine_metadata()
    for key in (
        "cpu_model",
        "physical_cores",
        "ram_bytes",
        "ram_gb",
        "power_plan_or_governor",
        "polars_max_threads",
        "omp_num_threads",
    ):
        assert key in machine and machine[key] is None

    software = collect_software_metadata()
    assert "pyperf_version" in software and software["pyperf_version"] is None


def test_extract_pyperf_values_json_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_find_spec = record_mod.importlib.util.find_spec
    monkeypatch.setattr(
        record_mod.importlib.util,
        "find_spec",
        lambda name: None if name == "pyperf" else real_find_spec(name),
    )
    raw = tmp_path / "sample.pyperf.json"
    raw.write_text(
        json.dumps({"benchmarks": [{"runs": [{"warmups": [[1, 0.5]], "values": [0.01, 0.02]}, {"values": [0.03]}]}]}),
        encoding="utf-8",
    )
    assert _extract_pyperf_values(raw) == [0.01, 0.02, 0.03]
