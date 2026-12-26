"""Deterministic benchmark datasets and fixture utilities for bynat comparisons."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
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
        generate_missing_value_report,
        generate_profiling,
        generate_six_rule_validation,
        hash_dataframe,
        load_fixture,
        write_all_fixtures,
        write_fixture,
    )

__all__ = [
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
    "generate_missing_value_report",
    "generate_profiling",
    "generate_six_rule_validation",
    "hash_dataframe",
    "load_fixture",
    "write_all_fixtures",
    "write_fixture",
]


def __getattr__(name: str) -> Any:
    if name in __all__:
        module = import_module("benchmarks.compare.datasets")
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
