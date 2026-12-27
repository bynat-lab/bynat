"""CI performance regression guard for bynat official claim workloads.

Compares equivalence-gated ``pyperf`` benchmark runs against a versioned
baseline (``benchmarks/results/baseline.json``). The regression threshold
(15% by default) is strictly distinct from the official claim threshold
(1.5x speedup vs. pandas in ``benchmarks/compare/CLAIMS.md``).
"""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import importlib.util
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from benchmarks.compare.redact import normalize_env_path, redact_run_metadata

BASELINE_SCHEMA_VERSION: int = 1
DEFAULT_BASELINE_PATH: Path = (
    Path(__file__).resolve().parents[1] / "results" / "baseline.json"
)
DEFAULT_CHANGELOG_PATH: Path = Path(__file__).resolve().parents[2] / "CHANGELOG.md"
DEFAULT_REGRESSION_THRESHOLD: float = 0.15
DEFAULT_CROSS_ENVIRONMENT_THRESHOLD: float = 0.50
MAX_BASELINE_RELEASE_AGE: int = 2
OFFICIAL_CLAIM_WORKLOADS: tuple[str, ...] = ("grouped_outliers", "keyword_extraction")
COMPARATOR_LIBRARY: str = "pandas"
GUARD_ROW_COUNT: int = 100_000
GUARD_PROCESSES: int = 2
GUARD_VALUES: int = 5
GUARD_WARMUPS: int = 2
GUARD_LOOPS: int = 1

_REQUIRED_PYPERF_KEYS: tuple[str, ...] = (
    "processes",
    "values",
    "warmups",
    "loops",
    "affinity",
)
_CLAIM_VERDICTS: dict[str, str] = {
    "grouped_outliers": "NOT_ESTABLISHED",
    "keyword_extraction": "ESTABLISHED",
}
_RELEASE_HEADING_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]")
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def _parse_semver(version: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.match(version.strip())
    if not match:
        raise ValueError(f"Expected semver X.Y.Z string, got {version!r}.")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def parse_changelog_releases(changelog_path: Path | None = None) -> list[str]:
    """Extract semver ``X.Y.Z`` release headings in chronological order."""
    path = DEFAULT_CHANGELOG_PATH if changelog_path is None else Path(changelog_path)
    if not path.is_file():
        return []
    found: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _RELEASE_HEADING_RE.match(line.strip())
        if match:
            found.append(match.group(1))
    found.reverse()
    return found


def check_baseline_age(
    baseline_release: str,
    current_release: str,
    *,
    max_release_age: int = MAX_BASELINE_RELEASE_AGE,
    releases: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Check whether a baseline release is within ``max_release_age`` releases."""
    if max_release_age < 0:
        raise ValueError("max_release_age must be >= 0.")
    release_list = (
        list(releases) if releases is not None else parse_changelog_releases()
    )
    if baseline_release in release_list and current_release in release_list:
        releases_behind = max(
            0, release_list.index(current_release) - release_list.index(baseline_release)
        )
    else:
        b_maj, b_min, b_patch = _parse_semver(baseline_release)
        c_maj, c_min, c_patch = _parse_semver(current_release)
        distance = (c_maj - b_maj) * 10 + (c_min - b_min) + (c_patch - b_patch)
        releases_behind = max(0, distance)
    return {
        "baseline_release": baseline_release,
        "current_release": current_release,
        "releases_behind": releases_behind,
        "max_release_age": max_release_age,
        "stale": releases_behind > max_release_age,
    }


def _cell_key(cell: Mapping[str, Any]) -> tuple[str, int, str]:
    return (str(cell["workload"]), int(cell["rows"]), str(cell["library"]))


def _load_pyperf_mean(raw_path: Path) -> float | None:
    if not raw_path.is_file():
        return None
    if importlib.util.find_spec("pyperf") is None:
        return None
    pyperf = importlib.import_module("pyperf")
    bench = pyperf.Benchmark.load(str(raw_path))
    mean_val = float(bench.mean())
    if mean_val <= 0.0:
        return None
    return mean_val


def _validate_baseline(baseline: Mapping[str, Any]) -> None:
    if baseline.get("schema_version") != BASELINE_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported baseline schema_version: {baseline.get('schema_version')!r} "
            f"(expected {BASELINE_SCHEMA_VERSION})."
        )
    cells = baseline.get("cells")
    if not isinstance(cells, list) or not cells:
        raise ValueError("Baseline must contain a non-empty 'cells' list.")
    baseline_release = baseline.get("baseline_release")
    if not isinstance(baseline_release, str) or not baseline_release.strip():
        raise ValueError("Baseline must specify a valid 'baseline_release' string.")
    _parse_semver(baseline_release)


def _validate_current(current: Mapping[str, Any]) -> None:
    if current.get("schema_version") != BASELINE_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported current results schema_version: {current.get('schema_version')!r} "
            f"(expected {BASELINE_SCHEMA_VERSION})."
        )
    if not isinstance(current.get("results"), list):
        raise ValueError("Current results must contain a 'results' list.")
    if not isinstance(current.get("equivalence_gate"), Mapping):
        raise ValueError("Current results must contain an 'equivalence_gate' mapping.")


def _derive_environment_tag(payload: Mapping[str, Any]) -> str | None:
    fp = payload.get("fingerprint")
    if isinstance(fp, Mapping) and isinstance(fp.get("environment_tag"), str) and fp["environment_tag"].strip():
        return fp["environment_tag"].strip()
    run_info = payload.get("run")
    if isinstance(run_info, Mapping) and isinstance(run_info.get("environment_tag"), str) and run_info["environment_tag"].strip():
        return run_info["environment_tag"].strip()
    env_type = payload.get("environment_type")
    if isinstance(env_type, str) and env_type.strip():
        return env_type.strip()
    machine = payload.get("machine")
    if isinstance(machine, Mapping):
        os_sys = machine.get("os_system")
        os_rel = machine.get("os_release")
        arch = machine.get("machine_arch")
        if all(isinstance(v, str) and v.strip() for v in (os_sys, os_rel, arch)):
            return f"{str(os_sys).lower()}-{str(os_rel).lower()}-{str(arch).lower()}-local"
    return None


def _extract_fingerprint(payload: Mapping[str, Any]) -> dict[str, Any]:
    raw_fp = payload.get("fingerprint")
    raw_machine = payload.get("machine")
    machine: Mapping[str, Any] = raw_machine if isinstance(raw_machine, Mapping) else {}
    raw_software = payload.get("software")
    software: Mapping[str, Any] = raw_software if isinstance(raw_software, Mapping) else {}
    raw_run = payload.get("run")
    run_info: Mapping[str, Any] = raw_run if isinstance(raw_run, Mapping) else {}
    raw_pyperf = (
        raw_fp.get("pyperf_config")
        if isinstance(raw_fp, Mapping) and isinstance(raw_fp.get("pyperf_config"), Mapping)
        else run_info.get("pyperf_config")
    )
    pyperf_cfg = (
        {key: raw_pyperf.get(key) for key in _REQUIRED_PYPERF_KEYS}
        if isinstance(raw_pyperf, Mapping)
        else {}
    )
    if isinstance(raw_fp, Mapping):
        return {
            "environment_tag": raw_fp.get("environment_tag") or _derive_environment_tag(payload),
            "cpu_model": raw_fp.get("cpu_model") if raw_fp.get("cpu_model") is not None else machine.get("cpu_model"),
            "os_system": raw_fp.get("os_system") if raw_fp.get("os_system") is not None else machine.get("os_system"),
            "python_version": raw_fp.get("python_version") if raw_fp.get("python_version") is not None else software.get("python_version"),
            "pandas_version": raw_fp.get("pandas_version") if raw_fp.get("pandas_version") is not None else software.get("pandas_version"),
            "pyperf_config": pyperf_cfg,
        }
    return {
        "environment_tag": _derive_environment_tag(payload),
        "cpu_model": machine.get("cpu_model"),
        "os_system": machine.get("os_system"),
        "python_version": software.get("python_version"),
        "pandas_version": software.get("pandas_version"),
        "pyperf_config": pyperf_cfg,
    }


def _fingerprint_complete(fp: Mapping[str, Any]) -> bool:
    for key in ("environment_tag", "cpu_model", "os_system", "python_version", "pandas_version"):
        val = fp.get(key)
        if not isinstance(val, str) or not val.strip():
            return False
    cfg = fp.get("pyperf_config")
    if not isinstance(cfg, Mapping):
        return False
    for key in ("processes", "values", "warmups", "loops"):
        if isinstance(cfg.get(key), bool) or not isinstance(cfg.get(key), int):
            return False
    if cfg.get("affinity") is not None and not isinstance(cfg.get("affinity"), str):
        return False
    return True


def _fingerprint_diffs(base_fp: Mapping[str, Any], cur_fp: Mapping[str, Any]) -> list[str]:
    diffs: list[str] = []
    for key in ("environment_tag", "cpu_model", "os_system", "python_version", "pandas_version"):
        if base_fp.get(key) != cur_fp.get(key):
            diffs.append(f"{key} ({base_fp.get(key)!r} != {cur_fp.get(key)!r})")
    raw_b = base_fp.get("pyperf_config")
    raw_c = cur_fp.get("pyperf_config")
    b_cfg: Mapping[str, Any] = raw_b if isinstance(raw_b, Mapping) else {}
    c_cfg: Mapping[str, Any] = raw_c if isinstance(raw_c, Mapping) else {}
    for key in _REQUIRED_PYPERF_KEYS:
        if b_cfg.get(key) != c_cfg.get(key):
            diffs.append(f"pyperf_config.{key} ({b_cfg.get(key)!r} != {c_cfg.get(key)!r})")
    return diffs


def _format_fingerprint_line(fp: Mapping[str, Any]) -> str:
    raw_cfg = fp.get("pyperf_config")
    cfg: Mapping[str, Any] = raw_cfg if isinstance(raw_cfg, Mapping) else {}
    return (
        f"tag=`{fp.get('environment_tag')}`, cpu=`{fp.get('cpu_model')}`, "
        f"os=`{fp.get('os_system')}`, python=`{fp.get('python_version')}`, "
        f"pandas=`{fp.get('pandas_version')}`, "
        f"pyperf=`p={cfg.get('processes')},v={cfg.get('values')},w={cfg.get('warmups')},"
        f"l={cfg.get('loops')},aff={cfg.get('affinity')}`"
    )


def compare_against_baseline(
    baseline: Mapping[str, Any],
    current: Mapping[str, Any],
    *,
    threshold: float = DEFAULT_REGRESSION_THRESHOLD,
    cross_environment_threshold: float = DEFAULT_CROSS_ENVIRONMENT_THRESHOLD,
    max_release_age: int = MAX_BASELINE_RELEASE_AGE,
    current_release: str | None = None,
    releases: Sequence[str] | None = None,
    baseline_dir: Path | None = None,
    current_dir: Path | None = None,
) -> dict[str, Any]:
    """Compare a current benchmark run against a baseline snapshot."""
    if threshold < 0.0:
        raise ValueError("threshold must be >= 0.0.")
    if cross_environment_threshold < 0.0:
        raise ValueError("cross_environment_threshold must be >= 0.0.")
    _validate_baseline(baseline)
    _validate_current(current)

    resolved_current_release = current_release
    if resolved_current_release is None:
        run_info = current.get("run")
        if isinstance(run_info, Mapping) and isinstance(
            run_info.get("bynat_version"), str
        ):
            resolved_current_release = run_info["bynat_version"]
        else:
            resolved_current_release = importlib.metadata.version("bynat")

    baseline_age = check_baseline_age(
        str(baseline["baseline_release"]),
        resolved_current_release,
        max_release_age=max_release_age,
        releases=releases,
    )

    eq_gate = current["equivalence_gate"]
    equivalence_ok = bool(eq_gate.get("passed"))

    baseline_fp = _extract_fingerprint(baseline)
    current_fp = _extract_fingerprint(current)
    baseline_fp_valid = _fingerprint_complete(baseline_fp)
    current_fp_valid = _fingerprint_complete(current_fp)
    environment_match = (
        baseline_fp_valid and current_fp_valid and (baseline_fp == current_fp)
    )
    comparison_mode = "same_environment" if environment_match else "cross_environment"
    effective_threshold = threshold if environment_match else cross_environment_threshold
    if environment_match:
        mode_reason = "Baseline and current fingerprints match; gating on absolute median and pandas-relative ratio."
    elif not baseline_fp_valid:
        mode_reason = "Baseline fingerprint is incomplete; cells marked invalid."
    elif not current_fp_valid:
        mode_reason = "Current run fingerprint is incomplete; selected cross-environment ratio-only mode."
    else:
        diffs = _fingerprint_diffs(baseline_fp, current_fp)
        mode_reason = (
            "Environment fingerprint mismatch; gating on pandas-relative ratio only "
            f"(differing: {', '.join(diffs)})."
        )

    current_index: dict[tuple[str, int, str], Mapping[str, Any]] = {}
    for entry in current["results"]:
        if isinstance(entry, Mapping):
            current_index[_cell_key(entry)] = entry

    evaluated_cells: list[dict[str, Any]] = []
    regressed_cells: list[dict[str, Any]] = []
    failed_cells: list[dict[str, Any]] = []

    for base_cell in baseline["cells"]:
        key = _cell_key(base_cell)
        workload, rows, library = key
        base_med_raw = base_cell.get("median_seconds")
        base_med = float(base_med_raw) if isinstance(base_med_raw, (int, float)) else None
        base_comp_lib = base_cell.get("comparator_library")
        base_comp_med_raw = base_cell.get("comparator_median_seconds")
        base_comp_med = (
            float(base_comp_med_raw)
            if isinstance(base_comp_med_raw, (int, float))
            else None
        )
        base_ratio_raw = base_cell.get("ratio")
        base_ratio = (
            float(base_ratio_raw) if isinstance(base_ratio_raw, (int, float)) else None
        )
        base_raw_rel = base_cell.get("raw_pyperf_file")

        def _fail_record(
            status: str,
            reason: str,
            *,
            cur_med: float | None = None,
            cur_eq: str = "unknown",
            comp_eq: str = "unknown",
            cur_ratio: float | None = None,
            pct_change: float | None = None,
            ratio_pct_change: float | None = None,
        ) -> dict[str, Any]:
            rec: dict[str, Any] = {
                "workload": workload,
                "rows": rows,
                "library": library,
                "baseline_median_seconds": base_med,
                "current_median_seconds": cur_med,
                "baseline_ratio": base_ratio,
                "current_ratio": cur_ratio,
                "comparator_library": base_comp_lib,
                "comparator_equivalence_status": comp_eq,
                "pct_change": pct_change,
                "ratio_pct_change": ratio_pct_change,
                "ratio": (cur_med / base_med) if (cur_med and base_med and base_med > 0.0) else None,
                "pyperf_mean_ratio": None,
                "equivalence_status": cur_eq,
                "status": status,
                "reason": reason,
            }
            evaluated_cells.append(rec)
            failed_cells.append(rec)
            return rec

        if (
            not baseline_fp_valid
            or not isinstance(base_comp_lib, str)
            or not base_comp_lib.strip()
            or base_comp_med is None
            or base_comp_med <= 0.0
            or base_ratio is None
            or base_ratio <= 0.0
        ):
            _fail_record(
                "invalid",
                "Baseline cell is missing required fingerprint or comparator metadata.",
            )
            continue

        cur_cell = current_index.get(key)
        if cur_cell is None:
            _fail_record("missing", "Cell not found in current results.", cur_eq="missing")
            continue

        cur_eq = str(cur_cell.get("equivalence_status", "unknown"))
        cur_timing = str(cur_cell.get("timing_status", "unknown"))
        if cur_eq not in ("reference", "passed") or cur_timing != "recorded":
            _fail_record(
                "equivalence_failed",
                (
                    f"Equivalence/timing gate failed "
                    f"(equivalence_status={cur_eq!r}, timing_status={cur_timing!r}); "
                    "timings not compared."
                ),
                cur_eq=cur_eq,
            )
            continue

        cur_med_raw = cur_cell.get("median_seconds")
        cur_reps = cur_cell.get("replicate_count", 0)
        if (
            base_med is None
            or base_med <= 0.0
            or not isinstance(cur_med_raw, (int, float))
            or float(cur_med_raw) <= 0.0
            or not isinstance(cur_reps, int)
            or cur_reps <= 0
        ):
            _fail_record(
                "invalid",
                "Missing or non-positive median_seconds / replicate_count.",
                cur_med=float(cur_med_raw) if isinstance(cur_med_raw, (int, float)) else None,
                cur_eq=cur_eq,
            )
            continue

        cur_med = float(cur_med_raw)
        comp_cell = current_index.get((workload, rows, base_comp_lib))
        if comp_cell is None:
            _fail_record(
                "invalid",
                f"Comparator cell {(workload, rows, base_comp_lib)!r} missing from current results.",
                cur_med=cur_med,
                cur_eq=cur_eq,
                comp_eq="missing",
            )
            continue

        comp_eq = str(comp_cell.get("equivalence_status", "unknown"))
        comp_timing = str(comp_cell.get("timing_status", "unknown"))
        if comp_eq != "passed" or comp_timing != "recorded":
            status = "equivalence_failed" if comp_eq == "failed" else "invalid"
            _fail_record(
                status,
                (
                    f"Comparator cell {base_comp_lib!r} failed per-cell gate "
                    f"(equivalence_status={comp_eq!r}, timing_status={comp_timing!r})."
                ),
                cur_med=cur_med,
                cur_eq=cur_eq,
                comp_eq=comp_eq,
            )
            continue

        cur_comp_med_raw = comp_cell.get("median_seconds")
        if not isinstance(cur_comp_med_raw, (int, float)) or float(cur_comp_med_raw) <= 0.0:
            _fail_record(
                "invalid",
                f"Comparator cell {base_comp_lib!r} has invalid median_seconds={cur_comp_med_raw!r}.",
                cur_med=cur_med,
                cur_eq=cur_eq,
                comp_eq=comp_eq,
            )
            continue

        cur_comp_med = float(cur_comp_med_raw)
        current_ratio = cur_med / cur_comp_med
        ratio = cur_med / base_med
        pct_change = ((cur_med - base_med) / base_med) * 100.0
        ratio_pct_change = ((current_ratio - base_ratio) / base_ratio) * 100.0

        pyperf_mean_ratio: float | None = None
        cur_raw_rel = cur_cell.get("raw_pyperf_file")
        if (
            baseline_dir is not None
            and current_dir is not None
            and isinstance(base_raw_rel, str)
            and isinstance(cur_raw_rel, str)
        ):
            base_mean = _load_pyperf_mean(baseline_dir / base_raw_rel)
            cur_mean = _load_pyperf_mean(current_dir / cur_raw_rel)
            if base_mean is not None and cur_mean is not None:
                pyperf_mean_ratio = cur_mean / base_mean

        abs_regressed = environment_match and (cur_med > base_med * (1.0 + threshold))
        ratio_regressed = current_ratio > base_ratio * (1.0 + effective_threshold)
        reg_notes: list[str] = []
        if abs_regressed:
            reg_notes.append(
                f"Current median {cur_med * 1000.0:.2f} ms exceeds baseline "
                f"{base_med * 1000.0:.2f} ms by {pct_change:+.2f}% "
                f"(threshold: +{threshold * 100.0:.1f}%)."
            )
        if ratio_regressed:
            reg_notes.append(
                f"Current ratio {current_ratio:.4f} exceeds baseline "
                f"{base_ratio:.4f} by {ratio_pct_change:+.2f}% "
                f"(threshold: +{effective_threshold * 100.0:.1f}%)."
            )

        status = "regressed" if reg_notes else "ok"
        reason: str | None = " ".join(reg_notes) if reg_notes else None
        record = {
            "workload": workload,
            "rows": rows,
            "library": library,
            "baseline_median_seconds": base_med,
            "current_median_seconds": cur_med,
            "baseline_ratio": base_ratio,
            "current_ratio": current_ratio,
            "comparator_library": base_comp_lib,
            "comparator_equivalence_status": comp_eq,
            "pct_change": pct_change,
            "ratio_pct_change": ratio_pct_change,
            "ratio": ratio,
            "pyperf_mean_ratio": pyperf_mean_ratio,
            "equivalence_status": cur_eq,
            "status": status,
            "reason": reason,
        }
        evaluated_cells.append(record)
        if status == "regressed":
            regressed_cells.append(record)
            failed_cells.append(record)

    reasons: list[str] = []
    if baseline_age["stale"]:
        reasons.append(
            f"Baseline release {baseline_age['baseline_release']} is "
            f"{baseline_age['releases_behind']} releases behind "
            f"{baseline_age['current_release']} "
            f"(max allowed: {baseline_age['max_release_age']})."
        )
    if failed_cells:
        reasons.append(f"{len(failed_cells)} cell(s) failed regression guard checks.")

    passed = (not baseline_age["stale"]) and (not failed_cells)
    summary = (
        f"PASS ({comparison_mode}): all {len(evaluated_cells)} cell(s) within "
        f"+{effective_threshold * 100.0:.1f}% threshold."
        if passed
        else f"FAIL ({comparison_mode}): " + " ".join(reasons)
    )

    return {
        "passed": passed,
        "comparison_mode": comparison_mode,
        "environment_match": environment_match,
        "mode_reason": mode_reason,
        "baseline_fingerprint": baseline_fp,
        "current_fingerprint": current_fp,
        "threshold_pct": threshold * 100.0,
        "cross_environment_threshold_pct": cross_environment_threshold * 100.0,
        "effective_threshold_pct": effective_threshold * 100.0,
        "baseline_age": baseline_age,
        "equivalence_ok": equivalence_ok,
        "failure_reasons": reasons,
        "regressed_cells": regressed_cells,
        "failed_cells": failed_cells,
        "cells": evaluated_cells,
        "summary": summary,
    }


def format_markdown_report(comparison: Mapping[str, Any]) -> str:
    """Render a Markdown summary table for PR comments and job summaries."""
    verdict = "PASS" if comparison.get("passed") else "FAIL"
    mode = str(comparison.get("comparison_mode", "same_environment"))
    effective_pct = float(
        comparison.get("effective_threshold_pct", comparison.get("threshold_pct", 0.0))
    )
    age = comparison.get("baseline_age", {})
    age_status = "STALE" if age.get("stale") else "OK"
    base_fp = comparison.get("baseline_fingerprint")
    cur_fp = comparison.get("current_fingerprint")

    lines = [
        f"## Benchmark Regression Guard: {verdict}",
        "",
        f"- **Comparison mode:** `{mode}` (`environment_match={comparison.get('environment_match')}`)",
        f"- **Mode reason:** {comparison.get('mode_reason', '')}",
        f"- **Effective threshold:** `+{effective_pct:.1f}%` (CI regression guard; distinct from 1.5x claim threshold)",
        (
            f"- **Baseline age:** `{age.get('baseline_release')}` -> "
            f"`{age.get('current_release')}` "
            f"({age.get('releases_behind')} release(s) behind, "
            f"max `{age.get('max_release_age')}`) — **{age_status}**"
        ),
        f"- **Global equivalence summary:** `{'PASS' if comparison.get('equivalence_ok') else 'FAIL'}` (per-cell gating applied)",
    ]
    if isinstance(base_fp, Mapping):
        lines.append(f"- **Baseline fingerprint:** {_format_fingerprint_line(base_fp)}")
    if isinstance(cur_fp, Mapping):
        lines.append(f"- **Current fingerprint:** {_format_fingerprint_line(cur_fp)}")
    lines.extend(
        [
            f"- **Summary:** {comparison.get('summary', '')}",
            "",
            "| Workload | Rows | Library | Baseline (ms) | Current (ms) | Change (%) | Base Ratio | Cur Ratio | Eq (bynat/comp) | Status |",
            "|---|---:|---|---:|---:|---:|---:|---:|---|---|",
        ]
    )

    for cell in comparison.get("cells", []):
        base_ms = (
            f"{cell['baseline_median_seconds'] * 1000.0:.2f}"
            if isinstance(cell.get("baseline_median_seconds"), (int, float))
            else "n/a"
        )
        cur_ms = (
            f"{cell['current_median_seconds'] * 1000.0:.2f}"
            if isinstance(cell.get("current_median_seconds"), (int, float))
            else "n/a"
        )
        pct = (
            f"{cell['pct_change']:+.2f}%"
            if isinstance(cell.get("pct_change"), (int, float))
            else "n/a"
        )
        b_ratio = (
            f"{cell['baseline_ratio']:.4f}"
            if isinstance(cell.get("baseline_ratio"), (int, float))
            else "n/a"
        )
        c_ratio = (
            f"{cell['current_ratio']:.4f}"
            if isinstance(cell.get("current_ratio"), (int, float))
            else "n/a"
        )
        lines.append(
            f"| `{cell['workload']}` | {cell['rows']:,} | `{cell['library']}` | "
            f"{base_ms} | {cur_ms} | {pct} | {b_ratio} | {c_ratio} | "
            f"`{cell['equivalence_status']}`/`{cell.get('comparator_equivalence_status', 'n/a')}` | "
            f"`{cell['status']}` |"
        )

    failed_cells = comparison.get("failed_cells", [])
    failure_reasons = comparison.get("failure_reasons", [])
    if failed_cells or failure_reasons:
        lines.extend(["", "### Regressions & Failures", ""])
        for reason in failure_reasons:
            lines.append(f"- {reason}")
        for cell in failed_cells:
            lines.append(
                f"- **`{cell['workload']}`** ({cell['rows']:,} rows, "
                f"`{cell['library']}`): `{cell['status']}` — {cell.get('reason') or 'Failed.'}"
            )

    return "\n".join(lines) + "\n"


def refresh_baseline(
    current_results_path: Path,
    baseline_path: Path = DEFAULT_BASELINE_PATH,
    *,
    release_version: str,
    provenance_note: str,
    environment_type: str | None = None,
    allow_overwrite: bool = False,
) -> dict[str, Any]:
    """Build and write a new versioned baseline snapshot from verified results."""
    _parse_semver(release_version)
    if baseline_path.exists() and not allow_overwrite:
        raise RuntimeError(
            "Refusing to overwrite existing baseline without explicit "
            "allow_overwrite=True (--confirm-refresh)."
        )

    current = json.loads(current_results_path.read_text(encoding="utf-8"))
    _validate_current(current)

    run_info = current.get("run")
    if not isinstance(run_info, Mapping) or run_info.get("bynat_native_available") is not True:
        raise ValueError(
            "Cannot refresh baseline: current results run.bynat_native_available is not True."
        )

    resolved_env_type = environment_type or _derive_environment_tag(current)
    if not resolved_env_type:
        raise ValueError(
            "Cannot refresh baseline: unable to derive environment_tag from results; "
            "pass --environment-type explicitly."
        )
    fp = _extract_fingerprint(current)
    fp["environment_tag"] = resolved_env_type
    if not _fingerprint_complete(fp):
        raise ValueError(
            f"Cannot refresh baseline: incomplete environment fingerprint {fp!r}."
        )

    result_index: dict[tuple[str, int, str], Mapping[str, Any]] = {}
    for entry in current["results"]:
        if isinstance(entry, Mapping):
            result_index[_cell_key(entry)] = entry

    selected_cells: list[dict[str, Any]] = []
    for workload in OFFICIAL_CLAIM_WORKLOADS:
        key = (workload, GUARD_ROW_COUNT, "bynat")
        cell = result_index.get(key)
        if cell is None:
            raise ValueError(f"Missing required cell {key!r} in {current_results_path}.")
        if cell.get("timing_status") != "recorded":
            raise ValueError(
                f"Required cell {key!r} is not recorded "
                f"(timing_status={cell.get('timing_status')!r})."
            )
        med = cell.get("median_seconds")
        if not isinstance(med, (int, float)) or float(med) <= 0.0:
            raise ValueError(f"Required cell {key!r} has invalid median_seconds={med!r}.")

        comp_key = (workload, GUARD_ROW_COUNT, COMPARATOR_LIBRARY)
        comp_cell = result_index.get(comp_key)
        if comp_cell is None:
            raise ValueError(
                f"Missing required comparator cell {comp_key!r} in {current_results_path}."
            )
        if (
            comp_cell.get("timing_status") != "recorded"
            or comp_cell.get("equivalence_status") != "passed"
        ):
            raise ValueError(
                f"Required comparator cell {comp_key!r} must be recorded with "
                f"equivalence_status='passed' (got timing_status="
                f"{comp_cell.get('timing_status')!r}, equivalence_status="
                f"{comp_cell.get('equivalence_status')!r})."
            )
        comp_med = comp_cell.get("median_seconds")
        if not isinstance(comp_med, (int, float)) or float(comp_med) <= 0.0:
            raise ValueError(
                f"Required comparator cell {comp_key!r} has invalid median_seconds={comp_med!r}."
            )

        selected_cells.append(
            {
                "workload": workload,
                "rows": GUARD_ROW_COUNT,
                "library": "bynat",
                "dataset_hash": cell.get("dataset_hash"),
                "equivalence_status": cell.get("equivalence_status"),
                "timing_status": cell.get("timing_status"),
                "replicate_count": cell.get("replicate_count"),
                "median_seconds": float(med),
                "iqr_seconds": cell.get("iqr_seconds"),
                "min_seconds": cell.get("min_seconds"),
                "raw_pyperf_file": cell.get("raw_pyperf_file"),
                "comparator_library": COMPARATOR_LIBRARY,
                "comparator_median_seconds": float(comp_med),
                "ratio": float(med) / float(comp_med),
                "claim_verdict": _CLAIM_VERDICTS[workload],
            }
        )

    source_results_file = (
        normalize_env_path(current_results_path)
        if current_results_path.is_absolute()
        else current_results_path.as_posix()
    )
    baseline_payload: dict[str, Any] = {
        "schema_version": BASELINE_SCHEMA_VERSION,
        "baseline_release": release_version,
        "environment_type": resolved_env_type,
        "fingerprint": fp,
        "provenance_note": provenance_note,
        "source_results_file": source_results_file,
        "regression_threshold": DEFAULT_REGRESSION_THRESHOLD,
        "cross_environment_threshold": DEFAULT_CROSS_ENVIRONMENT_THRESHOLD,
        "max_release_age": MAX_BASELINE_RELEASE_AGE,
        "claim_verdicts": dict(_CLAIM_VERDICTS),
        "run": redact_run_metadata(run_info),
        "machine": dict(current.get("machine") or {}),
        "software": dict(current.get("software") or {}),
        "cells": selected_cells,
    }

    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(
        json.dumps(baseline_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return baseline_payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmarks.compare.guard",
        description="CI performance regression guard for bynat benchmark baselines.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--compare",
        type=Path,
        metavar="RESULTS_JSON",
        help="Compare a current results.json against --baseline.",
    )
    mode.add_argument(
        "--refresh-baseline",
        type=Path,
        metavar="RESULTS_JSON",
        help="Generate/refresh a baseline.json from verified results (requires --confirm-refresh).",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=DEFAULT_BASELINE_PATH,
        help=f"Path to baseline JSON (default: {DEFAULT_BASELINE_PATH}).",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_REGRESSION_THRESHOLD,
        help=f"Relative regression threshold for same-environment runs (default: {DEFAULT_REGRESSION_THRESHOLD}).",
    )
    parser.add_argument(
        "--cross-environment-threshold",
        type=float,
        default=DEFAULT_CROSS_ENVIRONMENT_THRESHOLD,
        help=(
            "Relative pandas-ratio regression threshold for cross-environment runs "
            f"(default: {DEFAULT_CROSS_ENVIRONMENT_THRESHOLD})."
        ),
    )
    parser.add_argument(
        "--max-release-age",
        type=int,
        default=MAX_BASELINE_RELEASE_AGE,
        help=f"Maximum releases a baseline may lag behind (default: {MAX_BASELINE_RELEASE_AGE}).",
    )
    parser.add_argument(
        "--current-release",
        type=str,
        default=None,
        help="Override current bynat release version for baseline-age checking.",
    )
    parser.add_argument(
        "--markdown-out",
        type=Path,
        default=None,
        help="Optional path to write the Markdown summary report.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write the JSON comparison report.",
    )
    parser.add_argument(
        "--confirm-refresh",
        action="store_true",
        help="Required explicit confirmation flag for --refresh-baseline.",
    )
    parser.add_argument(
        "--release",
        type=str,
        default=None,
        help="Semver release X.Y.Z to record when refreshing the baseline.",
    )
    parser.add_argument(
        "--provenance-note",
        type=str,
        default="",
        help="Human-readable provenance note for the refreshed baseline.",
    )
    parser.add_argument(
        "--environment-type",
        type=str,
        default=None,
        help="Optional override for environment tag recorded in the refreshed baseline.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m benchmarks.compare.guard``."""
    args = _build_parser().parse_args(argv)

    if args.refresh_baseline is not None:
        if not args.confirm_refresh:
            print(
                "Error: --refresh-baseline requires explicit --confirm-refresh.",
                file=sys.stderr,
            )
            return 2
        if not args.release:
            print(
                "Error: --refresh-baseline requires --release X.Y.Z.",
                file=sys.stderr,
            )
            return 2
        payload = refresh_baseline(
            args.refresh_baseline,
            args.baseline,
            release_version=args.release,
            provenance_note=args.provenance_note,
            environment_type=args.environment_type,
            allow_overwrite=True,
        )
        print(
            f"Wrote baseline {payload['baseline_release']} "
            f"({len(payload['cells'])} cells) to {args.baseline}."
        )
        return 0

    baseline_path: Path = args.baseline
    current_path: Path = args.compare
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    current = json.loads(current_path.read_text(encoding="utf-8"))

    comparison = compare_against_baseline(
        baseline,
        current,
        threshold=args.threshold,
        cross_environment_threshold=args.cross_environment_threshold,
        max_release_age=args.max_release_age,
        current_release=args.current_release,
        baseline_dir=baseline_path.parent,
        current_dir=current_path.parent,
    )
    markdown = format_markdown_report(comparison)
    print(markdown, end="")

    if args.markdown_out is not None:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(markdown, encoding="utf-8")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(comparison, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return 0 if comparison["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
