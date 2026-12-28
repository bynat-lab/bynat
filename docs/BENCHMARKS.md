# bynat Benchmarks

Benchmark evidence for `bynat` (`0.7.0`). Every number on this page comes from committed Phase 4 `pyperf` JSON artifacts. They were generated with Phase 3 output-equivalence gating (a cell is only timed if its output matches `bynat`'s) and fail-closed native checks (`--require-native` stops the run if the native extension isn't loaded).

For the claim definitions, thresholds, and what would falsify them, see [`benchmarks/CLAIMS.md`](../benchmarks/CLAIMS.md). For the harness design, schemas, and hashing internals, see [`benchmarks/compare/README.md`](../benchmarks/compare/README.md).

---

## 1. Overview and Claim Summary

| Claim / Workload | Scope | Threshold | Verified Ratio (`competitor / bynat`) | Verdict |
|---|---|---|---:|---|
| **Claim 2 — `keyword_extraction`** (`extract_keywords(..., remove_extracted=True)`) | `100,000` and `500,000` rows vs. `pandas_single_pass` (`NATIVE_AVAILABLE=True`) | `>= 1.5x`, non-overlapping IQRs, `Eq = OK` | **`12.89x`** (`100k`), **`12.15x`** (`500k`) *(`claim2_attribution/`)* | **`ESTABLISHED`** |
| **Claim 1A — `grouped_outliers`** (`handle_outliers(..., hierarchy_cols=...)`) | `10,000`, `100,000`, and `500,000` rows vs. idiomatic `pandas 3.1.2` (`NATIVE_AVAILABLE=True`) | `>= 1.5x`, non-overlapping IQRs, `Eq = OK` | `1.35x` (`10k`), `1.12x` (`100k`), `1.12x` (`500k`) *(`claim1_attribution_v2/results.json`, `n=25`)* | **`NOT_ESTABLISHED`** |
| **Sub-workload 1B — `grouped_mode_imputation`** | Exploratory only (not a claim) | N/A | `1.74x` (`10k`), `3.15x` (`100k`) vs. `pandas` | **`exploratory`** |

- **Claim 2** is measured against the stronger reference: `pandas_single_pass`, a single union regex that passes the equivalence check. The ratios are `12.89x` at `100k` and `12.15x` at `500k`. Against multi-pass `pandas` they are `17.43x` and `17.15x`. The claim applies to the harness corpus (`3–8` word cells, `15` keywords, `5,000` distinct texts). It does **not** apply at `10,000` rows or when `remove_extracted=False`. It needs `NATIVE_AVAILABLE=True`, and it leaves out `Polars`, because Rust's `regex` rejects look-around patterns.
- **Claim 1A** is faster than idiomatic `pandas 3.1.2` at all three sizes, with non-overlapping IQRs. But every ratio is below the `>= 1.5x` threshold (`1.12x`–`1.35x` in `claim1_attribution_v2/results.json`). Against `polars (pd rt)` the ratios are `2.32x`–`4.32x`, but those include the `pandas <-> Polars` round-trip conversion, so they don't measure pure native Polars execution.
- `grouped_mode_imputation`, `profiling`, `six_rule_validation`, and `missing_value_report` are exploratory workloads. They are not performance claims.

---

## 2. Benchmark Environment and Software Versions

All Phase 4 native timings were recorded on a single Windows 11 machine. It is not a dedicated high-performance server or an isolated Linux host.

### Host and Runtime

| Field | Value |
|---|---|
| CPU | Redacted (Windows 11 x86_64 host) |
| RAM | Redacted |
| OS | `Windows 11` (`AMD64`) |
| Power plan | `Balanced` (not High-Performance / not isolated server) |
| `POLARS_MAX_THREADS` | `null` (unset) |
| `OMP_NUM_THREADS` | `null` (unset) |

### Software Versions (Native Isolated Environment)

| Package / Tool | Version |
|---|---|
| Python | `3.14.5` |
| `bynat` | `0.7.0` |
| `numpy` | `2.5.5` |
| `pandas` | `3.1.2` |
| `polars` | `2.2.0` |
| `pyarrow` | `27.0.0` (installed in isolated native venv for `pandas <-> Polars` conversion) |
| `pyperf` | `2.11.0` |
| `psutil` | `7.2.2` |
| C++ toolchain | `MinGW Makefiles`, `g++ 11.2.0`, `scikit-build-core 1.2.1` |

### Native Extension Build

The native runs used a non-editable wheel built with:

- `BYNAT_REQUIRE_NATIVE=1`
- `CMAKE_GENERATOR="MinGW Makefiles"`

Runtime checks confirmed `NATIVE_AVAILABLE=True` and `NATIVE_LOAD_STATUS="loaded"`. They also confirmed that `_native_ext.cp314-win_amd64.pyd` was loaded from the isolated venv's `site-packages`.

### Separate CI Environment Note

The Phase 2.1 `macos-15` GitHub Actions runner-capacity limit seen on commit `e13b817` is still unresolved, waiting on runner availability. Cross-OS fixture determinism was verified separately on commit `4c49325` across `ubuntu-latest`, `macos-15`, and `windows-latest` (see [`benchmarks/compare/README.md`](../benchmarks/compare/README.md)).

---

## 3. Datasets, Determinism, and Fixture Verification

All inputs come from [`benchmarks/compare/datasets.py`](../benchmarks/compare/datasets.py):

- **Seed:** `DEFAULT_SEED = 42` (`numpy.random.default_rng(seed)`).
- **Generator row counts (`SUPPORTED_ROW_COUNTS`):** `10,000`, `100,000`, `500,000`, `1,000,000`.
- **Committed fixtures (`FIXTURE_ROW_COUNTS`):** 12 compressed fixtures (`10,000` and `100,000` rows across 6 workloads) under `benchmarks/compare/fixtures/`. They are compressed deterministically with `mtime=0` and LF endings, and each comes with an explicit `schema.json` and `manifest.json`.
- **Portable IEEE-754 RNG:** Normal and lognormal values use pure IEEE-754 elementwise NumPy helpers (`_portable_log`, `_portable_exp`, `_portable_normal`, `_portable_lognormal`). This keeps the generated `float64` values bit-for-bit identical on Linux, macOS, and Windows.
- **Canonical SHA-256 hashing (`hash_dataframe`):** Computes one digest that stays the same across processes and platforms. It uses `hashlib.sha256` and `struct` with the format header `BYNAT_DF_HASH_V1`, and it turns `-0.0` into `+0.0` and every `NaN` payload into one canonical quiet `NaN`.
- **Dtype pinning:** Text columns that aren't categorical are explicitly `object`, and timestamps are `datetime64[ns]`, on both `pandas` 2.x and 3.x. Loading uses `Series.astype("float64")` to avoid 1-ULP `xstrtod` drift.

The `500,000`-row claim runs are generated from the same seed (`--rows 500000`). They are not loaded from committed fixtures.

---

## 4. Workloads and Library Support Matrix

Each comparison has one class, so workloads that can't be compared fairly are never ranked next to ones that can:

- `valid_comparison`: Same workload contract and same output (`Eq = OK`).
- `valid_with_caveats`: Output matches on the shared summary fields, but one library computes extra structure, uses a different execution abstraction, or includes round-trip conversion overhead.
- `not_comparable`: The libraries do materially different amounts of work, because no equivalent standalone API exists.
- `unsupported`: The library doesn't implement the workload contract.
- `missing_dependency`: An optional library isn't installed in the benchmark environment. This is not a failure or a measured result.

| Workload | `bynat` | `pandas` | `polars` (pd rt) | `ydata-profiling` | `great-expectations` | `skrub` | `feature-engine` | `missingno` |
|---|---|---|---|---|---|---|---|---|
| `grouped_outliers` *(claim)* | reference | `valid_comparison` | `valid_with_caveats` *(pd↔Polars rt)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `grouped_mode_imputation` *(exploratory)* | reference | `valid_comparison` | `valid_with_caveats` *(pd↔Polars rt)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `keyword_extraction` *(claim at >=100k)* | reference | `valid_comparison` | `skipped_equivalence_failed` *(`\b` regex)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `profiling` *(exploratory)* | reference | `valid_with_caveats` *(richer `bynat` profile)* | `valid_with_caveats` *(richer profile + rt)* | `missing_dependency` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `six_rule_validation` *(exploratory)* | reference | `valid_with_caveats` *(report objects vs. masks)* | `valid_with_caveats` *(masks + rt)* | `unsupported` | `missing_dependency` | `unsupported` | `unsupported` | `unsupported` |
| `missing_value_report` *(exploratory)* | reference | `not_comparable` *(full `profile()` vs. `isna().sum()`)* | `not_comparable` *(full `profile()` + rt)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |

Notes on the libraries that don't take part:

- `ydata-profiling` and `great-expectations` are optional dependencies. They show as `missing_dependency` because they weren't installed in the benchmark venv. That is not a benchmark failure.
- `skrub` (for example, its lazy `TableReport` constructor and row-scanning `Cleaner`), `feature-engine` (no matching hierarchical, validation, or extraction contracts here), and `missingno` (visualization only) are marked `unsupported` for these exact workload contracts.

---

## 5. Output Equivalence Gating and Native Extension Verification

Phase 3 output equivalence (`benchmarks/compare/check_equivalence.py`) gates the Phase 4 timing:

- Every `(workload, rows, library)` cell is checked against `bynat` before any timing starts.
- Only cells with `equivalence_status == "passed"` are timed.
- Cells that failed, are unsupported, or are missing a dependency are never timed. They are recorded with an explicit `timing_status`: `skipped_equivalence_failed`, `skipped_unsupported`, or `skipped_missing_dependency`.
- DataFrame comparisons check the exact shape, column names and order, index, dtype (including `CategoricalDtype` categories and `ordered`), and exact missing-value masks. Floats are compared with `np.isclose(rtol=1e-9, atol=1e-12)`, and `datetime64[ns]` values are compared as `int64` nanosecond views.
- `--require-native` makes the check fail-closed: recording stops if `NATIVE_AVAILABLE` is `False` or the extension fails to load.

### Verified Runtime Native Kernel Dispatch

Dispatch tracing confirmed that the C++20 native kernels ran inside the timed paths:

| Workload | Native Kernel(s) Dispatched | Observed Calls |
|---|---|---|
| `grouped_outliers` | `native_grouped_iqr_outliers` | 6 calls at `10k`; 4 calls at `500k` |
| `grouped_mode_imputation` | `native_hierarchical_modes` | 2 calls at `10k` |
| `keyword_extraction` | `native_first_literal_matches`, `native_remove_literal_keywords` | 1 + 2 calls at `10k` and `500k` |
| `profiling` | `native_numeric_stats` | 3 calls at `10k` |
| `six_rule_validation` | `native_numeric_range_scan` | 2 calls at `10k` |
| `missing_value_report` | `native_numeric_stats` | 4 calls at `10k` (confirms full `profile()` execution) |

---

## 6. Measurement Methodology

Benchmarks run through [`benchmarks/compare/record.py`](../benchmarks/compare/record.py) using `pyperf.Runner`:

- **CPU pinning:** `--affinity 0` (measurement is pinned to a single logical core).
- **Replicates:**
  - `10,000` and `100,000` rows: `--processes 5 --values 5 --warmups 2 --loops 1` (`n = 25` timed values per cell).
  - `500,000` rows: `--processes 3 --values 3 --warmups 1 --loops 1` (`n = 9` timed values per cell).
  - The `claim1_attribution_v2` run is the exception: it used the `n = 25` setup at all three sizes, including `500,000` rows.
- **Summary statistics:** Median (`p50`), `p25`, `p75`, `IQR` (`p75 - p25`), and `min`, in milliseconds.
- **Ratio definition:** `ratio = competitor_median / bynat_median`. Above `1.0x`, `bynat` is faster. Below `1.0x`, the competitor is faster.
- **Non-overlapping IQR criterion:** `bynat_p75 < competitor_p25`.
- **Artifacts:** Each run writes a schema-versioned `results.json` (`RESULT_SCHEMA_VERSION = 1`) and raw per-cell `.pyperf.json` files under `raw/`.

---

## 7. Results

Results are grouped by comparability class. Don't combine tables or build overall rankings across different classes.

### (a) Claim Workloads

#### `keyword_extraction` (`extract_keywords(..., remove_extracted=True)`)

**Authoritative attribution runs** (`benchmarks/compare/results/claim2_attribution/results.json` for `10k` and `100k` at `n = 25`; `benchmarks/compare/results/claim2_attribution/rows_500k/results.json` for `500k` at `n = 9`; `NATIVE_AVAILABLE=True`, `harness_source_hash = 7e247e1f1d6310302d3f98ce1796fed864626b0c155f0184a995996242629480`):

| Rows | Claim Scope | Source Artifact | `n` | `bynat` Median `[p25, p75]` (IQR) | `pandas` (multi-pass) Median (Ratio) | `pandas_single_pass` Median `[p25, p75]` (IQR) | Ratio vs. `pandas_single_pass` | Non-Overlapping IQRs |
|---:|---|---|---:|---|---|---|---:|:---:|
| `10,000` | Excluded (`<100k`) | `claim2_attribution/results.json` | 25 | `46.06 ms` `[44.74, 46.36]` (`1.62 ms`) | `486.40 ms` (`10.56x`) | `339.29 ms` `[335.52, 353.46]` (`17.94 ms`) | `7.37x` | Yes |
| **`100,000`** | **Claim 2** | `claim2_attribution/results.json` | 25 | `303.72 ms` `[299.27, 316.14]` (`16.86 ms`) | `5,294.23 ms` (`17.43x`) | `3,915.50 ms` `[3,786.13, 3,968.42]` (`182.29 ms`) | **`12.89x`** | **Yes** (`316.14 < 3,786.13`) |
| **`500,000`** | **Claim 2** | `claim2_attribution/rows_500k/results.json` | 9 | `1,575.41 ms` `[1,565.46, 1,595.80]` (`30.34 ms`) | `27,014.07 ms` (`17.15x`) | `19,140.47 ms` `[19,078.04, 19,435.94]` (`357.90 ms`) | **`12.15x`** | **Yes** (`1,595.80 < 19,078.04`) |

**Exploratory long-corpus probe (`keyword_extraction_long`, `20–40` words per cell, `100,000` rows, not a claim):**

Recorded in `benchmarks/compare/results/claim2_attribution/long_corpus_100k/results.json` (`n = 25`, `hash = 1668a7ed693a...`, `NATIVE_AVAILABLE=True`). **This is not an official claim workload.**

| Implementation | Eq Status | `n` | Median | `p25` | `p75` | IQR | Ratio vs. `bynat` |
|---|---|---:|---:|---:|---:|---:|---:|
| `bynat` | `reference` | 25 | `606.88 ms` | `598.22 ms` | `625.19 ms` | `26.97 ms` | `1.00x` |
| `pandas` (multi-pass) | `passed` | 25 | `8,683.15 ms` | `8,662.29 ms` | `8,705.92 ms` | `43.63 ms` | `14.31x` |
| `pandas_single_pass` | `passed` | 25 | `6,510.75 ms` | `6,444.79 ms` | `6,623.78 ms` | `178.98 ms` | `10.73x` |

*Earlier runs (multi-pass `pandas` only):* `native_claims/results.json` measured `18.96x` at `100k` (`167.62 ms` vs. `3,178.51 ms`, `n = 25`), and `native_claims_500k/results.json` measured `16.46x` at `500k` (`1,603.14 ms` vs. `26,383.77 ms`, `n = 9`). `polars` stays `skipped_equivalence_failed` at every size, because its `\b` regex gives different matches.

#### `grouped_outliers` (`handle_outliers(..., hierarchy_cols=...)`) — Attribution Table

Every Claim 1A verdict uses idiomatic vectorized `pandas` (`groupby.transform`) only. `pandas_loop` (an explicit Python per-group loop that calls `.quantile()` without `.transform()`) is included only to show how much the implementation style matters. **Never** use it in place of idiomatic `pandas`.

**Authoritative attribution v2 run** (`benchmarks/compare/results/claim1_attribution_v2/results.json`, `n = 25`, `processes=5`, `values=5`, `warmups=2`, `loops=1`, `affinity=0`, `NATIVE_AVAILABLE=True`, `harness_source_hash = 7e247e1f1d6310302d3f98ce1796fed864626b0c155f0184a995996242629480`):

| Rows | Input Hash | `bynat` Median `[p25, p75]` (IQR) | `pandas` (idiomatic) Median `[p25, p75]` (IQR) | Ratio vs. `pandas` | `pandas_loop` Median `[p25, p75]` (IQR) | Ratio vs. `pandas_loop` | Eq Status | Non-Overlapping IQRs |
|---:|---|---|---|---:|---|---:|---|:---:|
| `10,000` | `022de492dbe6...` | `13.66 ms` `[13.19, 14.10]` (`0.91 ms`) | `18.46 ms` `[17.44, 19.93]` (`2.48 ms`) | **`1.35x`** | `566.74 ms` `[542.67, 602.59]` (`59.93 ms`) | `41.48x` | `passed` | Yes |
| `100,000` | `aa2c43baf2b5...` | `116.16 ms` `[114.66, 117.66]` (`3.00 ms`) | `129.64 ms` `[127.81, 130.49]` (`2.69 ms`) | **`1.12x`** | `11,941.48 ms` `[11,850.31, 12,251.03]` (`400.72 ms`) | `102.80x` | `passed` | Yes |
| `500,000` | `b42c99681fda...` | `470.89 ms` `[449.70, 487.77]` (`38.06 ms`) | `528.49 ms` `[525.34, 531.33]` (`5.98 ms`) | **`1.12x`** | `18,332.92 ms` `[18,216.75, 18,459.29]` (`242.54 ms`) | `38.93x` | `passed` | Yes |

**Earlier runs (kept for transparency, not overwritten):**

| Rows | Source Artifact | `n` | `bynat` Median `[p25, p75]` (IQR) | `pandas 3.1.2` Median `[p25, p75]` (IQR) | Ratio vs. `pandas` | `polars 2.2.0 (pd rt)` Median `[p25, p75]` (IQR) | Ratio vs. `polars (pd rt)` |
|---:|---|---:|---|---|---:|---|---:|
| `10,000` | `benchmarks/compare/results/claim1_attribution/results.json` | 25 | `14.43 ms` `[14.03, 14.85]` (`0.82 ms`) | `19.06 ms` `[18.51, 20.10]` (`1.59 ms`) | `1.32x` | *(not run)* | — |
| `100,000` | `benchmarks/compare/results/claim1_attribution/results.json` | 25 | `123.90 ms` `[121.94, 131.92]` (`9.98 ms`) | `143.15 ms` `[141.78, 147.02]` (`5.23 ms`) | `1.16x` | *(not run)* | — |
| `500,000` | `benchmarks/compare/results/claim1_attribution/results.json` | 25 | `439.54 ms` `[436.31, 450.62]` (`14.31 ms`) | `543.84 ms` `[537.46, 549.99]` (`12.53 ms`) | `1.24x` | *(not run)* | — |
| `10,000` | `benchmarks/compare/results/native_claims/results.json` | 25 | `12.75 ms` `[12.59, 12.95]` (`0.35 ms`) | `17.12 ms` `[17.03, 17.71]` (`0.68 ms`) | `1.34x` | *(not run)* | — |
| `10,000` | `benchmarks/compare/results/native_polars_10k/results.json` | 25 | `13.51 ms` `[13.16, 13.63]` (`0.47 ms`) | `17.19 ms` `[17.07, 17.48]` (`0.41 ms`) | `1.27x` | `31.37 ms` `[30.69, 33.03]` (`2.34 ms`) | `2.32x` *(includes rt)* |
| `100,000` | `benchmarks/compare/results/native_claims/results.json` | 25 | `110.28 ms` `[105.70, 112.02]` (`6.32 ms`) | `114.93 ms` `[113.50, 123.15]` (`9.65 ms`) | `1.04x` | *(not run)* | — |
| `100,000` | `benchmarks/compare/results/native_polars_100k/results.json` | 25 | `111.02 ms` `[109.33, 118.14]` (`8.81 ms`) | `130.00 ms` `[128.45, 132.10]` (`3.65 ms`) | `1.17x` | `479.24 ms` `[343.61, 546.18]` (`202.57 ms`) | `4.32x` *(includes rt)* |
| `500,000` | `benchmarks/compare/results/native_claims_500k/results.json` | 9 | `472.56 ms` `[461.15, 509.31]` (`48.16 ms`) | `553.12 ms` `[544.41, 576.16]` (`31.75 ms`) | `1.17x` | `1,922.49 ms` `[1,886.70, 1,962.72]` (`76.02 ms`) | `4.07x` *(includes rt)* |

**Cardinality sensitivity probe (`grouped_outliers_200`, `100,000` rows, `200` distinct `company` groups instead of `2,000`, not a claim):**

Recorded in `benchmarks/compare/results/claim1_attribution/sensitivity_200/results.json` (`n = 25`, `hash = 232e8e8c06df...`, `NATIVE_AVAILABLE=True`). **This is not an official claim workload.**

| Implementation | Eq Status | `n` | Median | `p25` | `p75` | IQR | Ratio vs. `bynat` |
|---|---|---:|---:|---:|---:|---:|---:|
| `bynat` | `reference` | 25 | `99.35 ms` | `97.71 ms` | `101.01 ms` | `3.30 ms` | `1.00x` |
| `pandas` (idiomatic) | `passed` | 25 | `118.57 ms` | `115.58 ms` | `121.76 ms` | `6.18 ms` | `1.19x` |
| `pandas_loop` | `passed` | 25 | `12,492.48 ms` | `12,439.95 ms` | `12,567.36 ms` | `127.42 ms` | `125.74x` |

**What the attribution runs tell us:**
- **Implementation choice (supported):** The way the `pandas` reference is written changes the speedup a lot. Idiomatic vectorized `groupby.transform` gives `1.16x`–`1.32x` in the first attribution run and `1.12x`–`1.35x` in v2. An explicit Python per-group loop gives `42.12x`–`100.50x` in the first run and `38.93x`–`102.80x` in v2.
- **Dataset cardinality (weak effect):** Cutting the deepest-level cardinality 10× (from `2,000` to `200` groups at `100,000` rows) moved the idiomatic-`pandas` ratio only from `1.16x` to `1.19x`. That doesn't explain the `2.11x`–`2.72x` gap the December 25 report measured.
- **Hardware and library builds (untested, can't be isolated here):** The December 25 report ran on a different machine (Windows 10, Python `3.14.4`; exact host hardware redacted), and its script details and dataset parameters were `not recorded`. Differences in hardware, thermal state, and build flags can't be separated from this repository's runs. So don't treat the December 25 report as equivalent to the current benchmark harness.

### (b) Exploratory Grouped Imputation (`grouped_mode_imputation`)

This is not a performance claim. `500,000` rows and round-trip-free native Polars execution haven't been measured.

| Rows | Source Artifact | `n` | Input Hash | `bynat` Median (IQR) | `pandas 3.1.2` Median (IQR) | Ratio vs. `pandas` | `polars 2.2.0 (pd rt)` Median (IQR) | Ratio vs. `polars (pd rt)` |
|---:|---|---:|---|---|---|---:|---|---:|
| `10,000` | `native_polars_10k/results.json` | 25 | `90795fb9040b...` | `16.23 ms` (`1.30 ms`) | `28.24 ms` (`0.67 ms`) | `1.74x` | `26.83 ms` (`2.75 ms`) | `1.65x` *(includes rt)* |
| `100,000` | `native_polars_100k/results.json` | 25 | `dca6f00c30b7...` | `225.03 ms` (`20.48 ms`) | `708.42 ms` (`69.69 ms`) | `3.15x` | `401.46 ms` (`32.90 ms`) | `1.78x` *(includes rt)* |

### (c) Caveated and Non-Comparable Exploratory Workloads (`10,000` rows)

Recorded in `native_polars_10k/results.json` (`n = 25`). These workloads are **not** apples-to-apples speed comparisons.

| Workload | Class | `bynat` Median (IQR) | `pandas 3.1.2` Median | Ratio vs. `pandas` | `polars 2.2.0 (pd rt)` Median | Ratio vs. `polars (pd rt)` | Caveat |
|---|---|---|---:|---:|---:|---:|---|
| `profiling` | `valid_with_caveats` | `8.88 ms` (`0.45 ms`) | `5.51 ms` | `0.62x` | `4.09 ms` | `0.46x` | `bynat` computes full quartiles, outliers, memory, and top-N beyond the shared summary fields. |
| `six_rule_validation` | `valid_with_caveats` | `8.83 ms` (`0.43 ms`) | `3.07 ms` | `0.35x` | `3.49 ms` | `0.39x` | `bynat` builds declarative `Violation`, `CheckResult`, and `ValidationReport` objects vs. bare boolean masks. |
| `missing_value_report` | `not_comparable` | `9.23 ms` (`0.51 ms`) | `1.61 ms` | `0.17x` | `2.42 ms` | `0.26x` | `bynat` has no standalone missingness-only API and runs the full `df.bynat.profile()` vs. `df.isna().sum()`. |

---

## 8. Interpretation: What the Results Establish vs. Do Not Establish

### Established

- **Claim 2 (`keyword_extraction` with `remove_extracted=True`)** is **`ESTABLISHED`** at `100,000` rows (`12.89x`) and `500,000` rows (`12.15x`). The reference is the stronger single-pass union-regex `pandas_single_pass` (against multi-pass `pandas` it is `17.43x` and `17.15x`). It holds with `NATIVE_AVAILABLE=True`, `Eq = OK`, and wide non-overlapping IQRs (`316.14 < 3,786.13` at `100k`; `1,595.80 < 19,078.04` at `500k`).

### Not Established or Explicitly Excluded

- **Claim 1A (`grouped_outliers`)** is **`NOT_ESTABLISHED`** against idiomatic `pandas 3.1.2`. `bynat` is faster with non-overlapping IQRs at every size (`1.35x` at `10k`, `1.12x` at `100k`, `1.12x` at `500k` in `claim1_attribution_v2/results.json`), but every ratio is below the required `>= 1.5x`. Don't publish Claim 1A as a `>= 1.5x` win over `pandas`.
- **Polars round-trip conversion overhead:** Every `polars` timing here is `polars (pd rt)` and includes the `pandas <-> Polars` conversion (through `pyarrow 27.0.0`). Don't cite it as a speedup over pure native Polars DataFrame execution.
- **Polars `\b` regex exclusion on `keyword_extraction`:** Polars uses Rust's `regex` crate, which doesn't support look-around assertions such as `(?<!\w)...(?!\w)`. The adapter's `\b` fallback gives different matches on tokens bounded by punctuation, such as `c++` and `.net`. So `polars` is marked `skipped_equivalence_failed` and never timed.
- **`six_rule_validation` abstraction difference:** `bynat` runs a declarative validation framework that returns structured `Violation`, `CheckResult`, and `ValidationReport` objects. The `pandas` and `polars` adapters run bare imperative boolean masks.
- **`profiling` richness difference:** `bynat` also computes full column quartiles, outlier diagnostics, memory usage, and top-N summaries, on top of the shared fields that the equivalence suite checks.
- **`missing_value_report` non-comparability:** `bynat` has no standalone missingness-only API. The adapter runs the full `df.bynat.profile()` (confirmed by 4 `native_numeric_stats` calls at `10k`) against `df.isna().sum()`.
- **`grouped_mode_imputation`:** Stays exploratory (`1.74x` at `10k`, `3.15x` at `100k` vs. `pandas`). `500k` and native Polars without round-trip conversion haven't been measured, so don't promote it to a claim.

---

## 9. Reproducing the Benchmarks

### 1. Build the Native Extension

Do this in an isolated virtual environment (don't install inside the repository root):

```powershell
$env:BYNAT_REQUIRE_NATIVE = "1"
$env:CMAKE_GENERATOR = "MinGW Makefiles"
pip install --no-build-isolation --no-deps .
```

### 2. Verify Fixtures and Equivalence

```powershell
# Verify all 12 committed fixtures against schemas and manifest.json
.\.venv\Scripts\python.exe -m benchmarks.compare.datasets --verify-fixtures

# Verify output equivalence for pandas on 10k fixtures
.\.venv\Scripts\python.exe -m benchmarks.compare.check_equivalence --rows 10000 --libraries pandas
```

### 3. Record Benchmarks

```powershell
# Inspect all available recording options
.\.venv\Scripts\python.exe -m benchmarks.compare.record --help

# Reproduce Claim 2 and Claim 1A at 100k rows against pandas (native required)
.\.venv\Scripts\python.exe -m benchmarks.compare.record `
  --workloads grouped_outliers keyword_extraction `
  --rows 100000 `
  --libraries pandas `
  --processes 5 --values 5 --warmups 2 --loops 1 `
  --affinity 0 `
  --require-native `
  --output-dir benchmarks/compare/results/native_claims

# Reproduce 500k claim runs (generated deterministically from seed=42)
.\.venv\Scripts\python.exe -m benchmarks.compare.record `
  --workloads grouped_outliers keyword_extraction `
  --rows 500000 `
  --libraries pandas polars `
  --processes 3 --values 3 --warmups 1 --loops 1 `
  --affinity 0 `
  --require-native `
  --output-dir benchmarks/compare/results/native_claims_500k
```

### 4. Inspect Recorded Artifacts

```powershell
.\.venv\Scripts\python.exe -m pyperf stats benchmarks/compare/results/native_claims/raw/keyword_extraction_100000_bynat.pyperf.json
.\.venv\Scripts\python.exe -m pyperf compare_to `
  benchmarks/compare/results/native_claims/raw/keyword_extraction_100000_pandas.pyperf.json `
  benchmarks/compare/results/native_claims/raw/keyword_extraction_100000_bynat.pyperf.json
```

---

## 10. Artifact Traceability

| Artifact | Purpose |
|---|---|
| [`benchmarks/compare/results/claim1_attribution_v2/results.json`](../benchmarks/compare/results/claim1_attribution_v2/results.json) | Authoritative Claim 1A attribution v2 run (`10k`, `100k`, `500k`, `bynat`, `pandas`, `pandas_loop`, `n=25`, `harness_source_hash` recorded) |
| [`benchmarks/compare/results/claim2_attribution/results.json`](../benchmarks/compare/results/claim2_attribution/results.json) | Authoritative Claim 2 attribution run (`10k`, `100k`, `bynat`, `pandas`, `pandas_single_pass`, `n=25`, `harness_source_hash` recorded) |
| [`benchmarks/compare/results/claim2_attribution/rows_500k/results.json`](../benchmarks/compare/results/claim2_attribution/rows_500k/results.json) | Authoritative Claim 2 attribution run (`500k`, `bynat`, `pandas`, `pandas_single_pass`, `n=9`, `harness_source_hash` recorded) |
| [`benchmarks/compare/results/claim2_attribution/long_corpus_100k/results.json`](../benchmarks/compare/results/claim2_attribution/long_corpus_100k/results.json) | Exploratory long-corpus sensitivity probe (`100k`, 20–40 word cells, `n=25`, `harness_source_hash` recorded) |
| [`benchmarks/compare/results/claim1_attribution/results.json`](../benchmarks/compare/results/claim1_attribution/results.json) | Earlier Claim 1A attribution run (`10k`, `100k`, `500k`, `n=25`, preserved) |
| [`benchmarks/compare/results/claim1_attribution/sensitivity_200/results.json`](../benchmarks/compare/results/claim1_attribution/sensitivity_200/results.json) | Exploratory 200-group cardinality sensitivity probe (`100k`, `n=25`, preserved) |
| [`benchmarks/compare/results/native_claims/results.json`](../benchmarks/compare/results/native_claims/results.json) | Earlier Phase 4 native claim run (`10k`, `100k`, `bynat` vs. `pandas`, `n=25`; seeds `benchmarks/results/baseline.json`) |
| [`benchmarks/compare/results/native_claims_500k/results.json`](../benchmarks/compare/results/native_claims_500k/results.json) | Earlier Phase 4 native claim run (`500k`, `bynat`, `pandas`, `polars (pd rt)`, `n=9`) |
| [`benchmarks/compare/results/native_polars_10k/results.json`](../benchmarks/compare/results/native_polars_10k/results.json) | Native `10k` suite including `polars (pd rt)` (`n=25`) |
| [`benchmarks/compare/results/native_polars_100k/results.json`](../benchmarks/compare/results/native_polars_100k/results.json) | Native `100k` grouped workloads including `polars (pd rt)` (`n=25`) |
| [`benchmarks/compare/results/native/results.json`](../benchmarks/compare/results/native/results.json) | Initial native `10k` suite (`bynat` vs. `pandas`) |
| [`benchmarks/compare/results/results.json`](../benchmarks/compare/results/results.json) | Historical pure-Python baseline `10k` suite (`NATIVE_AVAILABLE=False`) |
| [`benchmarks/compare/results/claims/results.json`](../benchmarks/compare/results/claims/results.json) | Historical pure-Python claim-workload run (`10k`, `100k`) |

Representative raw `pyperf` JSON files for Claim 2:

- [`keyword_extraction_100000_bynat.pyperf.json`](../benchmarks/compare/results/claim2_attribution/raw/keyword_extraction_100000_bynat.pyperf.json)
- [`keyword_extraction_100000_pandas_single_pass.pyperf.json`](../benchmarks/compare/results/claim2_attribution/raw/keyword_extraction_100000_pandas_single_pass.pyperf.json)
- [`keyword_extraction_500000_bynat.pyperf.json`](../benchmarks/compare/results/claim2_attribution/rows_500k/raw/keyword_extraction_500000_bynat.pyperf.json)
- [`keyword_extraction_500000_pandas_single_pass.pyperf.json`](../benchmarks/compare/results/claim2_attribution/rows_500k/raw/keyword_extraction_500000_pandas_single_pass.pyperf.json)

---

## 11. Known Limitations and Next Investigation Areas

- **Single Windows baseline:** Re-run on an isolated Linux host, or with a pinned High-Performance power plan, to reduce variance. The noisiest cell is `polars (pd rt)` `grouped_outliers` at `100k`, with an IQR of `202.57 ms` on `Balanced`.
- **`polars` without round-trip conversion:** Add a native `pl.DataFrame` timing track, separate from the `pandas <-> Polars` conversion, before comparing against Polars engine performance.
- **`grouped_mode_imputation` at `500k` rows:** Measure `500,000` rows (and Polars without round-trip conversion) before deciding whether to evaluate it as a formal claim against `pandas`.
- **Optional libraries:** `ydata-profiling` and `great-expectations` are still unmeasured (`missing_dependency`).
- **Missingness-only API:** Decide whether a lightweight missingness-count API is needed, if `missing_value_report` is ever compared directly with `df.isna().sum()`.
- **CI runner capacity:** Resolve the Phase 2.1 `macos-15` GitHub Actions runner-capacity issue on commit `e13b817`.

---

## 12. CI Performance Regression Guard (Phase 6)

The CI regression guard lives in [`.github/workflows/bench.yml`](../.github/workflows/bench.yml). It runs on `pull_request` (limited to `bynat/**`, `benchmarks/**`, and `.github/workflows/bench.yml`) and on manual `workflow_dispatch`. It has no `push:` trigger.

### Guard Policy vs. Official Claim Threshold

- **CI regression threshold:**
  - **`+15.0%`** above the versioned baseline median and `bynat / pandas` ratio in `same_environment` mode (`DEFAULT_REGRESSION_THRESHOLD = 0.15`).
  - **`+50.0%`** on the machine-independent `bynat / pandas` ratio only, in `cross_environment` mode (`--cross-environment-threshold 0.5`), used when the environment fingerprints differ.
- **Official claim threshold:** **`1.5x` speedup** vs. `pandas`, defined in [`benchmarks/CLAIMS.md`](../benchmarks/CLAIMS.md).
- These two thresholds are separate. Passing the CI regression guard does **not** establish a performance claim: `grouped_outliers` stays **`NOT_ESTABLISHED`**, and `keyword_extraction` stays **`ESTABLISHED`**.

### Workload Scope and Execution

Each `regression-guard` run on `ubuntu-24.04` builds an isolated native wheel (`BYNAT_REQUIRE_NATIVE=1`) and checks that `NATIVE_AVAILABLE is True` and `NATIVE_LOAD_STATUS == "loaded"`. It then records both official claim workloads at `100,000` rows with equivalence gating on (`2` processes × `5` values = `10` replicates per cell, `2` warmups, affinity `0`).

If equivalence fails for any workload or cell, or a baseline cell is missing or invalid, the guard fails without comparing timings.

### Stale-Baseline Policy

The guard compares `baseline_release` with the current `bynat` release, using the release order in `CHANGELOG.md` (it falls back to semver distance if a version heading is missing). If the baseline is more than **`2` releases** behind (`MAX_BASELINE_RELEASE_AGE = 2`), the guard fails with `STALE` status.

### Current Seeded Baseline

[`benchmarks/results/baseline.json`](../benchmarks/results/baseline.json) is currently seeded from the verified Phase 4 Windows 11 native artifact ([`benchmarks/compare/results/native_claims/results.json`](../benchmarks/compare/results/native_claims/results.json), `bynat 0.7.0`, `100,000` rows):

- `grouped_outliers` (`bynat`, `100,000` rows): `110.28 ms` (`NOT_ESTABLISHED`)
- `keyword_extraction` (`bynat`, `100,000` rows): `167.62 ms` (`ESTABLISHED`)

### Manual Baseline Refresh Procedure

Baselines are never auto-committed or silently overwritten.

1. Run `.github/workflows/bench.yml` through `workflow_dispatch` with `refresh_baseline: true`.
2. Download the `benchmark-regression-guard` artifact and review `out/candidate_baseline.json` and the raw `pyperf` files.
3. Commit the reviewed file to `benchmarks/results/baseline.json` in a deliberate PR.

For a local refresh, you must confirm explicitly. `--environment-type` is optional and defaults to the run's `environment_tag`:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.compare.guard `
  --refresh-baseline benchmarks/compare/results/native_claims/results.json `
  --confirm-refresh `
  --release 0.7.0 `
  --environment-type windows-11-amd64-local `
  --provenance-note "Describe source run and reason for refresh."
```

Running `--refresh-baseline` without `--confirm-refresh` exits with an error and refuses to change the baseline file.