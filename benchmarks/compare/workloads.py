"""Workload contracts and input loaders for comparative benchmarks.

This module defines the canonical contract for each benchmark workload,
including claim status (``"claim"`` vs. ``"exploratory"``), target columns,
parameters, expected output shape, library support matrix, and honest
unsupported reasons.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from benchmarks.compare.datasets import (
    DEFAULT_FIXTURES_DIR,
    DEFAULT_SEED,
    FIXTURE_ROW_COUNTS,
    KEYWORD_LIST,
    generate_dataset,
    generate_grouped_outliers,
    generate_keyword_extraction_long,
    load_fixture,
)

ALL_LIBRARIES: tuple[str, ...] = (
    "bynat",
    "pandas",
    "pandas_loop",
    "pandas_single_pass",
    "polars",
    "skrub",
    "feature-engine",
    "ydata-profiling",
    "great-expectations",
    "missingno",
)

ClaimStatus = Literal["claim", "exploratory"]
OutputKind = Literal[
    "dataframe",
    "profile_summary",
    "validation_summary",
    "missing_summary",
]


@dataclass(frozen=True)
class WorkloadContract:
    """Canonical specification for a single benchmark workload."""

    name: str
    claim_status: ClaimStatus
    description: str
    target_columns: tuple[str, ...]
    parameters: dict[str, Any]
    output_kind: OutputKind
    output_description: str
    supported_libraries: tuple[str, ...]
    unsupported_reasons: dict[str, str]
    notes: str


WORKLOAD_CONTRACTS: dict[str, WorkloadContract] = {
    "grouped_outliers": WorkloadContract(
        name="grouped_outliers",
        claim_status="claim",
        description=(
            "Cascading hierarchical IQR outlier nulling across "
            "['country', 'title', 'company'] with min_samples=5 and "
            "fallback_global=False."
        ),
        target_columns=("salary", "bonus"),
        parameters={
            "hierarchy_cols": ["country", "title", "company"],
            "min_samples": 5,
            "fallback_global": False,
            "iqr_multiplier": 1.5,
        },
        output_kind="dataframe",
        output_description=(
            "DataFrame with identical shape and columns; values outside "
            "[Q1 - 1.5*IQR, Q3 + 1.5*IQR] at the deepest valid hierarchy level "
            "are replaced with NaN."
        ),
        supported_libraries=("bynat", "pandas", "pandas_loop", "polars"),
        unsupported_reasons={
            "pandas_single_pass": (
                "Attribution reference adapter implemented for keyword_extraction only."
            ),
            "skrub": (
                "No cascading hierarchical grouped IQR outlier nulling primitive."
            ),
            "feature-engine": (
                "OutlierTrimmer/Winsorizer operate globally or via fit/transform "
                "without cascading hierarchical group fallback."
            ),
            "ydata-profiling": (
                "Profiling library only; does not perform grouped outlier nulling."
            ),
            "great-expectations": (
                "Validation library only; does not transform or null outliers."
            ),
            "missingno": (
                "Missing-data visualization library only; no outlier handling."
            ),
        },
        notes=(
            "Primary performance claim workload per benchmarks/CLAIMS.md. "
            "Non-global fallback leaves rows unmatched if no hierarchy level "
            "meets min_samples=5."
        ),
    ),
    "grouped_mode_imputation": WorkloadContract(
        name="grouped_mode_imputation",
        claim_status="exploratory",
        description=(
            "Cascading hierarchical mode imputation across "
            "['region', 'department', 'team'] with min_samples=5, "
            "fallback_global=True, and tie_breaker='sorted'."
        ),
        target_columns=("role_level", "work_mode"),
        parameters={
            "hierarchy_cols": ["region", "department", "team"],
            "min_samples": 5,
            "fallback_global": True,
            "tie_breaker": "sorted",
        },
        output_kind="dataframe",
        output_description=(
            "DataFrame with identical shape, columns, and dtypes "
            "(preserving object and unordered category dtypes); missing values "
            "filled using the deepest valid hierarchy mode with sorted tie-break."
        ),
        supported_libraries=("bynat", "pandas", "polars"),
        unsupported_reasons={
            "pandas_loop": (
                "Attribution reference adapter implemented for grouped_outliers only."
            ),
            "pandas_single_pass": (
                "Attribution reference adapter implemented for keyword_extraction only."
            ),
            "skrub": (
                "No cascading hierarchical grouped mode imputation primitive."
            ),
            "feature-engine": (
                "CategoricalImputer operates globally or per fixed group without "
                "cascading hierarchical fallback and sorted tie-breaking."
            ),
            "ydata-profiling": (
                "Profiling library only; does not perform imputation."
            ),
            "great-expectations": (
                "Validation library only; does not impute missing values."
            ),
            "missingno": (
                "Missing-data visualization library only; no imputation."
            ),
        },
        notes=(
            "Exploratory workload only (MUST NOT be treated as a primary claim "
            "per benchmarks/CLAIMS.md)."
        ),
    ),
    "keyword_extraction": WorkloadContract(
        name="keyword_extraction",
        claim_status="claim",
        description=(
            "Case-insensitive keyword extraction from 'title' and 'body' into "
            "'skill' with earliest KEYWORD_LIST priority and removal of matched "
            "tokens from source text columns."
        ),
        target_columns=("title", "body"),
        parameters={
            "output_col": "skill",
            "keywords": list(KEYWORD_LIST),
            "remove_extracted": True,
        },
        output_kind="dataframe",
        output_description=(
            "DataFrame with cleaned 'title' and 'body' columns (matched tokens "
            "removed, whitespace collapsed and stripped) plus title-cased "
            "'skill' column."
        ),
        supported_libraries=("bynat", "pandas", "pandas_single_pass", "polars"),
        unsupported_reasons={
            "pandas_loop": (
                "Attribution reference adapter implemented for grouped_outliers only."
            ),
            "skrub": (
                "No deterministic keyword extraction with source-column token "
                "removal and ordered priority matching."
            ),
            "feature-engine": (
                "No multi-column keyword extraction and token-removal primitive."
            ),
            "ydata-profiling": (
                "Profiling library only; does not extract keywords from text."
            ),
            "great-expectations": (
                "Validation library only; does not extract or remove keywords."
            ),
            "missingno": (
                "Missing-data visualization library only; no text processing."
            ),
        },
        notes=(
            "Claim workload applies at >=100k rows with remove_extracted=True "
            "and NATIVE_AVAILABLE=True per benchmarks/CLAIMS.md. Polars uses "
            "Rust regex without look-around assertions, so its \\b word "
            "boundaries diverge from (?<!\\w)...(?!\\w) on punctuation-bounded "
            "tokens such as 'c++' and '.net'."
        ),
    ),
    "profiling": WorkloadContract(
        name="profiling",
        claim_status="exploratory",
        description=(
            "Eager mixed-dtype dataset and per-column profiling across numeric, "
            "string, ordered category, boolean, and datetime columns."
        ),
        target_columns=(
            "id",
            "amount",
            "score",
            "country",
            "tier",
            "is_active",
            "created_at",
        ),
        parameters={},
        output_kind="profile_summary",
        output_description=(
            "Canonical nested dict with dataset-level counts (row_count, "
            "column_count, missing_count, duplicate_rows) and per-column "
            "summaries (kind, count, missing_count, missing_proportion, "
            "distinct_count, numeric_stats)."
        ),
        supported_libraries=("bynat", "pandas", "polars", "ydata-profiling"),
        unsupported_reasons={
            "pandas_loop": (
                "Attribution reference adapter implemented for grouped_outliers only."
            ),
            "pandas_single_pass": (
                "Attribution reference adapter implemented for keyword_extraction only."
            ),
            "skrub": (
                "TableReport is a lazy constructor that defers computation and "
                "is not comparable to eager profiling."
            ),
            "feature-engine": (
                "Feature engineering library only; does not provide eager "
                "mixed-dtype dataset profiling."
            ),
            "great-expectations": (
                "Validation library only; does not produce a full dataset "
                "profiling summary."
            ),
            "missingno": (
                "Missing-data visualization library only; does not compute "
                "general column statistics."
            ),
        },
        notes="Exploratory workload per benchmarks/CLAIMS.md.",
    ),
    "six_rule_validation": WorkloadContract(
        name="six_rule_validation",
        claim_status="exploratory",
        description=(
            "Six-rule tabular validation covering uniqueness, numeric ranges, "
            "not-null check, allowed categorical values, and regex full-match."
        ),
        target_columns=("record_id", "age", "salary", "status", "code"),
        parameters={
            "rules": [
                {
                    "key": "unique:record_id",
                    "kind": "unique",
                    "column": "record_id",
                },
                {
                    "key": "range:age",
                    "kind": "numeric_range",
                    "column": "age",
                    "minimum": 18.0,
                    "maximum": 79.0,
                    "inclusive_minimum": True,
                    "inclusive_maximum": True,
                },
                {
                    "key": "not_null:age",
                    "kind": "not_null",
                    "column": "age",
                },
                {
                    "key": "range:salary",
                    "kind": "numeric_range",
                    "column": "salary",
                    "minimum": 0.0,
                    "maximum": None,
                    "inclusive_minimum": False,
                    "inclusive_maximum": True,
                },
                {
                    "key": "allowed:status",
                    "kind": "allowed_values",
                    "column": "status",
                    "allowed": ["active", "pending", "closed", "suspended"],
                },
                {
                    "key": "matches:code",
                    "kind": "matches",
                    "column": "code",
                    "pattern": r"^[A-Z]{2}-\d{3}$",
                },
            ]
        },
        output_kind="validation_summary",
        output_description=(
            "Canonical dict with overall 'passed' boolean and per-rule dicts "
            "containing 'passed', 'failed_count', and sorted 'failed_positions'."
        ),
        supported_libraries=("bynat", "pandas", "polars", "great-expectations"),
        unsupported_reasons={
            "pandas_loop": (
                "Attribution reference adapter implemented for grouped_outliers only."
            ),
            "pandas_single_pass": (
                "Attribution reference adapter implemented for keyword_extraction only."
            ),
            "skrub": (
                "Data preparation library only; does not provide rule-based "
                "row-level validation reports."
            ),
            "feature-engine": (
                "Feature engineering library only; does not execute multi-rule "
                "validation suites with violation indices."
            ),
            "ydata-profiling": (
                "Profiling library only; does not execute declarative validation "
                "rule suites."
            ),
            "missingno": (
                "Missing-data visualization library only; no validation rules."
            ),
        },
        notes=(
            "Exploratory workload per benchmarks/CLAIMS.md. Uniqueness uses "
            "keep='first' semantics; range, allowed-values, and regex rules "
            "ignore missing values."
        ),
    ),
    "missing_value_report": WorkloadContract(
        name="missing_value_report",
        claim_status="exploratory",
        description=(
            "Structured per-column missingness summary reporting null count, "
            "non-null count, and null rate."
        ),
        target_columns=(
            "row_id",
            "metric_low_na",
            "metric_mid_na",
            "metric_high_na",
            "label_sparse",
            "event_date",
        ),
        parameters={},
        output_kind="missing_summary",
        output_description=(
            "DataFrame indexed by column name ('column') with columns "
            "['null_count', 'non_null_count', 'null_rate'] using dtypes "
            "[int64, int64, float64]."
        ),
        supported_libraries=("bynat", "pandas", "polars"),
        unsupported_reasons={
            "pandas_loop": (
                "Attribution reference adapter implemented for grouped_outliers only."
            ),
            "pandas_single_pass": (
                "Attribution reference adapter implemented for keyword_extraction only."
            ),
            "missingno": (
                "Visualization-only library producing matplotlib figures rather "
                "than a structured missingness table."
            ),
            "skrub": (
                "No standalone structured missingness summary table API."
            ),
            "feature-engine": (
                "Feature engineering library only; no structured missingness "
                "report table."
            ),
            "ydata-profiling": (
                "Produces heavy HTML/full-profile reports rather than a compact "
                "missingness table comparable to this workload."
            ),
            "great-expectations": (
                "Validation library only; does not emit a per-column "
                "missingness summary table."
            ),
        },
        notes="Exploratory workload per benchmarks/CLAIMS.md.",
    ),
    "grouped_outliers_200": WorkloadContract(
        name="grouped_outliers_200",
        claim_status="exploratory",
        description=(
            "Cardinality sensitivity probe for cascading hierarchical IQR "
            "outlier nulling across ['country', 'title', 'company'] with "
            "200 distinct 'company' groups instead of 2,000 (min_samples=5, "
            "fallback_global=False)."
        ),
        target_columns=("salary", "bonus"),
        parameters={
            "hierarchy_cols": ["country", "title", "company"],
            "min_samples": 5,
            "fallback_global": False,
            "iqr_multiplier": 1.5,
            "company_cardinality": 200,
        },
        output_kind="dataframe",
        output_description=(
            "DataFrame with identical shape and columns; values outside "
            "[Q1 - 1.5*IQR, Q3 + 1.5*IQR] at the deepest valid hierarchy level "
            "are replaced with NaN."
        ),
        supported_libraries=("bynat", "pandas", "pandas_loop", "polars"),
        unsupported_reasons={
            "pandas_single_pass": (
                "Attribution reference adapter implemented for keyword_extraction only."
            ),
            "skrub": (
                "No cascading hierarchical grouped IQR outlier nulling primitive."
            ),
            "feature-engine": (
                "OutlierTrimmer/Winsorizer operate globally or via fit/transform "
                "without cascading hierarchical group fallback."
            ),
            "ydata-profiling": (
                "Profiling library only; does not perform grouped outlier nulling."
            ),
            "great-expectations": (
                "Validation library only; does not transform or null outliers."
            ),
            "missingno": (
                "Missing-data visualization library only; no outlier handling."
            ),
        },
        notes=(
            "Non-claim dataset-cardinality sensitivity probe (200 distinct "
            "'company' groups instead of 2,000). Not an official performance claim."
        ),
    ),
    "keyword_extraction_long": WorkloadContract(
        name="keyword_extraction_long",
        claim_status="exploratory",
        description=(
            "Exploratory long-corpus sensitivity probe for case-insensitive "
            "keyword extraction with removal using 20-40 words per cell "
            "(same 15 keywords and 5,000 distinct text pool)."
        ),
        target_columns=("title", "body"),
        parameters={
            "output_col": "skill",
            "keywords": list(KEYWORD_LIST),
            "remove_extracted": True,
        },
        output_kind="dataframe",
        output_description=(
            "DataFrame with cleaned 'title' and 'body' columns (matched tokens "
            "removed, whitespace collapsed and stripped) plus title-cased "
            "'skill' column."
        ),
        supported_libraries=("bynat", "pandas", "pandas_single_pass"),
        unsupported_reasons={
            "pandas_loop": (
                "Attribution reference adapter implemented for grouped_outliers only."
            ),
            "polars": (
                "Excluded from keyword extraction due to Rust regex look-around "
                "incompatibility with (?<!\\w)...(?!\\w)."
            ),
            "skrub": (
                "No deterministic keyword extraction with source-column token "
                "removal and ordered priority matching."
            ),
            "feature-engine": (
                "No multi-column keyword extraction and token-removal primitive."
            ),
            "ydata-profiling": (
                "Profiling library only; does not extract keywords from text."
            ),
            "great-expectations": (
                "Validation library only; does not extract or remove keywords."
            ),
            "missingno": (
                "Missing-data visualization library only; no text processing."
            ),
        },
        notes=(
            "Non-claim long-corpus sensitivity probe (20-40 words per cell). "
            "Exploratory only and never an official performance claim."
        ),
    ),
}


def get_workload_contract(workload: str) -> WorkloadContract:
    """Return the canonical contract for a benchmark workload name.

    Raises:
        KeyError: If ``workload`` is not a registered workload name.
    """
    if workload not in WORKLOAD_CONTRACTS:
        known = ", ".join(sorted(WORKLOAD_CONTRACTS))
        raise KeyError(f"Unknown workload {workload!r}. Expected one of: {known}.")
    return WORKLOAD_CONTRACTS[workload]


def load_workload_input(
    workload: str,
    rows: int = 10_000,
    *,
    use_fixture: bool = True,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> tuple[pd.DataFrame, str]:
    """Load the input DataFrame and fingerprint hash for a workload.

    Prefers the pre-generated fixture when ``use_fixture=True``,
    ``seed == DEFAULT_SEED``, and the fixture file exists on disk. Otherwise
    falls back to :func:`benchmarks.compare.datasets.generate_dataset`.
    """
    get_workload_contract(workload)
    if workload == "grouped_outliers_200":
        return generate_grouped_outliers(
            rows=rows, seed=seed, company_cardinality=200
        )
    if workload == "keyword_extraction_long":
        return generate_keyword_extraction_long(rows=rows, seed=seed)
    if use_fixture and seed == DEFAULT_SEED and rows in FIXTURE_ROW_COUNTS:
        fixture_path = fixtures_dir / f"{workload}_{rows}.csv.gz"
        if fixture_path.is_file():
            return load_fixture(workload, rows, fixtures_dir=fixtures_dir)
    return generate_dataset(workload, rows=rows, seed=seed)


__all__ = [
    "ALL_LIBRARIES",
    "WORKLOAD_CONTRACTS",
    "ClaimStatus",
    "OutputKind",
    "WorkloadContract",
    "get_workload_contract",
    "load_workload_input",
]
