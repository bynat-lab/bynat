"""Deterministic benchmark datasets and fixture utilities for bynat comparisons."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from benchmarks.compare.adapters import (
        ADAPTERS,
        AdapterResult,
        BenchmarkAdapter,
        get_adapter,
    )
    from benchmarks.compare.check_equivalence import (
        EquivalenceCheckResult,
        EquivalenceStatus,
        check_workload_equivalence,
        compare_outputs,
        run_equivalence_suite,
    )
    from benchmarks.compare.datasets import (
        DEFAULT_FIXTURES_DIR,
        DEFAULT_SEED,
        FIXTURE_FORMAT_VERSION,
        FIXTURE_NA_REP,
        FIXTURE_ROW_COUNTS,
        HASH_FORMAT_VERSION,
        KEYWORD_DISTINCT_TEXTS,
        KEYWORD_FILLER_WORDS,
        KEYWORD_LIST,
        KEYWORD_MAX_WORDS,
        KEYWORD_MIN_WORDS,
        SUPPORTED_ROW_COUNTS,
        WORKLOAD_GENERATORS,
        WORKLOAD_SPECS,
        ColumnSpec,
        WorkloadSpec,
        build_reproducibility_fingerprint,
        compare_fingerprints,
        generate_dataset,
        generate_grouped_mode_imputation,
        generate_grouped_outliers,
        generate_keyword_extraction,
        generate_keyword_extraction_long,
        generate_missing_value_report,
        generate_profiling,
        generate_six_rule_validation,
        hash_dataframe,
        load_fixture,
        write_all_fixtures,
        write_fixture,
    )
    from benchmarks.compare.guard import (
        BASELINE_SCHEMA_VERSION,
        DEFAULT_BASELINE_PATH,
        DEFAULT_REGRESSION_THRESHOLD,
        MAX_BASELINE_RELEASE_AGE,
        check_baseline_age,
        compare_against_baseline,
        format_markdown_report,
        refresh_baseline,
    )
    from benchmarks.compare.record import (
        DEFAULT_RESULTS_DIR,
        RESULT_SCHEMA_VERSION,
        BenchmarkCell,
        collect_machine_metadata,
        collect_run_metadata,
        collect_software_metadata,
        compute_harness_source_hash,
        compute_timing_summary,
        record_benchmarks,
    )
    from benchmarks.compare.redact import (
        PYPERF_HOST_PLACEHOLDER,
        PYPERF_INTERPRETER_PLACEHOLDER,
        LeakFinding,
        find_leaks,
        normalize_env_path,
        redact_pyperf_file,
        redact_pyperf_payload,
        redact_results_file,
        redact_run_metadata,
    )
    from benchmarks.compare.workloads import (
        ALL_LIBRARIES,
        WORKLOAD_CONTRACTS,
        WorkloadContract,
        get_workload_contract,
        load_workload_input,
    )

_DATASET_EXPORTS = (
    "DEFAULT_FIXTURES_DIR",
    "DEFAULT_SEED",
    "FIXTURE_FORMAT_VERSION",
    "FIXTURE_NA_REP",
    "FIXTURE_ROW_COUNTS",
    "HASH_FORMAT_VERSION",
    "KEYWORD_DISTINCT_TEXTS",
    "KEYWORD_FILLER_WORDS",
    "KEYWORD_LIST",
    "KEYWORD_MAX_WORDS",
    "KEYWORD_MIN_WORDS",
    "SUPPORTED_ROW_COUNTS",
    "WORKLOAD_GENERATORS",
    "WORKLOAD_SPECS",
    "ColumnSpec",
    "WorkloadSpec",
    "build_reproducibility_fingerprint",
    "compare_fingerprints",
    "generate_dataset",
    "generate_grouped_mode_imputation",
    "generate_grouped_outliers",
    "generate_keyword_extraction",
    "generate_keyword_extraction_long",
    "generate_missing_value_report",
    "generate_profiling",
    "generate_six_rule_validation",
    "hash_dataframe",
    "load_fixture",
    "write_all_fixtures",
    "write_fixture",
)

_WORKLOAD_EXPORTS = (
    "ALL_LIBRARIES",
    "WORKLOAD_CONTRACTS",
    "WorkloadContract",
    "get_workload_contract",
    "load_workload_input",
)

_ADAPTER_EXPORTS = (
    "ADAPTERS",
    "AdapterResult",
    "BenchmarkAdapter",
    "get_adapter",
)

_EQUIVALENCE_EXPORTS = (
    "EquivalenceCheckResult",
    "EquivalenceStatus",
    "check_workload_equivalence",
    "compare_outputs",
    "run_equivalence_suite",
)

_RECORD_EXPORTS = (
    "BenchmarkCell",
    "DEFAULT_RESULTS_DIR",
    "RESULT_SCHEMA_VERSION",
    "collect_machine_metadata",
    "collect_run_metadata",
    "collect_software_metadata",
    "compute_harness_source_hash",
    "compute_timing_summary",
    "record_benchmarks",
)

_GUARD_EXPORTS = (
    "BASELINE_SCHEMA_VERSION",
    "DEFAULT_BASELINE_PATH",
    "DEFAULT_REGRESSION_THRESHOLD",
    "MAX_BASELINE_RELEASE_AGE",
    "check_baseline_age",
    "compare_against_baseline",
    "format_markdown_report",
    "refresh_baseline",
)

_REDACT_EXPORTS = (
    "PYPERF_HOST_PLACEHOLDER",
    "PYPERF_INTERPRETER_PLACEHOLDER",
    "LeakFinding",
    "find_leaks",
    "normalize_env_path",
    "redact_pyperf_file",
    "redact_pyperf_payload",
    "redact_results_file",
    "redact_run_metadata",
)

_EXPORT_MODULES = {
    **dict.fromkeys(_DATASET_EXPORTS, "benchmarks.compare.datasets"),
    **dict.fromkeys(_WORKLOAD_EXPORTS, "benchmarks.compare.workloads"),
    **dict.fromkeys(_ADAPTER_EXPORTS, "benchmarks.compare.adapters"),
    **dict.fromkeys(_EQUIVALENCE_EXPORTS, "benchmarks.compare.check_equivalence"),
    **dict.fromkeys(_GUARD_EXPORTS, "benchmarks.compare.guard"),
    **dict.fromkeys(_RECORD_EXPORTS, "benchmarks.compare.record"),
    **dict.fromkeys(_REDACT_EXPORTS, "benchmarks.compare.redact"),
}

__all__ = [
    "ADAPTERS",
    "ALL_LIBRARIES",
    "BASELINE_SCHEMA_VERSION",
    "DEFAULT_BASELINE_PATH",
    "DEFAULT_FIXTURES_DIR",
    "DEFAULT_REGRESSION_THRESHOLD",
    "DEFAULT_RESULTS_DIR",
    "DEFAULT_SEED",
    "FIXTURE_FORMAT_VERSION",
    "FIXTURE_NA_REP",
    "FIXTURE_ROW_COUNTS",
    "HASH_FORMAT_VERSION",
    "KEYWORD_DISTINCT_TEXTS",
    "KEYWORD_FILLER_WORDS",
    "KEYWORD_LIST",
    "KEYWORD_MAX_WORDS",
    "KEYWORD_MIN_WORDS",
    "MAX_BASELINE_RELEASE_AGE",
    "PYPERF_HOST_PLACEHOLDER",
    "PYPERF_INTERPRETER_PLACEHOLDER",
    "RESULT_SCHEMA_VERSION",
    "SUPPORTED_ROW_COUNTS",
    "WORKLOAD_CONTRACTS",
    "WORKLOAD_GENERATORS",
    "WORKLOAD_SPECS",
    "AdapterResult",
    "BenchmarkAdapter",
    "BenchmarkCell",
    "ColumnSpec",
    "EquivalenceCheckResult",
    "EquivalenceStatus",
    "LeakFinding",
    "WorkloadContract",
    "WorkloadSpec",
    "build_reproducibility_fingerprint",
    "check_baseline_age",
    "check_workload_equivalence",
    "collect_machine_metadata",
    "collect_run_metadata",
    "collect_software_metadata",
    "compare_against_baseline",
    "compare_fingerprints",
    "compare_outputs",
    "compute_timing_summary",
    "find_leaks",
    "format_markdown_report",
    "generate_dataset",
    "generate_grouped_mode_imputation",
    "generate_grouped_outliers",
    "generate_keyword_extraction",
    "generate_keyword_extraction_long",
    "generate_missing_value_report",
    "generate_profiling",
    "generate_six_rule_validation",
    "get_adapter",
    "get_workload_contract",
    "hash_dataframe",
    "load_fixture",
    "load_workload_input",
    "normalize_env_path",
    "record_benchmarks",
    "redact_pyperf_file",
    "redact_pyperf_payload",
    "redact_results_file",
    "redact_run_metadata",
    "refresh_baseline",
    "run_equivalence_suite",
    "write_all_fixtures",
    "write_fixture",
]


def __getattr__(name: str) -> Any:
    module_name = _EXPORT_MODULES.get(name)
    if module_name is not None:
        module = import_module(module_name)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
