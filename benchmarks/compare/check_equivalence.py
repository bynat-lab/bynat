"""Output equivalence checker for comparative benchmark library adapters.

Compares each candidate adapter against the ``bynat`` reference adapter across
all Phase 3 benchmark workloads using strict, narrow comparisons that never
normalize away semantic differences (dtype, categorical order, missing-value
masks, floating-point tolerances, exact validation violation indices).
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from benchmarks.compare.adapters import ADAPTERS, BenchmarkAdapter
from benchmarks.compare.datasets import DEFAULT_FIXTURES_DIR, DEFAULT_SEED
from benchmarks.compare.workloads import (
    ALL_LIBRARIES,
    WORKLOAD_CONTRACTS,
    OutputKind,
    get_workload_contract,
    load_workload_input,
)

EquivalenceStatus = Literal[
    "passed",
    "failed",
    "unsupported",
    "missing_dependency",
]

_STATUS_LABELS: dict[EquivalenceStatus, str] = {
    "passed": "PASS",
    "failed": "FAIL",
    "unsupported": "UNSUPPORTED",
    "missing_dependency": "MISSING_DEP",
}


@dataclass(frozen=True)
class EquivalenceCheckResult:
    """Result of comparing one candidate library against the reference."""

    workload: str
    reference_library: str
    candidate_library: str
    status: EquivalenceStatus
    details: tuple[str, ...] = ()
    caveats: tuple[str, ...] = ()
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize this equivalence result to a JSON-compatible dict."""
        return {
            "workload": self.workload,
            "reference_library": self.reference_library,
            "candidate_library": self.candidate_library,
            "status": self.status,
            "details": list(self.details),
            "caveats": list(self.caveats),
            "summary": dict(self.summary),
        }


def _prefix(workload: str, candidate_library: str) -> str:
    return f"[workload={workload} candidate={candidate_library}]"


def compare_dataframes(
    reference: pd.DataFrame,
    candidate: pd.DataFrame,
    *,
    workload: str,
    candidate_library: str,
    rtol: float = 1e-9,
    atol: float = 1e-12,
) -> list[str]:
    """Compare two DataFrames strictly for shape, index, dtypes, nulls, and values."""
    tag = _prefix(workload, candidate_library)
    errors: list[str] = []

    if not isinstance(reference, pd.DataFrame):
        return [f"{tag} reference output is not a DataFrame (got {type(reference).__name__})."]
    if not isinstance(candidate, pd.DataFrame):
        return [f"{tag} candidate output is not a DataFrame (got {type(candidate).__name__})."]

    if reference.shape != candidate.shape:
        errors.append(
            f"{tag} shape mismatch: reference={reference.shape} vs candidate={candidate.shape}."
        )
        return errors

    ref_cols = list(reference.columns)
    cand_cols = list(candidate.columns)
    if ref_cols != cand_cols:
        errors.append(
            f"{tag} column names/order mismatch: reference={ref_cols!r} vs candidate={cand_cols!r}."
        )
        return errors

    if not reference.index.equals(candidate.index) or reference.index.name != candidate.index.name:
        errors.append(
            f"{tag} index mismatch: reference=(name={reference.index.name!r}, len={len(reference.index)}) "
            f"vs candidate=(name={candidate.index.name!r}, len={len(candidate.index)})."
        )
        return errors

    for col in ref_cols:
        ref_s = reference[col]
        cand_s = candidate[col]

        if str(ref_s.dtype) != str(cand_s.dtype):
            errors.append(
                f"{tag} column={col!r} dtype mismatch: "
                f"reference={ref_s.dtype} vs candidate={cand_s.dtype}."
            )
            continue

        if isinstance(ref_s.dtype, pd.CategoricalDtype) and isinstance(
            cand_s.dtype, pd.CategoricalDtype
        ):
            ref_cats = list(ref_s.dtype.categories)
            cand_cats = list(cand_s.dtype.categories)
            if ref_cats != cand_cats or ref_s.dtype.ordered != cand_s.dtype.ordered:
                errors.append(
                    f"{tag} column={col!r} categorical metadata mismatch: "
                    f"reference=(categories={ref_cats!r}, ordered={ref_s.dtype.ordered}) "
                    f"vs candidate=(categories={cand_cats!r}, ordered={cand_s.dtype.ordered})."
                )
                continue

        ref_na = ref_s.isna().to_numpy(dtype=bool)
        cand_na = cand_s.isna().to_numpy(dtype=bool)
        if not np.array_equal(ref_na, cand_na):
            diff_pos = np.flatnonzero(ref_na != cand_na)
            first = int(diff_pos[0])
            errors.append(
                f"{tag} column={col!r} missing-value mask mismatch: "
                f"diff_count={len(diff_pos)}, first_row={first}, "
                f"reference={ref_s.iloc[first]!r} vs candidate={cand_s.iloc[first]!r}."
            )
            continue

        valid = ~ref_na
        if not valid.any():
            continue

        if pd.api.types.is_float_dtype(ref_s.dtype):
            ref_vals = ref_s.to_numpy(dtype="float64")[valid]
            cand_vals = cand_s.to_numpy(dtype="float64")[valid]
            close = np.isclose(ref_vals, cand_vals, rtol=rtol, atol=atol, equal_nan=True)
            if not bool(close.all()):
                valid_positions = np.flatnonzero(valid)
                bad_local = np.flatnonzero(~close)
                first = int(valid_positions[bad_local[0]])
                max_abs = float(np.max(np.abs(ref_vals[bad_local] - cand_vals[bad_local])))
                errors.append(
                    f"{tag} column={col!r} float value mismatch: "
                    f"diff_count={len(bad_local)}, first_row={first}, "
                    f"reference={ref_s.iloc[first]!r} vs candidate={cand_s.iloc[first]!r}, "
                    f"max_abs_diff={max_abs:.3e}."
                )
        elif pd.api.types.is_datetime64_any_dtype(ref_s.dtype):
            ref_ns = ref_s.astype("datetime64[ns]").to_numpy().view("<i8")[valid]
            cand_ns = cand_s.astype("datetime64[ns]").to_numpy().view("<i8")[valid]
            eq = ref_ns == cand_ns
            if not bool(eq.all()):
                valid_positions = np.flatnonzero(valid)
                bad_local = np.flatnonzero(~eq)
                first = int(valid_positions[bad_local[0]])
                errors.append(
                    f"{tag} column={col!r} datetime value mismatch: "
                    f"diff_count={len(bad_local)}, first_row={first}, "
                    f"reference={ref_s.iloc[first]!r} vs candidate={cand_s.iloc[first]!r}."
                )
        else:
            ref_vals_obj = ref_s.to_numpy()[valid]
            cand_vals_obj = cand_s.to_numpy()[valid]
            eq_obj = ref_vals_obj == cand_vals_obj
            if not bool(np.all(eq_obj)):
                valid_positions = np.flatnonzero(valid)
                bad_local = np.flatnonzero(~eq_obj)
                first = int(valid_positions[bad_local[0]])
                errors.append(
                    f"{tag} column={col!r} value mismatch: "
                    f"diff_count={len(bad_local)}, first_row={first}, "
                    f"reference={ref_s.iloc[first]!r} vs candidate={cand_s.iloc[first]!r}."
                )

    return errors


def compare_profile_summaries(
    reference: dict[str, Any],
    candidate: dict[str, Any],
    *,
    workload: str,
    candidate_library: str,
    rtol: float = 1e-9,
    atol: float = 1e-12,
) -> list[str]:
    """Compare two canonical ``profile_summary`` dicts."""
    tag = _prefix(workload, candidate_library)
    errors: list[str] = []

    ref_ds = reference.get("dataset", {})
    cand_ds = candidate.get("dataset", {})
    for key in ("row_count", "column_count", "missing_count", "duplicate_rows"):
        if ref_ds.get(key) != cand_ds.get(key):
            errors.append(
                f"{tag} dataset.{key} mismatch: "
                f"reference={ref_ds.get(key)!r} vs candidate={cand_ds.get(key)!r}."
            )

    ref_cols_map = reference.get("columns", {})
    cand_cols_map = candidate.get("columns", {})
    ref_cols = list(ref_cols_map.keys())
    cand_cols = list(cand_cols_map.keys())
    if ref_cols != cand_cols:
        errors.append(
            f"{tag} profile column keys/order mismatch: "
            f"reference={ref_cols!r} vs candidate={cand_cols!r}."
        )
        return errors

    for col in ref_cols:
        rc = ref_cols_map[col]
        cc = cand_cols_map[col]
        for key in ("kind", "count", "missing_count", "distinct_count"):
            if rc.get(key) != cc.get(key):
                errors.append(
                    f"{tag} column={col!r} {key} mismatch: "
                    f"reference={rc.get(key)!r} vs candidate={cc.get(key)!r}."
                )
        ref_mp = rc.get("missing_proportion")
        cand_mp = cc.get("missing_proportion")
        if ref_mp is None or cand_mp is None:
            if ref_mp != cand_mp:
                errors.append(
                    f"{tag} column={col!r} missing_proportion mismatch: "
                    f"reference={ref_mp!r} vs candidate={cand_mp!r}."
                )
        elif not math.isclose(float(ref_mp), float(cand_mp), rel_tol=rtol, abs_tol=atol):
            errors.append(
                f"{tag} column={col!r} missing_proportion mismatch: "
                f"reference={ref_mp!r} vs candidate={cand_mp!r}."
            )

        ref_ns = rc.get("numeric_stats")
        cand_ns = cc.get("numeric_stats")
        if (ref_ns is None) != (cand_ns is None):
            errors.append(
                f"{tag} column={col!r} numeric_stats presence mismatch: "
                f"reference={'None' if ref_ns is None else 'present'} "
                f"vs candidate={'None' if cand_ns is None else 'present'}."
            )
        elif ref_ns is not None and cand_ns is not None:
            for stat in ("min", "max", "mean", "std", "median"):
                rv = ref_ns.get(stat)
                cv = cand_ns.get(stat)
                if rv is None or cv is None:
                    if rv != cv:
                        errors.append(
                            f"{tag} column={col!r} numeric_stats.{stat} mismatch: "
                            f"reference={rv!r} vs candidate={cv!r}."
                        )
                elif not math.isclose(float(rv), float(cv), rel_tol=rtol, abs_tol=atol):
                    errors.append(
                        f"{tag} column={col!r} numeric_stats.{stat} mismatch: "
                        f"reference={rv!r} vs candidate={cv!r}."
                    )

    return errors


def compare_validation_summaries(
    reference: dict[str, Any],
    candidate: dict[str, Any],
    *,
    workload: str,
    candidate_library: str,
) -> list[str]:
    """Compare two canonical ``validation_summary`` dicts."""
    tag = _prefix(workload, candidate_library)
    errors: list[str] = []

    if reference.get("passed") != candidate.get("passed"):
        errors.append(
            f"{tag} overall passed mismatch: "
            f"reference={reference.get('passed')!r} vs candidate={candidate.get('passed')!r}."
        )

    ref_rules = reference.get("rules", {})
    cand_rules = candidate.get("rules", {})
    ref_keys = list(ref_rules.keys())
    cand_keys = list(cand_rules.keys())
    if ref_keys != cand_keys:
        errors.append(
            f"{tag} rule keys/order mismatch: "
            f"reference={ref_keys!r} vs candidate={cand_keys!r}."
        )
        return errors

    for key in ref_keys:
        rr = ref_rules[key]
        cr = cand_rules[key]
        if rr.get("passed") != cr.get("passed"):
            errors.append(
                f"{tag} rule={key!r} passed mismatch: "
                f"reference={rr.get('passed')!r} vs candidate={cr.get('passed')!r}."
            )
        if rr.get("failed_count") != cr.get("failed_count"):
            errors.append(
                f"{tag} rule={key!r} failed_count mismatch: "
                f"reference={rr.get('failed_count')!r} vs candidate={cr.get('failed_count')!r}."
            )
        ref_pos = list(rr.get("failed_positions", []))
        cand_pos = list(cr.get("failed_positions", []))
        if ref_pos != cand_pos:
            ref_set = set(ref_pos)
            cand_set = set(cand_pos)
            missing = sorted(ref_set - cand_set)[:5]
            extra = sorted(cand_set - ref_set)[:5]
            errors.append(
                f"{tag} rule={key!r} failed_positions mismatch: "
                f"missing_sample={missing}, extra_sample={extra}."
            )

    return errors


def compare_outputs(
    output_kind: OutputKind,
    reference: Any,
    candidate: Any,
    *,
    workload: str,
    candidate_library: str,
) -> list[str]:
    """Dispatch output comparison according to ``output_kind``."""
    if output_kind in ("dataframe", "missing_summary"):
        return compare_dataframes(
            reference,
            candidate,
            workload=workload,
            candidate_library=candidate_library,
        )
    if output_kind == "profile_summary":
        return compare_profile_summaries(
            reference,
            candidate,
            workload=workload,
            candidate_library=candidate_library,
        )
    if output_kind == "validation_summary":
        return compare_validation_summaries(
            reference,
            candidate,
            workload=workload,
            candidate_library=candidate_library,
        )
    raise ValueError(f"Unsupported output_kind: {output_kind!r}")


def _resolve_adapter(
    name: str,
    adapter_map: Mapping[str, BenchmarkAdapter],
) -> BenchmarkAdapter:
    if name not in adapter_map:
        known = ", ".join(sorted(adapter_map))
        raise KeyError(f"Unknown adapter {name!r}. Expected one of: {known}.")
    return adapter_map[name]


def check_workload_equivalence(
    workload: str,
    *,
    rows: int = 10_000,
    libraries: Sequence[str] | None = None,
    reference: str = "bynat",
    use_fixture: bool = True,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    adapters: Mapping[str, BenchmarkAdapter] | None = None,
) -> list[EquivalenceCheckResult]:
    """Run equivalence checks for a single workload against candidate libraries."""
    contract = get_workload_contract(workload)
    adapter_map: Mapping[str, BenchmarkAdapter] = ADAPTERS if adapters is None else adapters
    ref_adapter = _resolve_adapter(reference, adapter_map)

    candidate_names = (
        [lib for lib in ALL_LIBRARIES if lib != reference]
        if libraries is None
        else [lib for lib in libraries if lib != reference]
    )

    df, input_hash = load_workload_input(
        workload,
        rows=rows,
        use_fixture=use_fixture,
        seed=seed,
        fixtures_dir=fixtures_dir,
    )

    ref_result = ref_adapter.run(workload, df)
    if ref_result.status != "ok":
        raise RuntimeError(
            f"Reference adapter {reference!r} failed to run workload {workload!r}: "
            f"status={ref_result.status!r}, reason={ref_result.reason!r}"
        )

    results: list[EquivalenceCheckResult] = []
    for lib_name in candidate_names:
        cand_adapter = _resolve_adapter(lib_name, adapter_map)
        cand_result = cand_adapter.run(workload, df)
        base_summary: dict[str, Any] = {
            "rows": rows,
            "input_hash": input_hash,
            "output_kind": contract.output_kind,
            "claim_status": contract.claim_status,
        }
        if cand_result.status == "unsupported":
            details = (cand_result.reason,) if cand_result.reason else ()
            results.append(
                EquivalenceCheckResult(
                    workload=workload,
                    reference_library=reference,
                    candidate_library=lib_name,
                    status="unsupported",
                    details=details,
                    caveats=cand_result.caveats,
                    summary=base_summary,
                )
            )
            continue

        if cand_result.status == "missing_dependency":
            details = (cand_result.reason,) if cand_result.reason else ()
            results.append(
                EquivalenceCheckResult(
                    workload=workload,
                    reference_library=reference,
                    candidate_library=lib_name,
                    status="missing_dependency",
                    details=details,
                    caveats=cand_result.caveats,
                    summary=base_summary,
                )
            )
            continue

        diffs = compare_outputs(
            contract.output_kind,
            ref_result.output,
            cand_result.output,
            workload=workload,
            candidate_library=lib_name,
        )
        base_summary["mismatch_count"] = len(diffs)
        results.append(
            EquivalenceCheckResult(
                workload=workload,
                reference_library=reference,
                candidate_library=lib_name,
                status="passed" if not diffs else "failed",
                details=tuple(diffs),
                caveats=cand_result.caveats,
                summary=base_summary,
            )
        )

    return results


def run_equivalence_suite(
    *,
    workloads: Sequence[str] | None = None,
    rows: int = 10_000,
    libraries: Sequence[str] | None = None,
    reference: str = "bynat",
    use_fixture: bool = True,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    adapters: Mapping[str, BenchmarkAdapter] | None = None,
) -> dict[str, Any]:
    """Run equivalence checks across multiple workloads and return a JSON report dict."""
    adapter_map: Mapping[str, BenchmarkAdapter] = ADAPTERS if adapters is None else adapters
    selected_workloads = list(WORKLOAD_CONTRACTS.keys()) if workloads is None else list(workloads)
    all_results: list[EquivalenceCheckResult] = []
    for workload in selected_workloads:
        all_results.extend(
            check_workload_equivalence(
                workload,
                rows=rows,
                libraries=libraries,
                reference=reference,
                use_fixture=use_fixture,
                seed=seed,
                fixtures_dir=fixtures_dir,
                adapters=adapter_map,
            )
        )

    counts: dict[EquivalenceStatus, int] = {
        "passed": 0,
        "failed": 0,
        "unsupported": 0,
        "missing_dependency": 0,
    }
    for item in all_results:
        counts[item.status] += 1

    library_versions = {
        name: adapter.version()
        for name, adapter in adapter_map.items()
    }

    return {
        "format_version": 1,
        "environment": {
            "python_version": platform.python_version(),
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "platform_system": platform.system(),
            "platform_machine": platform.machine(),
            "library_versions": library_versions,
        },
        "rows": rows,
        "seed": seed,
        "use_fixture": use_fixture,
        "reference_library": reference,
        "passed": counts["failed"] == 0,
        "counts": counts,
        "results": [r.to_dict() for r in all_results],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check output equivalence across comparative benchmark adapters."
    )
    parser.add_argument(
        "--workloads",
        nargs="+",
        default=None,
        help="Subset of workloads to check (default: all 6 workloads).",
    )
    parser.add_argument(
        "--libraries",
        nargs="+",
        default=None,
        help="Subset of candidate libraries to check (default: all non-reference).",
    )
    parser.add_argument(
        "--rows",
        type=int,
        default=10_000,
        help="Number of rows per workload dataset (default: 10000).",
    )
    parser.add_argument(
        "--no-fixtures",
        action="store_true",
        help="Generate datasets dynamically instead of loading prebuilt fixtures.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed when generating datasets (default: {DEFAULT_SEED}).",
    )
    parser.add_argument(
        "--fixtures-dir",
        type=Path,
        default=DEFAULT_FIXTURES_DIR,
        help="Directory containing benchmark fixtures.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write the JSON equivalence report.",
    )
    parser.add_argument(
        "--fail-on-missing-dependency",
        action="store_true",
        help="Return exit code 1 if any candidate adapter reports missing_dependency.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for running benchmark output equivalence checks."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    report = run_equivalence_suite(
        workloads=args.workloads,
        rows=args.rows,
        libraries=args.libraries,
        use_fixture=not args.no_fixtures,
        seed=args.seed,
        fixtures_dir=args.fixtures_dir,
    )

    print(
        f"{'WORKLOAD':<25} {'LIBRARY':<20} {'STATUS':<12} DETAILS"
    )
    print("-" * 92)
    failed_items: list[dict[str, Any]] = []
    for item in report["results"]:
        status_label = _STATUS_LABELS[item["status"]]
        short_detail = item["details"][0] if item["details"] else ""
        if len(short_detail) > 60:
            short_detail = short_detail[:57] + "..."
        print(
            f"{item['workload']:<25} {item['candidate_library']:<20} "
            f"{status_label:<12} {short_detail}"
        )
        if item["status"] == "failed":
            failed_items.append(item)

    counts = report["counts"]
    print("-" * 92)
    print(
        f"Summary: passed={counts['passed']} failed={counts['failed']} "
        f"unsupported={counts['unsupported']} "
        f"missing_dependency={counts['missing_dependency']}"
    )

    if failed_items:
        print("\nFailure details:")
        for item in failed_items:
            for line in item["details"]:
                print(f"  - {line}")

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote JSON report to {args.json_out}")

    if counts["failed"] > 0:
        return 1
    if args.fail_on_missing_dependency and counts["missing_dependency"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = [
    "EquivalenceCheckResult",
    "EquivalenceStatus",
    "check_workload_equivalence",
    "compare_dataframes",
    "compare_outputs",
    "compare_profile_summaries",
    "compare_validation_summaries",
    "main",
    "run_equivalence_suite",
]
