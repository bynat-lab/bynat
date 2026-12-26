# `bynat` Competitor Benchmark Digest

> **Authoritative Source:** `bynat_competitor_benchmark_report(1).pdf` (10 pages, generated `2026-12-25T19:34:40Z`, branch `dev @ 1ee28aa`, all 10 pages inspected directly via rendered page images and extracted text).
>
> **Scope & Integrity Notice:** Every numerical value, p-value, confidence interval, error string, and configuration parameter in this digest comes verbatim from `bynat_competitor_benchmark_report(1).pdf`. No benchmarks were rerun, no external measurements were added, missing fields are explicitly marked `not recorded`, and internal contradictions within the source PDF are preserved and documented rather than silently resolved.

---

## 1. Executive Overview

`bynat_competitor_benchmark_report(1).pdf` presents a multi-run wall-clock benchmark study of **`bynat` `0.7.0`** (commit `1ee28aa` on branch `dev`, with C++20 `nanobind` native kernels compiled and loaded) against peer Python tabular libraries across **21 workloads** spanning four domains:

1. **Cleaning — Outliers and Imputation** (6 workloads): global and hierarchical IQR outlier handling/dropping, global imputation, and hierarchical median/mode imputation.
2. **Cleaning — Text Extraction and Column Operations** (4 workloads): keyword extraction (`remove=False` and `remove=True`), column tidying pipeline, and `skrub.Cleaner` vs. `bynat` tidying.
3. **Data Profiling and Schema Validation** (6 workloads): full data profiling, 6-rule composite schema validation, and 4 single-rule validation micro-benchmarks (`NumericRange`, `Matches (Regex)`, `AllowedValues`, `Unique`).
4. **Analytics and Persistent Caching** (5 workloads): categorical distribution, numerical aggregation, histogram bins, cold cache save (10,000 keys), and incremental cache update (+100 keys).

An **internal C++20 native vs. pure-Python fallback ablation** covers 7 of those workloads inside the same process.

- **Libraries Evaluated:** `bynat` (`native` C++20, `pure-Py` fallback, `tidying`, `Analyzer`, `CacheManager`), `pandas` (`3.1.2`), `polars` (`2.2.0`, tested in both `native` and `pd rt` pandas round-trip modes), `feature-engine` (`1.9.4`), `skrub` (`0.12.0`, `Cleaner` and `TableReport`), `pandera` (`0.37.1`, `lazy`), `raw sqlite3` (version `not recorded`), and `stdlib json` (Python `3.14.4`).
- **Execution Environment:** Single Windows 10 laptop (`Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz`, 12 logical cores, `Windows-10-10.0.19045-SP0`), isolated external `bench-venv` running Python `3.14.4`. Dataset sizes: `10,000`, `100,000`, and `500,000` rows (caching fixed at `10,000` keys); protocol states `2` warmups and `7` timed runs per cell (though statistical signatures indicate fewer runs for `skrub`).
- **Primary Limitations:**
  - Single-host Windows laptop timing with OS/thermal noise: **25 cells exceed `CV > 15%`**, reaching `190.3%` for `raw sqlite3` incremental update.
  - **13 competitor runtime errors** (1 `feature-engine` tie-handling `ValueError` and 12 `polars` regex look-around `ComputeError`s).
  - **13 output-equivalence mismatches (`Eq = DIFF`)** across 3 workloads, including all competitor runs on `Hierarchical Drop Outliers` and all `feature-engine` runs on `Global Drop Outliers`.
  - **Non-equivalent workloads included in headline counts:** lazy `skrub.TableReport` constructor (defers computation until `.html()`) and row-scanning `skrub.Cleaner` vs. metadata-only `bynat` tidying.
  - **Omitted protocol outputs:** Section 2.2 specifies IQR ($p_{75} - p_{25}$) and `tracemalloc` peak Python-heap memory probing, yet **zero IQR values and zero memory measurements** appear anywhere in the PDF. Moreover, `tracemalloc` excludes C++ (`numpy`/`nanobind`) and Rust (`polars`) allocations.
  - **Statistical & reporting gaps:** No multiple-testing correction across 170 pairwise significance tests; `skrub` CIs and Mann–Whitney $p$-values indicate $n < 7$; 5 rounding discrepancies exist between summary/figure values and primary tables; synthetic dataset schemas, distributions, cardinalities, and exact validation rules are not recorded in the PDF.

---

## 2. Source Information

| Field | Recorded Value |
|---|---|
| Source File | `bynat_competitor_benchmark_report(1).pdf` |
| Page Count | 10 pages (all 10 pages inspected via rendered images and OCR) |
| Title | `bynat Competitor Benchmark Report` |
| Subtitle | `Direct Multi-Run Performance Evaluation Against pandas, polars, feature-engine, skrub, and pandera` |
| Branch / Git Commit | `dev @ 1ee28aa` |
| Native C++20 Extension | `True (loaded)` (`Load error: None`) |
| Generation Timestamp | `2026-12-25T19:34:40Z` |
| Referenced Input/Output Files | `benchmarks/results/competitor_benchmark_raw.json`, `benchmarks/results/statistical_analysis.json`, `benchmarks/results/bynat_competitor_benchmark_report.tex` *(not present in the local repository checkout; PDF is the sole authoritative source)* |

### Report Sections Inventory

| Section | Title | ToC Page (p. 1) | Actual Page(s) | Notes |
|---|---|---|---|---|
| — | Header & "At a Glance" Summary Box | — | p. 1 | Summarizes 51 direct 100k comparisons (20 faster / 31 slower), 13 errors, 25 cells `CV > 15%`. |
| 1 | Executive Summary | 1 | p. 1 | Three bullet groups ("decisively", "near parity", "competitors win decisively"). |
| 2 | Environment and Methodology | 1 | p. 2 | *ToC pagination slip: lists p. 1, actually starts on p. 2.* |
| 2.1 | Hardware and Software Stack | 1 | p. 2 | *ToC pagination slip: lists p. 1, actually on p. 2.* Contains Tables 1–2. |
| 2.2 | Timing, Statistics, and Memory Protocol | 2 | p. 2 | 6 bullet items describing sizes, repetitions, metrics, tests, memory, ablation. |
| 3 | Overall Speedup Matrix | 2 | pp. 2–3 | Intro paragraph on p. 2; Figure 1 renders on p. 3. |
| 4 | Cleaning: Outliers and Imputation | 3 | pp. 3–5 | Figure 2 on p. 3; Table 3 spans pp. 3–5. |
| 5 | Cleaning: Text Extraction and Column Operations | 5 | pp. 5–6 | Figure 3 & Polars regex note on p. 5; Table 4 spans pp. 5–6. |
| 6 | Data Profiling and Schema Validation | 6 | pp. 6–7 | Figure 4 on p. 6; Table 5 spans pp. 6–7. |
| 7 | Analytics and Persistent Caching | 7 | pp. 7–8 | Figure 5 on p. 7; Table 6 on p. 8. |
| 8 | Scaling Analysis and C++20 Native Kernel Ablation | 8 | pp. 8–9 | Figure 6 & paragraph on p. 8; Tables 7–8 on p. 9. |
| 9 | Stability Audit, Limitations, and Threats to Validity | 10 | p. 10 | 6 numbered validity notes + Table 9. |
| 10 | Reproducing This Report | 10 | p. 10 | 6 CLI commands verbatim. |

### Tables Inventory

| Table | PDF Page(s) | Caption (verbatim) | Rows |
|---|---|---|---|
| Table 1 | p. 2 | Benchmark host and runtime configuration recorded in `competitor_benchmark_raw.json`. | 6 properties + `Load error` |
| Table 2 | p. 2 | Exact library versions verified in the isolated benchmark environment. | 12 packages |
| Table 3 | pp. 3–5 | Cleaning domain: global and hierarchical outlier handling and imputation (times in ms). | 87 measurement rows (6 workloads) |
| Table 4 | pp. 5–6 | Text keyword extraction, column tidying, and skrub Cleaner benchmarks (times in ms). | 51 measurement rows (4 workloads; 12 errors) |
| Table 5 | pp. 6–7 | Data profiling, 6-rule schema validation, and per-rule micro-benchmarks (times in ms). | 67 measurement rows (6 workloads) |
| Table 6 | p. 8 | Analytics methods and persistent caching benchmarks (times in ms). | 33 measurement rows (5 workloads) |
| Table 7 | p. 9 | Ablation isolating `bynat`'s compiled C++20 kernels (`native_kernels`) against pure-Python fallback inside the same process. | 21 ablation rows (7 workloads × 3 sizes) |
| Table 8 | p. 9 | Empirical scaling exponents $\alpha$ from log–log linear regression $T(N) \propto N^\alpha$ across measured row sizes. $\alpha \approx 1.0$ indicates linear scaling. | 37 regression rows (8 workloads) |
| Table 9 | p. 10 | Timing stability audit: cells where coefficient of variation exceeded 15%. | 25 rows |

### Figures Inventory

| Figure | PDF Page | Caption / Description |
|---|---|---|
| Figure 1 | p. 3 | Speedup ratio matrix at 100,000 rows across cleaning, profiling, validation, and analytics workloads (`competitor mean / bynat mean`; 14 rows × 7 columns; 46 populated cells). |
| Figure 2 | p. 3 | Mean wall time (ms) with 95% Student-$t$ confidence intervals for outlier handling and imputation at 100,000 rows (6 workloads, integer-rounded bar labels). |
| Figure 3 | p. 5 | Log–log scaling curves (`10k → 100k → 500k` rows) for keyword extraction (`remove_extracted=False` and `remove_extracted=True`) with mean ± 95% CI (`bynat (native)`, `bynat (pure-Py)`, `pandas`). |
| Figure 4 | p. 6 | Full data profiling and 6-rule schema validation at 100,000 rows (mean ± 95% CI, 1-decimal bar labels). |
| Figure 5 | p. 7 | Analytics aggregations at 100,000 rows and persistent caching for 10,000 keys (2 bar panels, 1-decimal bar labels, **no CI error bars drawn**). |
| Figure 6 | p. 8 | C++20 native kernel ablation at 100,000 rows (`pure-Py / native`, horizontal bar chart with dashed `Parity (1.0x)` line, 7 workloads). |

### Reproduction Commands (Section 10, p. 10, verbatim)

```text
python -m benchmarks.competitors.run_benchmarks --sizes 10000 100000 500000 --runs 7 --warmup 2 --output-dir benchmarks/results
python -m benchmarks.competitors.analyze_and_plot --input benchmarks/results/competitor_benchmark_raw.json --output-dir benchmarks/results
python -m benchmarks.competitors.build_latex_report --raw benchmarks/results/competitor_benchmark_raw.json --analysis benchmarks/results/statistical_analysis.json --output-tex benchmarks/results/bynat_competitor_benchmark_report.tex
cd benchmarks/results
pdflatex -interaction=nonstopmode -halt-on-error bynat_competitor_benchmark_report.tex
pdflatex -interaction=nonstopmode -halt-on-error bynat_competitor_benchmark_report.tex
```

*(Note: `benchmarks/competitors/` is referenced in Section 10 but does not exist in the local repository checkout inspected alongside this digest.)*

---

## 3. Benchmark Environment

### Host Hardware & Runtime (Section 2.1, Table 1, p. 2)

| Property | Recorded Value |
|---|---|
| Branch / Git commit | `dev @ 1ee28aa` |
| OS | `Windows-10-10.0.19045-SP0` |
| CPU | `Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz` |
| Logical cores | `12` |
| Python | `3.14.4` (isolated external `bench-venv`) |
| Native kernels | `True (loaded)` |
| Native load error | `None` |

### Installed Package Versions (Section 2.1, Table 2, p. 2)

| Package | Version |
|---|---|
| `bynat` | `0.7.0` |
| `numpy` | `2.5.5` |
| `pandas` | `3.1.2` |
| `polars` | `2.2.0` |
| `skrub` | `0.12.0` |
| `feature-engine` | `1.9.4` |
| `pandera` | `0.37.1` |
| `scipy` | `1.18.1` |
| `matplotlib` | `3.11.2` |
| `seaborn` | `0.13.2` |
| `nanobind` | `3.1.0` |
| `scikit-learn` | `1.10.0` |

### Execution, Statistical & Memory Protocol (Section 2.2, p. 2)

| Parameter | Recorded Setting |
|---|---|
| Dataset sizes | `10,000`, `100,000`, `500,000` rows (caching fixed at `10,000` keys) |
| Data generation RNG | Deterministic via `np.random.default_rng(42)` |
| Warmup iterations | `2` per library / workload / size |
| Timed repetitions | `7` per library / workload / size *(see Section 7 for evidence of fewer runs on `skrub`)* |
| Timer | `time.perf_counter()` |
| Garbage collection | `gc.collect()` executed before every timed run |
| Reported summary metrics | Arithmetic mean, sample standard deviation ($s$), median, IQR ($p_{75} - p_{25}$) *[not printed]*, Student-$t$ 95% confidence interval, coefficient of variation ($\mathrm{CV}\% = 100 s / \bar{x}$) |
| Significance tests | Two-sided Welch's $t$-test and Mann–Whitney $U$ test comparing `bynat` against each competitor per workload and size (significance threshold not explicitly stated; standard $\alpha = 0.05$ discussed in Section 7) |
| Memory probe | Peak Python-allocator heap via `tracemalloc` in a separate non-timed pass *(results not printed; excludes C++ `numpy`/`nanobind` and Rust `polars` allocations)* |
| Native kernel ablation | `bynat (pure-Py)` disables `bynat._internal.native_kernels._native_ext` via a context manager in the same process |
| Speedup ratio definition | `Comp/Bynat` = `competitor mean / bynat mean` (`> 1.0x` = `bynat` faster; `< 1.0x` = competitor faster). In Table 7 / Figure 6: `pure-Py / native` (`> 1.0x` = native faster). |

### Relevant Metadata Not Recorded in Source

| Missing Field | Status | Impact |
|---|---|---|
| RAM capacity / speed & storage (SSD/HDD) model | `not recorded` | Limits hardware reproducibility and I/O caching context for `sqlite3`/`json` benchmarks. |
| Physical core count & CPU turbo/power-plan/governor/thermal state | `not recorded` | Prevents distinguishing OS scheduling noise from thermal throttling in `CV > 15%` cells. |
| C++ compiler, version, and CMake build flags (`-O3`/`/O2`, LTO, arch flags) | `not recorded` | Affects interpretation of C++20 `nanobind` ablation speedups. |
| Thread counts / env vars (Polars rayon threads, OpenBLAS/MKL/OMP threads) | `not recorded` | Important because Polars is multi-threaded by default whereas `bynat` native kernels/pandas operations are mostly single-threaded (thread configuration `not recorded`). |
| `sqlite3` / SQLite C library version & PRAGMAs for `raw sqlite3` | `not recorded` | Limits comparability of `raw sqlite3` vs. `CacheManager` (which uses WAL + `BEGIN IMMEDIATE`). |
| Exact synthetic dataset schemas (columns, dtypes, null rates, outlier rates, group cardinalities, string lengths, keyword list size, exact 6 validation rules, cache key/value byte sizes) | `not recorded` | Prevents verifying exact operation equivalence or predicting scaling on real-world schemas. |
| Actual `tracemalloc` memory numbers & IQR ($p_{75} - p_{25}$) values | `not recorded` | Described in Section 2.2 but completely absent from Tables 1–9 and Figures 1–6. |
| Actual runtime sample size $n$ per cell (to confirm `skrub` exception) | `not recorded` | Only inferred indirectly from CI half-widths and exact MW $U$ p-values (Section 7). |
| Per-run raw timings, outlier check definitions, and exact `Eq` tolerance rules | `not recorded` | Only summary stats and `OK`/`DIFF`/`NO` flags are published. |
| Exact `pandas` / `polars` / `feature-engine` / `skrub` / `pandera` competitor API calls and versions of transitive deps (e.g., `pyarrow`) | `not recorded` | Limits verifying whether competitors were used idiomatically and identically. |

---

## 4. Benchmark Coverage

Complete matrix of all **21 workloads** reported across Tables 3–6:

| # | Domain | Exact PDF Workload Name | Sizes Tested | `bynat` Variant(s) | Competitors Timed | Competitors Errored / Missing | Notes (Operation Details Recorded in PDF) |
|---|---|---|---|---|---|---|---|
| 1 | Cleaning: Outliers | `Global Drop Outliers` | 10k, 100k, 500k | `bynat (native)` | `feature-engine` (`DIFF`), `pandas`, `polars (native)`, `polars (pd rt)` | No `bynat (pure-Py)` | Global IQR trimming (`OutlierTrimmer` for `feature-engine`). Exact parameters `not recorded`. |
| 2 | Cleaning: Outliers | `Hierarchical Handle Outliers` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas`, `polars (native)`, `polars (pd rt)` | — | Hierarchical 3-level IQR outlier detection (`handle_outliers`). Group cols/min_samples/strategy `not recorded`. |
| 3 | Cleaning: Outliers | `Hierarchical Drop Outliers` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas` (`DIFF`), `polars (native)` (`DIFF`), `polars (pd rt)` (`DIFF`) | — | Hierarchical 3-level IQR outlier dropping (`drop_outliers`). Exact params `not recorded`. |
| 4 | Cleaning: Imputation | `Global Imputation (Median + Mode)` | 10k, 100k, 500k | `bynat (native)` | `feature-engine` (10k & 500k), `pandas`, `polars (native)`, `polars (pd rt)` | `feature-engine` **ERROR** at 100k; no `pure-Py` | Combined global median + mode imputation (`CategoricalImputer(imputation_method="frequent")` on `dept`). |
| 5 | Cleaning: Imputation | `Hierarchical Median Imputation` | 10k, 100k, 500k | `bynat (native)` | `pandas`, `polars (native)`, `polars (pd rt)` | No `bynat (pure-Py)`, no `feature-engine` | Hierarchical median imputation. Hierarchy levels/fallback `not recorded`. |
| 6 | Cleaning: Imputation | `Hierarchical Mode Imputation` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas` (10k `DIFF`), `polars (native)`, `polars (pd rt)` | No `feature-engine` | Hierarchical mode imputation (tie-breaker `not recorded`). |
| 7 | Cleaning: Text | `Extract Keywords (remove=False)` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas` | `polars (native)` & `polars (pd rt)` **ERROR** (all 3 sizes) | Keyword extraction with word-boundary look-around pattern `(?<!\w)...(?!\w)`, `remove_extracted=False`. Keyword list `not recorded`. |
| 8 | Cleaning: Text | `Extract Keywords (remove=True)` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas` | `polars (native)` & `polars (pd rt)` **ERROR** (all 3 sizes) | Same as #7 with `remove_extracted=True`. |
| 9 | Cleaning: Columns | `Column Tidying Pipeline` | 10k, 100k, 500k | `bynat (native)` | `feature-engine`, `pandas`, `polars (native)`, `polars (pd rt)` | No `bynat (pure-Py)` | Exact column-tidying operations `not recorded`. |
| 10 | Cleaning: Columns | `Skrub Cleaner vs. bynat Tidying` | 10k, 100k, 500k | `bynat (tidying)` | `skrub (Cleaner)` | — | Separate pair comparing `skrub.Cleaner` against `bynat` tidying (`O(N)` vs. `O(1)`). |
| 11 | Profiling | `Full Data Profiling` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas`, `polars (native)`, `polars (pd rt)`, `skrub (TableReport)` (10k & 100k) | `skrub (TableReport)` **missing at 500k** | Eager `bynat.profiling.profile(df)` vs. manual pandas/polars vs. lazy `skrub.TableReport(df)` constructor. |
| 12 | Validation | `6-Rule Schema Validation` | 10k, 100k, 500k | `bynat (native)`, `bynat (pure-Py)` | `pandas`, `pandera (lazy)`, `polars (native)`, `polars (pd rt)` | — | Composite 6-rule validation. Exact 6 rules `not recorded`. |
| 13 | Validation (Micro) | `Validation Micro: NumericRange` | 100k, 500k | `bynat (native)` | `pandas`, `pandera (lazy)`, `polars (native)` | No 10k, no `pure-Py`, no `polars (pd rt)` | Single-rule numeric range check. Bounds/missing policy `not recorded`. |
| 14 | Validation (Micro) | `Validation Micro: Matches (Regex)` | 100k, 500k | `bynat (native)` | `pandas`, `pandera (lazy)`, `polars (native)` | No 10k, no `pure-Py`, no `polars (pd rt)` | Single-rule regex match check. Pattern `not recorded`. |
| 15 | Validation (Micro) | `Validation Micro: AllowedValues` | 100k, 500k | `bynat (native)` | `pandas`, `pandera (lazy)`, `polars (native)` | No 10k, no `pure-Py`, no `polars (pd rt)` | Single-rule allowed-set membership check. Set size `not recorded`. |
| 16 | Validation (Micro) | `Validation Micro: Unique` | 100k, 500k | `bynat (native)` | `pandas`, `pandera (lazy)`, `polars (native)` | No 10k, no `pure-Py`, no `polars (pd rt)` | Single-rule uniqueness check. Column cardinality `not recorded`. |
| 17 | Analytics | `Analytics: Categorical Distribution` | 10k, 100k, 500k | `bynat (Analyzer)` | `pandas`, `polars (native)` | No `polars (pd rt)`, no `pure-Py` | Categorical distribution aggregation. Filter/orient params `not recorded`. |
| 18 | Analytics | `Analytics: Numerical Aggregation` | 10k, 100k, 500k | `bynat (Analyzer)` | `pandas`, `polars (native)` | No `polars (pd rt)`, no `pure-Py` | Numerical aggregation. Group/agg funcs `not recorded`. |
| 19 | Analytics | `Analytics: Histogram Bins` | 10k, 100k, 500k | `bynat (Analyzer)` | `pandas`, `polars (native)` | No `polars (pd rt)`, no `pure-Py` | Histogram binning. Bin count/edges `not recorded`. |
| 20 | Caching | `Cache: Cold Save (10k Keys)` | 10k keys | `bynat (CacheManager)` | `raw sqlite3`, `stdlib json` | Only 10k keys tested | Cold write of 10,000 keys. Key/value byte size `not recorded`. |
| 21 | Caching | `Cache: Incremental Update (+100 Keys)` | 10k keys | `bynat (CacheManager)` | `raw sqlite3`, `stdlib json` | Only 10k keys tested | Incremental save adding +100 keys on top of 10,000 existing keys. |

**`bynat` Subsystems / Methods Not Covered by This PDF:** `fill_missing_from`, `truncate_after_substring`, `categorize_by_reference`, `split_list_objects`, `melt_transform_pivot`, `get_hierarchical_stats`, `Analyzer.get_time_series`, `Analyzer.get_kpi_value`, `Validation` rules `RequiredColumns`/`NotNull`/`DType`/`Custom`, `suggest_rules`, all `bynat.cleaning.enrich` pipelines (translation, geocoding, currency, NLP), and CSV/JSON/SQL I/O (`read_csv`, `read_json`, `save_to_json`, `save_to_sql`).

---

## 5. Complete Measurements

**Shared Environment for ALL Tables Below:** Branch `dev @ 1ee28aa`, `bynat 0.7.0` (`Native kernels: True (loaded)`), `Windows-10-10.0.19045-SP0`, `Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz` (12 logical cores), Python `3.14.4`, `numpy 2.5.5`, `pandas 3.1.2`, `polars 2.2.0`, `skrub 0.12.0`, `feature-engine 1.9.4`, `pandera 0.37.1`; `2` warmups + `7` timed runs *(see Section 7 regarding `skrub` sample-size anomalies)*; times in **milliseconds (ms)**.

**Variant Class Key:** `BN-Native` = `bynat` with compiled C++20 kernels (`native` / `tidying` / `Analyzer` / `CacheManager`); `BN-Py` = `bynat (pure-Py)` fallback ablation; `Comp` = external library or stdlib baseline.

**Total Extracted Primary Records:** `87` (Table 3) + `51` (Table 4) + `67` (Table 5) + `33` (Table 6) = **238 primary records** (`225` timed + `13` runtime errors). Plus **21** ablation rows (Table 7), **37** scaling regression rows (Table 8), **25** high-CV rows (Table 9), and **46** populated Figure 1 cells.

### 5.1 Cleaning: Outliers and Imputation (Table 3, pp. 3–5 — 87 rows)

#### Global Drop Outliers (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 3.23 | 0.31 | 3.02 | [2.94, 3.51] | 9.5% | 1.00x | — / — | OK | Baseline |
| 10,000 | `feature-engine` | Comp | 6.22 | 0.39 | 6.14 | [5.86, 6.58] | 6.2% | 1.93x | < 0.001 / < 0.001 | DIFF | Output differs (Sec. 9 #4) |
| 10,000 | `pandas` | Comp | 4.21 | 0.35 | 4.07 | [3.88, 4.54] | 8.4% | 1.30x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 2.69 | 0.38 | 2.63 | [2.34, 3.04] | 14.1% | 0.83x | 0.013 / 0.038 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 5.01 | 0.27 | 5.03 | [4.75, 5.26] | 5.5% | 1.55x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 14.40 | 2.48 | 15.40 | [12.11, 16.69] | 17.2% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 100,000 | `feature-engine` | Comp | 25.27 | 0.51 | 25.27 | [24.80, 25.74] | 2.0% | 1.75x | < 0.001 / < 0.001 | DIFF | Fig. 1 prints `1.76x`! |
| 100,000 | `pandas` | Comp | 17.69 | 1.87 | 17.40 | [15.97, 19.42] | 10.6% | 1.23x | 0.017 / 0.026 | OK | — |
| 100,000 | `polars (native)` | Comp | 7.22 | 0.33 | 7.25 | [6.91, 7.52] | 4.5% | 0.50x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (pd rt)` | Comp | 17.50 | 1.53 | 17.10 | [16.08, 18.92] | 8.8% | 1.22x | 0.018 / 0.026 | OK | Includes pandas round-trip |
| 500,000 | `bynat (native)` | BN-Native | 55.64 | 2.59 | 55.31 | [53.24, 58.04] | 4.7% | 1.00x | — / — | OK | Baseline |
| 500,000 | `feature-engine` | Comp | 115.76 | 5.80 | 112.87 | [110.39, 121.13] | 5.0% | 2.08x | < 0.001 / < 0.001 | DIFF | Output differs (Sec. 9 #4) |
| 500,000 | `pandas` | Comp | 63.94 | 1.76 | 63.83 | [62.31, 65.57] | 2.8% | 1.15x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 16.04 | 1.28 | 15.83 | [14.86, 17.23] | 8.0% | 0.29x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (pd rt)` | Comp | 60.27 | 2.41 | 60.12 | [58.04, 62.51] | 4.0% | 1.08x | 0.005 / 0.017 | OK | Includes pandas round-trip |

#### Hierarchical Handle Outliers (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 12.02 | 0.54 | 12.03 | [11.52, 12.52] | 4.5% | 1.00x | — / — | OK | Baseline |
| 10,000 | `bynat (pure-Py)` | BN-Py | 17.12 | 1.82 | 16.66 | [15.43, 18.80] | 10.6% | 1.42x | < 0.001 / < 0.001 | OK | Internal ablation |
| 10,000 | `pandas` | Comp | 26.82 | 0.77 | 26.99 | [26.11, 27.54] | 2.9% | 2.23x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 29.75 | 1.11 | 29.79 | [28.72, 30.78] | 3.7% | 2.48x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 36.00 | 1.32 | 35.73 | [34.78, 37.23] | 3.7% | 3.00x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 83.13 | 2.34 | 83.00 | [80.97, 85.30] | 2.8% | 1.00x | — / — | OK | Baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 96.90 | 2.92 | 96.60 | [94.20, 99.61] | 3.0% | 1.17x | < 0.001 / < 0.001 | OK | Internal ablation |
| 100,000 | `pandas` | Comp | 175.76 | 3.01 | 176.22 | [172.98, 178.55] | 1.7% | 2.11x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 187.50 | 3.37 | 188.00 | [184.38, 190.62] | 1.8% | 2.25x | < 0.001 / < 0.001 | OK | Fig. 1 & Exec. Summary print `2.26x`! |
| 100,000 | `polars (pd rt)` | Comp | 199.48 | 4.80 | 198.60 | [195.05, 203.92] | 2.4% | 2.40x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 500,000 | `bynat (native)` | BN-Native | 388.43 | 27.96 | 384.70 | [362.57, 414.29] | 7.2% | 1.00x | — / — | OK | Baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 522.53 | 31.55 | 515.27 | [493.36, 551.71] | 6.0% | 1.34x | < 0.001 / < 0.001 | OK | Table 7 prints `1.35x`! |
| 500,000 | `pandas` | Comp | 1056.20 | 130.28 | 997.80 | [935.71, 1176.68] | 12.3% | 2.72x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 1073.54 | 311.96 | 920.22 | [785.02, 1362.06] | 29.1% | 2.76x | 0.001 / < 0.001 | OK | CV > 15% (wide CI) |
| 500,000 | `polars (pd rt)` | Comp | 1011.98 | 58.99 | 1007.19 | [957.42, 1066.53] | 5.8% | 2.60x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |

#### Hierarchical Drop Outliers (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 12.00 | 0.60 | 12.34 | [11.44, 12.56] | 5.0% | 1.00x | — / — | OK | Baseline |
| 10,000 | `bynat (pure-Py)` | BN-Py | 24.31 | 4.54 | 23.98 | [20.11, 28.50] | 18.7% | 2.03x | < 0.001 / < 0.001 | OK | Internal ablation; CV > 15% |
| 10,000 | `pandas` | Comp | 37.85 | 2.14 | 38.09 | [35.87, 39.83] | 5.7% | 3.15x | < 0.001 / < 0.001 | DIFF | Manual loop order (Sec. 9 #4) |
| 10,000 | `polars (native)` | Comp | 37.84 | 5.07 | 38.51 | [33.16, 42.53] | 13.4% | 3.15x | < 0.001 / < 0.001 | DIFF | Manual loop order (Sec. 9 #4) |
| 10,000 | `polars (pd rt)` | Comp | 36.38 | 4.03 | 37.65 | [32.65, 40.10] | 11.1% | 3.03x | < 0.001 / < 0.001 | DIFF | Round-trip + DIFF |
| 100,000 | `bynat (native)` | BN-Native | 83.02 | 0.63 | 82.95 | [82.44, 83.60] | 0.8% | 1.00x | — / — | OK | Baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 100.40 | 2.72 | 99.91 | [97.88, 102.91] | 2.7% | 1.21x | < 0.001 / < 0.001 | OK | Internal ablation |
| 100,000 | `pandas` | Comp | 185.59 | 3.67 | 184.93 | [182.20, 188.99] | 2.0% | 2.24x | < 0.001 / < 0.001 | DIFF | ≈0.14% rows diff (88,371 vs 88,244) |
| 100,000 | `polars (native)` | Comp | 189.11 | 8.90 | 189.28 | [180.88, 197.35] | 4.7% | 2.28x | < 0.001 / < 0.001 | DIFF | Manual loop order (Sec. 9 #4) |
| 100,000 | `polars (pd rt)` | Comp | 197.79 | 4.22 | 198.17 | [193.89, 201.70] | 2.1% | 2.38x | < 0.001 / < 0.001 | DIFF | Round-trip + DIFF |
| 500,000 | `bynat (native)` | BN-Native | 388.89 | 17.48 | 383.98 | [372.73, 405.05] | 4.5% | 1.00x | — / — | OK | Baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 423.74 | 6.75 | 422.36 | [417.49, 429.99] | 1.6% | 1.09x | 0.001 / 0.011 | OK | Internal ablation |
| 500,000 | `pandas` | Comp | 1061.84 | 44.46 | 1060.65 | [1020.73, 1102.96] | 4.2% | 2.73x | < 0.001 / < 0.001 | DIFF | Manual loop order (Sec. 9 #4) |
| 500,000 | `polars (native)` | Comp | 1001.27 | 115.97 | 944.77 | [894.02, 1108.52] | 11.6% | 2.58x | < 0.001 / < 0.001 | DIFF | Manual loop order (Sec. 9 #4) |
| 500,000 | `polars (pd rt)` | Comp | 1111.73 | 112.08 | 1111.74 | [1008.08, 1215.38] | 10.1% | 2.86x | < 0.001 / < 0.001 | DIFF | Round-trip + DIFF |

#### Global Imputation (Median + Mode) (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 7.75 | 1.26 | 7.42 | [6.58, 8.92] | 16.3% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 10,000 | `feature-engine` | Comp | 5.68 | 0.13 | 5.71 | [5.56, 5.80] | 2.3% | 0.73x | 0.005 / < 0.001 | OK | — |
| 10,000 | `pandas` | Comp | 2.65 | 0.10 | 2.70 | [2.56, 2.74] | 3.8% | 0.34x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 1.13 | 0.15 | 1.07 | [0.99, 1.26] | 13.0% | 0.14x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 3.55 | 0.20 | 3.54 | [3.36, 3.74] | 5.7% | 0.46x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 33.44 | 0.81 | 33.88 | [32.69, 34.19] | 2.4% | 1.00x | — / — | OK | Baseline |
| 100,000 | `feature-engine` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ValueError: The variable dept contai` (Sec. 9 #3: multiple frequent categories) |
| 100,000 | `pandas` | Comp | 13.84 | 0.42 | 13.96 | [13.45, 14.23] | 3.0% | 0.41x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 3.02 | 0.47 | 3.07 | [2.58, 3.46] | 15.7% | 0.09x | < 0.001 / < 0.001 | OK | CV > 15% |
| 100,000 | `polars (pd rt)` | Comp | 13.62 | 1.12 | 13.59 | [12.57, 14.66] | 8.3% | 0.41x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 500,000 | `bynat (native)` | BN-Native | 155.87 | 0.98 | 155.57 | [154.96, 156.78] | 0.6% | 1.00x | — / — | OK | Baseline |
| 500,000 | `feature-engine` | Comp | 111.42 | 4.81 | 108.49 | [106.98, 115.87] | 4.3% | 0.71x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `pandas` | Comp | 68.92 | 0.96 | 68.52 | [68.04, 69.81] | 1.4% | 0.44x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 11.51 | 1.74 | 10.52 | [9.90, 13.11] | 15.1% | 0.07x | < 0.001 / < 0.001 | OK | CV > 15% |
| 500,000 | `polars (pd rt)` | Comp | 51.94 | 3.98 | 50.61 | [48.25, 55.62] | 7.7% | 0.33x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |

#### Hierarchical Median Imputation (12 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 25.42 | 3.44 | 25.06 | [22.24, 28.61] | 13.5% | 1.00x | — / — | OK | Baseline |
| 10,000 | `pandas` | Comp | 18.39 | 2.98 | 16.81 | [15.64, 21.15] | 16.2% | 0.72x | 0.002 / 0.004 | OK | CV > 15% |
| 10,000 | `polars (native)` | Comp | 6.01 | 1.20 | 5.89 | [4.90, 7.12] | 19.9% | 0.24x | < 0.001 / < 0.001 | OK | CV > 15% |
| 10,000 | `polars (pd rt)` | Comp | 8.85 | 0.71 | 9.14 | [8.19, 9.51] | 8.1% | 0.35x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 99.92 | 2.48 | 100.37 | [97.63, 102.22] | 2.5% | 1.00x | — / — | OK | Baseline |
| 100,000 | `pandas` | Comp | 92.67 | 4.55 | 90.82 | [88.46, 96.88] | 4.9% | 0.93x | 0.005 / 0.007 | OK | — |
| 100,000 | `polars (native)` | Comp | 20.18 | 0.66 | 20.06 | [19.56, 20.79] | 3.3% | 0.20x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (pd rt)` | Comp | 29.68 | 1.53 | 29.91 | [28.26, 31.10] | 5.2% | 0.30x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 500,000 | `bynat (native)` | BN-Native | 529.27 | 13.37 | 526.74 | [516.90, 541.64] | 2.5% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 517.76 | 26.22 | 505.03 | [493.51, 542.01] | 5.1% | 0.98x | 0.328 / 0.165 | OK | NS (both tests) |
| 500,000 | `polars (native)` | Comp | 87.44 | 8.58 | 84.31 | [79.51, 95.38] | 9.8% | 0.17x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (pd rt)` | Comp | 135.38 | 7.63 | 133.67 | [128.32, 142.43] | 5.6% | 0.26x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |

#### Hierarchical Mode Imputation (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 36.87 | 1.62 | 37.81 | [35.37, 38.37] | 4.4% | 1.00x | — / — | OK | Baseline |
| 10,000 | `bynat (pure-Py)` | BN-Py | 58.46 | 3.61 | 59.43 | [55.12, 61.80] | 6.2% | 1.59x | < 0.001 / < 0.001 | OK | Internal ablation |
| 10,000 | `pandas` | Comp | 77.60 | 7.70 | 76.10 | [70.48, 84.72] | 9.9% | 2.10x | < 0.001 / < 0.001 | DIFF | Reason **not explained** in Sec. 9 |
| 10,000 | `polars (native)` | Comp | 18.47 | 1.69 | 18.23 | [16.90, 20.03] | 9.2% | 0.50x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 19.45 | 1.30 | 18.99 | [18.25, 20.65] | 6.7% | 0.53x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 145.52 | 3.32 | 144.96 | [142.44, 148.59] | 2.3% | 1.00x | — / — | OK | Baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 172.91 | 4.76 | 170.94 | [168.50, 177.31] | 2.8% | 1.19x | < 0.001 / < 0.001 | OK | Internal ablation |
| 100,000 | `pandas` | Comp | 201.34 | 2.30 | 202.46 | [199.21, 203.47] | 1.1% | 1.38x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 62.93 | 2.61 | 63.91 | [60.52, 65.34] | 4.1% | 0.43x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (pd rt)` | Comp | 113.96 | 24.25 | 106.92 | [91.53, 136.39] | 21.3% | 0.78x | 0.013 / 0.026 | OK | Round-trip; CV > 15% |
| 500,000 | `bynat (native)` | BN-Native | 897.21 | 85.78 | 918.26 | [817.87, 976.55] | 9.6% | 1.00x | — / — | OK | Baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 842.52 | 115.04 | 792.69 | [736.12, 948.92] | 13.7% | 0.94x | 0.335 / 0.128 | OK | Internal ablation; NS |
| 500,000 | `pandas` | Comp | 1105.48 | 147.86 | 1050.85 | [968.74, 1242.23] | 13.4% | 1.23x | 0.010 / 0.004 | OK | — |
| 500,000 | `polars (native)` | Comp | 317.57 | 17.60 | 308.17 | [301.29, 333.84] | 5.5% | 0.35x | < 0.001 / < 0.001 | OK | *(Table 3 cont. on p. 5)* |
| 500,000 | `polars (pd rt)` | Comp | 377.81 | 45.68 | 356.86 | [335.56, 420.05] | 12.1% | 0.42x | < 0.001 / < 0.001 | OK | *(Table 3 cont. on p. 5)* |

---

### 5.2 Cleaning: Text Extraction and Column Operations (Table 4, pp. 5–6 — 51 rows)

#### Extract Keywords (remove=False) (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 25.72 | 0.68 | 25.65 | [25.09, 26.35] | 2.6% | 1.00x | — / — | OK | Baseline |
| 10,000 | `bynat (pure-Py)` | BN-Py | 118.17 | 1.89 | 118.43 | [116.42, 119.92] | 1.6% | 4.59x | < 0.001 / < 0.001 | OK | Internal ablation |
| 10,000 | `pandas` | Comp | 11.88 | 0.56 | 11.71 | [11.36, 12.40] | 4.7% | 0.46x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 10,000 | `polars (pd rt)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 100,000 | `bynat (native)` | BN-Native | 301.63 | 29.40 | 301.50 | [274.44, 328.81] | 9.7% | 1.00x | — / — | OK | Baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 1341.61 | 135.19 | 1355.75 | [1216.59, 1466.64] | 10.1% | 4.45x | < 0.001 / < 0.001 | OK | Internal ablation |
| 100,000 | `pandas` | Comp | 103.77 | 1.92 | 103.11 | [101.99, 105.54] | 1.8% | 0.34x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 100,000 | `polars (pd rt)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 500,000 | `bynat (native)` | BN-Native | 1378.70 | 20.16 | 1372.34 | [1360.06, 1397.34] | 1.5% | 1.00x | — / — | OK | Baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 5960.49 | 112.17 | 5927.23 | [5856.76, 6064.23] | 1.9% | 4.32x | < 0.001 / < 0.001 | OK | Internal ablation |
| 500,000 | `pandas` | Comp | 561.69 | 12.20 | 558.58 | [550.40, 572.97] | 2.2% | 0.41x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 500,000 | `polars (pd rt)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |

#### Extract Keywords (remove=True) (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 77.41 | 3.08 | 76.61 | [74.56, 80.26] | 4.0% | 1.00x | — / — | OK | Baseline |
| 10,000 | `bynat (pure-Py)` | BN-Py | 205.17 | 16.23 | 201.75 | [190.17, 220.18] | 7.9% | 2.65x | < 0.001 / < 0.001 | OK | Internal ablation |
| 10,000 | `pandas` | Comp | 65.75 | 8.79 | 62.10 | [57.62, 73.88] | 13.4% | 0.85x | 0.012 / 0.026 | OK | `pandas` faster at 10k! |
| 10,000 | `polars (native)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 10,000 | `polars (pd rt)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 100,000 | `bynat (native)` | BN-Native | 368.38 | 30.99 | 364.58 | [339.72, 397.03] | 8.4% | 1.00x | — / — | OK | Baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 1314.96 | 28.37 | 1307.27 | [1288.71, 1341.20] | 2.2% | 3.57x | < 0.001 / < 0.001 | OK | Internal ablation |
| 100,000 | `pandas` | Comp | 591.06 | 4.84 | 589.62 | [586.58, 595.53] | 0.8% | 1.60x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 100,000 | `polars (pd rt)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 500,000 | `bynat (native)` | BN-Native | 1816.36 | 60.78 | 1791.37 | [1760.15, 1872.58] | 3.3% | 1.00x | — / — | OK | Baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 6373.89 | 84.33 | 6400.77 | [6295.90, 6451.89] | 1.3% | 3.51x | < 0.001 / < 0.001 | OK | Internal ablation |
| 500,000 | `pandas` | Comp | 2998.93 | 24.38 | 3002.65 | [2976.38, 3021.47] | 0.8% | 1.65x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |
| 500,000 | `polars (pd rt)` | Comp | ERROR | — | — | — | — | — | — | NO | `ERROR: ComputeError: regex error: regex par` |

#### Column Tidying Pipeline (15 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 2.03 | 0.20 | 1.98 | [1.84, 2.22] | 10.1% | 1.00x | — / — | OK | Baseline |
| 10,000 | `feature-engine` | Comp | 1.61 | 0.13 | 1.54 | [1.49, 1.73] | 8.0% | 0.80x | 0.001 / < 0.001 | OK | — |
| 10,000 | `pandas` | Comp | 1.91 | 0.12 | 1.85 | [1.80, 2.02] | 6.4% | 0.94x | 0.225 / 0.259 | OK | NS (both tests) |
| 10,000 | `polars (native)` | Comp | 0.46 | 0.04 | 0.45 | [0.42, 0.49] | 9.1% | 0.23x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 4.01 | 0.17 | 3.95 | [3.85, 4.17] | 4.3% | 1.98x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 1.96 | 0.11 | 1.92 | [1.86, 2.06] | 5.4% | 1.00x | — / — | OK | Baseline |
| 100,000 | `feature-engine` | Comp | 7.07 | 0.40 | 6.89 | [6.70, 7.44] | 5.7% | 3.61x | < 0.001 / < 0.001 | OK | *(Table 4 cont. on p. 6)* |
| 100,000 | `pandas` | Comp | 1.86 | 0.11 | 1.84 | [1.76, 1.96] | 5.7% | 0.95x | 0.102 / 0.097 | OK | NS (both tests) |
| 100,000 | `polars (native)` | Comp | 0.50 | 0.09 | 0.47 | [0.42, 0.58] | 17.5% | 0.26x | < 0.001 / < 0.001 | OK | CV > 15%; Fig. 1 prints `0.25x`! |
| 100,000 | `polars (pd rt)` | Comp | 8.25 | 0.93 | 8.08 | [7.39, 9.10] | 11.2% | 4.21x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 500,000 | `bynat (native)` | BN-Native | 1.90 | 0.18 | 1.84 | [1.74, 2.07] | 9.3% | 1.00x | — / — | OK | Baseline |
| 500,000 | `feature-engine` | Comp | 31.26 | 1.32 | 32.15 | [30.04, 32.48] | 4.2% | 16.42x | < 0.001 / < 0.001 | OK | Scales $O(N)$ vs. metadata-only $O(1)$ |
| 500,000 | `pandas` | Comp | 1.99 | 0.35 | 1.76 | [1.67, 2.32] | 17.7% | 1.05x | 0.558 / 0.620 | OK | NS (both tests); CV > 15% |
| 500,000 | `polars (native)` | Comp | 0.47 | 0.03 | 0.46 | [0.44, 0.50] | 7.2% | 0.24x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (pd rt)` | Comp | 26.28 | 1.50 | 25.80 | [24.90, 27.67] | 5.7% | 13.81x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |

#### Skrub Cleaner vs. bynat Tidying (6 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (tidying)` | BN-Native | 1.92 | 0.12 | 1.86 | [1.81, 2.04] | 6.4% | 1.00x | — / — | OK | Metadata-only baseline |
| 10,000 | `skrub (Cleaner)` | Comp | 102.90 | 14.66 | 111.91 | [84.69, 121.11] | 14.3% | 53.51x | < 0.001 / 0.003 | OK | Non-equivalent $O(N)$ op; CI/MW $p$ match $n=5$ |
| 100,000 | `bynat (tidying)` | BN-Native | 1.88 | 0.06 | 1.86 | [1.83, 1.94] | 3.0% | 1.00x | — / — | OK | Metadata-only baseline |
| 100,000 | `skrub (Cleaner)` | Comp | 481.43 | 11.83 | 484.93 | [466.73, 496.12] | 2.5% | 255.80x | < 0.001 / 0.003 | OK | Non-equivalent $O(N)$ op; CI/MW $p$ match $n=5$ |
| 500,000 | `bynat (tidying)` | BN-Native | 1.99 | 0.31 | 1.88 | [1.71, 2.28] | 15.5% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 500,000 | `skrub (Cleaner)` | Comp | 2151.72 | 14.48 | 2155.86 | [2133.74, 2169.70] | 0.7% | 1079.35x | < 0.001 / 0.003 | OK | Non-equivalent $O(N)$ op; CI/MW $p$ match $n=5$ |

---

### 5.3 Data Profiling and Schema Validation (Table 5, pp. 6–7 — 67 rows)

#### Full Data Profiling (17 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 15.88 | 0.54 | 15.70 | [15.38, 16.38] | 3.4% | 1.00x | — / — | OK | Eager baseline |
| 10,000 | `bynat (pure-Py)` | BN-Py | 16.76 | 0.58 | 16.79 | [16.22, 17.30] | 3.5% | 1.05x | 0.012 / 0.011 | OK | Table 7 prints `1.06x`! |
| 10,000 | `pandas` | Comp | 21.85 | 1.76 | 21.27 | [20.23, 23.48] | 8.0% | 1.38x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 8.43 | 0.79 | 8.53 | [7.70, 9.16] | 9.3% | 0.53x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 10.38 | 0.54 | 10.27 | [9.89, 10.88] | 5.2% | 0.65x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 10,000 | `skrub (TableReport)` | Comp | 0.04 | 0.00 | 0.04 | [0.03, 0.05] | 6.0% | 0.00x | < 0.001 / 0.017 | OK | **Lazy constructor**; MW $p$ matches $n=3$ |
| 100,000 | `bynat (native)` | BN-Native | 99.17 | 4.99 | 97.45 | [94.55, 103.79] | 5.0% | 1.00x | — / — | OK | Eager baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 95.11 | 3.11 | 95.07 | [92.23, 97.98] | 3.3% | 0.96x | 0.098 / 0.026 | OK | **Tests disagree** (Welch NS, MW sig) |
| 100,000 | `pandas` | Comp | 113.21 | 2.53 | 112.83 | [110.87, 115.55] | 2.2% | 1.14x | < 0.001 / 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 33.59 | 1.01 | 33.44 | [32.66, 34.52] | 3.0% | 0.34x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (pd rt)` | Comp | 37.23 | 1.05 | 37.25 | [36.26, 38.20] | 2.8% | 0.38x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `skrub (TableReport)` | Comp | 0.04 | 0.01 | 0.03 | [0.02, 0.05] | 14.4% | 0.00x | < 0.001 / 0.017 | OK | **Lazy constructor**; CI/MW $p$ match $n=3$ |
| 500,000 | `bynat (native)` | BN-Native | 617.50 | 52.38 | 597.85 | [569.06, 665.95] | 8.5% | 1.00x | — / — | OK | Eager baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 588.17 | 10.81 | 584.86 | [578.17, 598.16] | 1.8% | 0.95x | 0.193 / 0.053 | OK | Internal ablation; NS |
| 500,000 | `pandas` | Comp | 696.06 | 42.98 | 675.30 | [656.31, 735.82] | 6.2% | 1.13x | 0.010 / 0.011 | OK | — |
| 500,000 | `polars (native)` | Comp | 134.87 | 3.07 | 133.69 | [132.02, 137.71] | 2.3% | 0.22x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (pd rt)` | Comp | 151.14 | 5.02 | 149.66 | [146.50, 155.79] | 3.3% | 0.24x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |

*(Note: `skrub (TableReport)` at `500,000` rows is omitted from Table 5 with no explanation.)*

#### 6-Rule Schema Validation (18 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (native)` | BN-Native | 19.40 | 3.58 | 18.98 | [16.09, 22.71] | 18.4% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 10,000 | `bynat (pure-Py)` | BN-Py | 19.26 | 2.13 | 18.29 | [17.28, 21.23] | 11.1% | 0.99x | 0.929 / 0.620 | OK | Internal ablation; NS |
| 10,000 | `pandas` | Comp | 7.99 | 0.66 | 7.87 | [7.38, 8.60] | 8.2% | 0.41x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `pandera (lazy)` | Comp | 59.77 | 2.82 | 61.03 | [57.16, 62.38] | 4.7% | 3.08x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 1.35 | 0.16 | 1.40 | [1.20, 1.49] | 11.7% | 0.07x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (pd rt)` | Comp | 4.91 | 0.08 | 4.94 | [4.84, 4.98] | 1.5% | 0.25x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 100,000 | `bynat (native)` | BN-Native | 151.29 | 5.05 | 149.23 | [146.62, 155.96] | 3.3% | 1.00x | — / — | OK | Baseline |
| 100,000 | `bynat (pure-Py)` | BN-Py | 149.74 | 1.60 | 149.36 | [148.25, 151.22] | 1.1% | 0.99x | 0.463 / 0.901 | OK | Internal ablation; NS |
| 100,000 | `pandas` | Comp | 61.57 | 0.92 | 61.43 | [60.72, 62.42] | 1.5% | 0.41x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `pandera (lazy)` | Comp | 211.55 | 8.96 | 205.84 | [203.26, 219.83] | 4.2% | 1.40x | < 0.001 / < 0.001 | OK | *(Table 5 cont. on p. 7)* |
| 100,000 | `polars (native)` | Comp | 4.54 | 0.29 | 4.48 | [4.28, 4.81] | 6.3% | 0.03x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (pd rt)` | Comp | 30.88 | 1.27 | 30.57 | [29.70, 32.06] | 4.1% | 0.20x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |
| 500,000 | `bynat (native)` | BN-Native | 704.51 | 4.62 | 705.56 | [700.24, 708.79] | 0.7% | 1.00x | — / — | OK | Baseline |
| 500,000 | `bynat (pure-Py)` | BN-Py | 715.84 | 10.53 | 717.04 | [706.10, 725.58] | 1.5% | 1.02x | 0.031 / 0.073 | OK | **Tests disagree** (Welch sig, MW NS) |
| 500,000 | `pandas` | Comp | 305.22 | 5.88 | 304.88 | [299.78, 310.66] | 1.9% | 0.43x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `pandera (lazy)` | Comp | 891.73 | 11.53 | 886.32 | [881.07, 902.39] | 1.3% | 1.27x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 19.86 | 1.88 | 19.02 | [18.11, 21.60] | 9.5% | 0.03x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (pd rt)` | Comp | 152.31 | 15.12 | 146.22 | [138.33, 166.29] | 9.9% | 0.22x | < 0.001 / < 0.001 | OK | Includes pandas round-trip |

#### Validation Micro: NumericRange (8 rows — 10,000 rows not tested)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 100,000 | `bynat (native)` | BN-Native | 30.14 | 0.66 | 30.39 | [29.53, 30.75] | 2.2% | 1.00x | — / — | OK | Baseline |
| 100,000 | `pandas` | Comp | 0.84 | 0.09 | 0.80 | [0.76, 0.92] | 10.5% | 0.03x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `pandera (lazy)` | Comp | 17.72 | 0.88 | 17.45 | [16.91, 18.54] | 5.0% | 0.59x | < 0.001 / < 0.001 | OK | `pandera` faster |
| 100,000 | `polars (native)` | Comp | 0.73 | 0.05 | 0.72 | [0.68, 0.78] | 7.5% | 0.02x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `bynat (native)` | BN-Native | 142.65 | 2.48 | 143.04 | [140.36, 144.95] | 1.7% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 1.83 | 0.19 | 1.78 | [1.66, 2.01] | 10.2% | 0.01x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `pandera (lazy)` | Comp | 53.63 | 1.35 | 53.18 | [52.38, 54.88] | 2.5% | 0.38x | < 0.001 / < 0.001 | OK | `pandera` faster |
| 500,000 | `polars (native)` | Comp | 1.43 | 0.07 | 1.42 | [1.36, 1.49] | 5.0% | 0.01x | < 0.001 / < 0.001 | OK | — |

#### Validation Micro: Matches (Regex) (8 rows — 10,000 rows not tested)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 100,000 | `bynat (native)` | BN-Native | 78.69 | 1.43 | 78.88 | [77.37, 80.02] | 1.8% | 1.00x | — / — | OK | Baseline |
| 100,000 | `pandas` | Comp | 50.80 | 1.88 | 50.16 | [49.07, 52.54] | 3.7% | 0.65x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `pandera (lazy)` | Comp | 81.42 | 1.57 | 80.80 | [79.98, 82.87] | 1.9% | 1.03x | 0.005 / 0.007 | OK | — |
| 100,000 | `polars (native)` | Comp | 3.53 | 0.31 | 3.40 | [3.25, 3.81] | 8.7% | 0.04x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `bynat (native)` | BN-Native | 384.63 | 10.55 | 387.70 | [374.87, 394.38] | 2.7% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 267.28 | 31.28 | 254.26 | [238.36, 296.21] | 11.7% | 0.69x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `pandera (lazy)` | Comp | 383.22 | 21.85 | 376.84 | [363.00, 403.43] | 5.7% | 1.00x | 0.881 / 0.710 | OK | NS (statistical tie) |
| 500,000 | `polars (native)` | Comp | 16.36 | 2.56 | 15.41 | [13.99, 18.72] | 15.6% | 0.04x | < 0.001 / < 0.001 | OK | CV > 15% |

#### Validation Micro: AllowedValues (8 rows — 10,000 rows not tested)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 100,000 | `bynat (native)` | BN-Native | 34.00 | 0.81 | 33.78 | [33.25, 34.75] | 2.4% | 1.00x | — / — | OK | Baseline |
| 100,000 | `pandas` | Comp | 6.40 | 0.62 | 6.20 | [5.83, 6.97] | 9.7% | 0.19x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `pandera (lazy)` | Comp | 39.12 | 0.90 | 38.72 | [38.29, 39.96] | 2.3% | 1.15x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 2.13 | 0.29 | 2.01 | [1.87, 2.40] | 13.4% | 0.06x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `bynat (native)` | BN-Native | 324.40 | 92.46 | 348.84 | [238.89, 409.91] | 28.5% | 1.00x | — / — | OK | CV > 15% (9.5× jump from 100k!) |
| 500,000 | `pandas` | Comp | 29.30 | 1.30 | 28.73 | [28.10, 30.50] | 4.4% | 0.09x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `pandera (lazy)` | Comp | 178.30 | 19.16 | 171.21 | [160.58, 196.02] | 10.7% | 0.55x | 0.005 / 0.002 | OK | `pandera` faster at 500k! |
| 500,000 | `polars (native)` | Comp | 7.87 | 0.83 | 7.58 | [7.11, 8.64] | 10.5% | 0.02x | < 0.001 / < 0.001 | OK | — |

#### Validation Micro: Unique (8 rows — 10,000 rows not tested)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 100,000 | `bynat (native)` | BN-Native | 3.44 | 0.56 | 3.30 | [2.92, 3.96] | 16.4% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 100,000 | `pandas` | Comp | 1.84 | 0.47 | 1.65 | [1.40, 2.27] | 25.6% | 0.53x | < 0.001 / < 0.001 | OK | CV > 15% |
| 100,000 | `pandera (lazy)` | Comp | 44.02 | 1.07 | 43.96 | [43.03, 45.01] | 2.4% | 12.80x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 3.45 | 0.04 | 3.46 | [3.41, 3.49] | 1.2% | 1.00x | 0.961 / 0.073 | OK | **NS (statistical tie — counted as win in At a Glance!)** |
| 500,000 | `bynat (native)` | BN-Native | 19.67 | 2.57 | 19.12 | [17.30, 22.04] | 13.0% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 10.31 | 0.66 | 10.28 | [9.70, 10.92] | 6.4% | 0.52x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `pandera (lazy)` | Comp | 248.27 | 11.86 | 246.11 | [237.31, 259.24] | 4.8% | 12.62x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 20.05 | 0.81 | 20.11 | [19.30, 20.81] | 4.1% | 1.02x | 0.716 / 0.259 | OK | NS (statistical tie) |

---

### 5.4 Analytics and Persistent Caching (Table 6, p. 8 — 33 rows)

#### Analytics: Categorical Distribution (9 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (Analyzer)` | BN-Native | 3.91 | 0.71 | 3.61 | [3.26, 4.57] | 18.1% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 10,000 | `pandas` | Comp | 0.97 | 0.05 | 0.96 | [0.92, 1.01] | 5.0% | 0.25x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 0.66 | 0.19 | 0.58 | [0.49, 0.83] | 28.3% | 0.17x | < 0.001 / < 0.001 | OK | CV > 15% |
| 100,000 | `bynat (Analyzer)` | BN-Native | 6.11 | 0.60 | 6.24 | [5.55, 6.67] | 9.9% | 1.00x | — / — | OK | Baseline |
| 100,000 | `pandas` | Comp | 2.93 | 0.39 | 2.72 | [2.57, 3.29] | 13.3% | 0.48x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 2.55 | 0.60 | 2.34 | [1.99, 3.11] | 23.6% | 0.42x | < 0.001 / < 0.001 | OK | CV > 15% |
| 500,000 | `bynat (Analyzer)` | BN-Native | 13.94 | 0.44 | 13.78 | [13.52, 14.35] | 3.2% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 11.12 | 0.73 | 10.76 | [10.44, 11.79] | 6.6% | 0.80x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 8.97 | 0.45 | 8.86 | [8.55, 9.38] | 5.0% | 0.64x | < 0.001 / < 0.001 | OK | — |

#### Analytics: Numerical Aggregation (9 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (Analyzer)` | BN-Native | 3.11 | 0.06 | 3.10 | [3.05, 3.17] | 2.0% | 1.00x | — / — | OK | Baseline |
| 10,000 | `pandas` | Comp | 2.22 | 0.06 | 2.24 | [2.16, 2.27] | 2.8% | 0.71x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 0.97 | 0.05 | 0.97 | [0.92, 1.01] | 5.3% | 0.31x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `bynat (Analyzer)` | BN-Native | 6.27 | 0.71 | 6.05 | [5.61, 6.92] | 11.3% | 1.00x | — / — | OK | Baseline |
| 100,000 | `pandas` | Comp | 4.89 | 0.31 | 4.82 | [4.60, 5.17] | 6.4% | 0.78x | 0.001 / < 0.001 | OK | — |
| 100,000 | `polars (native)` | Comp | 2.07 | 0.48 | 1.90 | [1.63, 2.52] | 23.2% | 0.33x | < 0.001 / < 0.001 | OK | CV > 15% |
| 500,000 | `bynat (Analyzer)` | BN-Native | 21.75 | 1.18 | 21.75 | [20.66, 22.85] | 5.4% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 18.96 | 0.51 | 18.85 | [18.49, 19.43] | 2.7% | 0.87x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 6.46 | 0.66 | 6.15 | [5.84, 7.07] | 10.2% | 0.30x | < 0.001 / < 0.001 | OK | — |

#### Analytics: Histogram Bins (9 rows)

| Rows | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (Analyzer)` | BN-Native | 1.43 | 0.25 | 1.32 | [1.20, 1.65] | 17.3% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 10,000 | `pandas` | Comp | 0.49 | 0.02 | 0.48 | [0.47, 0.51] | 4.5% | 0.34x | < 0.001 / < 0.001 | OK | — |
| 10,000 | `polars (native)` | Comp | 0.53 | 0.07 | 0.49 | [0.46, 0.60] | 13.4% | 0.37x | < 0.001 / < 0.001 | OK | — |
| 100,000 | `bynat (Analyzer)` | BN-Native | 3.73 | 1.11 | 3.90 | [2.71, 4.76] | 29.6% | 1.00x | — / — | OK | Baseline; CV > 15% |
| 100,000 | `pandas` | Comp | 1.68 | 0.48 | 1.51 | [1.24, 2.12] | 28.6% | 0.45x | 0.002 / 0.001 | OK | CV > 15% |
| 100,000 | `polars (native)` | Comp | 1.45 | 0.07 | 1.44 | [1.38, 1.51] | 5.0% | 0.39x | 0.002 / < 0.001 | OK | — |
| 500,000 | `bynat (Analyzer)` | BN-Native | 7.56 | 0.24 | 7.55 | [7.34, 7.79] | 3.2% | 1.00x | — / — | OK | Baseline |
| 500,000 | `pandas` | Comp | 5.64 | 0.32 | 5.53 | [5.34, 5.93] | 5.7% | 0.74x | < 0.001 / < 0.001 | OK | — |
| 500,000 | `polars (native)` | Comp | 5.81 | 0.80 | 5.43 | [5.07, 6.56] | 13.8% | 0.77x | < 0.001 / < 0.001 | OK | — |

#### Cache: Cold Save (10k Keys) (3 rows)

| Keys | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (CacheManager)` | BN-Native | 73.64 | 1.19 | 74.00 | [72.54, 74.75] | 1.6% | 1.00x | — / — | OK | WAL + `BEGIN IMMEDIATE` + diff baseline |
| 10,000 | `raw sqlite3` | Comp | 26.72 | 1.59 | 25.99 | [25.25, 28.20] | 6.0% | 0.36x | < 0.001 / < 0.001 | OK | SQLite version/PRAGMAs `not recorded` |
| 10,000 | `stdlib json` | Comp | 3.11 | 0.05 | 3.12 | [3.07, 3.16] | 1.5% | 0.04x | < 0.001 / < 0.001 | OK | Flat JSON write |

#### Cache: Incremental Update (+100 Keys) (3 rows)

| Keys | Library | Class | Mean (ms) | Std (ms) | Med (ms) | 95% CI (ms) | CV% | Comp/Bynat | Welch / MW $p$ | Eq | Notes / Errors |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 10,000 | `bynat (CacheManager)` | BN-Native | 60.93 | 1.12 | 61.28 | [59.89, 61.97] | 1.8% | 1.00x | — / — | OK | Baseline |
| 10,000 | `raw sqlite3` | Comp | 19.09 | 36.34 | 5.43 | [0.00, 52.70] | 190.3% | 0.31x | 0.023 / 0.026 | OK | **Extreme variance (CI lower bound clamped to `0.00`)** |
| 10,000 | `stdlib json` | Comp | 12.48 | 0.89 | 12.60 | [11.66, 13.30] | 7.1% | 0.20x | < 0.001 / < 0.001 | OK | Full rewrite of JSON file |

---

### 5.5 Internal C++20 Native Kernel Ablation (Table 7, p. 9 — 21 rows)

Same-process comparison (`bynat._internal.native_kernels._native_ext` active vs. disabled via context manager). `C++20 Speedup` = `Pure-Py / Native` (`> 1.0x` = native faster). *Note: All 21 speedup values are printed in boldface in Table 7, including values `< 1.0x`.*

| Workload | Rows | Native (ms) | Pure-Py (ms) | C++20 Speedup | Primary Table Ratio & Note |
|---|---:|---:|---:|---:|---|
| `Hierarchical Handle Outliers` | 10,000 | 12.02 | 17.12 | **1.42x** | Table 3: `1.42x` |
| `Hierarchical Handle Outliers` | 100,000 | 83.13 | 96.90 | **1.17x** | Table 3: `1.17x` |
| `Hierarchical Handle Outliers` | 500,000 | 388.43 | 522.53 | **1.35x** | **Discrepancy:** Table 3 prints `1.34x` |
| `Hierarchical Drop Outliers` | 10,000 | 12.00 | 24.31 | **2.03x** | Table 3: `2.03x` |
| `Hierarchical Drop Outliers` | 100,000 | 83.02 | 100.40 | **1.21x** | Table 3: `1.21x` |
| `Hierarchical Drop Outliers` | 500,000 | 388.89 | 423.74 | **1.09x** | Table 3: `1.09x` |
| `Hierarchical Mode Imputation` | 10,000 | 36.87 | 58.46 | **1.59x** | Table 3: `1.59x` |
| `Hierarchical Mode Imputation` | 100,000 | 145.52 | 172.91 | **1.19x** | Table 3: `1.19x` |
| `Hierarchical Mode Imputation` | 500,000 | 897.21 | 842.52 | **0.94x** | Table 3: `0.94x` (NS: $p = 0.335 / 0.128$) |
| `Extract Keywords (remove=False)` | 10,000 | 25.72 | 118.17 | **4.59x** | Table 4: `4.59x` |
| `Extract Keywords (remove=False)` | 100,000 | 301.63 | 1341.61 | **4.45x** | Table 4: `4.45x` |
| `Extract Keywords (remove=False)` | 500,000 | 1378.70 | 5960.49 | **4.32x** | Table 4: `4.32x` |
| `Extract Keywords (remove=True)` | 10,000 | 77.41 | 205.17 | **2.65x** | Table 4: `2.65x` |
| `Extract Keywords (remove=True)` | 100,000 | 368.38 | 1314.96 | **3.57x** | Table 4: `3.57x` |
| `Extract Keywords (remove=True)` | 500,000 | 1816.36 | 6373.89 | **3.51x** | Table 4: `3.51x` |
| `Full Data Profiling` | 10,000 | 15.88 | 16.76 | **1.06x** | **Discrepancy:** Table 5 prints `1.05x` |
| `Full Data Profiling` | 100,000 | 99.17 | 95.11 | **0.96x** | Table 5: `0.96x` (tests disagree: $0.098 / 0.026$) |
| `Full Data Profiling` | 500,000 | 617.50 | 588.17 | **0.95x** | Table 5: `0.95x` (NS: $p = 0.193 / 0.053$) |
| `6-Rule Schema Validation` | 10,000 | 19.40 | 19.26 | **0.99x** | Table 5: `0.99x` (NS: $p = 0.929 / 0.620$) |
| `6-Rule Schema Validation` | 100,000 | 151.29 | 149.74 | **0.99x** | Table 5: `0.99x` (NS: $p = 0.463 / 0.901$) |
| `6-Rule Schema Validation` | 500,000 | 704.51 | 715.84 | **1.02x** | Table 5: `1.02x` (tests disagree: $0.031 / 0.073$) |

---

### 5.6 Empirical Scaling Exponents (Table 8, p. 9 — 37 rows)

Log–log linear regression $T(N) \propto N^\alpha$ across measured row sizes (`10k`, `100k`, `500k` — **3 points, 1 df**; except `skrub (TableReport)` which has only **2 points** `10k`, `100k`, making $R^2 = 1.0000$ an exact 2-point fit).

| Workload | Library | Exponent $\alpha$ | $R^2$ | Data Points |
|---|---|---:|---:|---:|
| `Extract Keywords (remove=False)` | `bynat (native)` | 1.021 | 0.9989 | 3 |
| `Extract Keywords (remove=False)` | `bynat (pure-Py)` | 1.006 | 0.9988 | 3 |
| `Extract Keywords (remove=False)` | `pandas` | 0.983 | 0.9991 | 3 |
| `Extract Keywords (remove=True)` | `bynat (native)` | 0.798 | 0.9883 | 3 |
| `Extract Keywords (remove=True)` | `bynat (pure-Py)` | 0.873 | 0.9970 | 3 |
| `Extract Keywords (remove=True)` | `pandas` | 0.975 | 0.9998 | 3 |
| `Full Data Profiling` | `bynat (native)` | 0.926 | 0.9897 | 3 |
| `Full Data Profiling` | `bynat (pure-Py)` | 0.899 | 0.9866 | 3 |
| `Full Data Profiling` | `pandas` | 0.873 | 0.9831 | 3 |
| `Full Data Profiling` | `polars (native)` | 0.701 | 0.9893 | 3 |
| `Full Data Profiling` | `polars (pd rt)` | 0.676 | 0.9835 | 3 |
| `Full Data Profiling` | `skrub (TableReport)` | -0.049 | 1.0000 | **2** *(10k & 100k only)* |
| `Global Drop Outliers` | `bynat (native)` | 0.722 | 0.9947 | 3 |
| `Global Drop Outliers` | `feature-engine` | 0.738 | 0.9843 | 3 |
| `Global Drop Outliers` | `pandas` | 0.690 | 0.9951 | 3 |
| `Global Drop Outliers` | `polars (native)` | 0.455 | 0.9983 | 3 |
| `Global Drop Outliers` | `polars (pd rt)` | 0.630 | 0.9903 | 3 |
| `Hierarchical Handle Outliers` | `bynat (native)` | 0.885 | 0.9986 | 3 |
| `Hierarchical Handle Outliers` | `bynat (pure-Py)` | 0.866 | 0.9912 | 3 |
| `Hierarchical Handle Outliers` | `pandas` | 0.931 | 0.9922 | 3 |
| `Hierarchical Handle Outliers` | `polars (native)` | 0.909 | 0.9925 | 3 |
| `Hierarchical Handle Outliers` | `polars (pd rt)` | 0.845 | 0.9925 | 3 |
| `Hierarchical Median Imputation` | `bynat (native)` | 0.764 | 0.9751 | 3 |
| `Hierarchical Median Imputation` | `pandas` | 0.843 | 0.9857 | 3 |
| `Hierarchical Median Imputation` | `polars (native)` | 0.674 | 0.9756 | 3 |
| `Hierarchical Median Imputation` | `polars (pd rt)` | 0.686 | 0.9724 | 3 |
| `Hierarchical Mode Imputation` | `bynat (native)` | 0.801 | 0.9671 | 3 |
| `Hierarchical Mode Imputation` | `bynat (pure-Py)` | 0.667 | 0.9567 | 3 |
| `Hierarchical Mode Imputation` | `pandas` | 0.661 | 0.9322 | 3 |
| `Hierarchical Mode Imputation` | `polars (native)` | 0.714 | 0.9674 | 3 |
| `Hierarchical Mode Imputation` | `polars (pd rt)` | 0.759 | 0.9999 | 3 |
| `6-Rule Schema Validation` | `bynat (native)` | 0.916 | 0.9996 | 3 |
| `6-Rule Schema Validation` | `bynat (pure-Py)` | 0.922 | 0.9994 | 3 |
| `6-Rule Schema Validation` | `pandas` | 0.928 | 0.9990 | 3 |
| `6-Rule Schema Validation` | `pandera (lazy)` | 0.681 | 0.9807 | 3 |
| `6-Rule Schema Validation` | `polars (native)` | 0.677 | 0.9755 | 3 |
| `6-Rule Schema Validation` | `polars (pd rt)` | 0.872 | 0.9963 | 3 |

*(Workloads omitted from Table 8: `Hierarchical Drop Outliers`, `Global Imputation (Median + Mode)`, `Column Tidying Pipeline`, `Skrub Cleaner vs. bynat Tidying`, all 4 `Validation Micro` workloads, all 3 `Analytics` workloads, and both `Cache` workloads.)*

---

### 5.7 Figure 1 Speedup Ratio Matrix (p. 3 — 100,000 rows, 46 populated cells)

Ratio = `competitor mean / bynat mean` (`> 1.0x` green = `bynat` faster; `< 1.0x` orange/red = competitor faster). **`—`** is used ambiguously for both not-applicable and runtime-error cells. Cells differing from Tables 3–4 are flagged with **`*`**.

| Figure 1 Row Label | `pandas` | `polars (native)` | `polars (pd rt)` | `feature-engine` | `skrub (TableReport)` | `pandera (lazy)` | `bynat (pure-Py)` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Global Drop Outliers` | 1.23x | 0.50x | 1.22x | **1.76x\*** *(T3: 1.75x, DIFF)* | — | — | — |
| `Hier. Handle Outliers` | 2.11x | **2.26x\*** *(T3: 2.25x)* | 2.40x | — | — | — | 1.17x |
| `Hier. Drop Outliers` | 2.24x *(DIFF)* | 2.28x *(DIFF)* | 2.38x *(DIFF)* | — | — | — | 1.21x |
| `Global Imputation` | 0.41x | 0.09x | 0.41x | — *(ERROR)* | — | — | — |
| `Hier. Impute Median` | 0.93x | 0.20x | 0.30x | — | — | — | — |
| `Hier. Impute Mode` | 1.38x | 0.43x | 0.78x | — | — | — | 1.19x |
| `Extract Keywords (keep)` | 0.34x | — *(ERROR)* | — *(ERROR)* | — | — | — | 4.45x |
| `Extract Keywords (rm)` | 1.60x | — *(ERROR)* | — *(ERROR)* | — | — | — | 3.57x |
| `Column Tidying` | 0.95x *(NS)* | **0.25x\*** *(T4: 0.26x)* | 4.21x | 3.61x | — | — | — |
| `Full Data Profile` | 1.14x | 0.34x | 0.38x | — | 0.00x *(lazy)* | — | 0.96x *(p: .098/.026)* |
| `Schema Validation (6)` | 0.41x | 0.03x | 0.20x | — | — | 1.40x | 0.99x *(NS)* |
| `Categorical Dist.` | 0.48x | 0.42x | — | — | — | — | — |
| `Numerical Aggregation` | 0.78x | 0.33x | — | — | — | — | — |
| `Histogram Bins` | 0.45x | 0.39x | — | — | — | — | — |

*(Omitted from Figure 1: `Skrub Cleaner vs. bynat Tidying`, all 4 `Validation Micro` workloads, and both `Cache` workloads.)*

### 5.8 Visual Verification Notes for Figures 2–6 (Bar Labels & Plotted Content)

- **Figure 2 (p. 3, 100k rows, integer-rounded labels, mean ± 95% CI):** Global Drop Outliers (`bynat (native)` `14`, `pandas` `18`, `polars (native)` `7`, `polars (pd rt)` `17` *[Table 3: `17.50`]*, `feature-engine` `25`); Hier. Handle Outliers (`83`, `97`, `176`, `188`, `199`); Hier. Drop Outliers (`83`, `100`, `186`, `189`, `198`); Global Imputation (`33`, `14`, `3`, `14`); Hier. Impute Median (`100`, `93`, `20`, `30`); Hier. Impute Mode (`146`, `173`, `201`, `63`, `114`).
- **Figure 3 (p. 5, log–log curves, `10k → 100k → 500k`, mean ± 95% CI):** Two panels (`remove_extracted=False`, `remove_extracted=True`) plotting `bynat (native)`, `bynat (pure-Py)`, and `pandas` with no numeric point labels; matches Table 4 visually (note crossover between 10k and 100k for `remove_extracted=True`, where `pandas` starts below `bynat (native)` at 10k and rises above it at 100k and 500k).
- **Figure 4 (p. 6, 100k rows, 1-decimal labels, mean ± 95% CI):** Full Data Profiling (`bynat (native)` `99.2`, `bynat (pure-Py)` `95.1`, `pandas` `113.2`, `polars (native)` `33.6`, `polars (pd rt)` `37.2`, `skrub (TableReport)` `0.0`); 6-Rule Schema Validation (`bynat (native)` `151.3`, `bynat (pure-Py)` `149.7`, `pandera (lazy)` `211.5` *[Table 5: `211.55`]*, `pandas` `61.6`, `polars (native)` `4.5`, `polars (pd rt)` `30.9`).
- **Figure 5 (p. 7, 1-decimal labels, NO CI error bars plotted):** Left (`Analytics Methods, 100,000 rows`): Categorical Dist. (`bynat` `6.1`, `pandas` `2.9`, `polars` `2.6`); Numerical Agg. (`6.3`, `4.9`, `2.1`); Histogram Bins (`3.7`, `1.7`, `1.4` *[Table 6: `1.45`]*). Right (`Persistent Caching, 10,000 keys`): Cold Save (`73.6`, `3.1`, `26.7`); Incremental (`60.9`, `12.5`, `19.1`). Absence of error bars hides `raw sqlite3`'s `[0.00, 52.70]` CI and `Analyzer`/`pandas` `~29%` CVs on Histogram Bins.
- **Figure 6 (p. 8, 100k rows, `pure-Py / native`):** Hier. Handle Outliers `1.17x`; Hier. Drop Outliers `1.21x`; Hier. Impute Mode `1.19x`; Extract Keywords (keep) `4.45x`; Extract Keywords (rm) `3.57x`; Full Data Profile `0.96x`; Schema Validation (6) `0.99x`. Matches Table 7 at 100k exactly.

---

## 6. Comparability Assessment

All timed runs share the same machine (`Intel(R) Core(TM) i7-9750H`, `Windows-10-10.0.19045-SP0`), Python `3.14.4`, and Table 2 package versions (`bynat 0.7.0 @ 1ee28aa`, `pandas 3.1.2`, `polars 2.2.0`, `feature-engine 1.9.4`, `skrub 0.12.0`, `pandera 0.37.1`, `numpy 2.5.5`). **Results must NOT be ranked across different dataset sizes, different workloads, or different groups below.**

### Group A — Directly Comparable Measurements (`Eq = OK`, Equivalent Workload, Same Host)

| Workload | Comparable Libraries | Sizes | Specific Caveats Within Group A |
|---|---|---|---|
| `Global Drop Outliers` | `bynat (native)` vs `pandas`, `polars (native)` | 10k, 100k, 500k | `bynat (native)` CV `17.2%` at 100k; Polars threading `not recorded`. |
| `Hierarchical Handle Outliers` | `bynat (native)` vs `pandas`, `polars (native)` | 10k, 100k, 500k | `polars (native)` CV `29.1%` at 500k (wide CI `[785.02, 1362.06]`). |
| `Global Imputation (Median + Mode)` | `bynat (native)` vs `pandas`, `polars (native)` (all); `feature-engine` (10k & 500k only) | 10k, 100k, 500k | `bynat` CV `16.3%` at 10k; `polars (native)` CV `15.7%` (100k) and `15.1%` (500k); `feature-engine` errored at 100k. |
| `Hierarchical Median Imputation` | `bynat (native)` vs `pandas`, `polars (native)` | 10k, 100k, 500k | `pandas` CV `16.2%` and `polars (native)` CV `19.9%` at 10k; 500k `pandas` is NS (`p = 0.328 / 0.165`). |
| `Hierarchical Mode Imputation` | `bynat (native)` vs `polars (native)` (all); `pandas` (100k & 500k only) | 10k, 100k, 500k | `pandas` at 10k is `Eq = DIFF` (moved to Group C). |
| `Extract Keywords (remove=False)` & `(remove=True)` | `bynat (native)` vs `pandas` | 10k, 100k, 500k | Only `pandas` completed; `polars` crashed (`ComputeError`). Sign flips between 10k (`0.85x`) and 100k/500k (`1.60x`/`1.65x`) for `remove=True`. |
| `Column Tidying Pipeline` | `bynat (native)` vs `pandas`, `polars (native)`, `feature-engine` | 10k, 100k, 500k | `pandas` is NS at all 3 sizes; `polars (native)` CV `17.5%` (100k); `pandas` CV `17.7%` (500k). `feature-engine` scales $O(N)$ (`1.61 → 7.07 → 31.26 ms`), suggesting copy/validation overhead not incurred by metadata-only `bynat`/`pandas`. |
| `Full Data Profiling` | `bynat (native)` vs `pandas`, `polars (native)` | 10k, 100k, 500k | Exact profiling fields computed by manual `pandas`/`polars` vs. `ProfileReport` are `not recorded`. |
| `6-Rule Schema Validation` | `bynat (native)` vs `pandas`, `pandera (lazy)`, `polars (native)` | 10k, 100k, 500k | `bynat` and `pandera` build structured violation/failure reports whereas raw `pandas`/`polars` checks may compute lighter boolean masks (exact implementations `not recorded`); `bynat` CV `18.4%` at 10k. |
| `Validation Micro` (4 rules) | `bynat (native)` vs `pandas`, `pandera (lazy)`, `polars (native)` | 100k, 500k | Same structured-reporting caveat as 6-rule; high CVs on `Unique` (100k `bynat` `16.4%`, `pandas` `25.6%`), `Matches` (500k `polars` `15.6%`), `AllowedValues` (500k `bynat` `28.5%`). |
| `Analytics` (3 methods) | `bynat (Analyzer)` vs `pandas`, `polars (native)` | 10k, 100k, 500k | `Analyzer` adds defensive-copy & JSON-serialization work not timed separately; 7 of 27 cells have CV > 15% (up to `29.6%`). |

### Group B — Comparable with Methodological Caveats

| Comparison Subgroup | Same Host / Env / Size? | Methodological Caveat |
|---|---|---|
| **Internal C++20 Ablation:** `bynat (native)` vs. `bynat (pure-Py)` (7 workloads × 3 sizes; Table 7) | Yes (same process & input frames) | Valid strictly for isolating C++20 kernel gain inside `bynat`. **Not an external competitor comparison.** |
| **Pandas Round-Trip:** `bynat (native)` vs. `polars (pd rt)` (applicable workloads across Tables 3–5) | Yes | Intentionally includes `pandas ↔ polars` conversion overhead. Fair for evaluating "drop-in Polars inside a pandas pipeline", **not** fair as pure Polars engine speed. |
| **Persistent Caching:** `bynat (CacheManager)` vs. `raw sqlite3` vs. `stdlib json` (10,000 keys; Table 6) | Yes (`10k` keys only) | Different durability, schema, and concurrency semantics (`CacheManager` uses WAL, `BEGIN IMMEDIATE`, diff-baseline tracking, registry; `raw sqlite3` PRAGMAs `not recorded`; `stdlib json` is a flat file rewrite without ACID guarantees). `raw sqlite3` incremental update has `CV = 190.3%` (`[0.00, 52.70]`). |

### Group C — Output-Divergent (`Eq = DIFF`) — Not Strictly Comparable

| Workload | Library | Sizes | Affected Rows | Recorded Explanation |
|---|---|---|---:|---|
| `Global Drop Outliers` | `feature-engine` | 10k, 100k, 500k | 3 | Sec. 9 #4: `OutlierTrimmer` retained fewer rows due to differing missing-value / IQR handling. |
| `Hierarchical Drop Outliers` | `pandas`, `polars (native)`, `polars (pd rt)` | 10k, 100k, 500k | 9 | Sec. 9 #4: manual reference loop differed from `bynat` by `≈ 0.14%` of rows at 100k (`88,371` vs. `88,244`) due to group-level filtering order. |
| `Hierarchical Mode Imputation` | `pandas` | 10k | 1 | **Not explained** in Section 9 (likely mode tie-breaking or null handling, unconfirmed). |

### Group D — Fundamentally Non-Comparable Comparisons

| Comparison | Reason Non-Comparable |
|---|---|
| `Full Data Profiling`: `bynat (native)` vs. `skrub (TableReport)` (10k, 100k) | Lazy constructor (`0.04 ms`) defers HTML/plot/association computation until `.html()`, versus eager `bynat.profiling.profile(df)`. Also shows $n = 3$ statistical signature (`MW p = 0.017`) and lacks 500k rows. |
| `Skrub Cleaner vs. bynat Tidying` (10k, 100k, 500k) | Different algorithmic work: `skrub.Cleaner` scans and transforms column values/dtypes across all rows ($O(N)$: `102.90 → 481.43 → 2151.72 ms`), whereas `bynat (tidying)` operates on column metadata ($O(1)$: `1.92 → 1.88 → 1.99 ms`). Also shows $n = 5$ statistical signature (`MW p = 0.003`). |
| Cross-size or cross-workload rankings | Mixing `10k`/`100k`/`500k` rows or `10k`-key caching in one rank conflates fixed overhead with asymptotic scaling. |
| Memory usage comparisons | **Zero memory measurements exist in the PDF**, and Section 2.2 notes `tracemalloc` excludes native C++ (`numpy`/`nanobind`) and Rust (`polars`) heaps. |

### Group E — Failed / Unsupported Cases (No Timing Comparison Possible)

- **13 competitor runtime errors** (detailed in Section 8): 1 `feature-engine` `ValueError` (`Global Imputation` at 100k) and 12 `polars` `ComputeError`s (`Extract Keywords` `remove=False`/`True`, `native` & `pd rt`, all 3 sizes). **Cannot be ranked or counted as `bynat` speed wins.**

---

## 7. Statistical Reliability

### Stability Threshold & High-CV Audit (Table 9, p. 10 — 25/25 Exact Match with Tables 3–6)

The report flags **`CV > 15%`** as elevated OS/thermal variance. Cross-checking all 225 timed rows in Tables 3–6 confirms **exact 25/25 correspondence** with Table 9:

| Workload | Rows | Library | CV% | Note |
|---|---:|---|---:|---|
| `Hierarchical Drop Outliers` | 10,000 | `bynat (pure-Py)` | 18.7% | Internal ablation |
| `Global Imputation (Median + Mode)` | 10,000 | `bynat (native)` | 16.3% | Baseline cell |
| `Hierarchical Median Imputation` | 10,000 | `pandas` | 16.2% | — |
| `Hierarchical Median Imputation` | 10,000 | `polars (native)` | 19.9% | — |
| `Global Drop Outliers` | 100,000 | `bynat (native)` | 17.2% | Affects 100k `feature-engine`/`pandas`/`polars (pd rt)` wins |
| `Global Imputation (Median + Mode)` | 100,000 | `polars (native)` | 15.7% | — |
| `Hierarchical Mode Imputation` | 100,000 | `polars (pd rt)` | 21.3% | — |
| `Column Tidying Pipeline` | 100,000 | `polars (native)` | 17.5% | — |
| `Hierarchical Handle Outliers` | 500,000 | `polars (native)` | 29.1% | Std `311.96 ms`, CI `[785.02, 1362.06]`, median `920.22` vs mean `1073.54` |
| `Global Imputation (Median + Mode)` | 500,000 | `polars (native)` | 15.1% | — |
| `Column Tidying Pipeline` | 500,000 | `pandas` | 17.7% | — |
| `Skrub Cleaner vs. bynat Tidying` | 500,000 | `bynat (tidying)` | 15.5% | Baseline cell |
| `6-Rule Schema Validation` | 10,000 | `bynat (native)` | 18.4% | Baseline cell |
| `Analytics: Categorical Distribution` | 10,000 | `bynat (Analyzer)` | 18.1% | Baseline cell |
| `Analytics: Categorical Distribution` | 10,000 | `polars (native)` | 28.3% | — |
| `Analytics: Histogram Bins` | 10,000 | `bynat (Analyzer)` | 17.3% | Baseline cell |
| `Validation Micro: Unique` | 100,000 | `bynat (native)` | 16.4% | Baseline cell |
| `Validation Micro: Unique` | 100,000 | `pandas` | 25.6% | — |
| `Analytics: Categorical Distribution` | 100,000 | `polars (native)` | 23.6% | — |
| `Analytics: Numerical Aggregation` | 100,000 | `polars (native)` | 23.2% | — |
| `Analytics: Histogram Bins` | 100,000 | `bynat (Analyzer)` | 29.6% | Baseline cell |
| `Analytics: Histogram Bins` | 100,000 | `pandas` | 28.6% | — |
| `Validation Micro: Matches (Regex)` | 500,000 | `polars (native)` | 15.6% | — |
| `Validation Micro: AllowedValues` | 500,000 | `bynat (native)` | 28.5% | Jumps to `324.40 ms` (CI `[238.89, 409.91]`) from `34.00 ms` at 100k |
| `Cache: Incremental Update (+100 Keys)` | 10,000 | `raw sqlite3` | 190.3% | **Severe outlier:** Mean `19.09`, Std `36.34`, Med `5.43`, CI `[0.00, 52.70]` |

### Summary of All 170 Pairwise Significance Tests (Uncorrected, $\alpha = 0.05$)

`238` primary records − `55` baselines − `13` runtime errors = **170 pairwise comparisons**:

- **Both Welch's $t$ and Mann–Whitney $U$ significant ($p < 0.05$):** **157** comparisons *(no Holm/Bonferroni/BH correction applied)*.
- **Both tests non-significant ($p \ge 0.05$):** **11** comparisons:
  1. `Hierarchical Median Imputation`, 500k, `pandas` (`0.98x`, $p = 0.328 / 0.165$)
  2. `Hierarchical Mode Imputation`, 500k, `bynat (pure-Py)` (`0.94x`, $p = 0.335 / 0.128$)
  3. `Column Tidying Pipeline`, 10k, `pandas` (`0.94x`, $p = 0.225 / 0.259$)
  4. `Column Tidying Pipeline`, 100k, `pandas` (`0.95x`, $p = 0.102 / 0.097$)
  5. `Column Tidying Pipeline`, 500k, `pandas` (`1.05x`, $p = 0.558 / 0.620$)
  6. `Full Data Profiling`, 500k, `bynat (pure-Py)` (`0.95x`, $p = 0.193 / 0.053$)
  7. `6-Rule Schema Validation`, 10k, `bynat (pure-Py)` (`0.99x`, $p = 0.929 / 0.620$)
  8. `6-Rule Schema Validation`, 100k, `bynat (pure-Py)` (`0.99x`, $p = 0.463 / 0.901$)
  9. `Validation Micro: Matches (Regex)`, 500k, `pandera (lazy)` (`1.00x`, $p = 0.881 / 0.710$)
  10. `Validation Micro: Unique`, 100k, `polars (native)` (`1.00x`, $p = 0.961 / 0.073$)
  11. `Validation Micro: Unique`, 500k, `polars (native)` (`1.02x`, $p = 0.716 / 0.259$)
- **Tests DISAGREE at $\alpha = 0.05$:** **2** comparisons (both internal ablation):
  1. `Full Data Profiling`, 100k, `bynat (pure-Py)`: `0.96x`, Welch $p = 0.098$ (NS) vs. MW $p = 0.026$ (significant).
  2. `6-Rule Schema Validation`, 500k, `bynat (pure-Py)`: `1.02x`, Welch $p = 0.031$ (significant) vs. MW $p = 0.073$ (NS).

### Critical Statistical Anomalies & Interpretation Warnings

1. **Hidden sample-size discrepancy on `skrub`:** Although Section 2.2 states $n = 7$ timed runs uniformly, the published Student-$t$ CI half-widths and exact two-sided Mann–Whitney $U$ $p$-values indicate smaller sample sizes for `skrub` (exact $n$ `not recorded` in the PDF):
   - **`skrub (Cleaner)` (10k, 100k, 500k):** Actual CI half-widths (`18.21`, `14.69`, `17.98 ms`) match $n = 5$ ($t_{0.975,4} \cdot s/\sqrt{5} =$ `18.20`, `14.69`, `17.98 ms`, vs. `13.56`, `10.94`, `13.39` for $n = 7$), and `MW p = 0.003` matches the exact minimum two-sided $p$-value for $(n_1=7, n_2=5)$ ($2/\binom{12}{5} = 0.00253$), whereas $(7,7)$ yields `0.00058` (`< 0.001`).
   - **`skrub (TableReport)` (10k, 100k):** `100k` CI half-width (`0.015 ms` rounded to `[0.02, 0.05]`) matches $n = 3$ (`0.02 ms` vs. `0.01 ms` for $n = 5, 7$), and `MW p = 0.017` matches the exact minimum two-sided $p$-value for $(n_1=7, n_2=3)$ ($2/\binom{10}{3} = 0.01667$).
2. **Non-normality & Student-$t$ CI clamping:** At $n = 7$, symmetric Student-$t$ CIs break down on right-skewed latency spikes (e.g., `raw sqlite3` Incremental Update: median `5.43 ms` vs. mean `19.09 ms`, lower bound clamped at `0.00 ms`).
3. **2-point regression tautology:** `skrub (TableReport)` in Table 8 uses only 2 sizes (`10k`, `100k`), so $R^2 = 1.0000$ is mathematically guaranteed regardless of scaling law; all other Table 8 fits have only 3 points (1 df).
4. **No multiple-testing correction:** At $\alpha = 0.05$ across 170 tests, ~8.5 false positives would be expected under a global null (marginal cases near $p \in [0.01, 0.05]$ deserve caution, especially combined with high CV — e.g., `raw sqlite3` incremental update $p = 0.023/0.026$, `Global Drop Outliers` 100k `pandas` $p = 0.017/0.026$ & `polars (pd rt)` $p = 0.018/0.026$, `Extract Keywords (remove=True)` 10k `pandas` $p = 0.012/0.026$).
5. **Results specifically needing reruns / investigation:** All 25 `CV > 15%` cells (especially `raw sqlite3` incremental update and `Analytics: Histogram Bins`), the 2 Welch/MW disagreements, `Validation Micro: AllowedValues` 500k `bynat (native)` jump (`34.00 ms` at 100k → `324.40 ms` at 500k, `9.54×` for `5×` rows, `CV 28.5%`), and `Hierarchical Mode Imputation` 500k (where `pure-Py` mean `842.52 ms` was faster than `native` `897.21 ms`, NS).

---

## 8. Failed and Unsupported Benchmarks

> **Explicit Rule:** None of the runtime errors or missing entries below constitute performance wins for `bynat`.

### Runtime Errors (13 cells — all marked `Eq = NO`)

| Workload | Rows | Library | Verbatim Table Error String | Full Explanation (Section 5 / Section 9) |
|---|---:|---|---|---|
| `Global Imputation (Median + Mode)` | 100,000 | `feature-engine` | `ERROR: ValueError: The variable dept contai` | Sec. 9 #3: `CategoricalImputer(imputation_method="frequent")` raised `ValueError: The variable dept contains multiple frequent categories` at 100k rows. *(Note: did not occur at 10k or 500k.)* |
| `Extract Keywords (remove=False)` | 10,000 | `polars (native)` | `ERROR: ComputeError: regex error: regex par` | Polars uses Rust's linear-time `regex` crate, which rejects look-around assertions `(?<!\w)...(?!\w)`. |
| `Extract Keywords (remove=False)` | 10,000 | `polars (pd rt)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=False)` | 100,000 | `polars (native)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=False)` | 100,000 | `polars (pd rt)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=False)` | 500,000 | `polars (native)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=False)` | 500,000 | `polars (pd rt)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=True)` | 10,000 | `polars (native)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=True)` | 10,000 | `polars (pd rt)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=True)` | 100,000 | `polars (native)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=True)` | 100,000 | `polars (pd rt)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=True)` | 500,000 | `polars (native)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |
| `Extract Keywords (remove=True)` | 500,000 | `polars (pd rt)` | `ERROR: ComputeError: regex error: regex par` | Same as above. |

### Omitted, Missing, or Structurally Unsupported Entries

- **`skrub (TableReport)` at 500,000 rows:** Omitted from Table 5 and Table 8 with no explanation; lazy constructor at 10k/100k is non-comparable to eager profiling.
- **`Validation Micro` (4 workloads) at 10,000 rows:** Not run; also omits `bynat (pure-Py)` and `polars (pd rt)`.
- **`bynat (pure-Py)` ablation omissions:** Not reported for `Global Drop Outliers`, `Global Imputation`, `Hierarchical Median Imputation`, `Column Tidying Pipeline`, `Validation Micro`, `Analytics`, or `Caching` (report does not state which of those call native kernels).
- **`Analytics` omissions:** `polars (pd rt)` omitted; `get_time_series` and `get_kpi_value` not benchmarked.
- **Caching omissions:** Only `10,000` keys tested (no `1k`/`50k`/`100k` scaling curve).
- **Domain scope omissions:** `feature-engine` omitted from hierarchical outlier/imputation, text extraction, profiling, validation, analytics, and caching; `pandera` omitted outside validation; `skrub` omitted outside tidying and profiling.
- **Missing protocol outputs:** `tracemalloc` peak memory and IQR ($p_{75} - p_{25}$) are described in Section 2.2 but omitted entirely from results.

---

## 9. Unsupported or Overstated Claims

Audit of claims across the **At a Glance** box (p. 1), **Section 1 Executive Summary** (p. 1), **Figure 1** (p. 3), **Section 2.2** (p. 2), and **Section 8** (p. 8):

| # | Location | Source Claim (Paraphrased / Quoted) | Assessment | Evidence |
|---|---|---|---|---|
| 1 | At a Glance (p. 1) | *"Across 51 direct competitor comparisons at 100k rows ... bynat was faster in 20 and slower in 31 pairwise comparisons."* | **Overstated / Misleading** | Total count reconciles to 51, **but** the "20 faster" bucket includes **1 statistical tie** (`Validation Micro: Unique` vs `polars (native)`: `3.45` vs `3.44 ms`, `1.00x`, $p = 0.961 / 0.073$), **4 `Eq = DIFF` comparisons** (`Global Drop Outliers` vs `feature-engine`; `Hierarchical Drop Outliers` vs all 3 competitors), and **1 non-equivalent workload** (`skrub (Cleaner)` `255.80x` vs metadata-only `bynat (tidying)`). Excluding those 6 leaves **14** output- and workload-equivalent statistically significant wins (3 of which are against `polars (pd rt)` round-trip conversion, and 2 involve `bynat` `CV = 17.2%`), vs. **30** statistically significant losses (excluding 1 tie: `Column Tidying` vs `pandas`, $p = 0.102 / 0.097$). |
| 2 | Exec. Summary (p. 1) | *"Hierarchical 3-level IQR outlier detection (`handle_outliers` and `drop_outliers`) is 2.11x–2.24x faster than `pandas` and 2.26x–2.28x faster than `polars (native)` at 100k rows (and 2.72x–2.76x at 500k rows)."* | **Partially Overstated & Internally Inconsistent** | (a) Omits that **all** `drop_outliers` competitor comparisons are `Eq = DIFF`; (b) prints `2.26x` instead of Table 3's **`2.25x`** for `handle_outliers` vs `polars (native)` at 100k; (c) the `2.72x–2.76x` 500k range omits `polars (native)`'s **`2.58x`** on `drop_outliers` at 500k and hides `polars (native)`'s **`CV = 29.1%`** instability (`Std 311.96 ms`) on `handle_outliers` at 500k. |
| 3 | Exec. Summary (p. 1) | *"Keyword extraction with removal (`remove_extracted=True`) is 1.60x faster than `pandas` at 100k rows and benefits from a 3.57x C++20 speedup..."* | **Size-Dependent & Incomplete Competitor Coverage** | Supported at 100k (`1.60x`) and 500k (`1.65x`), **reverses at 10k rows** where `pandas` is faster (`0.85x`, $p = 0.012 / 0.026$). Both `polars` variants crashed (`ComputeError`), so only `pandas` completed. |
| 4 | Exec. Summary (p. 1) | *"Multi-rule schema validation is 1.40x faster than `pandera (lazy)` at 100k rows (1.27x at 500k)."* | **Supported Only for Composite 6-Rule vs. `pandera (lazy)`** | True for the composite 6-rule workload vs. `pandera (lazy)`, but hides that `pandera (lazy)` beats `bynat` on `NumericRange` (`0.59x` / `0.38x`) and `AllowedValues` at 500k (`0.55x`), ties on `Matches` at 500k (`1.00x`, $p = 0.881`), and `bynat`'s composite lead is heavily driven by `Unique` (`12.80x` / `12.62x`). `pandas` (`0.41x–0.43x`), `polars (native)` (`0.03x–0.07x`), and `polars (pd rt)` (`0.20x–0.25x`) all outperform `bynat`. |
| 5 | Exec. Summary (p. 1) | *"Where bynat is near parity with pandas: ... hierarchical median imputation (99.92 ms vs. 92.67 ms at 100k rows)."* | **Understates Gap at 10k/100k** | Statistically significant loss at 10k (`0.72x`, $p = 0.002 / 0.004$) and 100k (`0.93x`, $p = 0.005 / 0.007$); statistical parity occurs only at 500k (`0.98x`, $p = 0.328 / 0.165$). |
| 6 | Exec. Summary (p. 1) | *"`Analyzer` methods add small defensive-copy and JSON-serialization overhead over raw `pandas`."* | **Overstated ("small") & Unmeasured Attribution** | Overhead is **2.1x–4.0x** slower than `pandas` at 10k–100k on Categorical Distribution (`0.25x`, `0.48x`) and Histogram Bins (`0.34x`, `0.45x`); becomes modest only at 500k (`0.74x–0.87x`). Defensive-copy and JSON-serialization costs are never separately isolated or measured. |
| 7 | Exec. Summary (p. 1) | *"`polars (native)` leads non-hierarchical columnar operations: global imputation, hierarchical median imputation, ..."; "`CacheManager` is slower ... due to WAL transactions, diff-baseline tracking, and registry overhead."* | **Imprecise Label & Unablated Causal Claims** | Mislabels `hierarchical median imputation` as "non-hierarchical"; omits `hierarchical mode imputation` (`0.35x–0.50x`) and `global drop outliers` (`0.29x–0.83x`) where `polars (native)` also leads. Causal attributions for `CacheManager` overhead are plausible architecturally but **not experimentally ablated** in the PDF. |
| 8 | Exec. Summary (p. 1) | *"Full profiling beats manual pandas by 1.14x at 100k rows."* | **Supported with Minor Caveat** | Confirmed at 10k (`1.38x`), 100k (`1.14x`), 500k (`1.13x`), all $p \le 0.011$; however, exact manual pandas profiling code is `not recorded`, and `polars (native)` is `3.0x–4.6x` faster (`0.22x–0.53x`). |
| 9 | Figure 1 (p. 3) | Visual speedup matrix across 14 workloads at 100k rows. | **Misleading Presentation** | Colors `Eq = DIFF` cells and lazy `skrub (TableReport)` (`0.00x`) identically to valid comparisons without badges; uses identical `—` for both N/A and runtime ERROR; omits `Validation Micro` (where `bynat` loses steeply on `NumericRange`/`AllowedValues`) and `Skrub Cleaner`; disagrees with Tables 3–4 on 3 rounded ratios (`1.76x`/`1.75x`, `2.26x`/`2.25x`, `0.25x`/`0.26x`). |
| 10 | Sec. 2.2 (p. 2) | Claims `n = 7` timed runs uniformly, plus IQR and `tracemalloc` peak memory reporting. | **Contradicted / Unfulfilled** | CI half-widths and exact MW $p$-values indicate $n = 5$ for `skrub (Cleaner)` and $n = 3$ for `skrub (TableReport)`; zero IQR values and zero `tracemalloc` numbers appear in the report. |
| 11 | Sec. 8 (p. 8) | Attributes `full_profile (0.96x)` and `schema_6_rules (0.99x)` to duplicate-row hashing, regex validation, and violation-object construction. | **Unablated Causal Attribution** | Directionally plausible, but no per-stage profiling breakdown is provided in the PDF to support the specific bottleneck attributions. |

*(Claims **clearly supported** by the measurements: C++20 Aho–Corasick speedup on `extract_keywords` (`4.32x–4.59x` keep, `2.65x–3.57x` remove vs. pure-Py fallback); C++20 hierarchical speedup on `handle_outliers` (`1.17x–1.42x`) and `drop_outliers` (`1.09x–2.03x`); `polars (native)` decisive lead on global imputation, hierarchical median/mode imputation, profiling, validation, analytics, and column tidying; `pandas` lead on `extract_keywords(remove=False)`, global imputation, and 6-rule/micro validation; `CacheManager` being slower than `stdlib json` and `raw sqlite3` on the tested 10k-key workloads.)*

---

## 10. Gaps Before Public Comparison

Before publishing external competitor performance claims derived from this benchmark suite:

1. **Resolve output-equivalence (`Eq = DIFF`) mismatches:** Align `feature-engine` `OutlierTrimmer` null/IQR handling on `Global Drop Outliers`, fix group-level filtering order on `Hierarchical Drop Outliers` (`88,371` vs. `88,244` rows at 100k), and explain/fix `pandas` 10k `DIFF` on `Hierarchical Mode Imputation`.
2. **Fix or remove non-equivalent comparisons:** Materialize `skrub.TableReport(df).html()` (or exclude lazy constructor timings) and either pair `skrub.Cleaner` with an equivalent value-cleaning pipeline or move it out of the tidying comparison.
3. **Address competitor errors fairly:** Rewrite the Polars keyword-extraction benchmark without look-around assertions (if feasible with equivalent token-boundary semantics) or report incompatibility in a dedicated compatibility matrix; diagnose why `feature-engine`'s `CategoricalImputer` failed only at 100k rows.
4. **Upgrade statistical rigor & host stability:** Run $n \ge 15$–$30$ repetitions (consistently across all libraries, including `skrub`) on controlled hardware (Linux + Windows, pinned frequency/power plan, thermal cooldown), record RAM/CPU/compiler/thread-count metadata, apply multiple-testing corrections (Holm or Benjamini–Hochberg), and replace symmetric Student-$t$ CIs with bootstrap/percentile CIs for skewed timings.
5. **Measure true cross-runtime memory & actually publish protocol metrics:** Use subprocess peak RSS / `memray` (or equivalent OS memory counters) so C++ and Rust allocations are captured, and publish both memory and IQR metrics in tables.
6. **Publish reproducible artifacts & eliminate internal discrepancies:** Commit/release the exact `benchmarks/competitors/` harness, dataset schemas, rule definitions, and `competitor_benchmark_raw.json`; generate all narrative numbers, Figure 1 cells, and Table 7 ratios directly from unrounded raw means (fixing all 5 rounding discrepancies); add `Eq = DIFF` / `ERROR` / `NS` markers directly onto summary matrices and CI bars onto Figure 5.
7. **Close coverage & investigation gaps:** Add `Analyzer.get_time_series`, `Analyzer.get_kpi_value`, `fill_missing_from`, 10k `Validation Micro` + pure-Python ablations, >3 row sizes for scaling regressions, and investigate `Validation Micro: AllowedValues` 500k `bynat (native)` jump (`324.40 ms`, `CV 28.5%`) and `raw sqlite3` incremental update (`CV 190.3%`).

---

## 11. Source Traceability

### Workload-to-PDF Mapping

| Content / Workload | PDF Page(s) | Table(s) | Figure(s) |
|---|---|---|---|
| Metadata, Title, At a Glance, ToC, Exec. Summary | p. 1 | — | — |
| Host Hardware, OS, Python, Native Status | p. 2 | Table 1 | — |
| Exact Package Versions (12 packages) | p. 2 | Table 2 | — |
| Timing, Statistics, Memory & Ablation Protocol | p. 2 | — | — |
| Overall Speedup Matrix (100k rows) | pp. 2–3 | — | Figure 1 |
| `Global Drop Outliers` | pp. 3–4, p. 9 | Table 3, Table 8, Table 9 | Figure 1, Figure 2 |
| `Hierarchical Handle Outliers` | pp. 3–4, p. 9 | Table 3, Table 7, Table 8, Table 9 | Figure 1, Figure 2, Figure 6 |
| `Hierarchical Drop Outliers` | pp. 3–4, p. 9 | Table 3, Table 7, Table 9 | Figure 1, Figure 2, Figure 6 |
| `Global Imputation (Median + Mode)` | pp. 3–4, p. 10 | Table 3, Table 9 | Figure 1, Figure 2 |
| `Hierarchical Median Imputation` | pp. 3–4, pp. 9–10 | Table 3, Table 8, Table 9 | Figure 1, Figure 2 |
| `Hierarchical Mode Imputation` | pp. 3–5, pp. 9–10 | Table 3, Table 7, Table 8, Table 9 | Figure 1, Figure 2, Figure 6 |
| `Extract Keywords (remove=False)` | p. 5, p. 9 | Table 4, Table 7, Table 8 | Figure 1, Figure 3, Figure 6 |
| `Extract Keywords (remove=True)` | p. 5, p. 9 | Table 4, Table 7, Table 8 | Figure 1, Figure 3, Figure 6 |
| `Column Tidying Pipeline` | pp. 5–6, p. 10 | Table 4, Table 9 | Figure 1 |
| `Skrub Cleaner vs. bynat Tidying` | p. 6, p. 10 | Table 4, Table 9 | — |
| `Full Data Profiling` | p. 6, pp. 8–9 | Table 5, Table 7, Table 8 | Figure 1, Figure 4, Figure 6 |
| `6-Rule Schema Validation` | pp. 6–7, pp. 8–10 | Table 5, Table 7, Table 8, Table 9 | Figure 1, Figure 4, Figure 6 |
| `Validation Micro: NumericRange` | p. 7 | Table 5 | — |
| `Validation Micro: Matches (Regex)` | p. 7, p. 10 | Table 5, Table 9 | — |
| `Validation Micro: AllowedValues` | p. 7, p. 10 | Table 5, Table 9 | — |
| `Validation Micro: Unique` | p. 7, p. 10 | Table 5, Table 9 | — |
| `Analytics: Categorical Distribution` | pp. 7–8, p. 10 | Table 6, Table 9 | Figure 1, Figure 5 |
| `Analytics: Numerical Aggregation` | pp. 7–8, p. 10 | Table 6, Table 9 | Figure 1, Figure 5 |
| `Analytics: Histogram Bins` | pp. 7–8, p. 10 | Table 6, Table 9 | Figure 1, Figure 5 |
| `Cache: Cold Save (10k Keys)` | pp. 7–8 | Table 6 | Figure 5 |
| `Cache: Incremental Update (+100 Keys)` | pp. 7–8, p. 10 | Table 6, Table 9 | Figure 5 |
| Stability Audit, Limitations & Threats to Validity | p. 10 | Table 9 | — |
| Reproduction Commands | p. 10 | — | — |

### Complete Register of Source Inconsistencies & Extraction Ambiguities (13 items)

| # | Category | Source Location(s) | Exact Discrepancy / Ambiguity |
|---|---|---|---|
| 1 | Rounding discrepancy | Fig. 1 (p. 3) vs. Table 3 (p. 4) | `Global Drop Outliers`, 100k, `feature-engine`: Fig. 1 prints **`1.76x`**, Table 3 prints **`1.75x`** (`25.27 / 14.40 = 1.7549`). |
| 2 | Rounding discrepancy | Fig. 1 (p. 3) & Exec. Summary (p. 1) vs. Table 3 (p. 4) | `Hierarchical Handle Outliers`, 100k, `polars (native)`: Fig. 1 and Exec. Summary print **`2.26x`**, Table 3 prints **`2.25x`** (`187.50 / 83.13 = 2.2555`). |
| 3 | Rounding discrepancy | Fig. 1 (p. 3) vs. Table 4 (p. 6) | `Column Tidying Pipeline`, 100k, `polars (native)`: Fig. 1 prints **`0.25x`**, Table 4 prints **`0.26x`** (`0.50 / 1.96 = 0.2551`). |
| 4 | Rounding discrepancy | Table 7 (p. 9) vs. Table 3 (p. 4) | `Hierarchical Handle Outliers`, 500k, `bynat (pure-Py)`: Table 7 prints **`1.35x`**, Table 3 prints **`1.34x`** (`522.53 / 388.43 = 1.3452`). |
| 5 | Rounding discrepancy | Table 7 (p. 9) vs. Table 5 (p. 6) | `Full Data Profiling`, 10k, `bynat (pure-Py)`: Table 7 prints **`1.06x`**, Table 5 prints **`1.05x`** (`16.76 / 15.88 = 1.0554`). |
| 6 | Omitted metric | Sec. 2.2 (p. 2) vs. all tables | IQR ($p_{75} - p_{25}$) is promised in Sec. 2.2 but appears nowhere in the PDF. |
| 7 | Omitted metric | Sec. 2.2 (p. 2) vs. all tables | `tracemalloc` peak heap memory probing is described in Sec. 2.2, yet zero memory values appear anywhere in the PDF. |
| 8 | Sample-size mismatch | Sec. 2.2 (p. 2) vs. Tables 4–5 (p. 6) | Sec. 2.2 states `n = 7` timed runs uniformly; CI half-widths and exact MW $p$-values indicate `n = 5` for `skrub (Cleaner)` and `n = 3` for `skrub (TableReport)`. |
| 9 | Unexplained `DIFF` | Table 3 (p. 4) vs. Sec. 9 (p. 10) | `Hierarchical Mode Imputation`, 10k, `pandas` is flagged `Eq = DIFF` with no explanation in Sec. 9. |
| 10 | ToC pagination slip | Contents (p. 1) vs. p. 2 | Table of Contents lists Sections 2 and 2.1 on page `1`; they actually begin on page `2`. |
| 11 | Table 1 layout quirk | Table 1 (p. 2) | Right half puts prose header `"Installed in isolated external bench-venv:"` in the `Package / Version` columns of row 1 and `"Load error | None"` in row 6 (actual package versions appear in Table 2). |
| 12 | Clamped CI lower bound | Table 6 (p. 8) | `raw sqlite3` Incremental Update reports CI `[0.00, 52.70]` (symmetric Student-$t$ lower bound would be negative and was clamped to `0.00`). |
| 13 | Truncated error strings & 2-point $R^2$ | Tables 3–4 (pp. 4–5); Table 8 (p. 9) | Error strings truncate mid-word (`contai`, `regex par`). `skrub (TableReport)` has only 2 rows in Table 5 (`10k`, `100k`), making its Table 8 $R^2 = 1.0000$ degenerate. |

*(Additional minor visual rounding observations: Fig. 2 `polars (pd rt)` Global Drop Outliers label `17` vs. Table 3 `17.50`; Fig. 4 `pandera (lazy)` 6-Rule Validation label `211.5` vs. Table 5 `211.55`; Fig. 5 `polars (native)` Histogram Bins label `1.4` vs. Table 6 `1.45`.)*
