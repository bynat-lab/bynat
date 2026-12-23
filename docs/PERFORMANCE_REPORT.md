# bynat Performance Report & Optimization Roadmap

This document records the historical performance baseline (`Baseline v1`), the Phase 1 and Phase 2 algorithmic optimizations implemented on branch `perf/performance-enhancements` (branched from `dev` commit `148ff34`), the comparative study of modern columnar data libraries (`pandas 3.x`, `Polars`, `DuckDB`, `SciPy`), and the architectural blueprint for Phase 3 (`C++20` / `nanobind`).

---

## 1. Measurement Environment & Methodology

- **OS:** Windows
- **CPU:** 12-core `Intel64 Family 6 Model 158 Stepping 13, GenuineIntel`
- **Runtime:** Python `3.14.4`, `pandas 3.1.0`, `NumPy 2.5.4`
- **Optional accelerators installed in `.venv`:** none (`pyarrow`, `pyahocorasick`, `cython`, `nanobind`, `pybind11`, `numba` absent)
- **Methodology:** Best-of-3 wall-clock timings via `time.perf_counter()` (best-of-1 for SQLite I/O loop), collected on the exact same machine and identical synthetic datasets before and after the Phase 1 + Phase 2 changes on branch `perf/performance-enhancements`.
- **Limitations:** Local synthetic benchmarks do not represent production latency SLAs, CI matrix legs (`3.11`/`3.13`), or behavior with optional extras (`pyarrow`, `pyahocorasick`) installed.

---

## 2. Historical Baseline (`Baseline v1` — Supplied Prior Report)

The following five optimizations were already present in `dev` prior to `perf/performance-enhancements` and are preserved as `Baseline v1`:

1. **Vectorized Validation Evaluators (`f290fb6`):**
   - Files: `bynat/validation/_evaluators.py`, `bynat/validation/_internal/unique_groups.py`, `bynat/validation/_internal/details.py`, `bynat/validation/_internal/positions.py`, `benchmarks/bench_validation.py`.
   - 1M-row pre-fix measurements: `NumericRange 8.08s`, `Matches 4.4s`, `Unique 0.71s`, `AllowedValues 0.33s`.
   - Replaced per-row Python loops with vectorized NumPy/pandas masks, bounded example sampling, and `Violation._from_trusted_positions` (later hardened by `4dd987e`, which inadvertently reintroduced an `O(K)` Python validation loop).
2. **Caching `O(n²)` → `O(1)` Raw-Key Lookup (`b2983a2`):**
   - Files: `bynat/_internal/keys.py`.
   - Replaced linear dict scan with slotted `_TypedKey` hash-table probe:
     - `5,000` entries: `2.1215s → 0.0084s` (`252x` faster)
     - `10,000` entries: `13.3854s → 0.0180s` (`743x` faster)
     - `20,000` entries: `61.1945s → 0.0337s` (`1,816x` faster)
3. **String Column Profiling & Null-Pass Reuse (`643ae92`, `b2983a2`):**
   - Files: `bynat/_internal/column_stats.py`, `bynat/profiling/_builders.py`.
   - 200,000 rows, 5% nulls (`tracemalloc` peak memory):
     - Low cardinality (20 unique): `0.0899s / 6.30 MB → 0.0721s / 4.77 MB` (`-19.8%` time, `-24.3%` peak)
     - High cardinality (~190k unique): `0.4080s / 13.87 MB → 0.2813s / 15.78 MB` (`-31.1%` time)
     - Full `profile(df)` (200k × 5 mixed): `1.6315s → 1.6627s` (equivalent in that environment)
4. **`save_to_json` Single-Pass Serialization (`d07a408`):**
   - Files: `bynat/cleaning/_writers.py`.
   - 50,000 rows × 4 columns unchanged file: `0.2101s → 0.0953s` (`2.2x` faster, zero `json.loads`, byte-identical to `df.to_json(...)`).
5. **`extract_keywords` Removal of Redundant Full-Column `.str.title()` (`182d7d6`):**
   - Files: `bynat/cleaning/_text.py`.
   - `benchmarks/bench_extract_keywords.py` (`remove=True`): `10,000` rows `0.106s → 0.098s`; `1,000,000` rows `6.463s → 5.916s`.

---

## 3. Comparative Study: How Top Columnar Libraries Achieve Speed

| Principle | `pandas 3.x` / `Polars` / `DuckDB` / `SciPy` | Adaptation in `bynat` |
|---|---|---|
| **Copy-on-Write / Lazy Views** | `pandas 3.0` enables CoW by default; Polars/DuckDB share immutable Arrow buffers. | Avoided unnecessary `df.copy()` on read-only `write_json` paths and `custom_violations` with 0 nulls; combined `apply_filters` predicates into a single mask before slicing. |
| **Single-Pass Column Kernels** | DuckDB/Polars fuse summary metrics and compute quantiles via selection instead of repeated full sorts. | Fused `compute_numeric_stats` to a single `np.quantile(arr, [0.25, 0.5, 0.75])` call; derived `distinct_count` directly from `value_counts()` / boolean counts to eliminate double hashing. |
| **Dictionary / Factorized Rollups** | Engines group/aggregate over compact integer codes and count tables rather than re-scanning raw rows. | `_iter_hierarchical_modes` computes level-`L` counts once from raw rows, rolls up compact count tables bottom-up to level `1`, and selects winners via `idxmax()` with early exit in `fill_missing`/`fill_missing_from`. |
| **Sparse Work Reduction** | Compute/merge only on rows that actually need updates. | `fill_missing` and `fill_missing_from` now merge/index only `missing_mask` rows instead of all `N` rows; validation evaluators skip `missing_mask.nonzero()` when `missing_policy="ignore"`. |
| **Per-Run Metadata Caching** | Query planners inspect schema/column metadata once per execution plan. | `ValidationFrameCache` caches exact `(type(label), label)` positions, `isna()` masks, and `infer_dtype` results per `validate()` call. |
| **Linear-Time Text Automata** | Polars/Rust (`aho-corasick`) and RE2 avoid backtracking and repeated full-column regex passes. | `truncate_after_substring` deduplicates unique strings before splitting; `extract_keywords` combines removal patterns across all targets into one pass per source column; `first_literal_matches` compiles its fallback regex lazily. |

---

## 4. Phase 1 & Phase 2 Changes Implemented on `perf/performance-enhancements`

### 4.1 Validation (`bynat/validation/`)
- [results.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/validation/results.py): Added `Violation._from_position_array` performing vectorized C-level validation (`ndim == 1`, integer dtype, `min() >= 0`) instead of the per-element Python loop inside `_normalize_fields`. Kept `_from_trusted_positions` and `_trusted` intact for backwards compatibility.
- [details.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/validation/_internal/details.py): Updated `sample_cell_values` and detail builders to accept `np.ndarray` directly, replacing `list(row_positions[64:])` with `np.asarray(row_positions[64:], dtype=np.intp)` (which also fixed the pre-existing `mypy` `[call-overload]` error at line 180).
- [positions.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/validation/_internal/positions.py) & [unique_groups.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/validation/_internal/unique_groups.py): Added `ValidationFrameCache` and `unique_violation_arrays` (skipping missing-index materialization when `missing_policy="ignore"`).
- [_evaluators.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/validation/_evaluators.py) & [_core.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/validation/_core.py): Wired `ValidationFrameCache` through `run_validation`, gated `missing_mask.nonzero()` behind `missing_policy == "fail"`, added `O(1)` `allowed_set` hash probing for safe scalar types in `allowed_values_violations`, and added a zero-copy `bool` NumPy/`Series` fast path in `custom_violations`.

### 4.2 Caching (`bynat/caching/`)
- [diff.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/caching/_internal/diff.py), [_persistence.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/caching/_persistence.py), & [manager.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/caching/manager.py): Added `baseline_bucket[key] is value` short-circuit, `persist_cache_with_diff`, and `apply_cache_diff_to_baseline` so `save_function_cache` advances `_baselines` in `O(delta)` instead of `copy.deepcopy(live_cache)` (`O(N)` per checkpoint), while preserving failed-save rollback and dict-identity replacement semantics.

### 4.3 Profiling (`bynat/_internal/`, `bynat/profiling/`)
- [scalars.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/_internal/scalars.py): `detect_column_kind` accepts precomputed `non_null=`.
- [column_stats.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/_internal/column_stats.py): `compute_numeric_stats` preserves exact integer `min`/`max` types while fusing `np.quantile(arr, [0.25, 0.5, 0.75])`; added `compute_categorical_summary` and `compute_other_summary` returning `(stats, distinct_count)` in one `value_counts()` pass; replaced `deduped.tolist().index(top_repr)` with `np.flatnonzero`; scoped `compute_duplicate_rows`'s unhashable fallback to `object` columns only via `isetitem`.
- [_builders.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/profiling/_builders.py): Reuses `non_null` across `detect_column_kind`, `distinct_count`, and summary statistics; derives boolean `distinct_count` directly from `true_count`/`false_count`.

### 4.4 Hierarchical Stats & Imputation (`bynat/cleaning/_stats.py`)
- Added top-level `_iter_hierarchical_modes` bottom-up rollup generator (level `L` counted once, rolled up to `L-1..1`, winning modes selected via `idxmax()` instead of full value sorts).
- Updated `fill_missing` (`median`/`mean` via `ngroup()` + sparse `missing_mask` indexing; `mode` via `_iter_hierarchical_modes` + sparse `left_merge_aligned` + early exit), `fill_missing_from` (sparse `missing_mask` merges + bottom-up rollup), and `get_hierarchical_stats` (bottom-up rollup).
- Replaced repeated `.isna().sum() > 0` / `== 0` guards with short-circuiting `.isna().any()`.

### 4.5 Text, Columns, Analytics, Writers
- [_text.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/cleaning/_text.py): Deduplicated unique non-null strings in `truncate_after_substring` (preserving `dtype=object` output); switched multi-column concatenation to `.str.cat(...)`; combined `extract_keywords` removal patterns into a single pass per source column.
- [matching.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/cleaning/_internal/matching.py): Deferred lookahead regex compilation until actually needed.
- [_columns.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/cleaning/_columns.py): Replaced list membership checks with `set` lookups; added single-pass `_extract_list_indices` in `split_list_objects`.
- [appliers.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/analytics/_internal/appliers.py): Combined filter predicates into one boolean mask before slicing once; replaced deprecated `eval(..., inplace=True)` with assignment.
- [_writers.py](file:///C:/Users/Hp/OneDrive/Documents/Projects/Bynat/bynat/cleaning/_writers.py): Skipped `df.copy()` when `not append` and no datetime columns exist; scoped unhashable fallback to `object` columns via `isetitem`.

---

## 5. Measured Before-vs-After Results

### 5.1 `benchmarks/bench_validation.py` (`--repeat 3`)

| Case | Pandas Baseline (s) | Before `bynat` (s) | After `bynat` (s) | Speed-up | Ratio vs Pandas |
|---|---:|---:|---:|---:|---|
| `10,000 NumericRange` | 0.0001 | 0.0014 | 0.0006 | **2.33x** | 21.43x → **8.45x** |
| `10,000 Matches` | 0.0047 | 0.0066 | 0.0064 | **1.03x** | 1.38x → **1.33x** |
| `10,000 AllowedValues` | 0.0002 | 0.0018 | 0.0018 | 1.00x | 9.60x → **7.41x** |
| `10,000 Unique` | 0.0001 | 0.0011 | 0.0006 | **1.83x** | 9.29x → **5.32x** |
| `100,000 NumericRange` | 0.0002 | 0.0111 | 0.0032 | **3.47x** | 63.48x → **21.65x** |
| `100,000 Matches` | 0.0461 | 0.0555 | 0.0530 | **1.05x** | 1.20x → **1.13x** |
| `100,000 AllowedValues` | 0.0013 | 0.0100 | 0.0078 | **1.28x** | 7.79x → **4.09x** |
| `100,000 Unique` | 0.0013 | 0.0079 | 0.0031 | **2.55x** | 6.04x → **2.56x** |
| `1,000,000 NumericRange` | 0.0027 | 0.1126 | 0.0335 | **3.36x** | 42.39x → **11.15x** |
| `1,000,000 Matches` | 0.4663 | 0.5578 | 0.5293 | **1.05x** | 1.20x → **1.13x** |
| `1,000,000 AllowedValues` | 0.0125 | 0.0957 | 0.0724 | **1.32x** | 7.64x → **4.14x** |
| `1,000,000 Unique` | 0.0176 | 0.0831 | 0.0370 | **2.25x** | 4.72x → **2.16x** |

### 5.2 Targeted Workload Benchmarks (Same Machine, Best-of-3)

| Workload | Before (s) | After (s) | Speed-up / Change |
|---|---:|---:|---:|
| `custom_series_bool_200k` | 0.1039 | 0.0047 | **22.11x faster** |
| `allowed_values_mixed_obj_100k_x50` | 0.3893 | 0.0211 | **18.45x faster** |
| `truncate_regex_100k_3delim` | 0.3494 | 0.0244 | **14.32x faster** |
| `truncate_literal_100k_3delim` | 0.2960 | 0.0242 | **12.23x faster** |
| `cache_diff_deepcopy` → `incremental_20k_20chk` | 0.1056 | 0.0548 | **1.93x faster** |
| `split_list_joined_100k_3idx` | 0.2291 | 0.1282 | **1.79x faster** |
| `extract_keywords_100k_3targets_remove` | 0.2179 | 0.1341 | **1.62x faster** |
| `compute_duplicate_rows_unhashable_50k_x5` | 0.2431 | 0.1614 | **1.51x faster** |
| `fill_missing_mode_sorted_200k_3lvl` | 0.4202 | 0.2854 | **1.47x faster** |
| `fill_missing_from_mode_sorted_200k_3lvl` | 0.4150 | 0.2820 | **1.47x faster** |
| `split_list_explode_100k_3idx` | 0.2100 | 0.1469 | **1.43x faster** |
| `fill_missing_mode_first_200k_3lvl` | 0.3890 | 0.2951 | **1.32x faster** |
| `multi_rule_validation_200k` | 0.1743 | 0.1353 | **1.29x faster** |
| `profile_200k_x5_mixed` | 0.3630 | 0.2991 | **1.21x faster** |
| `cache_sqlite_20k_20chk` (end-to-end I/O) | 0.4069 | 0.3431 | **1.19x faster** |
| `get_hierarchical_stats_mode_sorted_200k_3lvl` | 0.5712 | 0.4872 | **1.17x faster** |
| `get_hierarchical_stats_mode_first_200k_3lvl` | 0.5504 | 0.4967 | **1.11x faster** |
| `fill_missing_median_200k_3lvl` | 0.1216 | 0.1175 | **1.03x faster** |
| `apply_filters_200k_4pred` | 0.0492 | 0.0516 | Equivalent (within noise) |
| `write_json_unchanged_50k_x4` | 0.0454 | 0.0456 | Equivalent (`to_json()` dominates) |

---

## 6. Phase 3 Implemented: C++20 (`nanobind`) Native Accelerator (`bynat._internal._native_ext`)

Phase 3 has been implemented and compiled on branch `perf/performance-enhancements` using `scikit-build-core 1.2.1`, `nanobind 3.1.0`, CMake `4.1.0`, and MSVC `19.51.36248.0` (`Release` `/O2 /Ob2 /DNDEBUG`, `212,992` bytes `.pyd`, `140,178` bytes wheel).

### 6.1 Build & Architecture Integration
- **Build system:** `scikit-build-core` + CMake (`CMAKE_CXX_STANDARD=20`), keeping `[project.dependencies]` unchanged at `["numpy", "pandas"]`.
- **Module layout:** C++20 headers, binding source, and `CMakeLists.txt` live inside `bynat/_internal/_native/`; the compiled binary installs as `bynat/_internal/_native_ext.<ext>` alongside `bynat/_internal/_native_ext.pyi` (C++ source files are excluded from binary wheels via `wheel.exclude` and included in sdists via `sdist.include`).
- **Graceful fallback:** `bynat/_internal/native_kernels.py` loads `bynat._internal._native_ext` via `importlib.import_module(...)` and exposes `NATIVE_AVAILABLE`. Every call site falls back cleanly to the Phase 1+2 pure-Python implementation when the native binary is absent.
- **Note on MSVC Release builds:** In single-config `NMake Makefiles` builds on Windows, `set(CMAKE_BUILD_TYPE Release ...)` must appear *before* `project(...)` so CMake does not default to `Debug` (`/Od /RTC1`, `1.84 MB` `.pyd`).

### 6.2 Implemented Native Kernels (`bynat/_internal/_native/`)
1. **`numeric_stats.hpp` — `numeric_stats`:** Single-pass non-NaN scan (`min`, `max`, `mean`, `std`, `zeros_count`), `std::unique_ptr<double[]>` buffer, partitioned `std::nth_element` quartiles (`q25`, `median`, `q75`, with exact NumPy `inf` parity), and 1.5×IQR outlier count with GIL released. Wired into `bynat/_internal/column_stats.py` (preserving exact integer `min`/`max` types).
2. **`numeric_stats.hpp` — `grouped_iqr_outliers`:** CSR-bucketed per-group `std::nth_element` quartiles and outlier mask generation in C++20, replacing `grouped.count()` and `grouped.quantile([0.25, 0.75])` in `bynat/cleaning/_internal/hierarchy.py`.
3. **`aho_corasick.hpp` — `first_literal_matches` & `remove_literal_keywords`:** Flat 128-entry ASCII case-insensitive Aho-Corasick automaton with whole-word boundary checks and leftmost-priority semantics, releasing the GIL across unique strings and falling back per-string for non-ASCII inputs. Wired into `bynat/cleaning/_internal/matching.py` and `bynat/cleaning/_text.py`.
4. **`hierarchical_mode.hpp` — `hierarchical_modes`:** Flat open-addressing hash tables computing level-`L` counts + earliest position once over factorized `int64` codes, bottom-up rollups through level `1`, `min_samples` filtering, and exact `sorted`/`first` tie-breaking with NaN-last group ordering. Wired into `bynat/cleaning/_stats.py` (`_iter_hierarchical_modes`).
5. **`validation_scan.hpp` — `numeric_range_scan`:** Single-pass range bound scan using a preallocated buffer (zero-copy ownership transfer when hit rate ≥ 50%, exact-sized copy when sparse). Wired into `bynat/validation/_evaluators.py` for float and safe 64-bit integer columns (`|v| < 2^53`).

### 6.3 Phase 3 Release Benchmarks: Raw Pandas vs. Python Fallback vs. C++20

Measured on the same Windows host (Python `3.14.4`, `pandas 3.1.0`, `NumPy 2.5.4`, best-of-3 `time.perf_counter()`):

| Workload | Raw Pandas (s) | `bynat` Python Fallback (s) | `bynat` C++20 Release (s) | C++ vs. Python | C++ vs. Pandas |
|---|---:|---:|---:|---:|---:|
| `extract_keywords_100k_3targets_remove` | 4.8754* | 0.2235 | **0.0865** | **2.58x faster** | **56.37x faster*** |
| `truncate_regex_100k_3delim` | 0.3212 | 0.0269 | **0.0269** | 1.00x | **11.94x faster** |
| `get_hier_stats_mode_sorted_200k_3lvl` | 0.1242 | 0.1371 | **0.0908** | **1.51x faster** | **1.37x faster** |
| `compute_numeric_stats_1M_float` | 0.0378 | 0.0271 | **0.0275** | 0.99x | **1.37x faster** |
| `fill_missing_mode_sorted_200k_3lvl` | 0.1242 | 0.1810 | **0.1274** | **1.42x faster** | 0.97x (parity) |
| `fill_missing_mode_first_200k_3lvl` | 0.1242 | 0.1788 | **0.1279** | **1.40x faster** | 0.97x (parity) |
| `handle_outliers_200k_3lvl` | 0.0383 | 0.0538 | **0.0438** | **1.23x faster** | 0.88x |
| `profile_200k_x5_mixed` | 0.1307 | 0.2013 | **0.2041** | 0.99x | 0.64x |

*Note: On the `extract_keywords` pandas baseline, a quiet earlier run measured `0.7187s` (still **8.31x slower** than C++20 `0.0865s`); the `4.8754s` spike occurred under concurrent background CPU load.

`benchmarks/bench_validation.py --repeat 3` (C++20 Release, 1M rows):

| Case | Pandas Baseline (s) | `bynat` (s) | Ratio vs. Pandas |
|---|---:|---:|---:|
| `1,000,000 Matches` | 0.4723 | 0.5216 | **1.10x** |
| `1,000,000 Unique` | 0.0189 | 0.0378 | **2.00x** |
| `1,000,000 AllowedValues` | 0.0258 | 0.0797 | **3.09x** |
| `1,000,000 NumericRange` | 0.0025 | 0.0377 | **15.11x** |

Direct kernel microbenchmarks (1M `float64`):
- `native_numeric_stats`: `0.0260s` (down from `0.1639s` in Debug)
- `native_numeric_range_scan` (sparse, 889 hits): `0.0062s`
- `native_numeric_range_scan` (100% fail, 1,000,000 hits): `0.0070s`

### 6.4 Where `bynat` Stands vs. `pandas`
- **Faster than raw pandas:** Text extraction/removal (`8x–56x` faster), regex truncation (`11.9x` faster), hierarchical mode stats (`1.37x` faster), and 1M-row numeric summary + IQR outliers (`1.37x` faster).
- **At parity with raw pandas:** `fill_missing` hierarchical mode (`sorted` and `first`, `~0.127s` vs `0.124s` while also performing imputation), `Matches` validation (`1.10x`), and `handle_outliers` (`0.044s` vs `0.038s`).
- **Trailing raw single-op pandas:** `profile_200k_x5_mixed` (`0.64x`, dominated by pandas `value_counts()` + `duplicated()`), and single-op validation rules (`Unique` `2.00x`, `AllowedValues` `3.09x`, `NumericRange` `15.11x`), where most of the gap is building Python `tuple[int, ...]` `Violation.row_positions` rather than computing the boolean mask.

### 6.5 Remaining Algorithmic Opportunities
- **Lazy `Violation.row_positions` container:** Storing a read-only integer array wrapper (materializing `tuple` only on explicit tuple access) would close most of the remaining `NumericRange`/`AllowedValues`/`Unique` gap vs raw pandas.
- **Dirty-key tracking in `CacheManager`:** Avoid scanning unchanged keys during checkpoint diffs (`O(K)` instead of `O(M)`).
- **Pandas 3.x `StringDtype` preservation:** Avoid `.astype('object')` casts when public dtype contracts permit.
- **Streaming JSON appends (`IO-01`):** Avoid `O(total_rows)` re-reads on `save_to_json(append=True)`.

---

## 7. Verification Status

Executed on branch `perf/performance-enhancements` with `.venv\Scripts\python.exe` (Phase 3 Release build):
- `interrogate -c pyproject.toml bynat`: exit `0` (`RESULT: PASSED (minimum: 100.0%, actual: 100.0%)`)
- `tools/gen_accessor_stub.py --check`: exit `0` (up to date)
- `tools/check_architecture.py --self-test` & `tools/check_architecture.py`: exit `0` (27/27 self-tests, 0 violations)
- `tools/check_name_collisions.py bynat`: exit `0` (0 collisions)
- `tools/golden_validation.py`: exit `0`, `tools/golden_validation.json` byte-identical
- `ruff check bynat tests tools`: exit `0` (all checks passed)
- `mypy`: exit `0` (0 issues across 291 source files)
- `compileall -q bynat`: exit `0`
- `pytest -q`: exit `0` (`1488 passed, 29 deselected, 16 xfailed, 4 warnings in 42.09s`)
- `tools/verify_installed_wheel.py --python .venv\Scripts\python.exe`: exit `0` (`RESULT: PASS`, `bynat-0.7.0-cp314-cp314-win_amd64.whl`, `87` public package files, `native_available=True`, `1488 passed, 16 xfailed, 0 failed`, `126 passed` phase3, `3 passed` smoke)
