# Comparative Benchmark Datasets (`benchmarks/compare`)

`benchmarks/compare/datasets.py` is the single source of truth for all comparative benchmark inputs across `bynat` and baseline implementations. Every dataset generator is seeded deterministically with `numpy.random.default_rng(seed)` (default `seed=42`), pins exact pandas dtypes across pandas 2.x and 3.x (explicit `dtype="object"` for non-categorical strings and `dtype="datetime64[ns]"` for timestamps), and returns `(df, sha256)`.

## Supported Row Counts

- Generator row counts (`SUPPORTED_ROW_COUNTS`): `10_000`, `100_000`, `500_000`, `1_000_000`
- Committed fixture row counts (`FIXTURE_ROW_COUNTS`): `10_000`, `100_000` (12 fixtures total in `benchmarks/compare/fixtures/`)

## Workload Schemas

| Workload | Column | Dtype | Null Rate | Cardinality / Distribution |
|---|---|---|---:|---|
| `grouped_outliers` | `country` | `object` | 0% | 30 uniform groups (`c0`..`c29`) |
| `grouped_outliers` | `title` | `object` | 0% | 200 uniform groups (`t0`..`t199`) |
| `grouped_outliers` | `company` | `object` | 0% | 2,000 uniform groups (`k0`..`k1999`) |
| `grouped_outliers` | `salary` | `float64` | 5% | `lognormal(mean=10.0, sigma=1.0)` |
| `grouped_outliers` | `bonus` | `float64` | 0% | `normal(loc=100.0, scale=30.0)` |
| `grouped_mode_imputation` | `region` | `object` | 0% | 10 uniform groups (`r0`..`r9`) |
| `grouped_mode_imputation` | `department` | `object` | 0% | 50 uniform groups (`d0`..`d49`) |
| `grouped_mode_imputation` | `team` | `object` | 0% | 500 uniform groups (`tm0`..`tm499`) |
| `grouped_mode_imputation` | `role_level` | `object` | 10% | 8 weighted levels (`L1`..`L8`: `[0.30, 0.22, 0.16, 0.12, 0.08, 0.06, 0.04, 0.02]`) |
| `grouped_mode_imputation` | `work_mode` | `category` | 5% | Unordered `["remote", "hybrid", "onsite"]` (`[0.50, 0.35, 0.15]`) |
| `keyword_extraction` | `title` | `object` | 0% | Sampled from 5,000 distinct 3–8 term texts |
| `keyword_extraction` | `body` | `object` | 2% | Sampled from 5,000 distinct 3–8 term texts |
| `profiling` | `id` | `int64` | 0% | Sequential `0..rows-1` |
| `profiling` | `amount` | `float64` | 5% | `lognormal(mean=6.0, sigma=1.2)` |
| `profiling` | `score` | `float64` | 2% | `normal(loc=50.0, scale=15.0)` |
| `profiling` | `country` | `object` | 3% | 30 uniform groups (`c0`..`c29`) |
| `profiling` | `tier` | `category` | 2% | Ordered `["bronze", "silver", "gold", "platinum"]` (`[0.45, 0.30, 0.18, 0.07]`) |
| `profiling` | `is_active` | `bool` | 0% | Bernoulli(`p=0.70`) |
| `profiling` | `created_at` | `datetime64[ns]` | 1% | Uniform daily dates in `[2020-01-01, +5 years)` |
| `six_rule_validation` | `record_id` | `int64` | 0% | Sequential `0..rows-1` with ~1% deterministic duplicate injection |
| `six_rule_validation` | `age` | `float64` | 3% | Integers in `[18, 79]` with ~2% out-of-range (`-5.0` / `150.0`) |
| `six_rule_validation` | `salary` | `float64` | 2% | `lognormal(mean=10.0, sigma=0.8)` |
| `six_rule_validation` | `status` | `object` | 1% | `("active", "pending", "closed", "suspended", "INVALID")` (`[0.50, 0.25, 0.15, 0.08, 0.02]`) |
| `six_rule_validation` | `code` | `object` | 0% | `("AB-100", "CD-200", "EF-300", "ZZ-999", "bad-code")` (`[0.30, 0.25, 0.25, 0.15, 0.05]`) |
| `six_rule_validation` | `department` | `object` | 0% | 20 uniform groups (`dept_0`..`dept_19`) |
| `missing_value_report` | `row_id` | `int64` | 0% | Sequential `0..rows-1` |
| `missing_value_report` | `metric_low_na` | `float64` | 5% | `normal(loc=0.0, scale=1.0)` |
| `missing_value_report` | `metric_mid_na` | `float64` | 25% | `normal(loc=100.0, scale=25.0)` |
| `missing_value_report` | `metric_high_na` | `float64` | 50% | `lognormal(mean=4.0, sigma=1.0)` |
| `missing_value_report` | `label_sparse` | `object` | 40% | 50 uniform categories (`cat_0`..`cat_49`) |
| `missing_value_report` | `event_date` | `datetime64[ns]` | 15% | Uniform daily dates in `[2022-01-01, +3 years)` |

### Keyword Extraction Vocabulary Parameters

- `KEYWORD_DISTINCT_TEXTS = 5_000` strictly distinct strings built deterministically in insertion order.
- Each string joins `3` to `8` (`KEYWORD_MIN_WORDS`..`KEYWORD_MAX_WORDS`) space-separated terms sampled from `KEYWORD_LIST + KEYWORD_FILLER_WORDS`.
- `KEYWORD_LIST` (15 terms): `python`, `java`, `c++`, `.net`, `sql`, `excel`, `data analyst`, `data`, `machine learning`, `aws`, `docker`, `kubernetes`, `react`, `node`, `go`.
- `KEYWORD_FILLER_WORDS` (8 terms): `senior`, `junior`, `engineer`, `developer`, `remote`, `team`, `the`, `and`.

## Deterministic Hashing (`hash_dataframe`)

`hash_dataframe(df)` computes a cross-process, cross-platform SHA-256 hex digest using `hashlib.sha256` and `struct` (never Python's salted `hash()`, locale settings, or file paths):

1. Format header: `b"BYNAT_DF_HASH_V1\x00"`
2. Shape: little-endian `(nrows, ncols)` (`<QQ`)
3. Index: `RangeIndex` (`start`, `stop`, `step`, optional name), `MultiIndex` (`nlevels` + per-level name/values), or generic `Index` (name + values)
4. Per column in exact order:
   - Column name with type tag and length-prefixed UTF-8 bytes
   - Canonical dtype tag and little-endian value payload:
     - `float`: `-0.0` normalized to `+0.0`; all `NaN` payloads normalized to canonical quiet `NaN`
     - `int` / `bool`: little-endian raw bytes (`uint8` for `bool`)
     - `datetime64[ns]`: timezone flag + little-endian `int64` nanoseconds (`NaT` = `-2**63`)
     - `category`: `ordered` flag, category list (typed UTF-8), and `<i4` codes (`-1` = null)
     - `object` / string fallback: `b"\x00"` for nulls (`None`, `NaN`, `pd.NA`), `b"\x01"` + `<I` byte length + UTF-8 bytes for non-nulls

## Fixture Format

Fixtures require **zero extra dependencies** beyond `pandas`, `numpy`, and the Python standard library (no `pyarrow` or `fastparquet`):

- `<workload>_<rows>.csv.gz`: UTF-8 CSV with `na_rep="__BYNAT_NA__"`, ISO-8601 timestamps (`%Y-%m-%dT%H:%M:%S`), LF line endings, compressed via `gzip.GzipFile(filename="", mtime=0, compresslevel=6)` for byte-for-byte determinism.
- `<workload>_<rows>.schema.json`: Exact column dtypes (including categorical levels and ordering), index metadata, `na_rep`, relative `data_file` name, seed, and expected `sha256`.
- `manifest.json`: Sorted index of all fixture entries using relative filenames only.

## Usage

### Python API

```python
from benchmarks.compare.datasets import generate_dataset, load_fixture

df, digest = generate_dataset("profiling", rows=100_000, seed=42)
loaded_df, loaded_digest = load_fixture("profiling", rows=100_000)
assert digest == loaded_digest
```

### CLI

```bash
# Print SHA-256 summary for default workloads/row counts (10k & 100k)
python -m benchmarks.compare.datasets

# Write all 12 committed fixtures (10k & 100k x 6 workloads)
python -m benchmarks.compare.datasets --write-fixtures

# Verify all fixtures against their schemas and manifest.json
python -m benchmarks.compare.datasets --verify-fixtures

# Generate 1,000,000-row datasets and print their hashes
python -m benchmarks.compare.datasets --rows 1000000

# Export a reproducibility fingerprint for cross-machine comparison
python -m benchmarks.compare.datasets --export-fingerprint fingerprint.json

# Compare two or more exported fingerprints (exits 0 on exact match, 1 otherwise)
python -m benchmarks.compare.datasets --compare-fingerprints fp_a.json fp_b.json
```

## Compatibility & Reproducibility Verification

- **Cross-machine CI verification (GitHub Actions):**
  - Workflow: [`.github/workflows/benchmark-reproducibility.yml`](../../.github/workflows/benchmark-reproducibility.yml)
  - Verified on commit `4c49325` ([run `51970313854`](https://github.com/bynat-lab/bynat/actions/runs/51970313854)): all 6 runner jobs (`34 passed`, 12/12 fixtures verified each) and the 6-fingerprint comparison job passed (`MATCH | 12 datasets identical across 6 environments`):
    - `ubuntu-latest` (`Linux`): `Python 3.13.18`, `pandas 2.2.3` & `3.1.2`, `numpy 2.5.5`
    - `macos-15` (`Darwin`, arm64): `Python 3.13.17`, `pandas 2.2.3` & `3.1.2`, `numpy 2.5.5`
    - `windows-latest` (`Windows`): `Python 3.13.17`, `pandas 2.2.3` & `3.1.2`, `numpy 2.5.5`
- **Additional local cross-version verification (Windows):**
  - `Python 3.11.16`, `pandas 2.2.3`, `numpy 1.26.4`: all 6 workloads at `10,000`, `100,000`, and `1,000,000` rows, plus 12/12 committed fixtures.
  - `Python 3.13.2`, `pandas 2.3.3`, `numpy 2.3.4`: all 6 workloads at `10,000` and `100,000` rows, plus 12/12 committed fixtures.
  - `Python 3.14.5`, `pandas 3.1.2`, `numpy 2.5.5`: all 6 workloads at `10,000`, `100,000`, and `1,000,000` rows, plus 12/12 committed fixtures.
- **Cross-OS determinism details:**
  - Normal and lognormal columns use pure IEEE-754 elementwise NumPy helpers (`_portable_log`, `_portable_exp`, `_portable_normal`, `_portable_lognormal`) rather than platform `libm`-backed `rng.normal`/`rng.lognormal` so generated `float64` values are bit-for-bit identical across Linux (glibc), macOS (Apple libSystem/arm64), and Windows (UCRT).
  - Fixture loading uses `Series.astype("float64")` rather than `pd.to_numeric` to avoid 1-ULP precision drift observed with `pandas 2.2.x`'s C `xstrtod` parser.
- **Canonical hashing guarantees & remaining limitations:**
  - `hash_dataframe(df)` guarantees deterministic cross-version, cross-process, and cross-OS SHA-256 digests for NumPy-backed `int64`, `float64`, `bool`, `object`, `category` (including `ordered` flag and category order), and `datetime64[ns]`.
  - Pandas nullable extension dtypes (`Int64`, `boolean`) containing `pd.NA` are outside the benchmark schemas and are not supported by `hash_dataframe`.
  - Remote CI compares the 12 committed fixtures (`10,000` and `100,000` rows × 6 workloads); `1,000,000`-row datasets are verified locally across `pandas 2.2.3` and `3.1.2` and are not committed as fixtures.

## Comparative Harness & Output Equivalence (Phase 3)

Phase 3 adds the workload contracts, library adapters, and strict output-equivalence checker. **Phase 3 verifies output equivalence only** — it contains no timing or `pyperf` benchmark code.

### Modules

- `benchmarks/compare/workloads.py`: Canonical `WorkloadContract` specs (`WORKLOAD_CONTRACTS`), `ALL_LIBRARIES`, `get_workload_contract()`, and `load_workload_input()` (reusing `load_fixture` / `generate_dataset`).
- `benchmarks/compare/adapters.py`: `BenchmarkAdapter` base class, `AdapterResult`, `ADAPTERS`, `get_adapter()`, and concrete adapters for all 8 libraries with lazy imports for optional packages (`polars`, `ydata-profiling`, `great-expectations`).
- `benchmarks/compare/check_equivalence.py`: Strict output comparators (`compare_dataframes`, `compare_profile_summaries`, `compare_validation_summaries`, `compare_outputs`), orchestration (`check_workload_equivalence`, `run_equivalence_suite`), and CLI reporting.

### Support Matrix & Claim Status

Only `grouped_outliers` and `keyword_extraction` (at `>=100k` rows with `remove_extracted=True` and `NATIVE_AVAILABLE=True`) are claim workloads per [`benchmarks/CLAIMS.md`](../CLAIMS.md). All other workloads remain exploratory.

| Workload | Claim Status | Supported Libraries | Unsupported Libraries |
|---|---|---|---|
| `grouped_outliers` | `claim` | `bynat`, `pandas`, `polars` | `skrub`, `feature-engine`, `ydata-profiling`, `great-expectations`, `missingno` |
| `grouped_mode_imputation` | `exploratory` | `bynat`, `pandas`, `polars` | `skrub`, `feature-engine`, `ydata-profiling`, `great-expectations`, `missingno` |
| `keyword_extraction` | `claim` | `bynat`, `pandas`, `polars`* | `skrub`, `feature-engine`, `ydata-profiling`, `great-expectations`, `missingno` |
| `profiling` | `exploratory` | `bynat`, `pandas`, `polars`, `ydata-profiling` | `skrub`, `feature-engine`, `great-expectations`, `missingno` |
| `six_rule_validation` | `exploratory` | `bynat`, `pandas`, `polars`, `great-expectations` | `skrub`, `feature-engine`, `ydata-profiling`, `missingno` |
| `missing_value_report` | `exploratory` | `bynat`, `pandas`, `polars` | `skrub`, `feature-engine`, `ydata-profiling`, `great-expectations`, `missingno` |

\* `PolarsAdapter` uses Polars' Rust regex engine without look-around assertions, so `keyword_extraction` uses `\b` word boundaries and attaches an explicit caveat noting divergence from `(?<!\w)...(?!\w)` on punctuation-bounded tokens such as `c++` and `.net`. `skrub`, `feature-engine`, and `missingno` are explicitly unsupported with documented reasons (e.g., `missingno` is visualization-only; `skrub.TableReport` is a lazy constructor).

### Equivalence Rules

- **DataFrames (`dataframe` and `missing_summary`)**: exact shape, column names and order, index equality and name, exact dtype (plus `CategoricalDtype` categories and `ordered` flag), exact missing-value mask, `np.isclose(rtol=1e-9, atol=1e-12)` for floats, `int64` nanosecond view for `datetime64[ns]`, and exact elementwise equality for all other dtypes.
- **Profiles (`profile_summary`)**: exact dataset counts (`row_count`, `column_count`, `missing_count`, `duplicate_rows`), exact column order, exact `kind`/`count`/`missing_count`/`distinct_count`, and `math.isclose(rel_tol=1e-9, abs_tol=1e-12)` on `missing_proportion` and `numeric_stats` (`min`, `max`, `mean`, `std`, `median`).
- **Validation (`validation_summary`)**: exact overall `passed`, exact rule key order, and per-rule exact `passed`, `failed_count`, and sorted `failed_positions`.
- **Status discipline**: `unsupported` and `missing_dependency` are reported separately and are never collapsed into `passed`.

### CLI Usage

```bash
# Check all 6 workloads against all candidate libraries on 10k fixtures
python -m benchmarks.compare.check_equivalence --rows 10000

# Check pandas parity only and write a machine-readable JSON report
python -m benchmarks.compare.check_equivalence --rows 10000 --libraries pandas --json-out report.json

# Fail with exit code 1 if any optional dependency is missing
python -m benchmarks.compare.check_equivalence --rows 10000 --fail-on-missing-dependency
```

## Reproducible Benchmark Recording (Phase 4)

`benchmarks/compare/record.py` runs `pyperf.Runner` measurements strictly gated by Phase 3 output equivalence (`check_workload_equivalence`) and writes a versioned, machine-readable `results.json` report alongside raw per-cell `pyperf` JSON outputs under `benchmarks/compare/results/raw/`.

### Equivalence Gating Rule

- Every candidate `(workload, rows, library)` cell is checked against the `bynat` reference adapter before timing.
- Only candidates with `equivalence_status == "passed"` are timed.
- Failed, unsupported, and missing-dependency candidates are **never timed** and are recorded with explicit `timing_status` values: `skipped_equivalence_failed`, `skipped_unsupported`, or `skipped_missing_dependency`.
- The CLI exits with status `1` if any gated candidate fails equivalence.

### Result Schema (`schema_version = 1`)

- `schema_version`: Integer schema version (`RESULT_SCHEMA_VERSION = 1`); breaking structural changes increment this value.
- `run`: `harness_git_sha`, `harness_git_dirty`, `bynat_version`, `bynat_native_available`, and `pyperf_config` (`processes`, `values`, `warmups`, `loops`, `affinity`, `affinity_applied`).
- `machine`: `cpu_model`, `physical_cores`, `logical_cores`, `ram_bytes`, `ram_gb`, `os_system`, `os_release`, `os_version`, `os_platform`, `machine_arch`, `power_plan_or_governor`, `polars_max_threads`, `omp_num_threads`.
- `software`: `python_version`, `numpy_version`, `pandas_version`, `polars_version`, `pyperf_version`.
- `equivalence_gate`: `{ "passed": bool, "counts": { ... } }`.
- `timing_counts`: `{ "recorded", "skipped_equivalence_failed", "skipped_unsupported", "skipped_missing_dependency" }`.
- `results`: List of `BenchmarkCell` dicts with replicate timings, quantile summary (`median_seconds`, `p25_seconds`, `p75_seconds`, `iqr_seconds`, `min_seconds`), relative `raw_pyperf_file`, `reason`, and `caveats`.
- **Explicit `null` policy**: Any metadata field that cannot be collected reliably on the current host or environment is emitted as `null` (`None`), never fabricated or omitted.

### CLI Usage

```bash
# Record equivalence-gated pyperf benchmarks across 10k and 100k rows
python -m benchmarks.compare.record --rows 10000 100000 --libraries pandas --output-dir benchmarks/compare/results

# Custom pyperf settings
python -m benchmarks.compare.record --workloads grouped_outliers keyword_extraction --rows 100000 --processes 3 --values 3 --warmups 1 --loops 1
```

### Outstanding Environment Note

- The Phase 2.1 `macos-15` runner capacity limitation observed on commit `e13b817` remains unresolved pending runner availability.

## Artifact Redaction & Leak Detection

Committed benchmark artifacts must never contain machine-specific absolute paths, user-profile directories, or hostnames:

- Raw `pyperf` files (`*.pyperf.json`) replace `metadata.python_executable` with `"<interpreter>"` and `metadata.hostname` with `"<host>"`, serialized as single-line sorted compact JSON with a single trailing LF newline.
- `results.json` and `benchmarks/results/baseline.json` normalize `run.bynat_file` and `run.bynat_native_ext_file` to environment-relative forward-slash paths (relative to `sys.prefix` when inside the active environment, otherwise the final two path components).
- `benchmarks/compare/record.py` redacts raw files immediately after each worker finishes and runs a final redaction pass across `raw/*.pyperf.json` before writing `results.json`.
- `benchmarks/compare/guard.py` redacts `run` and normalizes `source_results_file` whenever a baseline is refreshed.
- `.github/workflows/bench.yml` runs the leak detector using only the standard library before installing benchmark dependencies.

Run the leak detector manually with:

```bash
python -m benchmarks.compare.redact --check benchmarks/compare/results benchmarks/results/baseline.json
```

## Provenance Hashing & Clean-Tree Enforcement

- `benchmarks/compare/record.py` records `run.harness_source_hash` (SHA-256 over sorted `(relative_posix_path, file_bytes)` for all `benchmarks/compare/*.py`), `run.harness_modified_paths`, and `run.environment_tag` (`<system>-<release>-<arch>-<ci|local>`).
- Verify the current harness source hash against any recorded artifact with:

```bash
python -m benchmarks.compare.record --print-source-hash
```

- Pass `--require-clean` (used in `.github/workflows/bench.yml`) to abort recording when the Git working tree is dirty. Dirty local recordings remain traceable through `harness_source_hash` and `harness_modified_paths`.
