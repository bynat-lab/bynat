"""Unit tests for benchmark artifact redaction and leak detection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from benchmarks.compare import guard, redact


def _sample_pyperf() -> dict[str, Any]:
    return {
        "benchmarks": [
            {
                "metadata": {"name": "grouped_outliers:10000:bynat"},
                "runs": [
                    {
                        "metadata": {"duration": 1.23, "loops": 1},
                        "values": [0.0123456789, 0.0124567890],
                        "warmups": [[1, 0.015]],
                    }
                ],
            }
        ],
        "metadata": {
            "hostname": "MY-LAPTOP-HOST",
            "python_executable": r"C:\Users\alice\venv\Scripts\python.exe",
            "python_version": "3.14.5",
        },
        "version": "1.0",
    }


def _sample_results(*, bynat_file: str, ext_file: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "run": {
            "environment_tag": "windows-11-amd64-local",
            "bynat_version": "0.7.0",
            "bynat_file": bynat_file,
            "bynat_native_available": True,
            "bynat_native_ext_file": ext_file,
            "pyperf_config": {"processes": 5, "values": 5, "warmups": 2, "loops": 1, "affinity": "0"},
        },
        "machine": {"cpu_model": "Test CPU", "os_system": "Windows"},
        "software": {"python_version": "3.14.5", "pandas_version": "3.1.2"},
        "equivalence_gate": {"passed": True, "counts": {"passed": 2, "failed": 0}},
        "results": [
            {
                "workload": "grouped_outliers", "rows": 100_000, "library": "bynat",
                "dataset_hash": "hash-1", "equivalence_status": "reference",
                "timing_status": "recorded", "replicate_count": 10,
                "median_seconds": 0.11, "iqr_seconds": 0.005, "min_seconds": 0.105,
                "raw_pyperf_file": None,
            },
            {
                "workload": "grouped_outliers", "rows": 100_000, "library": "pandas",
                "dataset_hash": "hash-1", "equivalence_status": "passed",
                "timing_status": "recorded", "replicate_count": 10,
                "median_seconds": 0.12, "iqr_seconds": 0.005, "min_seconds": 0.115,
                "raw_pyperf_file": None,
            },
            {
                "workload": "keyword_extraction", "rows": 100_000, "library": "bynat",
                "dataset_hash": "hash-2", "equivalence_status": "reference",
                "timing_status": "recorded", "replicate_count": 10,
                "median_seconds": 0.16, "iqr_seconds": 0.004, "min_seconds": 0.155,
                "raw_pyperf_file": None,
            },
            {
                "workload": "keyword_extraction", "rows": 100_000, "library": "pandas",
                "dataset_hash": "hash-2", "equivalence_status": "passed",
                "timing_status": "recorded", "replicate_count": 10,
                "median_seconds": 3.00, "iqr_seconds": 0.04, "min_seconds": 2.95,
                "raw_pyperf_file": None,
            },
        ],
    }


def test_redact_pyperf_replaces_identity_and_preserves_timings(tmp_path: Path) -> None:
    path = tmp_path / "sample.pyperf.json"
    original = _sample_pyperf()
    path.write_text(json.dumps(original, indent=2), encoding="utf-8")

    changed = redact.redact_pyperf_file(path)
    assert changed is True
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and raw.count(b"\n") == 1

    loaded = json.loads(raw.decode("utf-8"))
    assert loaded["metadata"]["python_executable"] == "<interpreter>"
    assert loaded["metadata"]["hostname"] == "<host>"
    assert loaded["metadata"]["python_version"] == "3.14.5"
    assert loaded["benchmarks"] == original["benchmarks"]
    assert raw == (json.dumps(loaded, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    assert redact.redact_pyperf_file(path) is False


def test_redact_results_normalizes_paths_relative_or_tail() -> None:
    prefix = r"C:\Users\alice\venv"
    inside = r"C:\Users\alice\venv\Lib\site-packages\bynat\__init__.py"
    outside = r"D:\other\dir\pkg\_internal\_native_ext.pyd"
    assert redact.normalize_env_path(inside, prefix=prefix) == "Lib/site-packages/bynat/__init__.py"
    assert redact.normalize_env_path(outside, prefix=prefix) == "_internal/_native_ext.pyd"
    assert redact.normalize_env_path("/home/alice/venv/lib/python3.14/site-packages/bynat/__init__.py", prefix="/home/alice/venv") == "lib/python3.14/site-packages/bynat/__init__.py"


def test_find_leaks_reports_exact_json_paths_and_clean_passes(tmp_path: Path) -> None:
    leaky = tmp_path / "leaky.json"
    leaky.write_text(
        json.dumps(
            {
                "metadata": {
                    "python_executable": r"C:\Users\alice\py.exe",
                    "hostname": "LAPTOP-1",
                },
                "nested": {"path": "/home/bob/project/file.py"},
            }
        ),
        encoding="utf-8",
    )
    findings = redact.find_leaks([leaky])
    paths = {f.json_path for f in findings}
    assert "metadata.python_executable" in paths
    assert "metadata.hostname" in paths
    assert "nested.path" in paths
    assert redact.main(["--check", str(leaky)]) == 1

    clean = tmp_path / "clean.json"
    clean.write_text(
        json.dumps(
            {
                "metadata": {"python_executable": "<interpreter>", "hostname": "<host>"},
                "run": {"bynat_file": "Lib/site-packages/bynat/__init__.py"},
            }
        ),
        encoding="utf-8",
    )
    assert redact.find_leaks([clean]) == []
    assert redact.main(["--check", str(clean)]) == 0


def test_cli_exits_nonzero_on_missing_or_invalid_json(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.json"
    bad = tmp_path / "broken.json"
    bad.write_text("{not-json", encoding="utf-8")
    assert redact.main(["--check", str(missing)]) == 2
    assert redact.main(["--check", str(bad)]) == 2


def test_refresh_baseline_redacts_run_and_source_paths(tmp_path: Path) -> None:
    cur_path = tmp_path / "results.json"
    base_path = tmp_path / "baseline.json"
    cur_path.write_text(
        json.dumps(
            _sample_results(
                bynat_file=r"C:\Users\alice\venv\Lib\site-packages\bynat\__init__.py",
                ext_file=r"C:\Users\alice\venv\Lib\site-packages\bynat\_internal\_native_ext.pyd",
            )
        ),
        encoding="utf-8",
    )
    guard.refresh_baseline(
        cur_path,
        base_path,
        release_version="0.7.0",
        provenance_note="unit test",
        allow_overwrite=True,
    )
    assert redact.find_leaks([base_path]) == []
