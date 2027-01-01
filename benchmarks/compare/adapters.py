"""Library adapters implementing canonical comparative benchmark workloads.

All optional third-party libraries (``polars``, ``ydata-profiling``,
``great-expectations``) are imported lazily inside adapter execution methods so
this module can always be imported in minimal environments.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import re
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from benchmarks.compare.workloads import (
    WORKLOAD_CONTRACTS,
    get_workload_contract,
)

AdapterStatus = Literal["ok", "unsupported", "missing_dependency"]

_POLARS_KEYWORD_CAVEAT = (
    "Polars Rust regex engine does not support look-around assertions "
    "(?<!\\w)...(?!\\w); uses \\b word boundaries, which diverge on "
    "punctuation-bounded tokens such as 'c++' and '.net'."
)


@dataclass(frozen=True)
class AdapterResult:
    """Structured result returned by :meth:`BenchmarkAdapter.run`."""

    library: str
    workload: str
    status: AdapterStatus
    output: Any = None
    reason: str | None = None
    caveats: tuple[str, ...] = ()


class BenchmarkAdapter:
    """Base class for comparative benchmark library adapters."""

    name: str
    package_name: str | None = None
    dist_name: str | None = None

    def is_available(self) -> bool:
        """Return whether the underlying library package is importable."""
        if self.package_name is None:
            return True
        return importlib.util.find_spec(self.package_name) is not None

    def version(self) -> str | None:
        """Return the installed package version string, or ``None``."""
        dist = self.dist_name or self.package_name or self.name
        try:
            return importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            return None

    def supports(self, workload: str) -> tuple[bool, str | None]:
        """Check whether this adapter supports the given workload contract."""
        contract = get_workload_contract(workload)
        if self.name in contract.supported_libraries:
            return True, None
        reason = contract.unsupported_reasons.get(
            self.name,
            f"Library {self.name!r} does not support workload {workload!r}.",
        )
        return False, reason

    def run(self, workload: str, df: pd.DataFrame) -> AdapterResult:
        """Execute ``workload`` on a copy of ``df`` if supported and available."""
        supported, reason = self.supports(workload)
        if not supported:
            return AdapterResult(
                library=self.name,
                workload=workload,
                status="unsupported",
                reason=reason,
            )
        if not self.is_available():
            return AdapterResult(
                library=self.name,
                workload=workload,
                status="missing_dependency",
                reason=f"Optional dependency {self.package_name!r} is not installed.",
            )
        output, caveats = self._execute(workload, df.copy())
        return AdapterResult(
            library=self.name,
            workload=workload,
            status="ok",
            output=output,
            caveats=caveats,
        )

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        """Execute a supported workload; overridden by concrete adapters."""
        raise NotImplementedError(
            f"Adapter {self.name!r} does not implement workload {workload!r}."
        )


def _normalize_profile_from_bynat(report: Any) -> dict[str, Any]:
    """Normalize a ``bynat.profiling.ProfileReport`` to canonical summary dict."""
    d = report.dataset.to_dict()
    columns: dict[str, Any] = {}
    for col, col_prof in report.columns.items():
        c = col_prof.to_dict()
        kind = str(c["kind"])
        stats = c.get("stats") or {}
        numeric_stats = (
            {
                k: (None if stats.get(k) is None else float(stats[k]))
                for k in ("min", "max", "mean", "std", "median")
            }
            if kind == "numeric"
            else None
        )
        columns[str(col)] = {
            "kind": kind,
            "count": int(c["count"]),
            "missing_count": int(c["missing_count"]),
            "missing_proportion": float(c["missing_proportion"]),
            "distinct_count": int(c["distinct_count"]),
            "numeric_stats": numeric_stats,
        }
    return {
        "dataset": {
            "row_count": int(d["row_count"]),
            "column_count": int(d["column_count"]),
            "missing_count": int(d["missing_count"]),
            "duplicate_rows": int(d["duplicate_rows"]),
        },
        "columns": columns,
    }


def _missing_summary_frame(
    columns: list[str],
    null_counts: list[int],
    row_count: int,
) -> pd.DataFrame:
    """Build the canonical per-column missingness summary DataFrame."""
    non_null_counts = [row_count - nc for nc in null_counts]
    null_rates = [
        float(nc / row_count) if row_count > 0 else 0.0 for nc in null_counts
    ]
    return pd.DataFrame(
        {
            "null_count": pd.Series(null_counts, dtype="int64"),
            "non_null_count": pd.Series(non_null_counts, dtype="int64"),
            "null_rate": pd.Series(null_rates, dtype="float64"),
        },
        index=pd.Index(columns, name="column"),
    )


def _infer_pandas_kind(series: pd.Series[Any]) -> str:
    """Map pandas Series dtype to ``bynat.profiling`` analytical kind strings."""
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "datetime"
    if pd.api.types.is_numeric_dtype(dtype):
        return "numeric"
    return "categorical"


def _validation_rules_spec() -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = WORKLOAD_CONTRACTS["six_rule_validation"].parameters[
        "rules"
    ]
    return rules


def _build_validation_summary(
    rule_positions: dict[str, list[int]],
) -> dict[str, Any]:
    rules_out: dict[str, Any] = {}
    all_passed = True
    for key, positions in rule_positions.items():
        sorted_pos = sorted(int(p) for p in positions)
        passed = len(sorted_pos) == 0
        if not passed:
            all_passed = False
        rules_out[key] = {
            "passed": passed,
            "failed_count": len(sorted_pos),
            "failed_positions": sorted_pos,
        }
    return {"passed": all_passed, "rules": rules_out}


class BynatAdapter(BenchmarkAdapter):
    """Adapter executing benchmark workloads through ``bynat`` public APIs."""

    name = "bynat"
    package_name = "bynat"

    def run_drop_outliers(self, df: pd.DataFrame) -> pd.DataFrame:
        """Execute ``df.bynat.drop_outliers`` with the grouped_outliers contract."""
        import bynat  # noqa: F401

        params = WORKLOAD_CONTRACTS["grouped_outliers"].parameters
        result: pd.DataFrame = df.copy().bynat.drop_outliers(
            *WORKLOAD_CONTRACTS["grouped_outliers"].target_columns,
            hierarchy_cols=list(params["hierarchy_cols"]),
            min_samples=int(params["min_samples"]),
            fallback_global=bool(params["fallback_global"]),
        )
        return result

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        import bynat
        from bynat.validation import (
            AllowedValues,
            Matches,
            NotNull,
            NumericRange,
            Unique,
            validate,
        )

        if workload in ("grouped_outliers", "grouped_outliers_200"):
            params = WORKLOAD_CONTRACTS[workload].parameters
            out = df.bynat.handle_outliers(
                *WORKLOAD_CONTRACTS[workload].target_columns,
                hierarchy_cols=list(params["hierarchy_cols"]),
                min_samples=int(params["min_samples"]),
                fallback_global=bool(params["fallback_global"]),
            )
            return out, ()

        if workload == "grouped_mode_imputation":
            params = WORKLOAD_CONTRACTS[workload].parameters
            out = df.bynat.fill_missing(
                *WORKLOAD_CONTRACTS[workload].target_columns,
                strategy="mode",
                hierarchy_cols=list(params["hierarchy_cols"]),
                min_samples=int(params["min_samples"]),
                fallback_global=bool(params["fallback_global"]),
                tie_breaker=str(params["tie_breaker"]),
            )
            return out, ()

        if workload in ("keyword_extraction", "keyword_extraction_long"):
            params = WORKLOAD_CONTRACTS[workload].parameters
            out = df.bynat.extract_keywords(
                *WORKLOAD_CONTRACTS[workload].target_columns,
                remove_extracted=bool(params["remove_extracted"]),
                **{str(params["output_col"]): list(params["keywords"])},
            )
            return out, ()

        if workload == "profiling":
            report = bynat.profiling.profile(df)
            return _normalize_profile_from_bynat(report), (
                "bynat.profiling.profile() computes full quartiles, outlier counts, "
                "memory, and top-N tables beyond the shared profile_summary subset.",
            )

        if workload == "six_rule_validation":
            rules_spec = _validation_rules_spec()
            rule_keys: list[str] = []
            rules: list[Any] = []
            for spec in rules_spec:
                rule_keys.append(str(spec["key"]))
                kind = spec["kind"]
                col = str(spec["column"])
                if kind == "unique":
                    rules.append(Unique(col))
                elif kind == "numeric_range":
                    rules.append(
                        NumericRange(
                            col,
                            minimum=spec["minimum"],
                            maximum=spec["maximum"],
                            inclusive_minimum=bool(spec["inclusive_minimum"]),
                            inclusive_maximum=bool(spec["inclusive_maximum"]),
                        )
                    )
                elif kind == "not_null":
                    rules.append(NotNull(col))
                elif kind == "allowed_values":
                    rules.append(AllowedValues(col, list(spec["allowed"])))
                elif kind == "matches":
                    rules.append(Matches(col, str(spec["pattern"])))
                else:
                    raise ValueError(f"Unsupported rule kind: {kind!r}")

            val_report = validate(df, rules)
            rules_out: dict[str, Any] = {}
            for key, check in zip(rule_keys, val_report.checks, strict=True):
                positions = sorted(
                    {
                        int(pos)
                        for violation in check.violations
                        for pos in violation.row_positions
                    }
                )
                rules_out[key] = {
                    "passed": bool(check.passed),
                    "failed_count": len(positions),
                    "failed_positions": positions,
                }
            return {"passed": bool(val_report.passed), "rules": rules_out}, (
                "bynat.validation.validate() executes a declarative validation "
                "framework with Violation/CheckResult/ValidationReport construction "
                "vs bare imperative boolean masks in pandas.",
            )

        if workload == "missing_value_report":
            report = df.bynat.profile()
            cols = [str(c) for c in df.columns]
            null_counts = [int(report.columns[c].missing_count) for c in cols]
            return _missing_summary_frame(cols, null_counts, len(df)), (
                "bynat has no standalone missingness-only API; adapter delegates "
                "to full df.bynat.profile() and extracts missing_count (asymmetric "
                "workload vs pandas df.isna().sum()).",
            )

        raise ValueError(f"Unhandled workload {workload!r}")


class PandasAdapter(BenchmarkAdapter):
    """Pure idiomatic pandas implementation of all six benchmark workloads."""

    name = "pandas"
    package_name = "pandas"

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        if workload in ("grouped_outliers", "grouped_outliers_200"):
            return self._grouped_outliers(df, workload), ()
        if workload == "grouped_mode_imputation":
            return self._grouped_mode_imputation(df), ()
        if workload in ("keyword_extraction", "keyword_extraction_long"):
            return self._keyword_extraction(df, workload), ()
        if workload == "profiling":
            return self._profiling(df), ()
        if workload == "six_rule_validation":
            return self._six_rule_validation(df), ()
        if workload == "missing_value_report":
            return self._missing_value_report(df), ()
        raise ValueError(f"Unhandled workload {workload!r}")

    def _grouped_outliers(
        self, df: pd.DataFrame, workload: str = "grouped_outliers"
    ) -> pd.DataFrame:
        contract = WORKLOAD_CONTRACTS[workload]
        hierarchy = list(contract.parameters["hierarchy_cols"])
        min_samples = int(contract.parameters["min_samples"])
        iqr_mult = float(contract.parameters["iqr_multiplier"])

        out = df.copy()
        for col in contract.target_columns:
            processed = pd.Series(False, index=df.index)
            for depth in range(len(hierarchy), 0, -1):
                series = out[col]
                group_cols = hierarchy[:depth]
                grouped = series.groupby(
                    [df[g] for g in group_cols],
                    sort=False,
                    dropna=False,
                    observed=True,
                )
                counts = grouped.transform("count")
                valid = counts >= min_samples
                active = ~processed & valid
                if active.any():
                    q1 = grouped.transform("quantile", 0.25)
                    q3 = grouped.transform("quantile", 0.75)
                    iqr = q3 - q1
                    lower = q1 - iqr_mult * iqr
                    upper = q3 + iqr_mult * iqr
                    is_outlier = active & series.notna() & (
                        (series < lower) | (series > upper)
                    )
                    out.loc[is_outlier, col] = np.nan
                processed = processed | valid
        return out

    @staticmethod
    def _mode_sorted(values: pd.Series[Any]) -> Any:
        non_null = values.dropna()
        if non_null.empty:
            return np.nan
        vc = non_null.value_counts()
        max_count = int(vc.max())
        candidates = vc[vc == max_count].index.tolist()
        if len(candidates) == 1:
            return candidates[0]
        if isinstance(values.dtype, pd.CategoricalDtype):
            cat_order = {cat: idx for idx, cat in enumerate(values.dtype.categories)}
            return min(candidates, key=lambda x: cat_order[x])
        return sorted(candidates, key=lambda x: str(x))[0]

    def _grouped_mode_imputation(self, df: pd.DataFrame) -> pd.DataFrame:
        contract = WORKLOAD_CONTRACTS["grouped_mode_imputation"]
        hierarchy = list(contract.parameters["hierarchy_cols"])
        min_samples = int(contract.parameters["min_samples"])
        fallback_global = bool(contract.parameters["fallback_global"])

        out = df.copy()
        for col in contract.target_columns:
            orig_dtype = out[col].dtype
            series = df[col]
            valid_mask = series.notna()
            filled = series.copy()

            for depth in range(len(hierarchy), 0, -1):
                still_missing = filled.isna()
                if not still_missing.any():
                    break
                group_cols = hierarchy[:depth]
                counts = series.groupby(
                    [df[g] for g in group_cols],
                    sort=False,
                    dropna=False,
                    observed=True,
                ).transform("count")
                valid = still_missing & (counts >= min_samples)
                if not valid.any():
                    continue
                non_null_df = df.loc[valid_mask, [*group_cols, col]]
                vc = (
                    non_null_df.groupby(
                        group_cols,
                        sort=False,
                        dropna=False,
                        observed=True,
                    )[col]
                    .value_counts(sort=False)
                    .rename("__count")
                    .reset_index()
                )
                vc_sorted = vc.sort_values(
                    by=[*group_cols, "__count", col],
                    ascending=[True] * len(group_cols) + [False, True],
                    kind="mergesort",
                )
                modes = vc_sorted.drop_duplicates(subset=group_cols, keep="first")
                if len(group_cols) == 1:
                    mode_map = modes.set_index(group_cols[0])[col]
                    lookup: Any = df[group_cols[0]].map(mode_map)
                else:
                    mode_map = modes.set_index(group_cols)[col]
                    keys = pd.MultiIndex.from_frame(df[group_cols])
                    lookup = pd.Series(
                        mode_map.reindex(keys).to_numpy(),
                        index=df.index,
                    )
                if isinstance(orig_dtype, pd.CategoricalDtype):
                    lookup = pd.Categorical(
                        lookup,
                        categories=orig_dtype.categories,
                        ordered=orig_dtype.ordered,
                    )
                filled.loc[valid] = (
                    lookup.loc[valid].to_numpy()
                    if isinstance(lookup, pd.Series)
                    else lookup[valid.to_numpy()]
                )

            if fallback_global and filled.isna().any():
                global_mode = self._mode_sorted(series)
                if pd.notna(global_mode):
                    filled = filled.fillna(global_mode)

            if isinstance(orig_dtype, pd.CategoricalDtype):
                out[col] = pd.Categorical(
                    filled,
                    categories=orig_dtype.categories,
                    ordered=orig_dtype.ordered,
                )
            else:
                out[col] = filled.astype(orig_dtype)
        return out

    def _keyword_extraction(
        self, df: pd.DataFrame, workload: str = "keyword_extraction"
    ) -> pd.DataFrame:
        contract = WORKLOAD_CONTRACTS[workload]
        cols = list(contract.target_columns)
        output_col = str(contract.parameters["output_col"])
        keywords = list(contract.parameters["keywords"])
        remove_extracted = bool(contract.parameters["remove_extracted"])

        out = df.copy()
        combined = df[cols].fillna("").astype(str).agg(" ".join, axis=1)
        extracted = pd.Series(index=out.index, dtype=str)
        # Iterate reversed so earliest keyword in KEYWORD_LIST wins.
        for kw in reversed(keywords):
            pat = rf"(?i)(?<!\w){re.escape(kw)}(?!\w)"
            mask = combined.str.contains(pat, na=False, regex=True)
            extracted.loc[mask] = kw.title()

        if remove_extracted:
            remove_pat = (
                rf"(?i)(?<!\w)({'|'.join(re.escape(kw) for kw in keywords)})(?!\w)"
            )
            for col in cols:
                non_null = out[col].notna()
                cleaned = (
                    out.loc[non_null, col]
                    .astype(str)
                    .str.replace(remove_pat, "", regex=True)
                    .str.replace(r"\s+", " ", regex=True)
                    .str.strip()
                )
                out.loc[non_null, col] = cleaned

        out[output_col] = extracted
        return out

    def _profiling(self, df: pd.DataFrame) -> dict[str, Any]:
        row_count = int(len(df))
        column_count = int(len(df.columns))
        missing_count = int(df.isna().sum().sum())
        duplicate_rows = int(df.duplicated(keep="first").sum())

        columns_out: dict[str, Any] = {}
        for col in df.columns:
            s = df[col]
            miss = int(s.isna().sum())
            cnt = row_count - miss
            miss_prop = float(miss / row_count) if row_count > 0 else 0.0
            distinct = int(s.nunique(dropna=True))
            kind = _infer_pandas_kind(s)

            numeric_stats: dict[str, float | None] | None = None
            if kind == "numeric":
                non_null = s.dropna()
                if len(non_null) == 0:
                    numeric_stats = {
                        k: None for k in ("min", "max", "mean", "std", "median")
                    }
                else:
                    std_val = (
                        float(non_null.std(ddof=1)) if len(non_null) >= 2 else None
                    )
                    numeric_stats = {
                        "min": float(non_null.min()),
                        "max": float(non_null.max()),
                        "mean": float(non_null.mean()),
                        "std": std_val,
                        "median": float(non_null.median()),
                    }

            columns_out[str(col)] = {
                "kind": kind,
                "count": cnt,
                "missing_count": miss,
                "missing_proportion": miss_prop,
                "distinct_count": distinct,
                "numeric_stats": numeric_stats,
            }

        return {
            "dataset": {
                "row_count": row_count,
                "column_count": column_count,
                "missing_count": missing_count,
                "duplicate_rows": duplicate_rows,
            },
            "columns": columns_out,
        }

    def _six_rule_validation(self, df: pd.DataFrame) -> dict[str, Any]:
        rule_positions: dict[str, list[int]] = {}
        for spec in _validation_rules_spec():
            key = str(spec["key"])
            kind = spec["kind"]
            col = str(spec["column"])
            s = df[col]
            if kind == "unique":
                mask = s.duplicated(keep="first")
            elif kind == "numeric_range":
                mask = pd.Series(False, index=df.index)
                non_null = s.notna()
                minimum = spec["minimum"]
                maximum = spec["maximum"]
                if minimum is not None:
                    if spec["inclusive_minimum"]:
                        mask |= non_null & (s < minimum)
                    else:
                        mask |= non_null & (s <= minimum)
                if maximum is not None:
                    if spec["inclusive_maximum"]:
                        mask |= non_null & (s > maximum)
                    else:
                        mask |= non_null & (s >= maximum)
            elif kind == "not_null":
                mask = s.isna()
            elif kind == "allowed_values":
                mask = s.notna() & ~s.isin(list(spec["allowed"]))
            elif kind == "matches":
                matched = s.dropna().astype(str).str.fullmatch(str(spec["pattern"]))
                mask = pd.Series(False, index=df.index)
                mask.loc[matched.index] = ~matched.to_numpy(dtype=bool)
            else:
                raise ValueError(f"Unsupported rule kind: {kind!r}")
            rule_positions[key] = np.flatnonzero(mask.to_numpy()).tolist()
        return _build_validation_summary(rule_positions)

    def _missing_value_report(self, df: pd.DataFrame) -> pd.DataFrame:
        cols = [str(c) for c in df.columns]
        null_counts = [int(df[c].isna().sum()) for c in cols]
        return _missing_summary_frame(cols, null_counts, len(df))


class PolarsAdapter(BenchmarkAdapter):
    """Native Polars adapter with lazy import and documented regex caveat."""

    name = "polars"
    package_name = "polars"

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        import polars as pl  # type: ignore[import-not-found]

        pdf = pl.from_pandas(df)

        if workload in ("grouped_outliers", "grouped_outliers_200"):
            return self._grouped_outliers(pl, pdf, df, workload), ()
        if workload == "grouped_mode_imputation":
            return self._grouped_mode_imputation(pl, pdf, df), ()
        if workload == "keyword_extraction":
            return self._keyword_extraction(pl, pdf, df), (_POLARS_KEYWORD_CAVEAT,)
        if workload == "profiling":
            return self._profiling(pl, pdf), ()
        if workload == "six_rule_validation":
            return self._six_rule_validation(pl, pdf), ()
        if workload == "missing_value_report":
            return self._missing_value_report(pdf), ()
        raise ValueError(f"Unhandled workload {workload!r}")

    def _grouped_outliers(
        self,
        pl: Any,
        pdf: Any,
        orig_df: pd.DataFrame,
        workload: str = "grouped_outliers",
    ) -> pd.DataFrame:
        contract = WORKLOAD_CONTRACTS[workload]
        hierarchy = list(contract.parameters["hierarchy_cols"])
        min_samples = int(contract.parameters["min_samples"])
        iqr_mult = float(contract.parameters["iqr_multiplier"])

        result = pdf
        for col in contract.target_columns:
            result = result.with_columns(pl.lit(False).alias("__processed"))
            for depth in range(len(hierarchy), 0, -1):
                group_cols = hierarchy[:depth]
                cnt = pl.col(col).count().over(group_cols)
                valid = cnt >= min_samples
                q1 = pl.col(col).quantile(0.25, interpolation="linear").over(group_cols)
                q3 = pl.col(col).quantile(0.75, interpolation="linear").over(group_cols)
                iqr = q3 - q1
                is_outlier = (
                    (~pl.col("__processed"))
                    & valid
                    & pl.col(col).is_not_null()
                    & (
                        (pl.col(col) < (q1 - iqr_mult * iqr))
                        | (pl.col(col) > (q3 + iqr_mult * iqr))
                    )
                )
                result = result.with_columns(
                    pl.when(is_outlier).then(None).otherwise(pl.col(col)).alias(col),
                    (pl.col("__processed") | valid).alias("__processed"),
                )
            result = result.drop("__processed")

        out_df: pd.DataFrame = result.to_pandas()
        out_df.index = orig_df.index
        for col in orig_df.columns:
            if orig_df[col].dtype == object and out_df[col].dtype != object:
                out_df[col] = out_df[col].astype(object)
        return out_df

    def _grouped_mode_imputation(
        self, pl: Any, pdf: Any, orig_df: pd.DataFrame
    ) -> pd.DataFrame:
        contract = WORKLOAD_CONTRACTS["grouped_mode_imputation"]
        hierarchy = list(contract.parameters["hierarchy_cols"])
        min_samples = int(contract.parameters["min_samples"])
        fallback_global = bool(contract.parameters["fallback_global"])

        result = pdf.with_row_index("__row_idx")
        for col in contract.target_columns:
            orig_dtype = orig_df[col].dtype
            cat_order: dict[str, int] | None = (
                {str(cat): idx for idx, cat in enumerate(orig_dtype.categories)}
                if isinstance(orig_dtype, pd.CategoricalDtype)
                else None
            )
            filled = pl.col(col).cast(pl.Utf8)
            work = result.with_columns(filled.alias("__filled"))
            for depth in range(len(hierarchy), 0, -1):
                group_cols = hierarchy[:depth]
                counts = (
                    work.filter(pl.col(col).is_not_null())
                    .group_by([*group_cols, pl.col(col).cast(pl.Utf8).alias("__val")])
                    .agg(pl.len().alias("__freq"))
                )
                group_totals = (
                    work.filter(pl.col(col).is_not_null())
                    .group_by(group_cols)
                    .agg(pl.len().alias("__grp_n"))
                )
                ranked = counts.join(group_totals, on=group_cols, how="inner").filter(
                    pl.col("__grp_n") >= min_samples
                )
                if cat_order is not None:
                    ranked = ranked.with_columns(
                        pl.col("__val")
                        .replace_strict(cat_order, return_dtype=pl.Int64)
                        .alias("__tie_key")
                    )
                else:
                    ranked = ranked.with_columns(pl.col("__val").alias("__tie_key"))
                modes = (
                    ranked.sort(["__freq", "__tie_key"], descending=[True, False])
                    .group_by(group_cols)
                    .agg(pl.col("__val").first().alias("__mode"))
                )
                work = (
                    work.join(modes, on=group_cols, how="left")
                    .with_columns(
                        pl.when(pl.col("__filled").is_null() & pl.col("__mode").is_not_null())
                        .then(pl.col("__mode"))
                        .otherwise(pl.col("__filled"))
                        .alias("__filled")
                    )
                    .drop("__mode")
                )

            if fallback_global:
                g_mode_df = (
                    work.filter(pl.col(col).is_not_null())
                    .group_by(pl.col(col).cast(pl.Utf8).alias("__val"))
                    .agg(pl.len().alias("__freq"))
                )
                if cat_order is not None:
                    g_mode_df = g_mode_df.with_columns(
                        pl.col("__val")
                        .replace_strict(cat_order, return_dtype=pl.Int64)
                        .alias("__tie_key")
                    )
                else:
                    g_mode_df = g_mode_df.with_columns(pl.col("__val").alias("__tie_key"))
                g_mode_df = g_mode_df.sort(
                    ["__freq", "__tie_key"], descending=[True, False]
                )
                if g_mode_df.height > 0:
                    g_mode = g_mode_df["__val"][0]
                    work = work.with_columns(
                        pl.col("__filled").fill_null(g_mode).alias("__filled")
                    )
            result = work.sort("__row_idx").with_columns(
                pl.col("__filled").alias(col)
            ).drop("__filled")

        out_df: pd.DataFrame = result.drop("__row_idx").to_pandas()
        out_df.index = orig_df.index
        for col in orig_df.columns:
            orig_dtype = orig_df[col].dtype
            if isinstance(orig_dtype, pd.CategoricalDtype):
                out_df[col] = pd.Categorical(
                    out_df[col],
                    categories=orig_dtype.categories,
                    ordered=orig_dtype.ordered,
                )
            elif out_df[col].dtype != orig_dtype:
                out_df[col] = out_df[col].astype(orig_dtype)
        return out_df

    def _keyword_extraction(
        self, pl: Any, pdf: Any, orig_df: pd.DataFrame
    ) -> pd.DataFrame:
        contract = WORKLOAD_CONTRACTS["keyword_extraction"]
        cols = list(contract.target_columns)
        output_col = str(contract.parameters["output_col"])
        keywords = list(contract.parameters["keywords"])
        remove_extracted = bool(contract.parameters["remove_extracted"])

        # Polars Rust regex engine lacks look-around assertions; use \b boundaries.
        combined = pl.concat_str(
            [pl.col(c).fill_null("").cast(pl.Utf8) for c in cols],
            separator=" ",
        )
        skill_expr = pl.lit(None, dtype=pl.Utf8)
        for kw in reversed(keywords):
            pattern = rf"(?i)\b{re.escape(kw)}\b"
            skill_expr = (
                pl.when(combined.str.contains(pattern))
                .then(pl.lit(kw.title()))
                .otherwise(skill_expr)
            )

        exprs: list[Any] = [skill_expr.alias(output_col)]
        if remove_extracted:
            remove_pattern = "(?i)" + "|".join(
                rf"\b{re.escape(kw)}\b" for kw in keywords
            )
            for col in cols:
                cleaned = (
                    pl.col(col)
                    .cast(pl.Utf8)
                    .str.replace_all(remove_pattern, "")
                    .str.replace_all(r"\s+", " ")
                    .str.strip_chars()
                )
                exprs.append(
                    pl.when(pl.col(col).is_null())
                    .then(None)
                    .otherwise(cleaned)
                    .alias(col)
                )

        out_df: pd.DataFrame = pdf.with_columns(exprs).to_pandas()
        out_df.index = orig_df.index
        for col in orig_df.columns:
            if orig_df[col].dtype == object and out_df[col].dtype != object:
                out_df[col] = out_df[col].astype(object)
        return out_df

    def _profiling(self, pl: Any, pdf: Any) -> dict[str, Any]:
        row_count = int(pdf.height)
        column_count = int(pdf.width)
        missing_count = int(sum(int(pdf[c].null_count()) for c in pdf.columns))
        duplicate_rows = int(pdf.is_duplicated().sum() - pdf.filter(pdf.is_duplicated()).n_unique())

        columns_out: dict[str, Any] = {}
        for col in pdf.columns:
            s = pdf[col]
            miss = int(s.null_count())
            cnt = row_count - miss
            miss_prop = float(miss / row_count) if row_count > 0 else 0.0
            distinct = int(s.drop_nulls().n_unique())
            dtype = s.dtype
            if dtype == pl.Boolean:
                kind = "boolean"
            elif dtype.is_temporal():
                kind = "datetime"
            elif dtype.is_numeric():
                kind = "numeric"
            else:
                kind = "categorical"

            numeric_stats: dict[str, float | None] | None = None
            if kind == "numeric":
                non_null = s.drop_nulls()
                if non_null.len() == 0:
                    numeric_stats = {
                        k: None for k in ("min", "max", "mean", "std", "median")
                    }
                else:
                    std_raw = non_null.std(ddof=1)
                    numeric_stats = {
                        "min": float(non_null.min()),
                        "max": float(non_null.max()),
                        "mean": float(non_null.mean()),
                        "std": None if std_raw is None else float(std_raw),
                        "median": float(non_null.median()),
                    }
            columns_out[str(col)] = {
                "kind": kind,
                "count": cnt,
                "missing_count": miss,
                "missing_proportion": miss_prop,
                "distinct_count": distinct,
                "numeric_stats": numeric_stats,
            }
        return {
            "dataset": {
                "row_count": row_count,
                "column_count": column_count,
                "missing_count": missing_count,
                "duplicate_rows": duplicate_rows,
            },
            "columns": columns_out,
        }

    def _six_rule_validation(self, pl: Any, pdf: Any) -> dict[str, Any]:
        rule_positions: dict[str, list[int]] = {}
        indexed = pdf.with_row_index("__row_idx")
        for spec in _validation_rules_spec():
            key = str(spec["key"])
            kind = spec["kind"]
            col = str(spec["column"])
            if kind == "unique":
                # keep='first' semantics: subsequent occurrences are flagged.
                dup_idx = (
                    indexed.filter(pl.col(col).is_first_distinct().not_())["__row_idx"]
                    .to_list()
                )
                rule_positions[key] = [int(i) for i in dup_idx]
            elif kind == "numeric_range":
                cond = pl.lit(False)
                minimum = spec["minimum"]
                maximum = spec["maximum"]
                if minimum is not None:
                    cond = cond | (
                        (pl.col(col) < minimum)
                        if spec["inclusive_minimum"]
                        else (pl.col(col) <= minimum)
                    )
                if maximum is not None:
                    cond = cond | (
                        (pl.col(col) > maximum)
                        if spec["inclusive_maximum"]
                        else (pl.col(col) >= maximum)
                    )
                bad = (
                    indexed.filter(pl.col(col).is_not_null() & cond)["__row_idx"]
                    .to_list()
                )
                rule_positions[key] = [int(i) for i in bad]
            elif kind == "not_null":
                bad = indexed.filter(pl.col(col).is_null())["__row_idx"].to_list()
                rule_positions[key] = [int(i) for i in bad]
            elif kind == "allowed_values":
                bad = (
                    indexed.filter(
                        pl.col(col).is_not_null()
                        & pl.col(col).cast(pl.Utf8).is_in(list(spec["allowed"])).not_()
                    )["__row_idx"]
                    .to_list()
                )
                rule_positions[key] = [int(i) for i in bad]
            elif kind == "matches":
                bad = (
                    indexed.filter(
                        pl.col(col).is_not_null()
                        & pl.col(col)
                        .cast(pl.Utf8)
                        .str.contains(str(spec["pattern"]))
                        .not_()
                    )["__row_idx"]
                    .to_list()
                )
                rule_positions[key] = [int(i) for i in bad]
            else:
                raise ValueError(f"Unsupported rule kind: {kind!r}")
        return _build_validation_summary(rule_positions)

    def _missing_value_report(self, pdf: Any) -> pd.DataFrame:
        cols = [str(c) for c in pdf.columns]
        null_counts = [int(pdf[c].null_count()) for c in cols]
        return _missing_summary_frame(cols, null_counts, int(pdf.height))


class SkrubAdapter(BenchmarkAdapter):
    """Adapter for ``skrub`` (all Phase 3 workloads unsupported)."""

    name = "skrub"
    package_name = "skrub"


class FeatureEngineAdapter(BenchmarkAdapter):
    """Adapter for ``feature-engine`` (all Phase 3 workloads unsupported)."""

    name = "feature-engine"
    package_name = "feature_engine"
    dist_name = "feature-engine"


class YDataProfilingAdapter(BenchmarkAdapter):
    """Optional adapter for ``ydata-profiling`` (supports ``profiling`` only)."""

    name = "ydata-profiling"
    package_name = "ydata_profiling"
    dist_name = "ydata-profiling"

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        if workload != "profiling":
            raise ValueError(f"Unhandled workload {workload!r}")
        from ydata_profiling import ProfileReport  # type: ignore[import-not-found]

        report = ProfileReport(df, minimal=True, progress_bar=False)
        desc = report.get_description()
        table = desc.table
        variables = desc.variables
        columns_out: dict[str, Any] = {}
        for col in df.columns:
            var = variables.get(col, {})
            n_missing = int(var.get("n_missing", 0))
            cnt = int(var.get("count", len(df) - n_missing))
            kind = _infer_pandas_kind(df[col])
            numeric_stats: dict[str, float | None] | None = None
            if kind == "numeric":
                numeric_stats = {
                    k: (None if var.get(k) is None else float(var[k]))
                    for k in ("min", "max", "mean", "std")
                }
                median_val = var.get("50%")
                numeric_stats["median"] = (
                    None if median_val is None else float(median_val)
                )
            columns_out[str(col)] = {
                "kind": kind,
                "count": cnt,
                "missing_count": n_missing,
                "missing_proportion": float(var.get("p_missing", 0.0)),
                "distinct_count": int(var.get("n_distinct", 0)),
                "numeric_stats": numeric_stats,
            }
        summary = {
            "dataset": {
                "row_count": int(table.get("n", len(df))),
                "column_count": int(table.get("n_var", len(df.columns))),
                "missing_count": int(table.get("n_cells_missing", 0)),
                "duplicate_rows": int(table.get("n_duplicates", 0)),
            },
            "columns": columns_out,
        }
        return summary, ()


class GreatExpectationsAdapter(BenchmarkAdapter):
    """Optional adapter for ``great-expectations`` (supports validation only)."""

    name = "great-expectations"
    package_name = "great_expectations"
    dist_name = "great-expectations"

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        if workload != "six_rule_validation":
            raise ValueError(f"Unhandled workload {workload!r}")
        import great_expectations as gx  # type: ignore[import-not-found]

        context = gx.get_context(mode="ephemeral")
        data_source = context.data_sources.add_pandas(name="bynat_bench")
        data_asset = data_source.add_dataframe_asset(name="input_df")
        batch = data_asset.add_batch_definition_whole_dataframe("whole").get_batch(
            batch_parameters={"dataframe": df}
        )
        suite = context.suites.add(gx.ExpectationSuite(name="six_rule_suite"))
        rules_spec = _validation_rules_spec()
        for spec in rules_spec:
            kind = spec["kind"]
            col = str(spec["column"])
            if kind == "unique":
                suite.add_expectation(gx.expectations.ExpectColumnValuesToBeUnique(column=col))
            elif kind == "numeric_range":
                suite.add_expectation(
                    gx.expectations.ExpectColumnValuesToBeBetween(
                        column=col,
                        min_value=spec["minimum"],
                        max_value=spec["maximum"],
                        strict_min=not bool(spec["inclusive_minimum"]),
                        strict_max=not bool(spec["inclusive_maximum"]),
                    )
                )
            elif kind == "not_null":
                suite.add_expectation(
                    gx.expectations.ExpectColumnValuesToNotBeNull(column=col)
                )
            elif kind == "allowed_values":
                suite.add_expectation(
                    gx.expectations.ExpectColumnValuesToBeInSet(
                        column=col,
                        value_set=list(spec["allowed"]),
                    )
                )
            elif kind == "matches":
                suite.add_expectation(
                    gx.expectations.ExpectColumnValuesToMatchRegex(
                        column=col,
                        regex=str(spec["pattern"]),
                    )
                )
        res = batch.validate(suite, result_format={"result_format": "COMPLETE"})
        rules_out: dict[str, Any] = {}
        for spec, exp_res in zip(rules_spec, res.results, strict=True):
            key = str(spec["key"])
            unexpected = exp_res.result.get("unexpected_index_list") or []
            positions = sorted(int(i) for i in unexpected)
            rules_out[key] = {
                "passed": bool(exp_res.success),
                "failed_count": len(positions),
                "failed_positions": positions,
            }
        return {"passed": bool(res.success), "rules": rules_out}, ()


class PandasLoopAdapter(BenchmarkAdapter):
    """Explicit per-group loop pandas reference for grouped-outlier attribution."""

    name = "pandas_loop"
    package_name = "pandas"

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        if workload not in ("grouped_outliers", "grouped_outliers_200"):
            raise ValueError(f"Unhandled workload {workload!r}")
        contract = WORKLOAD_CONTRACTS[workload]
        hierarchy = list(contract.parameters["hierarchy_cols"])
        min_samples = int(contract.parameters["min_samples"])
        iqr_mult = float(contract.parameters["iqr_multiplier"])

        out = df.copy()
        for col in contract.target_columns:
            processed = pd.Series(False, index=df.index)
            for depth in range(len(hierarchy), 0, -1):
                group_cols = hierarchy[:depth]
                series = out[col]
                grouped = series.groupby(
                    [df[g] for g in group_cols],
                    sort=False,
                    dropna=False,
                    observed=True,
                )
                for _, group_series in grouped:
                    if int(group_series.count()) < min_samples:
                        continue
                    idx = group_series.index
                    unprocessed = ~processed.loc[idx]
                    if bool(unprocessed.any()):
                        q1 = float(group_series.quantile(0.25))
                        q3 = float(group_series.quantile(0.75))
                        iqr = q3 - q1
                        lower = q1 - iqr_mult * iqr
                        upper = q3 + iqr_mult * iqr
                        is_outlier = (
                            unprocessed
                            & group_series.notna()
                            & ((group_series < lower) | (group_series > upper))
                        )
                        if bool(is_outlier.any()):
                            out.loc[idx[is_outlier], col] = np.nan
                    processed.loc[idx] = True
        return out, ()


class PandasSinglePassAdapter(BenchmarkAdapter):
    """Single-pass union-regex pandas reference for keyword-extraction attribution."""

    name = "pandas_single_pass"
    package_name = "pandas"

    def _execute(
        self, workload: str, df: pd.DataFrame
    ) -> tuple[Any, tuple[str, ...]]:
        if workload not in ("keyword_extraction", "keyword_extraction_long"):
            raise ValueError(f"Unhandled workload {workload!r}")
        contract = WORKLOAD_CONTRACTS[workload]
        cols = list(contract.target_columns)
        output_col = str(contract.parameters["output_col"])
        keywords = list(contract.parameters["keywords"])
        remove_extracted = bool(contract.parameters["remove_extracted"])

        out = df.copy()
        combined = df[cols].fillna("").astype(str).agg(" ".join, axis=1)
        union_pat = rf"(?i)(?<!\w)({'|'.join(re.escape(kw) for kw in keywords)})(?!\w)"
        kw_rank = {kw.lower(): idx for idx, kw in enumerate(keywords)}
        kw_titles = [kw.title() for kw in keywords]

        matches_series = combined.str.findall(union_pat)
        extracted_vals = [
            kw_titles[min(kw_rank[m.lower()] for m in matches)] if matches else None
            for matches in matches_series.tolist()
        ]
        extracted = pd.Series(extracted_vals, index=out.index, dtype=str)

        if remove_extracted:
            remove_pat = union_pat
            for col in cols:
                non_null = out[col].notna()
                cleaned = (
                    out.loc[non_null, col]
                    .astype(str)
                    .str.replace(remove_pat, "", regex=True)
                    .str.replace(r"\s+", " ", regex=True)
                    .str.strip()
                )
                out.loc[non_null, col] = cleaned

        out[output_col] = extracted
        return out, ()


class MissingnoAdapter(BenchmarkAdapter):
    """Adapter for ``missingno`` (visualization-only; no tabular summary API)."""

    name = "missingno"
    package_name = "missingno"


ADAPTERS: dict[str, BenchmarkAdapter] = {
    "bynat": BynatAdapter(),
    "pandas": PandasAdapter(),
    "pandas_loop": PandasLoopAdapter(),
    "pandas_single_pass": PandasSinglePassAdapter(),
    "polars": PolarsAdapter(),
    "skrub": SkrubAdapter(),
    "feature-engine": FeatureEngineAdapter(),
    "ydata-profiling": YDataProfilingAdapter(),
    "great-expectations": GreatExpectationsAdapter(),
    "missingno": MissingnoAdapter(),
}


def get_adapter(name: str) -> BenchmarkAdapter:
    """Return the registered benchmark adapter for ``name``.

    Raises:
        KeyError: If ``name`` is not a registered library adapter.
    """
    if name not in ADAPTERS:
        known = ", ".join(sorted(ADAPTERS))
        raise KeyError(f"Unknown adapter {name!r}. Expected one of: {known}.")
    return ADAPTERS[name]


__all__ = [
    "ADAPTERS",
    "AdapterResult",
    "AdapterStatus",
    "BenchmarkAdapter",
    "BynatAdapter",
    "FeatureEngineAdapter",
    "GreatExpectationsAdapter",
    "MissingnoAdapter",
    "PandasAdapter",
    "PandasLoopAdapter",
    "PandasSinglePassAdapter",
    "PolarsAdapter",
    "SkrubAdapter",
    "YDataProfilingAdapter",
    "get_adapter",
]
