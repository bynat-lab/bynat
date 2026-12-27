# bynat Benchmarks

Public benchmark evidence report for `bynat` (`0.7.0`). All numbers below come directly from committed Phase 4 `pyperf` JSON artifacts generated under strict Phase 3 output-equivalence gating and fail-closed native extension checks (`--require-native`).

For original claim definitions, thresholds, and falsification conditions, see [`benchmarks/CLAIMS.md`](../benchmarks/CLAIMS.md). For harness design, schemas, and hashing internals, see [`benchmarks/compare/README.md`](../benchmarks/compare/README.md).

---

## 1. Overview and Claim Summary

| Claim / Workload | Scope | Threshold | Verified Ratio (`competitor / bynat`) | Verdict |
|---|---|---|---:|---|
| **Claim 2 — `keyword_extraction`** (`extract_keywords(..., remove_extracted=True)`) | `100,000` and `500,000` rows vs. `pandas_single_pass` (`NATIVE_AVAILABLE=True`) | `>= 1.5x`, non-overlapping IQRs, `Eq = OK` | **`12.89x`** (`100k`), **`12.15x`** (`500k`) *(`claim2_attribution/`)* | **`ESTABLISHED`** |
| **Claim 1A — `grouped_outliers`** (`handle_outliers(..., hierarchy_cols=...)`) | `10,000`, `100,000`, and `500,000` rows vs. idiomatic `pandas 3.1.2` (`NATIVE_AVAILABLE=True`) | `>= 1.5x`, non-overlapping IQRs, `Eq = OK` | `1.35x` (`10k`), `1.12x` (`100k`), `1.12x` (`500k`) *(`claim1_attribution_v2/results.json`, `n=25`)* | **`NOT_ESTABLISHED`** |
| **Sub-workload 1B — `grouped_mode_imputation`** | Exploratory only (not a claim) | N/A | `1.74x` (`10k`), `3.15x` (`100k`) vs. `pandas` | **`exploratory`** |

- **Claim 2** is evaluated against the stronger equivalence-passing `pandas_single_pass` union-regex reference (`12.89x` at `100k`, `12.15x` at `500k`; vs. multi-pass `pandas`: `17.43x` / `17.15x`), applies to the harness corpus (`3–8` word cells, `15` keywords, `5,000` distinct texts), does **not** apply at `10,000` rows or when `remove_extracted=False`, requires `NATIVE_AVAILABLE=True`, and excludes `Polars` (Rust `regex` rejects look-around patterns).
- **Claim 1A** is faster than idiomatic `pandas 3.1.2` at all three measured sizes with non-overlapping IQRs, but falls below the `>= 1.5x` threshold (`1.12x`–`1.35x` in `claim1_attribution_v2/results.json`). Against `polars (pd rt)` it measures `2.32x`–`4.32x`, but that comparison includes `pandas <-> Polars` round-trip conversion overhead rather than pure native Polars execution.
- `grouped_mode_imputation`, `profiling`, `six_rule_validation`, and `missing_value_report` are exploratory workloads and are not performance claims.

---

## 2. Benchmark Environment and Software Versions

All Phase 4 native timings were recorded on a single Windows 11 laptop, not on a dedicated High-Performance server or isolated Linux host.

### Host and Runtime

| Field | Value |
|---|---|
| CPU | `12th Gen Intel(R) Core(TM) i5-12500H` (12 physical / 16 logical cores) |
| RAM | `7.67 GB` (`8,239,894,528` bytes) |
| OS | `Windows-11-10.0.26300-SP0` (`AMD64`) |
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
- Runtime checks confirmed `NATIVE_AVAILABLE=True`, `NATIVE_LOAD_STATUS="loaded"`, and `_native_ext.cp314-win_amd64.pyd` loaded from the isolated venv's `site-packages`.

### Separate CI Environment Note

The Phase 2.1 `macos-15` GitHub Actions runner-capacity limitation observed on commit `e13b817` remains unresolved pending runner availability. Cross-OS fixture determinism was verified separately on commit `4c49325` across `ubuntu-latest`, `macos-15`, and `windows-latest` (see [`benchmarks/compare/README.md`](../benchmarks/compare/README.md)).

---

## 3. Datasets, Determinism, and Fixture Verification

All inputs come from [`benchmarks/compare/datasets.py`](../benchmarks/compare/datasets.py):

- **Seed:** `DEFAULT_SEED = 42` (`numpy.random.default_rng(seed)`).
- **Generator row counts (`SUPPORTED_ROW_COUNTS`):** `10,000`, `100,000`, `500,000`, `1,000,000`.
- **Committed fixtures (`FIXTURE_ROW_COUNTS`):** 12 compressed fixtures (`10,000` and `100,000` rows across 6 workloads) under `benchmarks/compare/fixtures/`, compressed deterministically with `mtime=0`, LF endings, and explicit `schema.json` plus `manifest.json`.
- **Portable IEEE-754 RNG:** Normal and lognormal distributions use pure IEEE-754 elementwise NumPy helpers (`_portable_log`, `_portable_exp`, `_portable_normal`, `_portable_lognormal`) so generated `float64` values are bit-for-bit identical across Linux, macOS, and Windows.
- **Canonical SHA-256 hashing (`hash_dataframe`):** Computes a cross-process, cross-platform digest using `hashlib.sha256` and `struct` with format header `BYNAT_DF_HASH_V1`, normalizing `-0.0` to `+0.0` and `NaN` payloads to a canonical quiet `NaN`.
- **Dtype pinning:** Explicit `object` for non-categorical text columns and `datetime64[ns]` for timestamps across `pandas` 2.x and 3.x; `Series.astype("float64")` is used on load to avoid 1-ULP `xstrtod` drift.

`500,000`-row claim runs are generated deterministically from the same seed (`--rows 500000`) rather than loaded from committed fixtures.

---

## 4. Workloads and Library Support Matrix

Comparison classes are kept strictly separate so non-comparable workloads are never ranked alongside fair comparisons:

- `valid_comparison`: Semantically equivalent workload contract and output parity (`Eq = OK`).
- `valid_with_caveats`: Output parity holds on shared summary fields, but one library computes additional structure or uses a different execution abstraction (or includes round-trip conversion overhead).
- `not_comparable`: Libraries execute materially different amounts of work because no equivalent standalone API exists.
- `unsupported`: Library does not implement the workload contract.
- `missing_dependency`: Optional library is not installed in the benchmark environment (not a failure or measured result).

| Workload | `bynat` | `pandas` | `polars` (pd rt) | `ydata-profiling` | `great-expectations` | `skrub` | `feature-engine` | `missingno` |
|---|---|---|---|---|---|---|---|---|
| `grouped_outliers` *(claim)* | reference | `valid_comparison` | `valid_with_caveats` *(pd↔Polars rt)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `grouped_mode_imputation` *(exploratory)* | reference | `valid_comparison` | `valid_with_caveats` *(pd↔Polars rt)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `keyword_extraction` *(claim at >=100k)* | reference | `valid_comparison` | `skipped_equivalence_failed` *(`\b` regex)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `profiling` *(exploratory)* | reference | `valid_with_caveats` *(richer `bynat` profile)* | `valid_with_caveats` *(richer profile + rt)* | `missing_dependency` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |
| `six_rule_validation` *(exploratory)* | reference | `valid_with_caveats` *(report objects vs. masks)* | `valid_with_caveats` *(masks + rt)* | `unsupported` | `missing_dependency` | `unsupported` | `unsupported` | `unsupported` |
| `missing_value_report` *(exploratory)* | reference | `not_comparable` *(full `profile()` vs. `isna().sum()`)* | `not_comparable` *(full `profile()` + rt)* | `unsupported` | `unsupported` | `unsupported` | `unsupported` | `unsupported` |

Notes on non-participating libraries:

- `ydata-profiling` and `great-expectations` are optional dependencies reported as `missing_dependency` because they were not installed in the benchmark venv; they are not benchmark failures.
- `skrub` (e.g., lazy `TableReport` constructor / row-scanning `Cleaner`), `feature-engine` (no matching hierarchical/validation/extraction contracts here), and `missingno` (visualization-only) are explicitly `unsupported` for these exact workload contracts.

---

## 5. Output Equivalence Gating and Native Extension Verification

Phase 4 timing is gated by Phase 3 output equivalence (`benchmarks/compare/check_equivalence.py`):

- Every `(workload, rows, library)` cell is checked against `bynat` before timing begins.
- Only cells with `equivalence_status == "passed"` are timed.
- Failed, unsupported, and missing-dependency cells are never timed and are recorded with explicit `timing_status` values (`skipped_equivalence_failed`, `skipped_unsupported`, `skipped_missing_dependency`).
- DataFrame comparisons verify exact shape, column names and order, index, dtype (including `CategoricalDtype` categories and `ordered`), exact missing-value masks, `np.isclose(rtol=1e-9, atol=1e-12)` for floats, and `int64` nanosecond views for `datetime64[ns]`.
- `--require-native` enforces a fail-closed check: recording aborts if `NATIVE_AVAILABLE` is `False` or the extension fails to load.

### Verified Runtime Native Kernel Dispatch

Dispatch tracing confirmed the C++20 native kernels executed inside the timed paths:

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

Benchmarks are executed via [`benchmarks/compare/record.py`](../benchmarks/compare/record.py) using `pyperf.Runner`:

- **CPU pinning:** `--affinity 0` (single logical core affinity applied during measurement).
- **Replicates:**
  - `10,000` and `100,000` rows: `--processes 5 --values 5 --warmups 2 --loops 1` (`n = 25` timed values per cell).
  - `500,000` rows: `--processes 3 --values 3 --warmups 1 --loops 1` (`n = 9` timed values per cell).
- **Summary statistics:** Median (`p50`), `p25`, `p75`, `IQR` (`p75 - p25`), and `min` in milliseconds.
- **Ratio definition:** `ratio = competitor_median / bynat_median` (`> 1.0x` means `bynat` is faster; `< 1.0x` means the competitor is faster).
- **Non-overlapping IQR criterion:** `bynat_p75 < competitor_p25`.
- **Artifacts:** Each run writes a schema-versioned `results.json` (`RESULT_SCHEMA_VERSION = 1`) alongside raw per-cell `.pyperf.json` files under `raw/`.

---

## 7. Results

Results are grouped by comparability class. Do not combine tables or construct overall rankings across different comparability classes.

### (a) Claim Workloads

#### `keyword_extraction` (`extract_keywords(..., remove_extracted=True)`)

**Authoritative attribution runs** (`benchmarks/compare/results/claim2_attribution/results.json` for `10k`/`100k` at `n = 25`; `benchmarks/compare/results/claim2_attribution/rows_500k/results.json` for `500k` at `n = 9`; `NATIVE_AVAILABLE=True`, `harness_source_hash = 7e247e1f1d6310302d3f98ce1796fed864626b0c155f0184a995996242629480`):

| Rows | Claim Scope | Source Artifact | `n` | `bynat` Median `[p25, p75]` (IQR) | `pandas` (multi-pass) Median (Ratio) | `pandas_single_pass` Median `[p25, p75]` (IQR) | Ratio vs. `pandas_single_pass` | Non-Overlapping IQRs |
|---:|---|---|---:|---|---|---|---:|:---:|
| `10,000` | Excluded (`<100k`) | `claim2_attribution/results.json` | 25 | `46.06 ms` `[44.74, 46.36]` (`1.62 ms`) | `486.40 ms` (`10.56x`) | `339.29 ms` `[335.52, 353.46]` (`17.94 ms`) | `7.37x` | Yes |
| **`100,000`** | **Claim 2** | `claim2_attribution/results.json` | 25 | `303.72 ms` `[299.27, 316.14]` (`16.86 ms`) | `5,294.23 ms` (`17.43x`) | `3,915.50 ms` `[3,786.13, 3,968.42]` (`182.29 ms`) | **`12.89x`** | **Yes** (`316.14 < 3,786.13`) |
| **`500,000`** | **Claim 2** | `claim2_attribution/rows_500k/results.json` | 9 | `1,575.41 ms` `[1,565.46, 1,595.80]` (`30.34 ms`) | `27,014.07 ms` (`17.15x`) | `19,140.47 ms` `[19,078.04, 19,435.94]` (`357.90 ms`) | **`12.15x`** | **Yes** (`1,595.80 < 19,078.04`) |

**Exploratory long-corpus probe (`keyword_extraction_long`, `20–40` words/cell, `100,000` rows, non-claim):**

Recorded in `benchmarks/compare/results/claim2_attribution/long_corpus_100k/results.json` (`n = 25`, `hash = 1668a7ed693a...`, `NATIVE_AVAILABLE=True`). **Not an official claim workload.**

| Implementation | Eq Status | `n` | Median | `p25` | `p75` | IQR | Ratio vs. `bynat` |
|---|---|---:|---:|---:|---:|---:|---:|
| `bynat` | `reference` | 25 | `606.88 ms` | `598.22 ms` | `625.19 ms` | `26.97 ms` | `1.00x` |
| `pandas` (multi-pass) | `passed` | 25 | `8,683.15 ms` | `8,662.29 ms` | `8,705.92 ms` | `43.63 ms` | `14.31x` |
| `pandas_single_pass` | `passed` | 25 | `6,510.75 ms` | `6,444.79 ms` | `6,623.78 ms` | `178.98 ms` | `10.73x` |

*Prior recorded runs (multi-pass `pandas` only):* `native_claims/results.json` measured `18.96x` at `100k` (`167.62 ms` vs. `3,178.51 ms`, `n = 25`) and `native_claims_500k/results.json` measured `16.46x` at `500k` (`1,603.14 ms` vs. `26,383.77 ms`, `n = 9`). `polars` remains `skipped_equivalence_failed` at all sizes due to `\b` regex divergence.

#### `grouped_outliers` (`handle_outliers(..., hierarchy_cols=...)`) — Attribution Table

All Claim 1A verdicts use idiomatic vectorized `pandas` (`groupby.transform`) only. `pandas_loop` (explicit Python per-group loop using `.quantile()` without `.transform()`) is included solely to attribute implementation sensitivity and **must never** be substituted for idiomatic `pandas`.

**Authoritative attribution v2 run** (`benchmarks/compare/results/claim1_attribution_v2/results.json`, `n = 25`, `processes=5`, `values=5`, `warmups=2`, `loops=1`, `affinity=0`, `NATIVE_AVAILABLE=True`, `harness_source_hash = 7e247e1f1d6310302d3f98ce1796fed864626b0c155f0184a995996242629480`):

| Rows | Input Hash | `bynat` Median `[p25, p75]` (IQR) | `pandas` (idiomatic) Median `[p25, p75]` (IQR) | Ratio vs. `pandas` | `pandas_loop` Median `[p25, p75]` (IQR) | Ratio vs. `pandas_loop` | Eq Status | Non-Overlapping IQRs |
|---:|---|---|---|---:|---|---:|---|:---:|
| `10,000` | `022de492dbe6...` | `13.66 ms` `[13.19, 14.10]` (`0.91 ms`) | `18.46 ms` `[17.44, 19.93]` (`2.48 ms`) | **`1.35x`** | `566.74 ms` `[542.67, 602.59]` (`59.93 ms`) | `41.48x` | `passed` | Yes |
| `100,000` | `aa2c43baf2b5...` | `116.16 ms` `[114.66, 117.66]` (`3.00 ms`) | `129.64 ms` `[127.81, 130.49]` (`2.69 ms`) | **`1.12x`** | `11,941.48 ms` `[11,850.31, 12,251.03]` (`400.72 ms`) | `102.80x` | `passed` | Yes |
| `500,000` | `b42c99681fda...` | `470.89 ms` `[449.70, 487.77]` (`38.06 ms`) | `528.49 ms` `[525.34, 531.33]` (`5.98 ms`) | **`1.12x`** | `18,332.92 ms` `[18,216.75, 18,459.29]` (`242.54 ms`) | `38.93x` | `passed` | Yes |

**Prior recorded runs (preserved for transparency; not overwritten):**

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

**Non-claim cardinality sensitivity probe (`grouped_outliers_200`, `100,000` rows, `200` distinct `company` groups instead of `2,000`):**

Recorded in `benchmarks/compare/results/claim1_attribution/sensitivity_200/results.json` (`n = 25`, `hash = 232e8e8c06df...`, `NATIVE_AVAILABLE=True`). **Not an official claim workload.**

| Implementation | Eq Status | `n` | Median | `p25` | `p75` | IQR | Ratio vs. `bynat` |
|---|---|---:|---:|---:|---:|---:|---:|
| `bynat` | `reference` | 25 | `99.35 ms` | `97.71 ms` | `101.01 ms` | `3.30 ms` | `1.00x` |
| `pandas` (idiomatic) | `passed` | 25 | `118.57 ms` | `115.58 ms` | `121.76 ms` | `6.18 ms` | `1.19x` |
| `pandas_loop` | `passed` | 25 | `12,492.48 ms` | `12,439.95 ms` | `12,567.36 ms` | `127.42 ms` | `125.74x` |

**Attribution interpretation:**
- **Implementation choice (supported):** Replacing idiomatic vectorized `groupby.transform` (`1.16x`–`1.32x`) with an explicit Python per-group loop (`42.12x`–`100.50x`) demonstrates that `pandas` reference implementation style dramatically alters the reported speedup ratio.
- **Dataset cardinality (weak effect):** Reducing deepest-level cardinality 10× (from `2,000` to `200` groups at `100,000` rows) moved the idiomatic-`pandas` ratio only from `1.16x` to `1.19x`, which does not explain a `2.11x`–`2.72x` gap.
- **Hardware and library builds (untested / cannot be isolated here):** The December 25 report ran on a different machine (`Intel Core i7-9750H`, Windows 10, Python `3.14.4`) with `not recorded` script details and dataset parameters; hardware, thermal state, and build-flag differences cannot be isolated from this repository's runs. Consequently, the December 25 report must not be treated as equivalent to the current benchmark harness.

### (b) Exploratory Grouped Imputation (`grouped_mode_imputation`)

Not a performance claim. `500,000` rows and round-trip-free native Polars execution have not been measured.

| Rows | Source Artifact | `n` | Input Hash | `bynat` Median (IQR) | `pandas 3.1.2` Median (IQR) | Ratio vs. `pandas` | `polars 2.2.0 (pd rt)` Median (IQR) | Ratio vs. `polars (pd rt)` |
|---:|---|---:|---|---|---|---:|---|---:|
| `10,000` | `native_polars_10k/results.json` | 25 | `90795fb9040b...` | `16.23 ms` (`1.30 ms`) | `28.24 ms` (`0.67 ms`) | `1.74x` | `26.83 ms` (`2.75 ms`) | `1.65x` *(includes rt)* |
| `100,000` | `native_polars_100k/results.json` | 25 | `dca6f00c30b7...` | `225.03 ms` (`20.48 ms`) | `708.42 ms` (`69.69 ms`) | `3.15x` | `401.46 ms` (`32.90 ms`) | `1.78x` *(includes rt)* |

### (c) Caveated and Non-Comparable Exploratory Workloads (`10,000` rows)

Recorded in `native_polars_10k/results.json` (`n = 25`). These workloads do **not** represent apples-to-apples speed claims.

| Workload | Class | `bynat` Median (IQR) | `pandas 3.1.2` Median | Ratio vs. `pandas` | `polars 2.2.0 (pd rt)` Median | Ratio vs. `polars (pd rt)` | Caveat |
|---|---|---|---:|---:|---:|---:|---|
| `profiling` | `valid_with_caveats` | `8.88 ms` (`0.45 ms`) | `5.51 ms` | `0.62x` | `4.09 ms` | `0.46x` | `bynat` computes full quartiles, outliers, memory, and top-N beyond the shared summary fields. |
| `six_rule_validation` | `valid_with_caveats` | `8.83 ms` (`0.43 ms`) | `3.07 ms` | `0.35x` | `3.49 ms` | `0.39x` | `bynat` builds declarative `Violation`, `CheckResult`, and `ValidationReport` objects vs. bare boolean masks. |
| `missing_value_report` | `not_comparable` | `9.23 ms` (`0.51 ms`) | `1.61 ms` | `0.17x` | `2.42 ms` | `0.26x` | `bynat` has no standalone missingness-only API and executes full `df.bynat.profile()` vs. `df.isna().sum()`. |

---

## 8. Interpretation: What the Results Establish vs. Do Not Establish

### Established

- **Claim 2 (`keyword_extraction` with `remove_extracted=True`)** is **`ESTABLISHED`** at `100,000` (`12.89x`) and `500,000` (`12.15x`) rows against the stronger single-pass union-regex `pandas_single_pass` reference (`17.43x` and `17.15x` vs. multi-pass `pandas`), with `NATIVE_AVAILABLE=True`, `Eq = OK`, and wide non-overlapping IQRs (`316.14 < 3,786.13` at `100k`; `1,595.80 < 19,078.04` at `500k`).

### Not Established or Explicitly Excluded

- **Claim 1A (`grouped_outliers`)** is **`NOT_ESTABLISHED`** against idiomatic `pandas 3.1.2`. Although `bynat` is faster with non-overlapping IQRs at every size (`1.35x` at `10k`, `1.12x` at `100k`, `1.12x` at `500k` in `claim1_attribution_v2/results.json`), every ratio is below the required `>= 1.5x` threshold. Do not publish Claim 1A as a `>= 1.5x` win over `pandas`.
- **Polars round-trip conversion overhead:** Every `polars` timing in this report is `polars (pd rt)` and includes `pandas <-> Polars` conversion (via `pyarrow 27.0.0`). It must not be cited as a speedup over pure native Polars DataFrame execution.
- **Polars `\b` regex exclusion on `keyword_extraction`:** Polars uses Rust's `regex` crate, which does not support look-around assertions `(?<!\w)...(?!\w)`. The adapter's `\b` fallback produces different matches on punctuation-bounded tokens such as `c++` and `.net`, so `polars` is marked `skipped_equivalence_failed` and never timed.
- **`six_rule_validation` abstraction difference:** `bynat` runs a declarative validation framework returning structured `Violation`, `CheckResult`, and `ValidationReport` objects, whereas `pandas` and `polars` adapters execute bare imperative boolean masks.
- **`profiling` richness difference:** `bynat` computes full column quartiles, outlier diagnostics, memory usage, and top-N summaries in addition to the shared fields checked by the equivalence suite.
- **`missing_value_report` non-comparability:** `bynat` has no standalone missingness-only API, so the adapter runs full `df.bynat.profile()` (confirmed by 4 `native_numeric_stats` calls at `10k`) against `df.isna().sum()`.
- **`grouped_mode_imputation`:** Remains exploratory (`1.74x` at `10k`, `3.15x` at `100k` vs. `pandas`); `500k` and native Polars without round-trip conversion are unmeasured, so it must not be promoted to a claim.

---

## 9. Reproducing the Benchmarks

### 1. Build the Native Extension

In an isolated virtual environment (do not install inside the repository root):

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
| [`benchmarks/compare/results/native_claims/results.json`](../benchmarks/compare/results/native_claims/results.json) | Native claim runs (`10k`, `100k`, `bynat` vs. `pandas`, `n=25`) — authoritative for Claim 2 at `100k` |
| [`benchmarks/compare/results/native_claims_500k/results.json`](../benchmarks/compare/results/native_claims_500k/results.json) | Native claim runs (`500k`, `bynat`, `pandas`, `polars (pd rt)`, `n=9`) — authoritative for Claim 2 and Claim 1A at `500k` |
| [`benchmarks/compare/results/native_polars_10k/results.json`](../benchmarks/compare/results/native_polars_10k/results.json) | Native `10k` suite including `polars (pd rt)` (`n=25`) |
| [`benchmarks/compare/results/native_polars_100k/results.json`](../benchmarks/compare/results/native_polars_100k/results.json) | Native `100k` grouped workloads including `polars (pd rt)` (`n=25`) |
| [`benchmarks/compare/results/native/results.json`](../benchmarks/compare/results/native/results.json) | Initial native `10k` suite (`bynat` vs. `pandas`) |
| [`benchmarks/compare/results/results.json`](../benchmarks/compare/results/results.json) | Historical pure-Python baseline `10k` suite (`NATIVE_AVAILABLE=False`) |
| [`benchmarks/compare/results/claims/results.json`](../benchmarks/compare/results/claims/results.json) | Historical pure-Python claim-workload run (`10k`, `100k`) |

Representative raw `pyperf` JSONs for Claim 2:

- [`keyword_extraction_100000_bynat.pyperf.json`](../benchmarks/compare/results/native_claims/raw/keyword_extraction_100000_bynat.pyperf.json)
- [`keyword_extraction_100000_pandas.pyperf.json`](../benchmarks/compare/results/native_claims/raw/keyword_extraction_100000_pandas.pyperf.json)
- [`keyword_extraction_500000_bynat.pyperf.json`](../benchmarks/compare/results/native_claims_500k/raw/keyword_extraction_500000_bynat.pyperf.json)
- [`keyword_extraction_500000_pandas.pyperf.json`](../benchmarks/compare/results/native_claims_500k/raw/keyword_extraction_500000_pandas.pyperf.json)

---

## 11. Known Limitations and Next Investigation Areas

- **Single-machine Windows laptop baseline:** Re-run on an isolated Linux host or pinned High-Performance power plan to reduce variance (notably `polars (pd rt)` `grouped_outliers` at `100k` with IQR `202.57 ms` on `Balanced`).
- **`polars` without round-trip conversion:** Add a native `pl.DataFrame` timing track separate from `pandas <-> Polars` conversion before making any comparison against Polars engine performance.
- **`grouped_mode_imputation` at `500k` rows:** Measure `500,000` rows (and round-trip-free Polars) before considering whether to evaluate it as a formal claim against `pandas`.
- **Optional libraries:** `ydata-profiling` and `great-expectations` remain unmeasured (`missing_dependency`).
- **Missingness-only API:** Consider whether a lightweight missingness-count API is needed if `missing_value_report` is ever to be compared directly against `df.isna().sum()`.
- **CI runner capacity:** Resolve the Phase 2.1 `macos-15` GitHub Actions runner-capacity issue on commit `e13b817`.

---

## 12. CI Performance Regression Guard (Phase 6)

The CI regression guard lives in [`.github/workflows/bench.yml`](../.github/workflows/bench.yml) and runs on `pull_request` (scoped to `bynat/**`, `benchmarks/**`, and `.github/workflows/bench.yml`) plus manual `workflow_dispatch`. It has no `push:` trigger.

### Guard Policy vs. Official Claim Threshold

- **CI regression threshold:** **`+15.0%`** above the versioned baseline median in [`benchmarks/results/baseline.json`](../benchmarks/results/baseline.json) (`DEFAULT_REGRESSION_THRESHOLD = 0.15`).
- **Official claim threshold:** **`1.5x` speedup** vs. `pandas` in [`benchmarks/compare/CLAIMS.md`](../benchmarks/compare/CLAIMS.md).
- These two thresholds are strictly distinct. Passing the CI regression guard does **not** establish a performance claim: `grouped_outliers` remains **`NOT_ESTABLISHED`**, while `keyword_extraction` remains **`ESTABLISHED`**.

### Workload Scope & Execution

Each `regression-guard` run on `ubuntu-24.04` builds an isolated native wheel (`BYNAT_REQUIRE_NATIVE=1`), verifies `NATIVE_AVAILABLE is True` and `NATIVE_LOAD_STATUS == "loaded"`, and records both official claim workloads at `100,000` rows with equivalence gating enabled (`2` processes × `5` values = `10` replicates/cell, `2` warmups, affinity `0`).

If equivalence fails for any workload or cell, or if a baseline cell is missing or invalid, the guard fails without comparing timings.

### Stale-Baseline Policy

The guard checks `baseline_release` against the current `bynat` release using `CHANGELOG.md` release order (falling back to semver distance if a version heading is absent). If the baseline lags by more than **`2` releases** (`MAX_BASELINE_RELEASE_AGE = 2`), the guard fails with `STALE` status.

### Current Seeded Baseline

[`benchmarks/results/baseline.json`](../benchmarks/results/baseline.json) is currently seeded from the verified Phase 4 Windows 11 native artifact ([`benchmarks/compare/results/native_claims/results.json`](../benchmarks/compare/results/native_claims/results.json), `bynat 0.7.0`, `100,000` rows):

- `grouped_outliers` (`bynat`, `100,000` rows): `110.28 ms` (`NOT_ESTABLISHED`)
- `keyword_extraction` (`bynat`, `100,000` rows): `167.62 ms` (`ESTABLISHED`)

### Manual Baseline Refresh Procedure

Baselines are never auto-committed or overwritten silently.

1. Run `.github/workflows/bench.yml` via `workflow_dispatch` with `refresh_baseline: true`.
2. Download the `benchmark-regression-guard` artifact and review `out/candidate_baseline.json` and the raw `pyperf` files.
3. Commit the reviewed file to `benchmarks/results/baseline.json` in a deliberate PR.

For local refreshes (explicit confirmation required):

```powershell
.\.venv\Scripts\python.exe -m benchmarks.compare.guard `
  --refresh-baseline benchmarks/compare/results/native_claims/results.json `
  --confirm-refresh `
  --release 0.7.0 `
  --environment-type github_ubuntu_24_04 `
  --provenance-note "Describe source run and reason for refresh."
```

Running `--refresh-baseline` without `--confirm-refresh` exits nonzero and refuses to modify the baseline file.

