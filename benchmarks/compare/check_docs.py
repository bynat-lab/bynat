"""Consistency checker for benchmark documentation vs. committed artifacts.

Checks three invariants across ``benchmarks/CLAIMS.md`` and ``docs/BENCHMARKS.md``:

1. Every printed ratio token (``\\d+\\.\\d{1,2}x``) and median token
   (``\\d[\\d,]*\\.\\d{2} ms``) inside active (non-historical) claim sections
   matches at least one committed ``benchmarks/compare/results/**/results.json``
   value at the printed precision.
2. Official claim verdicts (``ESTABLISHED`` / ``NOT_ESTABLISHED``) agree across
   ``benchmarks/CLAIMS.md``, ``docs/BENCHMARKS.md``, and ``guard._CLAIM_VERDICTS``.
3. Every authoritative artifact path referenced in active claim sections exists
   and carries a non-empty ``run.harness_source_hash``.

Lines explicitly labeled as historical (Dec 25 PDF, ``BENCHMARK_DIGEST.md``,
prior runs, or threshold rules like ``1.5x``) are excluded from token checks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from benchmarks.compare.guard import _CLAIM_VERDICTS

_RATIO_RE = re.compile(r"\b(\d+\.\d{1,2})x\b")
_MEDIAN_MS_RE = re.compile(r"\b(\d[\d,]*\.\d{2})\s*ms\b")
_ARTIFACT_PATH_RE = re.compile(
    r"(?:benchmarks/compare/results/[\w./-]+/results\.json)"
)
_HISTORICAL_MARKERS: tuple[str, ...] = (
    "benchmark_digest",
    "dec 25",
    "december 25",
    "historical",
    "prior ",
    "prior recorded",
    "pdf",
    "1.5x threshold",
    "threshold:",
    "`>= 1.5x`",
)
_THRESHOLD_RATIOS: set[str] = {"1.5x", "1.50x", "1.0x", "1.00x"}


def _collect_artifact_values(
    results_dir: Path,
) -> tuple[set[str], list[float], set[str], list[float]]:
    ratios_str: set[str] = set()
    ratios_float: list[float] = []
    medians_str: set[str] = set()
    medians_float: list[float] = []

    for res_file in sorted(results_dir.rglob("results.json")):
        payload = json.loads(res_file.read_text(encoding="utf-8"))
        rows = payload.get("results", [])
        if not isinstance(rows, list):
            continue
        by_group: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for cell in rows:
            if not isinstance(cell, dict) or cell.get("timing_status") != "recorded":
                continue
            for stat_key in ("median_seconds", "p25_seconds", "p75_seconds", "iqr_seconds"):
                val = cell.get(stat_key)
                if isinstance(val, (int, float)) and float(val) >= 0.0:
                    ms = float(val) * 1000.0
                    medians_float.append(ms)
                    medians_str.add(f"{ms:.2f}")
                    medians_str.add(f"{ms:,.2f}")
            wl = cell.get("workload")
            rc = cell.get("rows")
            if isinstance(wl, str) and isinstance(rc, int):
                by_group.setdefault((wl, rc), []).append(cell)

        for cells in by_group.values():
            bynat_cell = next(
                (c for c in cells if c.get("library") == "bynat"), None
            )
            if bynat_cell is None:
                continue
            b_med = bynat_cell.get("median_seconds")
            if not isinstance(b_med, (int, float)) or float(b_med) <= 0.0:
                continue
            for other in cells:
                o_med = other.get("median_seconds")
                if not isinstance(o_med, (int, float)) or float(o_med) <= 0.0:
                    continue
                r = float(o_med) / float(b_med)
                ratios_float.append(r)
                ratios_str.add(f"{r:.2f}x")
                ratios_str.add(f"{r:.1f}x")

    return ratios_str, ratios_float, medians_str, medians_float


def _closest_value(target: float, values: list[float]) -> str:
    if not values:
        return "none"
    closest = min(values, key=lambda v: abs(v - target))
    return f"{closest:.2f}"


def _extract_active_claim_lines(text: str, *, doc_name: str) -> list[tuple[int, str]]:
    lines = text.splitlines()
    active: list[tuple[int, str]] = []
    in_active = doc_name == "CLAIMS.md"
    in_historical_block = False

    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        lower = stripped.lower()

        if doc_name == "BENCHMARKS.md":
            if stripped.startswith("## "):
                in_active = stripped.startswith(
                    ("## 1. Overview", "## 7. Results", "## 8. Interpretation")
                )
                in_historical_block = False
            elif stripped.startswith(("### (b)", "### (c)", "**Prior recorded")):
                in_historical_block = True
            elif stripped.startswith(("### (a)", "#### `grouped_outliers`", "#### `keyword_extraction`")):
                in_historical_block = False
        else:
            if stripped.startswith(("## 2.", "## 3.")):
                in_active = False
            elif stripped.startswith(
                (
                    "#### Exact publishable sentence",
                    "#### Claim 2 attribution",
                    "> **Current Evidence Status",
                )
            ):
                in_historical_block = False
            elif stripped.startswith(
                (
                    "#### Sub-workload 1B",
                    "#### Explicit falsification conditions",
                    "- **Existing baseline evidence",
                    "- **Explicit `10,000`-row",
                    "- **Native-kernel prerequisite",
                )
            ) or "| `10,000` | `12.02 ms`" in stripped or "BENCHMARK_DIGEST.md" in stripped:
                in_historical_block = True
            elif stripped.startswith(("#### Attribution of the December 25",)):
                in_historical_block = False

        if not in_active or in_historical_block:
            continue
        if any(marker in lower for marker in _HISTORICAL_MARKERS):
            continue
        if stripped.startswith("```"):
            continue
        active.append((lineno, line))
    return active


def _extract_verdict(text: str, label_pattern: str) -> str | None:
    for line in text.splitlines():
        if re.search(label_pattern, line, re.IGNORECASE):
            if "NOT_ESTABLISHED" in line:
                return "NOT_ESTABLISHED"
            if "ESTABLISHED" in line:
                return "ESTABLISHED"
    return None


def _is_authoritative_line(line: str) -> bool:
    lower = line.lower()
    if any(w in lower for w in ("prior ", "historical", "legacy", "superseded")):
        return False
    return "authoritative" in lower or "governs" in lower or "primary attribution" in lower


def check_docs_consistency(repo_root: Path | None = None) -> list[str]:
    """Validate claim verdicts, printed numbers, and authoritative artifact paths."""
    root = Path(__file__).resolve().parents[2] if repo_root is None else Path(repo_root)
    results_dir = root / "benchmarks" / "compare" / "results"
    claims_path = root / "benchmarks" / "CLAIMS.md"
    bench_path = root / "docs" / "BENCHMARKS.md"

    errors: list[str] = []
    if not results_dir.is_dir():
        return [f"Missing results directory: {results_dir}"]

    ratios_str, ratios_float, medians_str, medians_float = _collect_artifact_values(
        results_dir
    )

    claims_text = claims_path.read_text(encoding="utf-8")
    bench_text = bench_path.read_text(encoding="utf-8")

    # 1. Verdict consistency across CLAIMS.md, BENCHMARKS.md, and guard._CLAIM_VERDICTS.
    verdict_specs = (
        ("grouped_outliers", r"Claim 1A.*grouped_outliers|Claim 1A.*handle_outliers"),
        ("keyword_extraction", r"Claim 2.*extract_keywords|Claim 2.*keyword_extraction"),
    )
    for workload, pattern in verdict_specs:
        expected = _CLAIM_VERDICTS[workload]
        c_verdict = _extract_verdict(claims_text, pattern)
        b_verdict = _extract_verdict(bench_text, pattern)
        if c_verdict != expected:
            errors.append(
                f"benchmarks/CLAIMS.md: verdict for {workload!r} is {c_verdict!r}, "
                f"expected {expected!r} (from guard._CLAIM_VERDICTS)."
            )
        if b_verdict != expected:
            errors.append(
                f"docs/BENCHMARKS.md: verdict for {workload!r} is {b_verdict!r}, "
                f"expected {expected!r} (from guard._CLAIM_VERDICTS)."
            )

    # 2. Check ratio/median tokens and authoritative artifact provenance.
    for doc_rel, doc_text, doc_name in (
        ("benchmarks/CLAIMS.md", claims_text, "CLAIMS.md"),
        ("docs/BENCHMARKS.md", bench_text, "BENCHMARKS.md"),
    ):
        for lineno, line in _extract_active_claim_lines(doc_text, doc_name=doc_name):
            for m in _RATIO_RE.finditer(line):
                token = f"{m.group(1)}x"
                if token in _THRESHOLD_RATIOS:
                    continue
                if token not in ratios_str:
                    closest = _closest_value(float(m.group(1)), ratios_float)
                    errors.append(
                        f"{doc_rel}:{lineno}: ratio {token!r} not found in committed "
                        f"results.json (closest: {closest}x)."
                    )
            for m in _MEDIAN_MS_RE.finditer(line):
                token = m.group(1)
                if token not in medians_str and token.replace(",", "") not in medians_str:
                    val = float(token.replace(",", ""))
                    closest = _closest_value(val, medians_float)
                    errors.append(
                        f"{doc_rel}:{lineno}: median '{token} ms' not found in committed "
                        f"results.json (closest: {closest} ms)."
                    )
            if _is_authoritative_line(line):
                for art_match in _ARTIFACT_PATH_RE.finditer(line):
                    rel_art = art_match.group(0)
                    art_path = root / rel_art
                    if not art_path.is_file():
                        errors.append(
                            f"{doc_rel}:{lineno}: authoritative artifact {rel_art!r} does not exist."
                        )
                        continue
                    art_payload = json.loads(art_path.read_text(encoding="utf-8"))
                    run_meta = art_payload.get("run")
                    src_hash = (
                        run_meta.get("harness_source_hash")
                        if isinstance(run_meta, dict)
                        else None
                    )
                    if not isinstance(src_hash, str) or not src_hash.strip():
                        errors.append(
                            f"{doc_rel}:{lineno}: authoritative artifact {rel_art!r} "
                            "is missing run.harness_source_hash."
                        )

    return errors


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python -m benchmarks.compare.check_docs``."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmarks.compare.check_docs",
        description="Verify benchmark docs match committed results.json artifacts.",
    )
    parser.add_argument("--repo-root", type=Path, default=None)
    args = parser.parse_args(argv)
    errors = check_docs_consistency(args.repo_root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print(f"Documentation consistency check FAILED ({len(errors)} issue(s)).", file=sys.stderr)
        return 1
    print("Documentation consistency check PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["check_docs_consistency", "main"]
