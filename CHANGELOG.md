# Changelog

## [0.8.0]

### Breaking changes
- `fill_missing` and `fill_missing_from` now raise `ValueError` when no imputation source is configured (`hierarchy_cols` is `None` or empty and `fallback_global=False`).
- `fill_missing` now raises `ValueError` when any column in `hierarchy_cols` is missing from the DataFrame or when target and hierarchy columns overlap, matching `fill_missing_from`.
- `fill_missing_from` no longer accepts `targets=`. Pass the target columns positionally or with `*target_cols` instead.
- Missing targets no longer abort the call when at least one target is valid: `fill_missing` and `fill_missing_from` warn once with closest-column suggestions and continue. They raise `ValueError` naming the missing columns only when no target is valid.
- `handle_outliers` and `drop_outliers` now validate `min_samples` (int >= 1; booleans, strings and floats rejected) and raise when the hierarchy is empty unless `fallback_global=True`.

### Added

- **New validation API.** `bynat.validation` is now available, with `validate(df, rules)` checking a `pandas.DataFrame` against rules you write and telling you what fails. It reads your data and never changes it.
  - Five rules ship with it: `RequiredColumns`, `NotNull`, `Unique`, `NumericRange` and `AllowedValues`.
  - Rules run in the order you give them, and you get back a `ValidationReport` with one check per rule.
  - Each finding has a stable reason code, such as `missing_value` or `duplicate_value`. Findings tied to rows report their row positions, counting from 0.
  - Use it any of three ways: `validate(df, rules)` from `bynat.validation`, `BaseData(df).validate(rules)`, or `df.bynat.validate(rules)` after `import bynat`. All three give the same report.
  - It needs only `pandas` and `numpy`, with no optional extras.
 - **Easier-to-read validation reports.** `ValidationReport` now has a few helpers, so you can use a report without writing loops.
  - `print(report)` shows a short pass/fail summary.
  - `report.to_frame()` returns a DataFrame with one row per violation.
  - `report.failed_rows(df)` returns the rows that failed, found by position. Pass a rule or a reason to narrow it down.
  - `report.failed_rows(df, reason="duplicate_value", include_originals=True)` also includes the first occurrence of each duplicated key. The default remains False.
  - `report.raise_if_failed()` raises a `ValidationError` importable from `bynat.validation` (a `ValueError` subclass) if any check failed. The message is the report, and the report is on its `.report` attribute.
  - These are additions only. Existing reports, equality and `__repr__` behave exactly as before.
- **Failure-first validation reports.** `print(report)` now shows the failed checks first and hides the ones that passed.
  - If some checks passed, it adds a line at the end, for example `✓ 3 other checks passed`.
  - If every check passed, it prints a single line: `Validation passed: N checks`.
  - Want to see everything? Use `report.summary(show_passed=True)` to include the passing checks too.
  - Use `report.summary(max_rows=N)` to choose how many row positions show for each violation. The default is 5.
  - Failed reports with hidden passing checks append a hint to the count line pointing to `report.summary(show_passed=True)`; pass `show_hint=False` to suppress it.
- **Column-first validation.** `validate`, `BaseData.validate` and `df.bynat.validate` now also accept a schema, so you can describe your rules per column, for example `{"id": ["required", "unique"], "age": {"range": (18, 99)}}`.
  - Rules are emitted deterministically: column order, then written rule order.
  - A schema gives the same report as the equivalent list of rules.
  - Rules on a combination of columns still use the `Unique` class directly.
- **New validation rules.** `Matches`, `DType` and `Custom` join the five rules you already have, so you can check text patterns, column types, and your own conditions.
  - Mistakes in how you set up a rule fail right away, when you create it. That covers invalid patterns, unknown dtype kinds, and bad `Custom` reasons.
  - If a `Custom` function raises an error, or returns something that isn't one True/False per row, you get a single `custom_error` finding. The remaining rules still run.
  - They work as rule classes, in the schema shorthand, and through all three entry points.
  - `Matches` checks values against a regular expression. Choose full or search matching, and case-sensitive or not. Values that aren't text are reported as `incompatible_value`, not converted.
  - `DType` checks the kind of a column: `numeric`, `integer`, `float`, `bool`, `string`, `datetime` or `category`. Booleans don't count as numeric or integer. A mismatch gives one `wrong_dtype` finding, with no row positions.
  - `Custom` takes one column or several. Row positions always point to the right rows of your full table, even when the index has repeated labels. It supports `missing_policy="ignore"` and `"fail"`, and a snake_case `reason` of your choice.
- **Integer column labels.** Validation, schemas, and `suggest_rules` accept string and integer DataFrame column labels, keeping each label's type. A schema keyed by `0` targets the integer column, not `"0"`; NumPy integer labels are normalized to plain `int`. Booleans, floats, tuples, and NaN are rejected with a clear `TypeError`.
- **Rule suggestions.** `bynat.validation.suggest_rules(df)`, `BaseData(df).suggest_rules()` and `df.bynat.suggest_rules()` look at your data and return a starter schema, written column by column.
  - It builds on the profiling statistics, gives the same result every time, and returns plain Python types.
  - It never changes your DataFrame, and passing the schema back to `validate` on the same data works.
  - Treat suggestions as a starting point. They only reflect the data they saw, and the minimum and maximum they pick are not business rules, so review them before you rely on them.
- **Every violation now explains itself.** Each violation has a short, plain-English `detail`, with a few example values in row order (3 by default, see `max_examples`). Every example is shown with `repr` and cut at 40 characters.
  - `print(report)` adds the detail to each violation line. If the line would pass 100 characters, the detail moves to an indented line below it.
  - `report.to_frame()` includes the `detail` too.
- **Control the examples in violation details.** `validate`, `BaseData.validate` and `df.bynat.validate` now accept `unique_examples` and `max_examples`.
  - `unique_examples=True` (the default) shows each example value once, in the order it first appears. Two values count as the same when their `repr` is the same.
  - Pass `unique_examples=False` if you want repeated values to show up.
  - `max_examples` sets how many examples each violation shows. The default is 3.
- **Install all optional extras at once.** Added the `all` optional dependency group (`pip install "bynat[all]"`), which combines the dependencies of `translation`, `geocoding`, `currency`, `categorization`, `nlp`, and `sql`.
- **Configurable mode tie-breaking.** Added `tie_breaker` (`"sorted"` default matching pandas' sorted mode output, or `"first"` selecting the earliest occurring tied value in the original data) to `get_hierarchical_stats`, `fill_missing`, and `fill_missing_from` across the shared functions, `BaseData`, and `df.bynat`.
- **Native C++20 accelerator kernels (`bynat._internal._native_ext`).** Switched packaging to `scikit-build-core` + `nanobind` (keeping runtime dependencies at `numpy` and `pandas` only) with automatic pure-Python fallback for numeric profiling statistics, grouped IQR outlier detection, ASCII Aho-Corasick literal keyword extraction/removal, bottom-up hierarchical mode rollups, and single-pass `NumericRange` validation scans. See `docs/PERFORMANCE_REPORT.md` for Release benchmarks and head-to-head comparisons against pandas.
- **Prebuilt wheels.** bynat now ships native wheels for Linux (`manylinux_2_28` and `musllinux`, x86_64 and aarch64), macOS (arm64 and x86_64) and Windows (x86_64 and ARM64) for CPython 3.11 through 3.14. Any other platform installs from the source distribution: with a C++20 compiler the native kernels are built, without one bynat falls back to pure Python and produces the same results.

### Changed

- **Unified validation.** `fill_missing`, `fill_missing_from`, `handle_outliers` and `drop_outliers` share one validation helper in `bynat/cleaning/_stats.py` (`_resolve_and_validate`). It flattens and deduplicates targets, validates `min_samples`, resolves the hierarchy, enforces the overlap/source rules, warns once about missing targets, and raises when none are valid. The numeric rule stays per function: outliers always require numeric targets, while `fill_missing`/`fill_missing_from` require them only for `median`/`mean`, so `mode` still works on text columns.
- **`fallback_global` on the outlier functions.** `handle_outliers` and `drop_outliers` now accept `fallback_global`; with an empty hierarchy it evaluates leftover rows against each target's global 1.5 IQR instead of raising.
- **Faster profiling and saving.** `profile()` is quicker on text columns, and `save_to_json` is quicker at noticing that a file hasn't changed. The results are the same as before.
- **Broad Phase 1 & Phase 2 performance improvements.** Added `Violation._from_position_array`, per-validation `ValidationFrameCache`, `O(1)` mixed-object `AllowedValues` probing, and a boolean fast path for `Custom` rules; replaced full-cache `deepcopy` checkpoints in `CacheManager` with incremental `O(delta)` baseline updates; fused numeric quantiles and reused `value_counts()` for `distinct_count` in `profile()` while scoping unhashable duplicate fallbacks to `object` columns; replaced repeated raw-row mode sorts with bottom-up count rollups and sparse missing-row merges in `get_hierarchical_stats`, `fill_missing`, and `fill_missing_from`; deduplicated `truncate_after_substring`, combined `extract_keywords` removal passes, switched `split_list_objects` to single-pass extraction, and combined `apply_filters` predicates into a single mask.

### Fixed

- **Duplicate-row counts follow cell values.** Profiling now treats all missing values as equal, including inside containers. Lists, tuples, dictionaries, and ndarrays remain distinct kinds; ndarray shape matters, while sets and frozensets count as the same kind.
- **`extract_keywords` keeps the values you already have.** If the target column already had values, such as `"USA HQ"` or mixed-case text, they are left as they were instead of being title-cased.
- **Different values no longer share a cache entry.** The cache key format now tags non-string types so values like `1`, `1.0`, `"1"`, `True`, the missing-value types (`None`, `NaN`, `pd.NA`, `pd.NaT`), and containers each get their own cache key and can't return another's result. Old entries stored under the legacy `str(value)` key format are read once on lookup while newly written entries use the new tagged format.
- **`split_list_objects` handles nested values.** Extracting or exploding lists that contain nested lists (including `[]` and `[None]`), dictionaries, or NumPy arrays no longer raises an error or drops items.
- **Hierarchical `mode` preserves `NaN`/`None` group keys on pandas 2.x (BRK-001).** `fill_missing`, `fill_missing_from`, and `get_hierarchical_stats` now pass an explicit dtype-appropriate `fill_value` to `Index.take`, preventing `-1` missing-group codes from wrapping to the last valid label and causing duplicate logical keys.
- **`NumericRange` guards large integer precision against float bounds (BRK-002).** Columns with `int64`/`uint64` values of magnitude `>= 2^53` now fall back to exact Python comparisons when checked against float bounds instead of losing precision through `float64` casting.
- **`extract_keywords` collapses whitespace between removal groups (BRK-003).** With `remove_extracted=True`, both the native C++20 and pure-Python paths now collapse whitespace between sequential target removal groups so multi-word keywords spanning removed tokens still match.
- **`profile()` preserves exact odd-length medians with infinities (BRK-004).** `compute_numeric_stats` no longer returns `None` from `0 * inf` quantile interpolation when an odd-length column contains `±inf`.
- **`NumericRange` fallback matches native `float32` comparisons (BRK-005).** The pure-Python fallback now upcasts `float32` columns to `float64` when comparing against float bounds, matching the native kernel and Python semantics under NumPy 2.x (NEP 50).
- **Validation details preserve distinct scalar examples past row 64 (BRK-006).** `sample_cell_values` now skips pandas `drop_duplicates` on `object` and `float` tail slices so distinct representations (`1`, `1.0`, `True`, `-0.0`, `0.0`) are preserved.
- **Native `NumericRange` matches Python bound precedence on equal exclusive bounds (BRK-009).** `validation_scan.hpp` now uses `else if` for the upper-bound flag so equal exclusive bounds consistently report `"below minimum ..."` in violation details.

## [0.7.0]

### Breaking changes

- **`inplace` is now reserved on variadic `df.bynat` methods.** In `0.6.6`, `extract_keywords`, `split_list_objects`, `truncate_after_substring`, `melt_transform_pivot`, and `extract_entities_nlp` forwarded extra keywords through flexible arguments, so `inplace` could be treated as method data or passed on as an option instead of controlling mutation. It now controls mutation on supported transformations, so code that relied on `inplace` as another argument may behave differently.

### Added

- **New analytics API.** `bynat.analytics` is now available, with `Analyzer` providing `get_categorical_distribution`, `get_numerical_aggregation`, `get_time_series`, `get_kpi_value` and `get_bins`. Each one summarizes a `pandas.DataFrame` into a dictionary (`{"data": ...}`) that is ready for charts, dashboards and APIs.
  - Use it either as `df.bynat.<method>` after `import bynat`, or as `Analyzer(df)` from `bynat.analytics`. Both give the same results.
  - It needs only `pandas` and `numpy`, supports optional `filters` and post-aggregation `rules`, and is not tied to Power BI or any other application.
  - `Analyzer` checks that it receives a `pandas.DataFrame`. Distribution, aggregation, time-series and bin methods return empty data when a required column is missing or the frame has no rows.
  - KPI results follow the aggregation you choose: `count` returns `0` for an empty frame, while a missing source column returns `None` for the other aggregations.
  - Filter and aggregation problems are logged as warnings, and unsafe or unsupported computed rules are skipped.
- **`inplace=True` on `df.bynat`.** Every transformation that supports `inplace` on `BaseData` now supports it on the accessor too, such as `drop_by_substring`, `rename_by_substring`, `reorder_columns`, `move_column`, `extract_keywords`, `fill_missing`, `handle_outliers`, `drop_outliers`, `convert_to_usd` and `extract_entities_nlp`.
  - `inplace=True` changes your DataFrame directly and returns `None`, and every reference you hold to it sees the change.
  - The default (`inplace=False`) returns a new DataFrame and leaves the original untouched.
  - Pass it by keyword on any method, or positionally where `BaseData` accepts it positionally, for example `df.bynat.rename_all_DOTS("_", True)`.
  - `handle_outliers`, `drop_outliers`, `fill_missing` and `fill_missing_from` still return the hierarchical statistics frame when `get_hierarchical_stats=True`, even with `inplace=True`.
- **IDE support for the new methods.** Autocomplete and static type checking now cover the new analytics methods and the `inplace` signatures.
- **Better autocomplete and type checking in your IDE.** Parameters that accept a fixed set of strings now suggest their valid values and flag typos before you run the code: `strategy` (`"median"`, `"mean"`, `"mode"`), `position` (`"before"`, `"after"`), `orient` and `if_exists` on the JSON/SQL save methods, and `orient` on the analytics methods. This works on `df.bynat`, on `BaseData`, and on the module-level functions.
- **"Did you mean?" suggestions for column names.** If you mistype a column name, the error now suggests the closest match, for example `Did you mean 'address'?`. The same hint is added to the analytics log warnings.
- **Rich display of profiling results in Jupyter.** `ProfileReport`, `DatasetProfile` and `ColumnProfile` now render as formatted tables directly in a notebook cell. Large reports are truncated to the first 50 columns with a "... N more columns" note.
- **A clearer "Optional features" section in the README.** It lists each extra, the features it enables, and the exact install command.

### Changed
- **Clearer errors for missing optional dependencies.** When a feature needs a package you have not installed, the error now includes the exact command, for example `pip install 'bynat[translation]'`.
- **Clearer error when Python has no `sqlite3` module.** `import bynat` now fails with a single explanatory message instead of a bare `ModuleNotFoundError`. The README now lists this requirement. It is included in standard Python builds, so most users are not affected.
- **Docstrings now name the required extra.** Every function that needs an optional dependency says which extra to install.
- **Analytics aggregation docs.** The `agg_func` docs now list common values (`mean`, `sum`, `median`, `min`, `max`, `count`). Other pandas aggregation names are still accepted.

### Fixed

- **README corrections about optional features.** The README implied that some features worked without extra packages. Only core cleaning, profiling, analytics and keyword extraction (which has a regex fallback) work with a base install. Categorization, SQL export, currency conversion, NLP and translation need their extras.

## [0.6.6]

### Added

- Reference-based missing value imputation via `fill_missing_from` (`STATS-02`), computing imputation statistics exclusively from a separate reference DataFrame (e.g., training data) to prevent data leakage in train/test workflows. Available via `bynat.cleaning.stats.fill_missing_from`, `df.bynat.fill_missing_from`, and `BaseData.fill_missing_from`.
- Schema column mapping via `match_cols` (dict mapping target column names to reference column names) in `fill_missing_from` for datasets with divergent column naming conventions.
- `min_samples` parameter in `fill_missing` and `fill_missing_from` (`STATS-01`), requiring a minimum threshold of non-null observations within a hierarchical group before supplying an imputation statistic, falling through to coarser hierarchy levels when not met.
- `fallback_global` parameter in `fill_missing` and `fill_missing_from` (`STATS-01`), optionally applying column-wide imputation when hierarchy levels are exhausted or when `hierarchy_cols=None`.

## 0.6.5

This release introduces the DataFrame data quality profiling API (`DQ-01`), providing non-mutating profiling reports with dataset-level metrics, per-column quality summaries, kind detection, and descriptive statistics across pandas data types. It also introduces static typing preservation and editor hover support (`DX-01`), providing PEP 484 stub files, PEP 561 packaging marker, docstring synchronization tooling, and formal project branding.

### Added

- Data quality profiling API: `bynat.profile(df, *columns, output_type=None)`, `df.bynat.profile(*columns, output_type=None)`, and `BaseData.profile(*columns, output_type=None)` generate structured data quality reports without mutating the input DataFrame.
- Profiling data structures: `ProfileReport`, `DatasetProfile`, and `ColumnProfile` in `bynat.cleaning.profile` (with `ProfileReport` and `profile` re-exported at top-level `bynat`).
- Multiple report output formats via `output_type`: `None` or `ProfileReport` (interactive object with attribute and dict access), `dict` (pure JSON-serializable primitives), `pandas.DataFrame` (one summary row per profiled column with `stat_` prefixes), or any `BaseData` subclass.
- Column kind detection across broad kinds (`numeric`, `categorical`, `boolean`, `datetime`, `other`) with type-specific statistics, missing value analysis via `isna()`, duplicate row detection with `keep="first"` semantics supporting unhashable nested cells (lists/dicts), sample standard deviation, and IQR-based outlier counts.
- Programmatic conversions: `report.to_dict()` for JSON serialization and `report.to_dataframe()` for tabular quality summaries.
- Brand assets: project logos and iconography in `assets/Full Logo/` and `assets/Icon/`, and formal trademark guidelines in `TRADEMARKS.md`.
- Documentation drift regression test: `tests/test_doc_drift.py` ensuring docstrings and accessor stubs remain synchronized with implementation functions.

### Changed

- Scoped `bynat.cleaning` exports exclusively to the public class-based API (`BaseData`, `CsvFile`, `JsonFile`). Top-level convenience functions (`read_csv`, `read_json`, `profile`, `ProfileReport`) and the accessor (`BynatAccessor`) remain accessible from the root `bynat` package.

### Fixed

- Preserve method signatures, parameter names, defaults, and return types in static type checkers (Pyright, Pylance, mypy) for `BaseData` methods decorated with `_shares_doc`.
- Generate `bynat/cleaning/accessor.pyi` so static type checkers and IDEs can inspect `BynatAccessor` methods with full parameter signatures, return types, and docstrings on hover.
- Make docstrings statically visible in `BaseData` via `tools/sync_docs.py` using implementation functions as the single source of truth, backed by automated drift tests.
- Ship PEP 561 `py.typed` marker and `.pyi` stubs in the built package distribution.
- Ensure compatibility shims `bynat.cleaning.Cleaning` and `bynat.caching.Caching` re-export all module members for static analysis.

## 0.6.0

This release moves the cleaning API to a `df.bynat` pandas accessor, splits the implementation into focused modules, routes every external-service method through one cached-lookup engine with injectable providers, and speeds up keyword extraction, outlier detection, and external calls. Review the **Breaking changes** and **Deprecated** sections before upgrading.

### Breaking changes

- **Methods no longer return the original object.** Early exits (for example a missing column, or nothing to rename) used to return `self`, an alias of the input, while normal paths returned a copy. Every transformation now returns a new object by default. Code that relied on `result is frame` must use the returned object instead. Methods called with `inplace=True` retain their in-place behavior.
- **`BaseData.__module__` is `bynat.cleaning.base`.** `bynat.cleaning.Cleaning` and `bynat.caching.Caching` still import and resolve to the new modules, so existing imports and pickles keep working.
- **`convert_to_usd` downloads each currency once.** A custom or fake `yfinance` must return history with a `DatetimeIndex`; yearly means are computed from one download covering every year the look-back may need, instead of one download per year. Per-item failures in the currency-code lookup are now logged and left uncached instead of propagating.

### Deprecated

- No deprecations are introduced for `inplace`, `BaseData`, `JsonFile`, or `CsvFile`. These APIs remain supported, and `df.bynat` remains an optional, complementary interface.
- The misspelled `noisey_terms` parameter is not supported. Use `noisy_terms` instead.

### Added

- `df.bynat` accessor, registered on import, exposing every cleaning, enrichment, and export method on ordinary DataFrames. It never modifies the original frame and has no `inplace` argument. `df.bynat.with_cache(directory_or_manager)` selects the cache.
- `bynat.read_json(path, key=None)` and `bynat.read_csv(path, **read_kwargs)` return plain DataFrames.
- `bynat.caching.shared_cache_manager(cache_dir=None)` returns one `CacheManager` per resolved directory.
- Provider protocols `Translator`, `Geocoder`, and `RateSource` in `bynat.cleaning.enrich`, with `GoogleTranslatorProvider`, `NominatimGeocoder`, and `YFinanceRateSource` as defaults. `translate_categorical_column`, `translate_conditional_column`, `fill_missing_coordinates`, and `convert_to_usd` accept `provider=`.
- `translate_conditional_column(random_state=0)` makes partition sampling reproducible; pass `None` for unseeded sampling.
- `mypy` configuration for the cache manager and the cleaning helpers, a `dev` extra, and a CI type-checking job.
- `benchmarks/` scripts comparing the optimized methods with the `0.3.0` algorithms.

### Fixed

- `split_list_objects(inplace=True, explode_rows=True)` now reshapes the original object instead of silently leaving it unchanged.
- pandas operations on `BaseData` no longer construct a new `CacheManager` each time; derived frames share the original's manager, which is created on first use.
- `melt_transform_pivot` results keep the source frame's `CacheManager` instead of falling back to the default cache directory.
- `handle_outliers` and `drop_outliers` no longer fail or miss outliers in groups with null hierarchy keys on pandas 2, because bounds are no longer merged back on the key columns.

### Changed

- `Cleaning.py` is split into `columns`, `text`, `stats`, `enrich` (`translate`, `geocode`, `currency`, `nlp`, `engine`, `providers`), `io`, `accessor`, and `base` modules, and `Caching.py` is now `bynat/caching/manager.py`. `bynat.cleaning` re-exports the same public names.
- Translation, geocoding, currency-code lookup, and NLP extraction share one cached-lookup engine: unique values, cache lookup, fetching, `save_every` checkpoints, and logged, uncached failures.
- Translation no longer sleeps 0.2 seconds after each value. Providers with `translate_batch` get chunks of values; otherwise requests run in a small rate-limited thread pool (`GoogleTranslatorProvider`: four workers, at most five requests per second, one translator per thread).
- `extract_keywords` builds the combined source text with vectorized concatenation instead of a row-wise `agg(..., axis=1)`, matches each unique combined text once with a single combined pattern, or an Aho-Corasick automaton for ASCII text when `pyahocorasick` is installed, and removes keywords once per unique value. Results are unchanged.
- `handle_outliers` and `drop_outliers` share one generator of per-level outlier masks with one grouped `quantile([0.25, 0.75])` per level and no merge. Results are unchanged.
- `translate_conditional_column` processes partitions with one `groupby` instead of filtering the frame once per partition.
- `hierarchy_cols` given as a single string to `handle_outliers` or `drop_outliers` is treated as one column, as in `fill_missing`.

## 0.3.0

This release adds a SQLite-backed caching system with automatic migration from legacy JSON caches, safer concurrent cache updates, and improved cache persistence, alongside optional hierarchical statistics in hierarchy-aware cleaning methods and configurable spaCy pipeline components, while preserving existing default behavior.

### Breaking changes

None.

### Added

- `handle_outliers`, `drop_outliers`, and `fill_missing` accept `get_hierarchical_stats=False`. When enabled, they reuse `get_hierarchical_stats()` and return original-data hierarchical statistics alongside non-inplace results, or directly for inplace calls.
- `extract_entities_nlp` accepts configurable spaCy pipeline components through `disable`, rejects components required for lemmatization, warns for unknown names, and isolates caches by target column, model, and normalized configuration.

### Fixed

None.

### Changed

- Removed the deprecated `noisey_terms` parameter; use `noisy_terms` instead.
- `CacheManager` stores each function cache as rows in a SQLite database named `cache.sqlite3` instead of one JSON file per function, while keeping `load_function_cache`, `get_column_cache`, `save_function_cache`, and `delete_column_cache` and their ordinary dictionary results.
- Legacy `<func_name>_cache.json` files are migrated into SQLite at most once; existing SQLite rows take precedence over stale JSON; malformed or non-object JSON is quarantined to a `.corrupt` path for recovery, while valid JSON with unsupported nested bucket shapes remains in place, unmarked, for recovery.
- `save_function_cache` writes only the added, changed, and removed entries in one transaction, so a failed save keeps the previous state for retry, concurrent writers merge disjoint keys, and same-key writes take the last committed value.
- Deleting a column bucket removes only the entries known when the cache was loaded, so rows added concurrently or in unrelated buckets are preserved.

## 0.2.0

This release changes how problems are reported. Review the **Breaking changes** before upgrading.

### Breaking changes

- **Messages use `logging` instead of `print`.** Everything is logged under the `bynat` logger. Warnings (skipped columns, failed lookups) still appear on stderr by default; progress and checkpoint messages are `INFO` and hidden unless you enable them, e.g. `logging.basicConfig(level=logging.INFO)`. Code that captured stdout to read these messages must read log records instead.
- **Invalid arguments raise instead of printing and returning unchanged data:**
  - `fill_missing` and `get_hierarchical_stats` raise `ValueError` for an unknown `strategy`.
  - `save_to_json` raises `ValueError` for an empty `file_path`, and when `append=True` but the existing file cannot be read with the given `orient`. It previously overwrote that file, losing its contents.
  - `save_to_sql` raises `ValueError` for missing or invalid connection settings, and lets database errors propagate.
  - `extract_entities_nlp` raises `ValueError` when no target columns are given, no terms match the requested lexicon keys, or `spacy_model` is empty. Lexicon-file and spaCy-model loading errors propagate (`OSError`, `json.JSONDecodeError`) instead of producing empty lists.
- **Corrupted cache files are moved aside, not overwritten.** A cache file that is not a valid JSON object is renamed to `<name>.corrupt.<timestamp>` before an empty cache takes its place.

### Added

- `BYNAT_CACHE_DIR` environment variable: used when `cache_dir` is omitted. The default `cache_dir` is now `None`, which falls back to `BYNAT_CACHE_DIR` and then to the previous `Settings/Cache Data/Automated`, so existing caches keep working.

### Fixed

- `save_to_sql` now disposes its SQLAlchemy engine, so SQLite files are not left locked (notably on Windows).

## 0.1.2

Fixes and hardening with no intended API breaks.

### Fixed

- `save_to_json(append=True)` no longer discards the existing file when a column holds lists or dictionaries. Such rows are deduplicated by their JSON content; frames without them keep pandas' fast path.
- `handle_outliers`, `drop_outliers`, `fill_missing(strategy="mode")`, and `convert_to_usd` work with named, multi-level, and duplicate indexes (previously `KeyError: "None of ['index'] are in the columns"`).
- `drop_outliers` drops rows by position, so an outlier with a duplicated index label no longer removes its twin row.
- `fill_missing_coordinates` now shortens failed queries one part at a time (`"street, city, country"` → `"city, country"` → `"country"`) as documented, instead of jumping straight to the last part.
- Cache saves are atomic (temporary file + `os.replace`). An interrupted or failed save keeps the previous cache file instead of leaving it truncated.
- Bare `except:` clauses were narrowed, so `KeyboardInterrupt` is no longer swallowed during language detection and currency lookup.

### Changed

- Lookups that definitively fail are cached and not re-queried on later runs: geocoding queries Nominatim cannot resolve, countries `pycountry` cannot match, and past years with no exchange-rate data. Network and service errors are still not cached.
- `extract_entities_nlp` disables spaCy's `parser` and `ner` components when processing input texts; only the tagger and lemmatizer are needed.

### Added

- `fill_missing_coordinates(user_agent=..., retry_not_found=False)`.
- README documentation for `get_hierarchical_stats`.
- Offline tests for translation, geocoding, currency conversion, and NLP extraction using fake modules; tests against real `pyahocorasick` and SQLAlchemy/SQLite when those extras are installed.
- Ruff linting (`ruff check bynat tests`) and a CI matrix on Ubuntu and Windows with Python 3.11 and 3.13, plus an extras job.
