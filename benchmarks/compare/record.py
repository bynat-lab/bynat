"""Reproducible ``pyperf`` benchmark recorder gated by Phase 3 equivalence checks.

``pyperf`` is imported lazily inside worker/extraction helpers so this module
remains importable in minimal environments without optional dependencies.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from benchmarks.compare.adapters import ADAPTERS, BenchmarkAdapter, get_adapter
from benchmarks.compare.check_equivalence import check_workload_equivalence
from benchmarks.compare.datasets import DEFAULT_FIXTURES_DIR, DEFAULT_SEED
from benchmarks.compare.redact import normalize_env_path, redact_pyperf_file
from benchmarks.compare.workloads import (
    ALL_LIBRARIES,
    WORKLOAD_CONTRACTS,
    get_workload_contract,
    load_workload_input,
)

RESULT_SCHEMA_VERSION: int = 1
DEFAULT_RESULTS_DIR: Path = Path(__file__).resolve().parent / "results"
DEFAULT_PYPERF_PROCESSES: int = 3
DEFAULT_PYPERF_VALUES: int = 3
DEFAULT_PYPERF_WARMUPS: int = 1
DEFAULT_PYPERF_LOOPS: int = 1

TimingStatus = Literal[
    "recorded",
    "skipped_equivalence_failed",
    "skipped_unsupported",
    "skipped_missing_dependency",
]
CellEquivalenceStatus = Literal[
    "reference",
    "passed",
    "failed",
    "unsupported",
    "missing_dependency",
]
TimeCellFn = Callable[[str, int, str, Path], list[float]]


@dataclass(frozen=True)
class BenchmarkCell:
    """Single `(workload, rows, library)` benchmark measurement cell."""

    workload: str
    claim_status: str
    library: str
    rows: int
    dataset_hash: str
    equivalence_status: CellEquivalenceStatus
    timing_status: TimingStatus
    replicates_seconds: tuple[float, ...] = ()
    replicate_count: int = 0
    median_seconds: float | None = None
    p25_seconds: float | None = None
    p75_seconds: float | None = None
    iqr_seconds: float | None = None
    min_seconds: float | None = None
    raw_pyperf_file: str | None = None
    reason: str | None = None
    caveats: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize this measurement cell to a JSON-compatible dict."""
        return {
            "workload": self.workload,
            "claim_status": self.claim_status,
            "library": self.library,
            "rows": self.rows,
            "dataset_hash": self.dataset_hash,
            "equivalence_status": self.equivalence_status,
            "timing_status": self.timing_status,
            "replicates_seconds": list(self.replicates_seconds),
            "replicate_count": self.replicate_count,
            "median_seconds": self.median_seconds,
            "p25_seconds": self.p25_seconds,
            "p75_seconds": self.p75_seconds,
            "iqr_seconds": self.iqr_seconds,
            "min_seconds": self.min_seconds,
            "raw_pyperf_file": self.raw_pyperf_file,
            "reason": self.reason,
            "caveats": list(self.caveats),
        }


def compute_timing_summary(replicates: Sequence[float]) -> dict[str, Any]:
    """Compute quantile-based timing statistics from positive/zero replicate seconds."""
    if len(replicates) == 0:
        raise ValueError("replicates must contain at least one timing value.")
    arr = np.asarray(replicates, dtype=np.float64)
    if not bool(np.all(np.isfinite(arr))):
        raise ValueError("replicates must contain only finite numbers.")
    if bool(np.any(arr < 0.0)):
        raise ValueError("replicates must contain only non-negative durations.")
    p25, p50, p75 = np.percentile(arr, [25.0, 50.0, 75.0])
    return {
        "replicates_seconds": [float(v) for v in arr],
        "replicate_count": int(len(arr)),
        "median_seconds": float(p50),
        "p25_seconds": float(p25),
        "p75_seconds": float(p75),
        "iqr_seconds": float(p75 - p25),
        "min_seconds": float(np.min(arr)),
    }


def _safe_run_cmd(cmd: Sequence[str], *, timeout: float = 5.0) -> str | None:
    try:
        completed = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def _safe_package_version(dist_name: str) -> str | None:
    try:
        return importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _read_cpu_model() -> str | None:
    system = platform.system()
    if sys.platform == "win32":
        try:
            import winreg

            key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if isinstance(value, str) and value.strip():
                    return value.strip()
        except OSError:
            pass
    elif system == "Linux":
        try:
            cpuinfo = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore")
            for line in cpuinfo.splitlines():
                if line.lower().startswith("model name"):
                    parts = line.split(":", 1)
                    if len(parts) == 2 and parts[1].strip():
                        return parts[1].strip()
        except OSError:
            pass
    elif system == "Darwin":
        brand = _safe_run_cmd(["sysctl", "-n", "machdep.cpu.brand_string"])
        if brand:
            return brand
    proc = platform.processor().strip()
    return proc or None


def _read_physical_cores() -> int | None:
    if importlib.util.find_spec("psutil") is not None:
        try:
            psutil = importlib.import_module("psutil")

            count = psutil.cpu_count(logical=False)
            if isinstance(count, int) and count > 0:
                return count
        except Exception:
            pass
    system = platform.system()
    if system == "Darwin":
        raw = _safe_run_cmd(["sysctl", "-n", "hw.physicalcpu"])
        if raw and raw.isdigit():
            return int(raw)
    elif system == "Linux":
        try:
            cpuinfo = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore")
            pairs: set[tuple[str, str]] = set()
            phys_id: str | None = None
            core_id: str | None = None
            for line in cpuinfo.splitlines():
                if not line.strip():
                    if phys_id is not None and core_id is not None:
                        pairs.add((phys_id, core_id))
                    phys_id = None
                    core_id = None
                elif line.startswith("physical id"):
                    phys_id = line.split(":", 1)[1].strip()
                elif line.startswith("core id"):
                    core_id = line.split(":", 1)[1].strip()
            if phys_id is not None and core_id is not None:
                pairs.add((phys_id, core_id))
            if pairs:
                return len(pairs)
        except OSError:
            pass
    elif system == "Windows":
        raw = _safe_run_cmd(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "((Get-CimInstance Win32_Processor).NumberOfCores | Measure-Object -Sum).Sum",
            ],
            timeout=5.0,
        )
        if raw:
            try:
                val = int(float(raw))
                if val > 0:
                    return val
            except ValueError:
                pass
    return None


def _read_ram_bytes() -> int | None:
    if importlib.util.find_spec("psutil") is not None:
        try:
            psutil = importlib.import_module("psutil")

            total = psutil.virtual_memory().total
            if isinstance(total, int) and total > 0:
                return total
        except Exception:
            pass
    system = platform.system()
    if system == "Windows":
        try:
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            windll = getattr(ctypes, "windll", None)
            if windll is not None and windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return int(stat.ullTotalPhys)
        except Exception:
            pass
    elif system == "Linux":
        try:
            meminfo = Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore")
            for line in meminfo.splitlines():
                if line.startswith("MemTotal:"):
                    match = re.search(r"(\d+)", line)
                    if match:
                        return int(match.group(1)) * 1024
        except OSError:
            pass
    elif system == "Darwin":
        raw = _safe_run_cmd(["sysctl", "-n", "hw.memsize"])
        if raw and raw.isdigit():
            return int(raw)
    return None


def _read_power_plan_or_governor() -> str | None:
    system = platform.system()
    if system == "Windows":
        raw = _safe_run_cmd(["powercfg", "/getactivescheme"])
        if raw:
            match = re.search(r"\((.+?)\)\s*$", raw)
            if match:
                return match.group(1).strip()
            return raw
    elif system == "Linux":
        gov_path = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
        try:
            text = gov_path.read_text(encoding="utf-8").strip()
            if text:
                return text
        except OSError:
            pass
    return None


def compute_harness_source_hash(compare_dir: Path | None = None) -> str:
    """Return a SHA-256 hex digest over sorted ``benchmarks/compare/*.py`` files."""
    target = Path(__file__).resolve().parent if compare_dir is None else Path(compare_dir)
    hasher = hashlib.sha256()
    for py_file in sorted(target.glob("*.py")):
        rel = py_file.relative_to(target).as_posix().encode("utf-8")
        data = py_file.read_bytes()
        hasher.update(rel)
        hasher.update(b"\x00")
        hasher.update(str(len(data)).encode("ascii"))
        hasher.update(b"\x00")
        hasher.update(data)
        hasher.update(b"\x00")
    return hasher.hexdigest()


def _build_environment_tag() -> str:
    """Build a canonical ``<system>-<release>-<arch>-<ci|local>`` tag."""
    system = (platform.system() or "unknown").lower()
    release = (platform.release() or "unknown").lower()
    if system == "linux":
        os_release = Path("/etc/os-release")
        if os_release.is_file():
            try:
                for line in os_release.read_text(encoding="utf-8").splitlines():
                    if line.startswith("VERSION_ID="):
                        val = line.split("=", 1)[1].strip().strip('"').strip("'")
                        if val:
                            release = val.lower()
                        break
            except OSError:
                pass
    arch = (platform.machine() or "unknown").lower()
    ci_tag = "ci" if os.environ.get("GITHUB_ACTIONS") else "local"
    return f"{system}-{release}-{arch}-{ci_tag}"


def _parse_modified_paths(git_status_raw: str | None) -> list[str] | None:
    if git_status_raw is None:
        return None
    if not git_status_raw.strip():
        return []
    paths: set[str] = set()
    for line in git_status_raw.splitlines():
        if len(line) < 4:
            continue
        entry = line[3:].strip()
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1].strip()
        if entry:
            paths.add(entry.strip('"').replace("\\", "/"))
    return sorted(paths)


def collect_run_metadata(*, pyperf_config: dict[str, Any]) -> dict[str, Any]:
    """Collect git, source-hash, environment-tag, bynat, and pyperf metadata."""
    repo_root = str(Path(__file__).resolve().parents[2])
    git_sha = _safe_run_cmd(["git", "-C", repo_root, "rev-parse", "HEAD"])
    git_status = _safe_run_cmd(["git", "-C", repo_root, "status", "--porcelain"])
    git_dirty: bool | None = None if git_status is None else bool(git_status.strip())
    modified_paths = _parse_modified_paths(git_status)

    bynat_file: str | None = None
    try:
        import bynat

        if getattr(bynat, "__file__", None):
            bynat_file = normalize_env_path(Path(bynat.__file__).resolve())
    except Exception:
        bynat_file = None

    native_available: bool | None = None
    native_status: str | None = None
    native_ext_file: str | None = None
    try:
        from bynat._internal import native_kernels

        native_available = bool(native_kernels.NATIVE_AVAILABLE)
        raw_status = getattr(native_kernels, "NATIVE_LOAD_STATUS", None)
        native_status = None if raw_status is None else str(raw_status)
        if native_available:
            from bynat._internal import _native_ext

            if getattr(_native_ext, "__file__", None):
                native_ext_file = normalize_env_path(
                    Path(_native_ext.__file__).resolve()
                )
    except Exception:
        pass

    return {
        "environment_tag": _build_environment_tag(),
        "harness_git_sha": git_sha or None,
        "harness_git_dirty": git_dirty,
        "harness_modified_paths": modified_paths,
        "harness_source_hash": compute_harness_source_hash(),
        "bynat_version": get_adapter("bynat").version(),
        "bynat_file": bynat_file,
        "bynat_native_available": native_available,
        "bynat_native_status": native_status,
        "bynat_native_ext_file": native_ext_file,
        "pyperf_config": dict(pyperf_config),
    }


def collect_machine_metadata() -> dict[str, Any]:
    """Collect host hardware, OS, power plan, and thread environment metadata."""
    ram_bytes = _read_ram_bytes()
    ram_gb = round(ram_bytes / (1024**3), 2) if ram_bytes is not None else None
    return {
        "cpu_model": _read_cpu_model(),
        "physical_cores": _read_physical_cores(),
        "logical_cores": os.cpu_count(),
        "ram_bytes": ram_bytes,
        "ram_gb": ram_gb,
        "os_system": platform.system() or None,
        "os_release": platform.release() or None,
        "os_version": platform.version() or None,
        "os_platform": platform.platform() or None,
        "machine_arch": platform.machine() or None,
        "power_plan_or_governor": _read_power_plan_or_governor(),
        "polars_max_threads": os.environ.get("POLARS_MAX_THREADS"),
        "omp_num_threads": os.environ.get("OMP_NUM_THREADS"),
    }


def collect_software_metadata() -> dict[str, Any]:
    """Collect runtime Python and key library versions."""
    return {
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "pandas_version": pd.__version__,
        "polars_version": get_adapter("polars").version(),
        "pyperf_version": _safe_package_version("pyperf"),
    }


def _supports_affinity() -> bool:
    return (
        hasattr(os, "sched_setaffinity")
        or importlib.util.find_spec("psutil") is not None
    )


def _extract_pyperf_values(raw_path: Path) -> list[float]:
    """Extract replicate timing values (seconds) from a raw ``pyperf`` JSON file."""
    if importlib.util.find_spec("pyperf") is not None:
        pyperf = importlib.import_module("pyperf")

        bench = pyperf.Benchmark.load(str(raw_path))
        return [float(v) for v in bench.get_values()]

    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    benchmarks = payload.get("benchmarks") or []
    if not benchmarks:
        raise ValueError(f"No benchmarks found in pyperf file: {raw_path}")
    runs = benchmarks[0].get("runs") or []
    values: list[float] = []
    for run in runs:
        for val in run.get("values") or []:
            values.append(float(val))
    if not values:
        raise ValueError(f"No timing values found in pyperf file: {raw_path}")
    return values


def _run_pyperf_worker(
    workload: str,
    rows: int,
    library: str,
    *,
    use_fixture: bool,
    seed: int,
    fixtures_dir: Path,
    pyperf_args: Sequence[str],
) -> int:
    pyperf = importlib.import_module("pyperf")

    df, _ = load_workload_input(
        workload,
        rows=rows,
        use_fixture=use_fixture,
        seed=seed,
        fixtures_dir=fixtures_dir,
    )
    adapter = get_adapter(library)

    def add_cmdline_args(cmd: list[str], _args: Any) -> None:
        cmd.extend(
            [
                "--_pyperf-worker",
                "--workload",
                workload,
                "--rows",
                str(rows),
                "--library",
                library,
                "--seed",
                str(seed),
                "--fixtures-dir",
                str(fixtures_dir),
            ]
        )
        if not use_fixture:
            cmd.append("--no-fixtures")

    runner = pyperf.Runner(
        add_cmdline_args=add_cmdline_args,
        _argparser=_build_worker_pyperf_parser(),
        program_args=["-m", "benchmarks.compare.record"],
    )
    runner.args = runner.argparser.parse_args(list(pyperf_args))
    bench_name = f"{workload}:{rows}:{library}"
    runner.bench_func(bench_name, lambda: adapter.run(workload, df))
    return 0


def _build_worker_pyperf_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--_pyperf-worker", action="store_true")
    parser.add_argument("--workload", type=str)
    parser.add_argument("--rows", type=int)
    parser.add_argument("--library", type=str)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES_DIR)
    parser.add_argument("--no-fixtures", action="store_true")
    return parser


def _default_time_cell(
    workload: str,
    rows: int,
    library: str,
    raw_output: Path,
    *,
    use_fixture: bool,
    seed: int,
    fixtures_dir: Path,
    processes: int,
    values: int,
    warmups: int,
    loops: int,
    affinity: str | None,
) -> list[float]:
    if raw_output.exists():
        raw_output.unlink()
    raw_output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "benchmarks.compare.record",
        "--_pyperf-worker",
        "--workload",
        workload,
        "--rows",
        str(rows),
        "--library",
        library,
        "--seed",
        str(seed),
        "--fixtures-dir",
        str(fixtures_dir),
        "-o",
        str(raw_output),
        "--processes",
        str(processes),
        "--values",
        str(values),
        "--warmups",
        str(warmups),
        "--loops",
        str(loops),
    ]
    if not use_fixture:
        cmd.append("--no-fixtures")
    if affinity and _supports_affinity():
        cmd.extend(["--affinity", affinity])
    completed = subprocess.run(cmd, check=False)
    if completed.returncode != 0:
        raise RuntimeError(
            f"pyperf worker failed for ({workload}, {rows}, {library}) "
            f"with exit code {completed.returncode}."
        )
    redact_pyperf_file(raw_output)
    return _extract_pyperf_values(raw_output)


def record_benchmarks(
    *,
    workloads: Sequence[str] | None = None,
    row_counts: Sequence[int] = (10_000,),
    libraries: Sequence[str] | None = None,
    reference: str = "bynat",
    use_fixture: bool = True,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    output_dir: Path = DEFAULT_RESULTS_DIR,
    processes: int = DEFAULT_PYPERF_PROCESSES,
    values: int = DEFAULT_PYPERF_VALUES,
    warmups: int = DEFAULT_PYPERF_WARMUPS,
    loops: int = DEFAULT_PYPERF_LOOPS,
    affinity: str | None = None,
    require_native: bool = False,
    adapters: Mapping[str, BenchmarkAdapter] | None = None,
    time_cell_fn: TimeCellFn | None = None,
) -> dict[str, Any]:
    """Run equivalence-gated ``pyperf`` benchmarks and persist ``results.json``."""
    if require_native:
        from bynat._internal import native_kernels

        if not bool(native_kernels.NATIVE_AVAILABLE):
            raise RuntimeError(
                "Native extension required (--require-native) but "
                "bynat._internal.native_kernels.NATIVE_AVAILABLE is False."
            )

    selected_workloads = (
        list(WORKLOAD_CONTRACTS.keys()) if workloads is None else list(workloads)
    )
    candidate_libs = (
        [lib for lib in ALL_LIBRARIES if lib != reference]
        if libraries is None
        else [lib for lib in libraries if lib != reference]
    )
    adapter_map: Mapping[str, BenchmarkAdapter] = ADAPTERS if adapters is None else adapters
    affinity_applied = bool(affinity and _supports_affinity())

    pyperf_config: dict[str, Any] = {
        "processes": processes,
        "values": values,
        "warmups": warmups,
        "loops": loops,
        "affinity": affinity,
        "affinity_applied": affinity_applied,
        "require_native": require_native,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = output_dir / "raw"

    def _time_one(workload: str, rows: int, library: str, raw_path: Path) -> list[float]:
        if time_cell_fn is not None:
            return time_cell_fn(workload, rows, library, raw_path)
        return _default_time_cell(
            workload,
            rows,
            library,
            raw_path,
            use_fixture=use_fixture,
            seed=seed,
            fixtures_dir=fixtures_dir,
            processes=processes,
            values=values,
            warmups=warmups,
            loops=loops,
            affinity=affinity,
        )

    eq_counts: dict[str, int] = {
        "passed": 0,
        "failed": 0,
        "unsupported": 0,
        "missing_dependency": 0,
    }
    timing_counts: dict[TimingStatus, int] = {
        "recorded": 0,
        "skipped_equivalence_failed": 0,
        "skipped_unsupported": 0,
        "skipped_missing_dependency": 0,
    }
    failed_eq_cells: list[dict[str, Any]] = []
    cells: list[BenchmarkCell] = []

    for workload in selected_workloads:
        contract = get_workload_contract(workload)
        for rows in row_counts:
            eq_results = check_workload_equivalence(
                workload,
                rows=rows,
                libraries=candidate_libs,
                reference=reference,
                use_fixture=use_fixture,
                seed=seed,
                fixtures_dir=fixtures_dir,
                adapters=adapter_map,
            )
            dataset_hash = (
                str(eq_results[0].summary.get("input_hash", ""))
                if eq_results
                else load_workload_input(
                    workload,
                    rows=rows,
                    use_fixture=use_fixture,
                    seed=seed,
                    fixtures_dir=fixtures_dir,
                )[1]
            )

            # Time reference adapter.
            ref_raw = raw_dir / f"{workload}_{rows}_{reference}.pyperf.json"
            ref_reps = _time_one(workload, rows, reference, ref_raw)
            ref_stats = compute_timing_summary(ref_reps)
            cells.append(
                BenchmarkCell(
                    workload=workload,
                    claim_status=contract.claim_status,
                    library=reference,
                    rows=rows,
                    dataset_hash=dataset_hash,
                    equivalence_status="reference",
                    timing_status="recorded",
                    replicates_seconds=tuple(ref_stats["replicates_seconds"]),
                    replicate_count=int(ref_stats["replicate_count"]),
                    median_seconds=ref_stats["median_seconds"],
                    p25_seconds=ref_stats["p25_seconds"],
                    p75_seconds=ref_stats["p75_seconds"],
                    iqr_seconds=ref_stats["iqr_seconds"],
                    min_seconds=ref_stats["min_seconds"],
                    raw_pyperf_file=f"raw/{ref_raw.name}" if ref_raw.exists() else None,
                )
            )
            timing_counts["recorded"] += 1

            for res in eq_results:
                eq_counts[res.status] += 1
                if res.status == "passed":
                    cand_raw = raw_dir / f"{workload}_{rows}_{res.candidate_library}.pyperf.json"
                    reps = _time_one(workload, rows, res.candidate_library, cand_raw)
                    stats = compute_timing_summary(reps)
                    cells.append(
                        BenchmarkCell(
                            workload=workload,
                            claim_status=contract.claim_status,
                            library=res.candidate_library,
                            rows=rows,
                            dataset_hash=dataset_hash,
                            equivalence_status="passed",
                            timing_status="recorded",
                            replicates_seconds=tuple(stats["replicates_seconds"]),
                            replicate_count=int(stats["replicate_count"]),
                            median_seconds=stats["median_seconds"],
                            p25_seconds=stats["p25_seconds"],
                            p75_seconds=stats["p75_seconds"],
                            iqr_seconds=stats["iqr_seconds"],
                            min_seconds=stats["min_seconds"],
                            raw_pyperf_file=(
                                f"raw/{cand_raw.name}" if cand_raw.exists() else None
                            ),
                            caveats=res.caveats,
                        )
                    )
                    timing_counts["recorded"] += 1
                elif res.status == "failed":
                    reason_text = "; ".join(res.details) or None
                    failed_eq_cells.append(
                        {
                            "workload": workload,
                            "rows": rows,
                            "library": res.candidate_library,
                            "reason": reason_text,
                        }
                    )
                    cells.append(
                        BenchmarkCell(
                            workload=workload,
                            claim_status=contract.claim_status,
                            library=res.candidate_library,
                            rows=rows,
                            dataset_hash=dataset_hash,
                            equivalence_status="failed",
                            timing_status="skipped_equivalence_failed",
                            reason=reason_text,
                            caveats=res.caveats,
                        )
                    )
                    timing_counts["skipped_equivalence_failed"] += 1
                elif res.status == "unsupported":
                    cells.append(
                        BenchmarkCell(
                            workload=workload,
                            claim_status=contract.claim_status,
                            library=res.candidate_library,
                            rows=rows,
                            dataset_hash=dataset_hash,
                            equivalence_status="unsupported",
                            timing_status="skipped_unsupported",
                            reason="; ".join(res.details) or None,
                            caveats=res.caveats,
                        )
                    )
                    timing_counts["skipped_unsupported"] += 1
                else:
                    cells.append(
                        BenchmarkCell(
                            workload=workload,
                            claim_status=contract.claim_status,
                            library=res.candidate_library,
                            rows=rows,
                            dataset_hash=dataset_hash,
                            equivalence_status="missing_dependency",
                            timing_status="skipped_missing_dependency",
                            reason="; ".join(res.details) or None,
                            caveats=res.caveats,
                        )
                    )
                    timing_counts["skipped_missing_dependency"] += 1

    report: dict[str, Any] = {
        "schema_version": RESULT_SCHEMA_VERSION,
        "run": collect_run_metadata(pyperf_config=pyperf_config),
        "machine": collect_machine_metadata(),
        "software": collect_software_metadata(),
        "equivalence_gate": {
            "passed": eq_counts["failed"] == 0,
            "counts": eq_counts,
            "failed_cells": failed_eq_cells,
        },
        "timing_counts": timing_counts,
        "results": [cell.to_dict() for cell in cells],
    }

    if raw_dir.is_dir():
        for raw_file in sorted(raw_dir.glob("*.pyperf.json")):
            redact_pyperf_file(raw_file)

    results_path = output_dir / "results.json"
    results_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run equivalence-gated pyperf benchmarks and record results.json."
    )
    parser.add_argument("--workloads", nargs="+", default=None)
    parser.add_argument("--rows", nargs="+", type=int, default=[10_000])
    parser.add_argument("--libraries", nargs="+", default=None)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--processes", type=int, default=DEFAULT_PYPERF_PROCESSES)
    parser.add_argument("--values", type=int, default=DEFAULT_PYPERF_VALUES)
    parser.add_argument("--warmups", type=int, default=DEFAULT_PYPERF_WARMUPS)
    parser.add_argument("--loops", type=int, default=DEFAULT_PYPERF_LOOPS)
    parser.add_argument("--affinity", type=str, default=None)
    parser.add_argument("--require-native", action="store_true")
    parser.add_argument("--require-clean", action="store_true")
    parser.add_argument("--print-source-hash", action="store_true")
    parser.add_argument("--no-fixtures", action="store_true")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES_DIR)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point supporting orchestrator and internal ``--_pyperf-worker`` modes."""
    arg_list = list(sys.argv[1:] if argv is None else argv)
    if "--_pyperf-worker" in arg_list:
        wargs, pyperf_args = _build_worker_pyperf_parser().parse_known_args(arg_list)
        return _run_pyperf_worker(
            str(wargs.workload),
            int(wargs.rows),
            str(wargs.library),
            use_fixture=not wargs.no_fixtures,
            seed=int(wargs.seed),
            fixtures_dir=wargs.fixtures_dir,
            pyperf_args=pyperf_args,
        )

    parser = _build_cli_parser()
    args = parser.parse_args(arg_list)
    if args.print_source_hash:
        print(compute_harness_source_hash())
        return 0
    if args.require_clean:
        repo_root = str(Path(__file__).resolve().parents[2])
        status_out = _safe_run_cmd(["git", "-C", repo_root, "status", "--porcelain"])
        if status_out is None:
            print(
                "Error: --require-clean could not determine git status.",
                file=sys.stderr,
            )
            return 2
        if status_out.strip():
            print(
                "Error: --require-clean failed because the git working tree is dirty.",
                file=sys.stderr,
            )
            return 2
    report = record_benchmarks(
        workloads=args.workloads,
        row_counts=args.rows,
        libraries=args.libraries,
        use_fixture=not args.no_fixtures,
        seed=args.seed,
        fixtures_dir=args.fixtures_dir,
        output_dir=args.output_dir,
        processes=args.processes,
        values=args.values,
        warmups=args.warmups,
        loops=args.loops,
        affinity=args.affinity,
        require_native=args.require_native,
    )
    tc = report["timing_counts"]
    ec = report["equivalence_gate"]["counts"]
    print(
        f"Recorded={tc['recorded']} skipped_eq_failed={tc['skipped_equivalence_failed']} "
        f"skipped_unsupported={tc['skipped_unsupported']} "
        f"skipped_missing_dep={tc['skipped_missing_dependency']} | "
        f"eq_passed={ec['passed']} eq_failed={ec['failed']}"
    )
    print(f"Wrote results to {args.output_dir / 'results.json'}")
    return 1 if ec["failed"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = [
    "DEFAULT_PYPERF_LOOPS",
    "DEFAULT_PYPERF_PROCESSES",
    "DEFAULT_PYPERF_VALUES",
    "DEFAULT_PYPERF_WARMUPS",
    "DEFAULT_RESULTS_DIR",
    "RESULT_SCHEMA_VERSION",
    "BenchmarkCell",
    "CellEquivalenceStatus",
    "TimeCellFn",
    "TimingStatus",
    "collect_machine_metadata",
    "collect_run_metadata",
    "collect_software_metadata",
    "compute_harness_source_hash",
    "compute_timing_summary",
    "main",
    "record_benchmarks",
]
