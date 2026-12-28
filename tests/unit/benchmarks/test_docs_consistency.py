"""Unit tests for benchmarks.compare.check_docs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.compare import check_docs

pytestmark = pytest.mark.unit


def _seed_fake_repo(
    root: Path,
    *,
    claims_text: str,
    bench_text: str,
    source_hash: str | None = "abc123",
) -> Path:
    res_dir = root / "benchmarks" / "compare" / "results" / "run_a"
    res_dir.mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (res_dir / "results.json").write_text(
        json.dumps(
            {
                "run": {"harness_source_hash": source_hash} if source_hash else {},
                "results": [
                    {"workload": "grouped_outliers", "rows": 100_000, "library": "bynat", "timing_status": "recorded", "median_seconds": 0.100},
                    {"workload": "grouped_outliers", "rows": 100_000, "library": "pandas", "timing_status": "recorded", "median_seconds": 0.120},
                    {"workload": "keyword_extraction", "rows": 100_000, "library": "bynat", "timing_status": "recorded", "median_seconds": 0.200},
                    {"workload": "keyword_extraction", "rows": 100_000, "library": "pandas", "timing_status": "recorded", "median_seconds": 3.000},
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "benchmarks" / "CLAIMS.md").write_text(claims_text, encoding="utf-8")
    (root / "docs" / "BENCHMARKS.md").write_text(bench_text, encoding="utf-8")
    return root


def test_check_docs_passes_matching_repo(tmp_path: Path) -> None:
    claims = (
        "# Claims\n"
        "- Claim 1A `grouped_outliers`: NOT_ESTABLISHED (1.20x, 100.00 ms)\n"
        "- Claim 2 `keyword_extraction`: ESTABLISHED (15.00x, 200.00 ms)\n"
        "Authoritative: benchmarks/compare/results/run_a/results.json\n"
    )
    bench = (
        "## 1. Overview\n"
        "| Claim 1A `grouped_outliers` | NOT_ESTABLISHED | 1.20x |\n"
        "| Claim 2 `keyword_extraction` | ESTABLISHED | 15.00x |\n"
    )
    root = _seed_fake_repo(tmp_path, claims_text=claims, bench_text=bench)
    assert check_docs.check_docs_consistency(root) == []


def test_check_docs_catches_bad_number_verdict_and_missing_hash(tmp_path: Path) -> None:
    claims = (
        "# Claims\n"
        "- Claim 1A `grouped_outliers`: ESTABLISHED (9.99x, 999.99 ms)\n"
        "- Claim 2 `keyword_extraction`: ESTABLISHED (15.00x)\n"
        "Authoritative: benchmarks/compare/results/run_a/results.json\n"
    )
    bench = (
        "## 1. Overview\n"
        "| Claim 1A `grouped_outliers` | NOT_ESTABLISHED | 1.20x |\n"
        "| Claim 2 `keyword_extraction` | ESTABLISHED | 15.00x |\n"
    )
    root = _seed_fake_repo(tmp_path, claims_text=claims, bench_text=bench, source_hash=None)
    errors = check_docs.check_docs_consistency(root)
    joined = "\n".join(errors)
    assert "9.99x" in joined
    assert "999.99 ms" in joined
    assert "verdict" in joined
    assert "harness_source_hash" in joined


_CHECKOUT_ROOT = Path(__file__).resolve().parents[3]


def test_check_docs_consistency_passes_on_this_checkout() -> None:
    """Run the checker against the real repository root, not a seeded fake repo."""
    required = (
        _CHECKOUT_ROOT / "benchmarks" / "CLAIMS.md",
        _CHECKOUT_ROOT / "docs" / "BENCHMARKS.md",
        _CHECKOUT_ROOT / "benchmarks" / "compare" / "results",
    )
    if not all(path.exists() for path in required):
        pytest.skip(f"not a full checkout: {_CHECKOUT_ROOT}")

    errors = check_docs.check_docs_consistency(_CHECKOUT_ROOT)
    assert errors == [], "documentation drifted from committed artifacts:\n" + "\n".join(errors)

    # The no-argument default resolves the root from check_docs.py itself, so it
    # must reach this same checkout.
    assert check_docs.check_docs_consistency() == []
