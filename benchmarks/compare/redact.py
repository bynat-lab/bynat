"""Machine-identity redaction and leak detection for benchmark artifacts.

This module uses the Python standard library only so CI workflows can run
``python -m benchmarks.compare.redact --check <paths...>`` without installing
benchmark dependencies.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

PYPERF_INTERPRETER_PLACEHOLDER: str = "<interpreter>"
PYPERF_HOST_PLACEHOLDER: str = "<host>"

_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
_HOME_ROOT_RE = re.compile(r"^/(?:Users|home)/")
_USER_PROFILE_SEG_RE = re.compile(r"(?:^|[\\/])(?:Users|home)[\\/][^\\/]+", re.IGNORECASE)


@dataclass(frozen=True)
class LeakFinding:
    """A single machine-identity leak discovered in a JSON artifact."""

    file: str
    json_path: str
    category: str
    value: str


def _is_windows_style(path_str: str) -> bool:
    return bool(_WIN_DRIVE_RE.match(path_str)) or ("\\" in path_str)


def normalize_env_path(
    path: str | Path | None,
    *,
    prefix: str | Path | None = None,
) -> str | None:
    """Return a non-identifying environment-relative path using forward slashes.

    If ``path`` lies inside ``prefix`` (defaulting to ``sys.prefix``), returns
    its path relative to ``prefix``. Otherwise returns only the final two path
    components. Always uses forward slashes.
    """
    if path is None:
        return None
    raw = str(path)
    if not raw:
        return raw

    is_win = _is_windows_style(raw)
    is_abs = bool(_WIN_DRIVE_RE.match(raw)) or raw.startswith("/")
    if not is_abs and not _USER_PROFILE_SEG_RE.search(raw):
        return raw.replace("\\", "/")

    ref = sys.prefix if prefix is None else str(prefix)
    parsed = PureWindowsPath(raw) if is_win else PurePosixPath(raw)

    if ref:
        ref_is_win = _is_windows_style(ref)
        if is_win and ref_is_win:
            norm_path = raw.replace("/", "\\").rstrip("\\")
            norm_ref = ref.replace("/", "\\").rstrip("\\")
            if norm_path.lower().startswith(norm_ref.lower() + "\\"):
                rel = norm_path[len(norm_ref) + 1 :]
                return rel.replace("\\", "/")
            if norm_path.lower() == norm_ref.lower():
                return "."
        elif not is_win and not ref_is_win:
            norm_path = str(PurePosixPath(raw))
            norm_ref = str(PurePosixPath(ref)).rstrip("/")
            if norm_path.startswith(norm_ref + "/"):
                return norm_path[len(norm_ref) + 1 :]
            if norm_path == norm_ref:
                return "."

    parts = [part for part in parsed.parts if part not in ("\\", "/", parsed.anchor)]
    if len(parts) >= 2:
        return "/".join(parts[-2:])
    if len(parts) == 1:
        return parts[0]
    return raw.replace("\\", "/")


def redact_pyperf_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep copy of a ``pyperf`` JSON payload with identity redacted."""
    redacted: dict[str, Any] = copy.deepcopy(dict(payload))

    top_meta = redacted.get("metadata")
    if isinstance(top_meta, dict):
        if "python_executable" in top_meta:
            top_meta["python_executable"] = PYPERF_INTERPRETER_PLACEHOLDER
        if "hostname" in top_meta:
            top_meta["hostname"] = PYPERF_HOST_PLACEHOLDER

    benchmarks = redacted.get("benchmarks")
    if isinstance(benchmarks, list):
        for bench in benchmarks:
            if not isinstance(bench, dict):
                continue
            bench_meta = bench.get("metadata")
            if isinstance(bench_meta, dict):
                if "python_executable" in bench_meta:
                    bench_meta["python_executable"] = PYPERF_INTERPRETER_PLACEHOLDER
                if "hostname" in bench_meta:
                    bench_meta["hostname"] = PYPERF_HOST_PLACEHOLDER
            runs = bench.get("runs")
            if isinstance(runs, list):
                for run in runs:
                    if not isinstance(run, dict):
                        continue
                    run_meta = run.get("metadata")
                    if isinstance(run_meta, dict):
                        if "python_executable" in run_meta:
                            run_meta["python_executable"] = (
                                PYPERF_INTERPRETER_PLACEHOLDER
                            )
                        if "hostname" in run_meta:
                            run_meta["hostname"] = PYPERF_HOST_PLACEHOLDER
    return redacted


def redact_pyperf_file(path: Path) -> bool:
    """Redact a ``.pyperf.json`` file in place using compact sorted single-line JSON."""
    raw_bytes = path.read_bytes()
    payload = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in pyperf file: {path}")
    redacted = redact_pyperf_payload(payload)
    serialized = (
        json.dumps(redacted, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    if serialized == raw_bytes:
        return False
    path.write_bytes(serialized)
    return True


def redact_run_metadata(
    run: Mapping[str, Any],
    *,
    prefix: str | Path | None = None,
) -> dict[str, Any]:
    """Return a copy of ``run`` metadata with path fields normalized."""
    redacted = dict(run)
    for key in ("bynat_file", "bynat_native_ext_file"):
        if key in redacted and isinstance(redacted[key], str):
            redacted[key] = normalize_env_path(redacted[key], prefix=prefix)
    return redacted


def redact_results_file(
    path: Path,
    *,
    prefix: str | Path | None = None,
) -> bool:
    """Redact a ``results.json`` or ``baseline.json`` file in place."""
    raw_bytes = path.read_bytes()
    payload = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in results file: {path}")
    if isinstance(payload.get("run"), dict):
        payload["run"] = redact_run_metadata(payload["run"], prefix=prefix)
    serialized = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if serialized == raw_bytes:
        return False
    path.write_bytes(serialized)
    return True


def _scan_value(
    value: Any,
    json_path: str,
    file_label: str,
    findings: list[LeakFinding],
) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{json_path}.{key}" if json_path else str(key)
            if (
                key == "python_executable"
                and isinstance(item, str)
                and item != PYPERF_INTERPRETER_PLACEHOLDER
            ):
                findings.append(
                    LeakFinding(file_label, child, "python_executable", item)
                )
            elif (
                key == "hostname"
                and isinstance(item, str)
                and item != PYPERF_HOST_PLACEHOLDER
            ):
                findings.append(LeakFinding(file_label, child, "hostname", item))
            else:
                _scan_value(item, child, file_label, findings)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _scan_value(item, f"{json_path}[{idx}]", file_label, findings)
    elif isinstance(value, str):
        categories: list[str] = []
        if _WIN_DRIVE_RE.match(value):
            categories.append("windows_drive_path")
        if _HOME_ROOT_RE.match(value):
            categories.append("root_home_path")
        if _USER_PROFILE_SEG_RE.search(value):
            categories.append("user_profile_segment")
        if categories:
            findings.append(
                LeakFinding(file_label, json_path, "+".join(categories), value)
            )


def _expand_json_paths(paths: Sequence[str | Path]) -> list[Path]:
    collected: list[Path] = []
    for raw_path in paths:
        p = Path(raw_path)
        if not p.exists():
            raise FileNotFoundError(f"Path does not exist: {p}")
        if p.is_dir():
            collected.extend(sorted(p.rglob("*.json")))
        elif p.is_file():
            collected.append(p)
        else:
            raise OSError(f"Unsupported path type: {p}")
    return collected


def find_leaks(paths: Sequence[str | Path]) -> list[LeakFinding]:
    """Recursively scan JSON files under ``paths`` for machine-identity leaks.

    Raises:
        FileNotFoundError: If any supplied path does not exist.
        OSError: If a file cannot be read.
        ValueError: If a JSON file cannot be parsed.
    """
    findings: list[LeakFinding] = []
    for json_file in _expand_json_paths(paths):
        try:
            text = json_file.read_text(encoding="utf-8")
        except OSError as exc:
            raise OSError(f"Failed to read {json_file}: {exc}") from exc
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {json_file}: {exc}") from exc
        _scan_value(payload, "", json_file.as_posix(), findings)
    return findings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmarks.compare.redact",
        description="Detect machine-specific identity leaks in benchmark JSON artifacts.",
    )
    parser.add_argument(
        "--check",
        nargs="+",
        required=True,
        metavar="PATH",
        help="Files or directories to scan recursively for identity leaks.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m benchmarks.compare.redact --check``."""
    args = _build_parser().parse_args(argv)
    try:
        findings = find_leaks(args.check)
    except (FileNotFoundError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if findings:
        for finding in findings:
            print(
                f"LEAK [{finding.category}] {finding.file} :: "
                f"{finding.json_path} = {finding.value!r}"
            )
        print(f"Found {len(findings)} identity leak(s).")
        return 1

    print(f"No identity leaks found in {len(args.check)} path(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = [
    "PYPERF_HOST_PLACEHOLDER",
    "PYPERF_INTERPRETER_PLACEHOLDER",
    "LeakFinding",
    "find_leaks",
    "main",
    "normalize_env_path",
    "redact_pyperf_file",
    "redact_pyperf_payload",
    "redact_results_file",
    "redact_run_metadata",
]
