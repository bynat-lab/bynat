"""Regression tests for native provenance metadata, --require-native, and caveats."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from benchmarks.compare.adapters import BynatAdapter
from benchmarks.compare.record import collect_run_metadata, record_benchmarks
from benchmarks.compare.workloads import load_workload_input

pytestmark = pytest.mark.unit


def test_record_benchmarks_require_native_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import bynat._internal.native_kernels as nk

    monkeypatch.setattr(nk, "NATIVE_AVAILABLE", False)

    with pytest.raises(RuntimeError, match="Native extension required"):
        record_benchmarks(
            workloads=["grouped_outliers"],
            row_counts=[10_000],
            libraries=["pandas"],
            output_dir=tmp_path,
            require_native=True,
        )

    assert not (tmp_path / "results.json").exists()


def test_collect_run_metadata_includes_native_provenance() -> None:
    meta = collect_run_metadata(pyperf_config={"require_native": False})
    for key in (
        "bynat_file",
        "bynat_native_available",
        "bynat_native_status",
        "bynat_native_ext_file",
    ):
        assert key in meta

    assert isinstance(meta["bynat_file"], str)
    assert meta["bynat_file"].endswith("__init__.py")
    if meta["bynat_native_available"] is False:
        assert meta["bynat_native_ext_file"] is None


def test_asymmetric_workload_caveats_present_on_bynat_adapter() -> None:
    adapter = BynatAdapter()

    df_miss, _ = load_workload_input("missing_value_report", rows=10_000)
    res_miss = adapter.run("missing_value_report", df_miss)
    assert res_miss.status == "ok" and res_miss.caveats

    df_prof, _ = load_workload_input("profiling", rows=10_000)
    res_prof = adapter.run("profiling", df_prof)
    assert res_prof.status == "ok" and res_prof.caveats

    df_val = pd.DataFrame(
        {
            "record_id": [1, 2, 3],
            "age": [25.0, 30.0, 40.0],
            "salary": [50000.0, 60000.0, 70000.0],
            "status": ["active", "pending", "closed"],
            "code": ["AB-123", "CD-456", "EF-789"],
            "department": ["d0", "d1", "d2"],
        }
    )
    res_val = adapter.run("six_rule_validation", df_val)
    assert res_val.status == "ok" and res_val.caveats
