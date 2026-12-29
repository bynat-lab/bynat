"""Unit tests for deterministic benchmark fixture writing, loading, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from benchmarks.compare.datasets import (
    DEFAULT_FIXTURES_DIR,
    DEFAULT_SEED,
    FIXTURE_ROW_COUNTS,
    WORKLOAD_GENERATORS,
    _reconstruct_column,
    compare_fingerprints,
    generate_dataset,
    load_fixture,
    main,
    write_fixture,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("workload", list(WORKLOAD_GENERATORS.keys()))
def test_fixture_roundtrip_exact_values_and_hash(
    workload: str,
    tmp_path: Path,
) -> None:
    expected_df, expected_hash = generate_dataset(
        workload,
        rows=10_000,
        seed=DEFAULT_SEED,
    )
    entry = write_fixture(
        workload,
        rows=10_000,
        seed=DEFAULT_SEED,
        fixtures_dir=tmp_path,
    )
    assert entry["sha256"] == expected_hash
    assert (tmp_path / entry["data_file"]).exists()
    assert (tmp_path / entry["schema_file"]).exists()

    loaded_df, loaded_hash = load_fixture(
        workload,
        rows=10_000,
        fixtures_dir=tmp_path,
        verify_hash=True,
    )
    assert loaded_hash == expected_hash
    pd.testing.assert_frame_equal(
        loaded_df,
        expected_df,
        check_exact=True,
        check_dtype=True,
        check_categorical=True,
    )


def test_cli_write_and_verify_fixtures_deterministic_bytes(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    rc_a = main(
        [
            "--write-fixtures",
            "--fixtures-dir",
            str(dir_a),
            "--workloads",
            "profiling",
            "missing_value_report",
            "--rows",
            "10000",
        ]
    )
    rc_b = main(
        [
            "--write-fixtures",
            "--fixtures-dir",
            str(dir_b),
            "--workloads",
            "profiling",
            "missing_value_report",
            "--rows",
            "10000",
        ]
    )
    assert rc_a == 0
    assert rc_b == 0

    for name in (
        "manifest.json",
        "profiling_10000.csv.gz",
        "profiling_10000.schema.json",
        "missing_value_report_10000.csv.gz",
        "missing_value_report_10000.schema.json",
    ):
        assert (dir_a / name).read_bytes() == (dir_b / name).read_bytes()

    manifest_text = (dir_a / "manifest.json").read_text(encoding="utf-8")
    assert str(dir_a) not in manifest_text
    assert "\\" not in manifest_text

    rc_verify = main(["--verify-fixtures", "--fixtures-dir", str(dir_a)])
    assert rc_verify == 0


def test_committed_fixtures_manifest_and_hashes() -> None:
    manifest_path = DEFAULT_FIXTURES_DIR / "manifest.json"
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["fixtures"]
    expected_count = len(WORKLOAD_GENERATORS) * len(FIXTURE_ROW_COUNTS)
    assert len(entries) == expected_count

    seen_pairs: set[tuple[str, int]] = set()
    for entry in entries:
        workload = entry["workload"]
        rows = int(entry["rows"])
        seen_pairs.add((workload, rows))
        _, loaded_hash = load_fixture(
            workload,
            rows,
            fixtures_dir=DEFAULT_FIXTURES_DIR,
            verify_hash=True,
        )
        assert loaded_hash == entry["sha256"]

    expected_pairs = {
        (w, r) for w in WORKLOAD_GENERATORS for r in FIXTURE_ROW_COUNTS
    }
    assert seen_pairs == expected_pairs


def test_float64_roundtrip_exact_ieee754_values() -> None:
    expected = pd.Series(
        [128571.58075509395, 129640.81335699551, 110.29649466080141, np.nan],
        dtype="float64",
    )
    raw = pd.Series(
        ["128571.58075509395", "129640.81335699551", "110.29649466080141", np.nan],
        dtype="object",
    )
    reconstructed = _reconstruct_column(raw, {"name": "salary", "dtype": "float64"})
    pd.testing.assert_series_equal(reconstructed, expected, check_exact=True)


def test_reproducibility_fingerprint_export_and_compare(tmp_path: Path) -> None:
    fp_a = tmp_path / "fp_a.json"
    fp_b = tmp_path / "fp_b.json"
    fp_bad = tmp_path / "fp_bad.json"
    common = ["--workloads", "profiling", "--rows", "10000"]

    assert main(["--export-fingerprint", str(fp_a), *common]) == 0
    assert main(["--export-fingerprint", str(fp_b), *common]) == 0
    assert main(["--compare-fingerprints", str(fp_a), str(fp_b)]) == 0

    tampered = json.loads(fp_b.read_text(encoding="utf-8"))
    tampered["datasets"][0]["sha256"] = "0" * 64
    fp_bad.write_text(json.dumps(tampered), encoding="utf-8")
    assert main(["--compare-fingerprints", str(fp_a), str(fp_bad)]) == 1

    base_fp = json.loads(fp_a.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="at least 2"):
        compare_fingerprints([base_fp])

    for field, value in (
        ("schema", []),
        ("seed", 99),
        ("fixture_sha256", None),
        ("fixture_sha256", "f" * 64),
    ):
        alt = json.loads(fp_a.read_text(encoding="utf-8"))
        alt["datasets"][0][field] = value
        assert any(field in msg for msg in compare_fingerprints([base_fp, alt]))

    alt_ver = json.loads(fp_a.read_text(encoding="utf-8"))
    alt_ver["format_version"] = 999
    assert any("format_version" in msg for msg in compare_fingerprints([base_fp, alt_ver]))
