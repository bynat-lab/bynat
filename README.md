<h1 align="center">
  <picture>
    <source
      media="(prefers-color-scheme: dark)"
      srcset="https://raw.githubusercontent.com/bynat-lab/bynat/refs/heads/main/assets/Full%20Logo/logo-dark.svg">
    <img
      alt="bynat"
      src="https://raw.githubusercontent.com/bynat-lab/bynat/refs/heads/main/assets/Full%20Logo/logo.svg"
      width="320">
  </picture>
</h1>

<p align="center">
  <strong>A Python toolkit for simplifying data workflows.</strong><br><br>
</p>

<div align="center">
  Python <code>&gt;=3.11</code> &nbsp;·&nbsp; MIT license &nbsp;·&nbsp; version <code>0.7.0</code>

  [Overview](#what-is-bynat) ·
  [Installation](#installation) ·
  [Quick start](#quick-start) ·
  [Usage](#using-bynat) ·
  [Advanced](#advanced-features) ·
  [Performance](#performance) ·
  [Reference](#cleaning-method-reference) ·
  [Notes](#limitations-and-operational-notes) ·
  [Development](#development-and-verification)

</div>

---

## What is bynat?

`bynat` is a Python toolkit for the small, fiddly jobs around tabular data. It works on pandas `DataFrame` objects (a `DataFrame` is pandas' name for a table of rows and columns) and includes SQLite-backed caching, so slow lookups are not repeated.

### What you can do with it

- **Tidy columns:** rename, drop, reorder, move, and reshape columns, and split list values into separate columns.
- **Work with text:** extract keywords, truncate text at a delimiter, and categorize rows by reference keywords.
- **Profile data quality:** check completeness, duplicate rows, column types, and per-type statistics without changing your data.
- **Validate data quality:** check required columns, not-null values, unique keys, numeric ranges, and allowed values, and get clear pass/fail findings without changing your data.
- **Handle outliers and gaps:** find outliers and fill missing values by comparing each row with similar rows (grouped by a hierarchy of columns).
- **Enrich data:** translate values, geocode missing coordinates, convert amounts to USD, and extract entities with spaCy.
- **Read and write files:** load CSV and JSON files, and save data to JSON or a SQL database.
- **Analyze data:** compute categorical distributions, grouped numerical aggregations, gap-filled time series, single-value KPIs, and histogram bins.
- **Cache results:** store lookup results in a SQLite database and reuse them between runs.

### Ways to use it

You can mix these styles in the same project:

- **Class-based API:** `BaseData`, `JsonFile`, and `CsvFile`. This is the primary API.
- **pandas accessor:** the optional `df.bynat` accessor adds the same cleaning operations to ordinary `pandas.DataFrame` objects.
- **Analytics API:** `Analyzer` in `bynat.analytics` turns a DataFrame into dictionary-ready summaries for charts, dashboards, and APIs, independent of any BI tool.
- **Validation API:** `bynat.validation.validate`, `BaseData.validate`, and `df.bynat.validate` check your data against rules and return a `ValidationReport`.
- **Caching API:** `CacheManager` stores per-function dictionaries in a SQLite database.

New here? [Install bynat](#installation), then go to the [Quick start](#quick-start).

### Project status

`0.7.0` is the version declared in `pyproject.toml`. See [CHANGELOG.md](https://github.com/bynat-lab/bynat/blob/main/CHANGELOG.md) for behavior changes since `0.1.1`, and [ROADMAP.md](https://github.com/bynat-lab/bynat/blob/main/docs/ROADMAP.md) for planned work.

---

## Installation

Install from PyPI:

```bash
python -m pip install bynat
```

To work from a repository checkout, install in editable mode:

```bash
python -m pip install -e .
```

### Prebuilt wheels

On the platforms below, `pip install bynat` downloads a prebuilt wheel (a ready-to-install package), so nothing is compiled on your machine. On any other platform, pip builds bynat from the source distribution. If you have a C++20 compiler, the native kernels are compiled. If you don't, bynat falls back to pure Python. Both paths give the same results, and the native one is faster.

| Platform | Wheel |
| --- | --- |
| Linux x86_64 | `manylinux_2_28`, glibc 2.28 or newer |
| Linux aarch64 | `manylinux_2_28`, glibc 2.28 or newer |
| Linux x86_64, Alpine | `musllinux` |
| Linux aarch64, Alpine | `musllinux` |
| macOS Apple silicon | `macosx_11_0_arm64` |
| macOS Intel | `macosx_11_0_x86_64` |
| Windows x86_64 | `win_amd64` |
| Windows ARM64 | `win_arm64` |

The wheels cover CPython 3.11 through 3.14.

### Requirements

- Python `>=3.11`
- Required packages: `numpy` and `pandas`
- A Python build that includes the standard-library `sqlite3` module (present in standard CPython builds). No pip package is needed for it; bynat's caching layer uses the stdlib module.

### Optional integrations

Core cleaning, profiling, validation, and analytics run on just `numpy` and `pandas`. Anything that calls an outside library lives in an optional extra declared in `pyproject.toml`, and it is imported only when a method actually uses it. If the extra is missing, bynat raises an `ImportError` that names it and prints the exact install command, so the fix is one copy-paste away.

| Extra | Enables | Install |
| --- | --- | --- |
| `translation` | `impute_by_language`, `translate_conditional_column`, `translate_categorical_column` (`deep-translator`, `langdetect`) | `pip install 'bynat[translation]'` |
| `geocoding` | `fill_missing_coordinates` when rows need geocoding (`geopy`) | `pip install 'bynat[geocoding]'` |
| `currency` | `convert_to_usd` (`Babel`, `pycountry`, `yfinance`) | `pip install 'bynat[currency]'` |
| `categorization` | `categorize_by_reference`, and faster literal matching in `extract_keywords` (`pyahocorasick`) | `pip install 'bynat[categorization]'` |
| `nlp` | `extract_entities_nlp` (`spacy`) | `pip install 'bynat[nlp]'` |
| `sql` | `save_to_sql` (`SQLAlchemy`) | `pip install 'bynat[sql]'` |
| `mcp` | Local MCP server (`bynat-mcp` CLI) (`mcp`) | `pip install 'bynat[mcp]'` |
| `all` | Every extra above, in one go | `pip install 'bynat[all]'` |

Two of these are less strict than they look. `extract_keywords` still works without `bynat[categorization]` through a regular-expression fallback, and `fill_missing_coordinates` doesn't need `bynat[geocoding]` when no row requires geocoding.

Install an extra when you need it, or everything at once with `all`:

```bash
python -m pip install "bynat[translation]"
python -m pip install "bynat[all]"
```

Optional integrations are imported only when a method uses them. Basic imports and core DataFrame operations work without them. If a method needs a missing integration, it raises an `ImportError` that names the extra to install.

> **Not bundled:** `extract_entities_nlp` also needs a compatible spaCy model (default: `en_core_web_sm`), and `save_to_sql` needs the database driver required by your SQLAlchemy URL. Neither model files nor database drivers are included.

---

## Quick start

`import bynat` registers the `df.bynat` accessor on every `pandas.DataFrame`.

```python
import bynat
import pandas as pd

records = pd.DataFrame({
    "user.display_name": ["Ada", "Grace"],
    "user_id": [1, 2],
    "description": ["Blue shoes", "Red shirt"],
})

cleaned = records.bynat.rename_all_DOTS().bynat.drop_by_substring("user")
```

This takes two steps:

1. `rename_all_DOTS` replaces dots in column names (with `_` by default).
2. `drop_by_substring("user")` drops every column whose name contains `user`.

Only the `description` column is left.

Prefer a class over the accessor? `BaseData` is a `pandas.DataFrame` subclass that does the same cleanup:

```python
from bynat.cleaning import BaseData

cleaned = BaseData(records).rename_all_DOTS().drop_by_substring("user")
```

Both versions return a new object and leave `records` unchanged. Accessor methods return a new DataFrame by default, and class methods return a new object by default. Both accept `inplace=True` for the transformations that support it.

---

## Using bynat

bynat has five parts that work together:

- **Cleaning** (`bynat.cleaning`): column, text, statistics, enrichment, and file methods.
- **Analytics** (`bynat.analytics`): reusable DataFrame aggregations, distributions, time series, KPIs, and histogram bins.
- **Caching** (`bynat.caching`): SQLite-backed storage for lookup results.
- **Profiling** (`bynat.profiling`): non-mutating data-quality inspection and profiling reports.
- **Validation** (`bynat.validation`): rule checks that report failures without changing your data.

Cleaning methods that call outside services (translation, geocoding, NLP extraction, and exchange-rate lookup) use a shared `CacheManager`. See [Caching](#caching).

### AI agents

Start with [llms.txt](llms.txt) for links to task guides, tested examples and the JSON API reference.

If your coding agent supports [Agent Skills](https://agentskills.io/), [install bynat](#installation) in your Python environment. Then use Node.js and npm to add the [bynat-cleaning skill](.agents/skills/bynat-cleaning/SKILL.md) from your project directory.

```bash
npx skills add https://github.com/bynat-lab/bynat/tree/dev/.agents/skills/bynat-cleaning --skill bynat-cleaning
```

Choose your agent when prompted. Try asking “Profile this CSV and fill missing salaries with each department’s median. Save a new file.” If your agent needs an explicit skill selection, choose `bynat-cleaning` first.

For an MCP client, you can also run the [local bynat server](tools/bynat_mcp/README.md) to profile small tables, rename columns, fill missing values and flag outliers.

#### Look up a call before generating code

The [JSON API reference](docs/agent-api.json) describes this checkout. Check the installed method with `inspect.signature` when working with a released wheel. For example, the published 0.7.0 wheel lacks `df.bynat.validate` even though this checkout has the same project version.

Use `exports` to find public import names and `functions` to look up a function by its full path. For a pandas call such as `df.bynat.fill_missing("salary", hierarchy_cols=["department"])`, look up `accessor.fill_missing`. Each entry lists parameters in call order, with Python parameter kinds, defaults and literal choices where available. A missing `default` differs from a default of `null` (Python `None`). The `required` flag reflects the Python signature. Check the [method reference](#cleaning-method-reference) for constraints such as the grouping or fallback needed for imputation.

### Import styles

There are three supported ways to import bynat. None is required; use whichever reads best in your code.

| Style | Example | Good when |
| --- | --- | --- |
| Module imports | `import bynat.cleaning as cl`<br>`import bynat.caching as ch` | You prefer a module namespace, such as `cl.BaseData` or `ch.CacheManager`. |
| Direct imports | `from bynat.cleaning import BaseData` | You want specific objects under their own names. |
| pandas accessor | `import pandas as pd`<br>`import bynat` | You already have a plain `DataFrame` and want to call `df.bynat.<method>(...)`. |

The accessor is always called `bynat` (`df.bynat...`), whatever alias you give the module. Importing `bynat` or any of its submodules registers it.

#### Supported imports

```python
import bynat                          # registers the df.bynat accessor
from bynat import read_csv, read_json
from bynat.caching import CacheManager, shared_cache_manager
from bynat.cleaning import BaseData, CsvFile, JsonFile
from bynat.cleaning.enrich import Geocoder, RateSource, Translator
from bynat.cleaning.io import save_to_json, save_to_sql
from bynat.profiling import ProfileReport, profile
from bynat.validation import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    validate,
)
```

What each module provides:

| Module | Public objects |
| --- | --- |
| `bynat` | `cleaning`, `caching`, `analytics`, `profiling`, `validation`, `read_csv`, `read_json` (importing `bynat` also registers `df.bynat`) |
| `bynat.caching` | `CacheManager`, `shared_cache_manager`, `CACHE_DIR_ENV_VAR`, `DEFAULT_CACHE_DIR` |
| `bynat.cleaning` | `BaseData`, `JsonFile`, `CsvFile` |
| `bynat.profiling` | `profile`, `ProfileReport`, `DatasetProfile`, `ColumnProfile` |
| `bynat.validation` | `validate`, `suggest_rules`, `RequiredColumns`, `NotNull`, `Unique`, `NumericRange`, `AllowedValues`, `Matches`, `DType`, `Custom`, `Violation`, `CheckResult`, `ValidationReport`, `ValidationError`, `Schema`, `SuggestionSchema` |
| `bynat.cleaning.io` | `read_csv`, `read_json`, `save_to_json`, `save_to_sql` |
| `bynat.cleaning.enrich` | Provider protocols `Translator`, `Geocoder`, `RateSource`, and their defaults `GoogleTranslatorProvider`, `NominatimGeocoder`, `YFinanceRateSource` |

> **Import submodules explicitly.** The top-level `bynat` namespace exposes the five package entry points (`cleaning`, `caching`, `analytics`, `profiling`, `validation`) plus the canonical `read_csv` and `read_json` loader functions. `bynat.read_csv` and `bynat.read_json` are the same objects as `bynat.cleaning.io.read_csv` and `bynat.cleaning.io.read_json`; use the module path for the other I/O helpers. Import the class API from `bynat.cleaning`, the cache API from `bynat.caching`, the profiling API from `bynat.profiling`, and the rules and report types from `bynat.validation`.

---

## Cleaning

Got a table that needs tidying? `bynat.cleaning` is where the table-tidying methods live, and you can call them through a class (`BaseData`, `JsonFile`, or `CsvFile`) or through the optional `df.bynat` accessor.

This section covers how to use them. [Advanced features](#advanced-features) goes deeper into hierarchical statistics and external-service enrichment, and the [Cleaning method reference](#cleaning-method-reference) lists every method and its parameters.

### Class-based API and accessor: key differences

Here is how the two ways in compare:

| | Class-based API | pandas accessor |
| --- | --- | --- |
| Works on | `BaseData`, `JsonFile`, `CsvFile` | Any `pandas.DataFrame` |
| Return value | A new object by default | A new DataFrame by default |
| `inplace` argument | Accepted by the transformations that support it | Accepted by the same transformations |
| Cache directory | `cache_dir` constructor argument | `df.bynat.with_cache(...)` |

### The class-based API

`BaseData`, `JsonFile`, and `CsvFile` are supported public classes. `BaseData` is a `pandas.DataFrame` subclass. All three use the same cleaning code as the accessor.

| Class | Constructor parameters | Equivalent accessor or function form |
| --- | --- | --- |
| `BaseData` | `data=None`, `cache_dir=None`, `*args`, `**kwargs` | `pandas.DataFrame(...)` with `df.bynat`; use `df.bynat.with_cache(cache_dir)` to set a cache directory |
| `JsonFile` | `data=None`, `json_file_path=None`, `key=None`, `cache_dir=None`, `*args`, `**kwargs` | `bynat.read_json(json_file_path, key=None)` (also `bynat.cleaning.io.read_json`), then `df.bynat` methods |
| `CsvFile` | `data=None`, `csv_file_path=None`, `cache_dir=None`, `read_kwargs=None`, `*args`, `**kwargs` | `bynat.read_csv(csv_file_path, **read_kwargs)` (also `bynat.cleaning.io.read_csv`), then `df.bynat` methods |

How `inplace` works, in both the class-based API and the accessor:

- With `inplace=True`, the method changes the original object in place and returns `None` (or the documented statistics result). The object keeps its identity, so every reference to it sees the change.
- Without `inplace=True`, every method returns a new object and leaves the original untouched, including early exits that previously returned the original object.
- Pass `inplace` positionally or by keyword, exactly as on the corresponding `BaseData` method: `df.bynat.rename_all_DOTS("_", True)` and `df.bynat.rename_all_DOTS(inplace=True)` are both accepted.

The class-based API is unchanged: `BaseData`, `JsonFile`, and `CsvFile` keep their existing signatures, defaults, return values, and `inplace` behavior.

`BaseData` creates its `CacheManager` on first use and shares it with every frame pandas derives from it.

### The pandas accessor

The accessor is an optional extra way to use bynat on ordinary DataFrames. It does not replace the class-based API. It exposes the same cleaning operations through `df.bynat`.

- Accessor transformations return a new DataFrame by default, and also accept `inplace=True`, which mutates the DataFrame the accessor wraps and returns `None` (or the documented statistics result).
- `df.bynat.with_cache(...)` returns an accessor that caches in another directory or in an explicit `CacheManager`.
- `bynat.read_csv` and `bynat.read_json` (also available from `bynat.cleaning.io`) return plain DataFrames that you can use the accessor on right away.
- `get_hierarchical_stats`, `profile`, `validate`, `save_to_json`, `save_to_sql`, `clear_cache_for_column`, and `with_cache` do not transform the wrapped DataFrame, so they do not accept `inplace`.

### Editor autocomplete: what to expect

`df.bynat` always works when you run your code. Your editor (VS Code, Pylance, etc.) is a bit pickier, because it reads your code without running it.

**Autocomplete works when your DataFrame comes from bynat:**

- You load data with `bynat.read_csv()` or `bynat.read_json()`.
- You type your DataFrame as `bynat.pandas_typing.DataFrame`.

```python
import bynat

df = bynat.read_csv("data.csv")
df.bynat.   # methods and signatures show up here
```

**Easy workaround:** load your data with `bynat.read_csv()` or `bynat.read_json()`, or type your frame as `bynat.pandas_typing.DataFrame`.

Using a DataFrame from somewhere else, like `pd.DataFrame(...)` or `pd.read_csv(...)`? Your code still runs fine, but your editor might not show suggestions. See [Limitations](#limitations-and-operational-notes) for why and what to do.

### The same job in both styles

```python
# Class-based style
from bynat.cleaning import JsonFile
jobs = JsonFile(json_file_path="jobs.json", key="items", cache_dir="cache")
jobs = jobs.rename_all_DOTS()
jobs.translate_categorical_column("status", inplace=True)

# Accessor style
import bynat
jobs = bynat.read_json("jobs.json", key="items")
jobs = jobs.bynat.rename_all_DOTS()
jobs = jobs.bynat.with_cache("cache").translate_categorical_column("status")
```

The class-based version uses `JsonFile` and changes the object in place with `inplace=True`. The accessor version works on a plain DataFrame: reassign the returned frame, or pass `inplace=True` to change `jobs` itself.

### Common tasks

**Extract keywords from text.** This continues with the `records` DataFrame from the quick start:

```python
labeled = records.bynat.extract_keywords(
    "description",
    colors=["blue", "red"],
)
```

**Profile a DataFrame.** This also uses `records` from the quick start. See [Data profiling](#data-profiling) for the full report:

```python
report = records.bynat.profile()
print(report)
# ProfileReport(rows=2, columns=3, missing=0 (0.0%), duplicate_rows=0)
```

**Read and write files.** The loader helpers return plain DataFrames:

```python
import bynat

from_csv = bynat.read_csv("input.csv", sep=";")
from_json = bynat.read_json("input.json", key="items")

from_csv.bynat.save_to_json("output.json", orient="records")
```

### How the cleaning code is organized

Each function in the `_columns`, `_text`, `_stats`, `enrich`, and `io` modules takes a DataFrame as its first argument and returns a new one by default. The classes and the accessor are thin layers over these functions. See the [module layout](#module-layout).

---

## Data profiling

Profiling gives you a quick quality check of a table before you clean or model it. A profile reports completeness, duplicate rows, memory use, column types, and statistics for each column. It only reads your data. The input DataFrame, its index, and its column names are left unchanged.

```python
import bynat
import pandas as pd

df = pd.DataFrame({
    "customer_id": [1001, 1002, 1003, 1004, 1004],
    "name": ["Alice", "Bob", "Charlie", "David", "David"],
    "age": [28.0, 34.0, None, 45.0, 45.0],
    "active": [True, True, False, True, True],
    "joined": pd.to_datetime(["2021-01-15", "2022-03-20", "2023-05-12", "2024-07-01", "2024-07-01"]),
})

report = df.bynat.profile()
print(report)
# ProfileReport(rows=5, columns=5, missing=1 (4.0%), duplicate_rows=1)

report.dataset.duplicate_rows        # 1
report.columns["age"].kind           # "numeric"
report.columns["age"].missing_count  # 1
report.columns["age"].stats["mean"]  # 38.0
```

### Ways to call it

All four forms return the same report:

| Form | Call |
| --- | --- |
| pandas accessor | `df.bynat.profile(*columns, output_type=None)` |
| Class-based API | `BaseData(df).profile(*columns, output_type=None)` |
| Package function | `bynat.profiling.profile(df, *columns, output_type=None)` |
| Profiling function | `from bynat.profiling import profile`<br>`profile(df, *columns, output_type=None)` |

Passing something other than a `pandas.DataFrame` to the function forms raises a `TypeError`.

### Choosing columns

By default, every column is profiled. To profile only some columns, pass their names as separate arguments or as one list, tuple, or set. A set works, but its order is arbitrary.

```python
df.bynat.profile()                    # all columns
df.bynat.profile("age", "name")       # names as arguments
df.bynat.profile(["age", "name"])     # names as one list
```

A name that is not in the DataFrame raises a `KeyError`.

### Output types

Use `output_type` to choose what you get back:

| `output_type` | Returns | Use it for |
| --- | --- | --- |
| `None` (default) or `ProfileReport` | `ProfileReport` | Working with the report in Python. |
| `dict` | `dict` | Logging or sending the report as JSON. |
| `pandas.DataFrame` | `pandas.DataFrame` | A table with one row per profiled column. |
| A `BaseData` subclass | An object of that class | The same table, wrapped in your class. |

Any other value raises a `TypeError`.

```python
import json
import pandas as pd
from bynat.cleaning import BaseData
from bynat.profiling import profile

report = profile(df)                              # ProfileReport
as_dict = profile(df, output_type=dict)           # plain dictionary
summary = profile(df, output_type=pd.DataFrame)   # one row per column
wrapped = profile(df, output_type=BaseData)       # table as BaseData

json_text = json.dumps(as_dict, indent=2)
```

### Working with a report

A `ProfileReport` has two parts: `report.dataset` (a `DatasetProfile`) and `report.columns` (a dictionary of `ColumnProfile` objects keyed by column name). You can read them as attributes or like a dictionary:

```python
report.dataset.row_count
report["dataset"]["row_count"]
report.columns["age"].missing_proportion
```

- `report.column_list` is the same set of `ColumnProfile` objects as an ordered list. Use it if your DataFrame has repeated column names, because `report.columns` holds one entry per name.
- `report.to_dict()` returns the dataset and column profiles as plain Python values.
- `report.to_dataframe()` returns one row per column. Column statistics become columns with a `stat_` prefix, such as `stat_mean`. A statistic that does not apply to a column's kind is left empty (`NaN`) in that row.

For example, to list columns with missing values or candidate keys:

```python
with_missing = [c.name for c in report.column_list if c.missing_count > 0]
candidate_keys = [c.name for c in report.column_list if c.is_unique and c.missing_count == 0]

table = report.to_dataframe()
table[["column", "kind", "missing_proportion", "distinct_count", "stat_mean"]]
```

`report.to_dict()` and `profile(..., output_type=dict)` use only plain Python values, with dates written as ISO 8601 strings. They work with `json.dumps` as long as your column names are plain strings or numbers.

### What a report contains

#### Dataset fields

`report.dataset` is a `DatasetProfile`:

| Field | Type | Meaning |
| --- | --- | --- |
| `row_count` | `int` | Number of rows. |
| `column_count` | `int` | Number of profiled columns. |
| `total_cells` | `int` | `row_count * column_count`. |
| `missing_count` | `int` | Number of missing cells. |
| `missing_proportion` | `float` | Missing cells divided by `total_cells`. |
| `duplicate_rows` | `int` | Number of repeated rows. The first copy of a row is not counted. |
| `duplicate_proportion` | `float` | `duplicate_rows` divided by `row_count`. |
| `empty_column_count` | `int` | Number of columns with no non-null values. |
| `memory_bytes` | `int` | Memory use in bytes, from `memory_usage(deep=True)` (includes the index). `0` for an empty frame. |
| `dtype_counts` | `dict[str, int]` | Number of columns for each pandas dtype name. |

#### Column fields

Each entry in `report.columns` is a `ColumnProfile`:

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | any | The column name. |
| `dtype` | `str` | The pandas dtype name. |
| `inferred_type` | `str` | The more specific type pandas infers from the values, such as `integer` or `string`. |
| `kind` | `str` | The broad group: `numeric`, `categorical`, `boolean`, `datetime`, or `other`. |
| `count` | `int` | Number of non-null values. |
| `missing_count` | `int` | Number of missing values. |
| `missing_proportion` | `float` | Missing values divided by the row count. |
| `distinct_count` | `int` | Number of different non-null values. |
| `distinct_proportion` | `float` | `distinct_count` divided by `count`. |
| `is_unique` | `bool` | `True` when there is at least one non-null value and all of them are different. |
| `stats` | `dict` | Statistics that depend on `kind`. See below. |

#### Statistics by kind

Every column of the same `kind` has the same keys in `stats`. A value that cannot be computed is `None`, not `NaN`.

| Kind | Keys in `stats` |
| --- | --- |
| `numeric` | `min`, `max`, `mean`, `std`, `median`, `q25`, `q75`, `iqr`, `zeros_count`, `zeros_proportion`, `outliers_count` |
| `categorical` | `top`, `top_frequency`, `top_proportion`, `min_length`, `max_length`, `mean_length` |
| `boolean` | `true_count`, `false_count`, `true_proportion` |
| `datetime` | `min`, `max`, `range_days` |
| `other` | `top`, `top_frequency`, `top_proportion` |

Notes on these statistics:

- **Numeric:** `std` is the sample standard deviation and needs at least 2 non-null values. `outliers_count` counts values below `q25 - 1.5 * iqr` or above `q75 + 1.5 * iqr`, and needs at least 5 non-null values. When there are no non-null values, `zeros_count` is `0`, `zeros_proportion` is `0.0`, and the other statistics are `None`.
- **Categorical and other:** `top` is the most frequent value, with its count in `top_frequency` and its share of non-null values in `top_proportion`. These are `None` when there are no non-null values.
- **Categorical lengths:** `min_length`, `max_length`, and `mean_length` are set only when every non-null value is a string. Otherwise they are `None`.
- **Boolean:** `true_count` and `false_count` are `0` when there are no non-null values, and `true_proportion` is `None`.
- **Datetime:** `min` and `max` are ISO 8601 strings. `range_days` is the time between them in days, including fractions.

### How columns are classified

bynat assigns each column a `kind`:

| Kind | Columns |
| --- | --- |
| `boolean` | Boolean dtypes, including pandas `boolean`, and columns whose values are all booleans. |
| `datetime` | Datetime dtypes, both naive and timezone-aware, and columns of date or datetime objects. |
| `numeric` | Numeric dtypes, including pandas `Int64` and `Float64`, and columns of integers, floats, or decimals. |
| `categorical` | pandas `Categorical`, the `string` dtype, and columns whose non-null values are all strings. |
| `other` | Everything else, such as mixed types, arbitrary Python objects, and timedeltas. |

Empty and all-null columns do not raise errors. When a column has no non-null values, its `kind` follows its dtype. An all-null `object` column becomes `other`.

### How values are counted

- **Missing values** are found with pandas `isna()`, so `None`, `NaN`, `NaT`, and `pd.NA` all count.
- **Duplicate rows** are counted across the profiled columns, keeping the first copy of each row. Cells that hold lists or dicts are compared by value. An empty DataFrame, or one with no columns, has `0` duplicates.
- **Distinct values** exclude nulls. Unhashable values, such as lists and dicts, are compared by value.
- **Proportions** at the dataset and column level, and `zeros_proportion`, are `0.0` when the denominator is zero. `top_proportion` and `true_proportion` are `None` when there are no non-null values.

---

## Data validation

Got a table you don't fully trust? Validation checks it against rules you write and tells you what fails. It only reads your data: it never fills, drops, renames, or fixes anything.

### Start from your data

`suggest_rules` drafts the rules for you. It looks at your table and gives you a starter schema, with one entry per column. You can print it, edit it, and pass it straight to `validate`:

```python
import bynat
import pandas as pd

df = pd.DataFrame({
    "id": [1, 2, 3],
    "status": ["active", "paused", "active"],
})

schema = df.bynat.suggest_rules()
print(schema)
df.bynat.validate(schema)
```

```text
{'id': {'required': True, 'dtype': 'integer', 'not_null': True, 'unique': True, 'range': {'minimum': 1, 'maximum': 3}}, 'status': {'required': True, 'dtype': 'string', 'not_null': True}}
```

Suggestions only know the sample they saw, so review them before you rely on them. The minimum and maximum it picks are just what it observed, not a business rule. And a column that looks unique today may have repeats tomorrow. Treat the suggestion as a first draft, then tighten or loosen it to fit your data.

Column labels can be strings or integers. Integer labels stay integers, so `0` and `"0"` are different columns. This matters for tables read with `header=None`, where the columns are numbered from 0:

```python
import pandas as pd

df = pd.DataFrame([[10, 20], [30, 40]], columns=[0, 1])
schema = df.bynat.suggest_rules()
print(schema)  # {0: {...}, 1: {...}}
print(df.bynat.validate(schema).passed)  # True
```

### Write your own schema

The quickest way to write rules yourself is a column-first schema. Each column maps to one rule key, or a list of them. You can call it from the pandas accessor (`df.bynat.validate`), from `BaseData` (`BaseData(df).validate`), or as a plain function (`bynat.validation.validate`). All three give the same report, and the examples below start with the accessor:

```python
import bynat
import pandas as pd

df = pd.DataFrame(
    {
        "id": [1, 1, 2, 3],
        "age": [17.0, 34.0, 41.0, None],
        "status": ["active", "paused", "unknown", "active"],
    },
    index=["a", "a", "b", "c"],
)

report = df.bynat.validate(
    {
        "id": ["required", "unique"],
        "age": ["not_null", {"range": (18, 99)}],
        "status": {"allowed": ["active", "paused"]},
    }
)

print(report)
```

```text
Validation failed: 4 of 5 checks failed
  ✗ Unique('id')             duplicate_value  1 row   [1]  | 1 duplicate value in 'id' (e.g. 1)
  ✗ NotNull('age')           missing_value    1 row   [3]  | 1 missing value in 'age'
  ✗ NumericRange('age')      out_of_range     1 row   [0]
    1 value in 'age' below minimum 18 (e.g. 17.0)
  ✗ AllowedValues('status')  not_allowed      1 row   [2]
    1 value in 'status' not in allowed values (e.g. 'unknown')
✓ 1 other check passed (list it with .summary(show_passed=True))
```

The report shows the failed checks first, and each one comes with a short explanation. If a line gets too long, the explanation moves to the next line.

Passing checks are hidden by default. To see every check, use `report.summary(show_passed=True)`. To hide the hint at the end, use `report.summary(show_hint=False)`.

You can also control the examples. This one keeps duplicates and shows at most two examples per violation:

```python
report = df.bynat.validate(
    {
        "id": ["required", "unique"],
        "age": ["not_null", {"range": (18, 99)}],
    },
    unique_examples=False,
    max_examples=2,
)
```

- `unique_examples=True` (the default) shows each example once, in the order it first appears. Two values count as the same when their `repr` is the same. Set it to `False` to keep repeated values.
- `max_examples` is how many examples each violation shows. The default is 3.

`report.failed_rows(df)` gives you back the rows behind the findings. It finds them by position, not index label. Pass a rule or a reason to narrow them down:

```python
print(report.failed_rows(df, reason="missing_value"))
```

```text
   id  age  status
c   3  NaN  active
```

Duplicates have an original row too. By default, `failed_rows` returns only the duplicate copies. Pass `include_originals=True` to get the first row of each duplicated key as well:

```python
print(report.failed_rows(df, reason="duplicate_value"))
print(report.failed_rows(df, reason="duplicate_value", include_originals=True))
```

```text
   id  age  status
a   1  34.0  paused

   id  age  status
a   1  17.0  active
a   1  34.0  paused
```

The first call returns the duplicate copy at row 1. The second returns rows 0 and 1: the original and the copy. Positions still count from 0, so the repeated `"a"` label doesn't pick the wrong row.

Two more helpers:

- `report.to_frame()` gives you a DataFrame with one row per violation. Its columns are `rule_index`, `rule_type`, `columns`, `reason`, `row_positions`, `n_rows`, and `detail`.
- `report.raise_if_failed()` stops your code when any check fails. It raises a `ValidationError`, which you can import from `bynat.validation` (it's a `ValueError` subclass). The message is the report, and the report is also on its `.report` attribute. For a one-liner, use `report = validate(df, rules).raise_if_failed()`.

To catch the failure and look at the report:

```python
from bynat.validation import ValidationError

try:
    df.bynat.validate(rules).raise_if_failed()
except ValidationError as e:
    print(e.report)
```

A schema is just shorthand for the equivalent list of rule objects, so it gives the same report.

### Reading the report

`report.passed` is `True` only when every check passes. `report.checks` has one `CheckResult` per rule, in the order you gave them. Each check has `rule_index`, `rule_type`, `columns`, `passed`, and `violations`. A violation has a `reason`, the `columns` it is about, the `row_positions` (counting from 0), and a short `detail`. A check can have several violations, and the row positions inside one violation go from smallest to largest.

Row positions count rows from the top. They are not index labels: in the example, the repeated `"a"` label still reports row `1`.

Quick recap: `print(report)` is the short summary, `report.to_frame()` is the table, and `report.failed_rows(df)` takes you back to the rows. `report.raise_if_failed()` turns a failure into a `ValidationError` (importable from `bynat.validation`) that carries the report.

### The full rule classes

For a composite key, custom bounds, or anything the shorthand doesn't cover, use the rule classes directly. You can call validation three ways, and all three run the same code (they accept a schema too):

- `bynat.validation.validate(df, rules)`: the plain function.
- `BaseData(df).validate(rules)`: the class-based API.
- `df.bynat.validate(rules)`: the pandas accessor, after `import bynat`.

All three take the same rules, return the same `ValidationReport`, and leave `df` unchanged. The example below uses the plain function; the other two give identical reports.

```python
import bynat
import pandas as pd
from bynat.cleaning import BaseData
from bynat.validation import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    validate,
)

df = pd.DataFrame(
    {
        "id": [1, 1, 2, 3],
        "age": [17.0, 34.0, 41.0, None],
        "status": ["active", "paused", "unknown", "active"],
    },
    index=["a", "a", "b", "c"],
)
rules = [
    RequiredColumns("id"),
    NotNull("age"),
    Unique("id"),
    NumericRange("age", minimum=18, maximum=99),
    AllowedValues("status", ["active", "paused"]),
]

module_report = validate(df, rules)
class_report = BaseData(df).validate(rules)
accessor_report = df.bynat.validate(rules)

assert module_report == class_report == accessor_report
print(module_report.passed)  # False
print(module_report)
print(module_report.to_frame())
```

`print(module_report)` shows the same kind of summary as above, and `to_frame()` gives one row per violation. For the full detail of each violation, `report.checks` still has every `CheckResult` and its `Violation` objects.

### Rule families

| Rule | What it checks | Typical call |
| --- | --- | --- |
| `RequiredColumns` | That the named columns exist. It does not look at their values. | `RequiredColumns("id")` or `RequiredColumns(["id", "name"])` |
| `NotNull` | That the named columns have no missing values. | `NotNull("email")` or `NotNull(["user_id", "email"])` |
| `Unique` | That one column, or a combination of columns, has no repeats. The first row counts as the original; later copies are reported. | `Unique("id")` or `Unique(["customer_id", "day"])` |
| `NumericRange` | That one numeric column stays within your limits. Each limit can be inclusive or exclusive. | `NumericRange("age", minimum=18, maximum=99)` |
| `AllowedValues` | That every non-missing value in one column is in your list of allowed values. | `AllowedValues("status", ["active", "paused"])` |
| `Matches` | That every non-missing value in one column matches a regular expression. By default the whole value must match (`full=True`); set `full=False` to search inside it, and `case=False` to ignore case. Values that aren't text are reported as incompatible, not converted. | `Matches("code", r"^\d{5}$")` or `Matches("code", "abc", full=False, case=False)` |
| `DType` | That a column is one of these kinds: `numeric`, `integer`, `float`, `bool`, `string`, `datetime`, or `category`. Booleans don't count as numeric or integer. `string` accepts pandas string columns, and object columns where every value is text. | `DType("age", "integer")` or `DType("flag", "bool")` |
| `Custom` | That rows pass a function you write. The function gets a Series for one column, or a DataFrame for several, with your original index, and returns True for valid rows. By default, rows missing any listed column are skipped. | `Custom("age", lambda s: s >= 18)` or `Custom(["x", "y"], lambda d: d["x"] > d["y"])` |

The schema shorthand covers the single-column forms of these rules. A composite `Unique` key can't be written in a schema, so use `Unique(["customer_id", "day"])` directly for that.

### Schema keys

A column's value in the schema can be a single key, a mapping of keys to arguments, or a list that mixes them. Here are all the keys:

| Schema key | Arguments | Builds |
| --- | --- | --- |
| `required` | nothing or `True` | `RequiredColumns(column)` |
| `not_null` | nothing or `True` | `NotNull(column)` |
| `unique` | nothing, `True`, or the keyword arguments of `Unique` | `Unique(column, ...)` |
| `range` | a `(minimum, maximum)` tuple, or a mapping of `NumericRange` arguments | `NumericRange(column, ...)` |
| `allowed` | a list, tuple, or set of values, or a mapping with a `values` entry | `AllowedValues(column, values, ...)` |
| `matches` | a pattern string, or a mapping with `pattern` plus optional `full`, `case`, and `missing_policy` | `Matches(column, pattern, ...)` |
| `dtype` | a kind string (`numeric`, `integer`, `float`, `bool`, `string`, `datetime`, `category`), or a mapping with `kind` | `DType(column, kind)` |
| `custom` | a function, or a mapping with `func` plus optional `reason` and `missing_policy` | `Custom(column, func, ...)` |

In a `custom` entry, the columns are always the schema column. Only `custom` needs a function, so a printed schema runs as Python only if that function is already defined. A schema gives the same report as the equivalent list of rule classes.

### Missing values

`Unique`, `NumericRange`, `AllowedValues`, `Matches`, and `Custom` skip missing values by default (`missing_policy="ignore"`). Use `missing_policy="fail"` to get one `missing_value` violation per check, with the row positions (counting from 0) of the missing rows. Those rows are still left out of the duplicate and range checks. `NotNull` always checks for missing values, and `RequiredColumns` only cares whether the column exists. If a column is missing, or its label appears twice, you get `missing_column` or `ambiguous_column` instead of a guess.

### Limits and edge cases

- Bad top-level inputs or rule collections raise `TypeError` or `ValueError`. An empty list of rules raises `ValueError`, and so does an empty schema or a schema column with no rules.
- `NumericRange` does not convert text or object columns, and boolean and complex columns don't work with it. `AllowedValues` does not convert values either, so `1` and `"1"` are different.
- `Unique` reports `incompatible_value` for key values that can't be hashed (like lists) and leaves those rows out of the duplicate check.
- An empty table passes, as long as the columns you named exist and appear once.

### Validation versus profiling and cleaning

Profiling describes your data: completeness, duplicate rows, column types, and per-column statistics. Cleaning changes your data. Validation does neither. It checks your rules and reports what broke. A missing value or an out-of-range number tells you what to look at, and fixing it is up to you.

### Where you can call it

`validate` works the same from everywhere, with a schema or with rule classes:

| Style | Call | Good when |
| --- | --- | --- |
| pandas accessor | `df.bynat.validate(rules)` | You already have a plain `DataFrame`. |
| Class-based API | `BaseData(df).validate(rules)` | You work with `BaseData`, `JsonFile`, or `CsvFile`. |
| Plain function | `validate(df, rules)` | You prefer importing the function from `bynat.validation`. |

All three leave `df` unchanged and return an equal `ValidationReport`.

---

## Analytics

Need numbers for a chart, a dashboard, or an API response? `Analyzer` summarizes a `pandas.DataFrame` into plain dictionaries (`{"data": ...}`) you can serialize as they are.

Use it either way:

- **On a DataFrame:** `import bynat`, then call the methods on `df.bynat`.
- **With `Analyzer`:** `from bynat.analytics import Analyzer`, then call the same methods on an instance.

Both routes run the same code, so the results match.

```python
import bynat
import pandas as pd

sales = pd.DataFrame({
    "region": ["North", "North", "South", "East", "West"],
    "revenue": [120.0, 80.0, 200.0, 50.0, 40.0],
    "order_date": ["2026-01-05", "2026-01-20", "2026-03-10", "2026-03-12", "2026-03-15"],
})

# 1. Categorical distribution with top_n + Others breakdown
dist = sales.bynat.get_categorical_distribution("region", top_n=2, show_others=True)

# 2. Grouped numerical aggregation
rev_by_region = sales.bynat.get_numerical_aggregation("region", "revenue", agg_func="sum")

# 3. Gap-filled time series ("M", "Y", "H", "D")
monthly = sales.bynat.get_time_series("order_date", time_period="M", num_col="revenue", agg_func="sum")

# 4. Single-value KPI card
total_rev = sales.bynat.get_kpi_value("revenue", agg_func="sum", round_value=2, title="Total Revenue")

# 5. Histogram bins
hist = sales.bynat.get_bins("revenue", bins=3)
```

Each call returns the same `{"data": ...}` dictionary as the matching `Analyzer` method, and leaves your DataFrame untouched.

The five methods are `get_categorical_distribution`, `get_numerical_aggregation`, `get_time_series`, `get_kpi_value`, and `get_bins`. Their arguments are the same through either route.

Prefer `Analyzer` directly?

```python
import pandas as pd

from bynat.analytics import Analyzer

sales = pd.DataFrame({
    "region": ["North", "North", "South", "East", "West"],
    "revenue": [120.0, 80.0, 200.0, 50.0, 40.0],
    "order_date": ["2026-01-05", "2026-01-20", "2026-03-10", "2026-03-12", "2026-03-15"],
})

analyzer = Analyzer(sales)
dist = analyzer.get_categorical_distribution("region", top_n=2, show_others=True)
```

`Analyzer` copies the input DataFrame when you create it, so your original stays untouched. It takes any `pandas.DataFrame`, including a `BaseData` or a frame you cleaned with `bynat.cleaning`.

Other things to know:

- Both routes support optional `filters` and post-aggregation `rules`.
- Both routes need only `pandas` and `numpy`, with no optional extras.
- Both stay independent of Power BI and other application-specific integrations.

What happens when something goes wrong:

- The distribution, numerical aggregation, time-series, and bin methods return `{"data": []}` when required columns are missing or the input has no rows. `get_kpi_value` follows the selected aggregation: `count` returns the row count (including `0` for an empty frame), while a missing source column returns `None` for non-count aggregations.
- `Analyzer(...)` raises `TypeError` on non-`DataFrame` inputs.
- Filter and aggregation errors log warnings; unsafe or unsupported computed rules are skipped.

---

## Caching

Caching lets bynat remember results between runs instead of repeating slow lookups. Cleaning methods use it automatically. You can also use `CacheManager` directly.

`bynat.caching` provides:

- `CacheManager`
- `shared_cache_manager`
- `CACHE_DIR_ENV_VAR`
- `DEFAULT_CACHE_DIR`

Methods that translate, geocode, extract entities, or look up exchange rates use one shared `CacheManager` per cache directory. That is the `BYNAT_CACHE_DIR` directory or the default, unless `df.bynat.with_cache(...)` selects another directory or an explicit `CacheManager`.

### Where the cache is stored

`CacheManager` stores each function's cache as rows in a SQLite database.

- The database file is named `cache.sqlite3` and lives under `cache_dir`.
- If `cache_dir` is omitted (here or in `BaseData`, `JsonFile`, and `CsvFile`), bynat uses the `BYNAT_CACHE_DIR` environment variable when set. Otherwise it uses `Settings/Cache Data/Automated`.
- Relative cache paths are resolved from the current working directory. `~` and environment variables are expanded.
- The directory and database are created lazily. Constructing a manager creates neither. The SQLite backend is created on first cache access or on the first save of in-memory changes.

### Using CacheManager directly

```python
from pathlib import Path
from bynat.caching import CacheManager

cache = CacheManager(Path(".cache") / "bynat")
translations = cache.get_column_cache("translate_categorical_column", "status")
translations["pending"] = "Pending"
cache.save_function_cache("translate_categorical_column")

# Load the same function cache later.
loaded = cache.load_function_cache("translate_categorical_column")
assert loaded["status"]["pending"] == "Pending"
```

### Cache rules

- Cache keys must be non-empty strings and cannot contain path separators.
- Values are stored as JSON inside SQLite rows, so use JSON-compatible values: strings, numbers, `None`, lists, and dictionaries.

### Saving and failures

`save_function_cache` writes added, changed, and removed entries in one SQLite transaction. If serialization, locking, or the commit fails:

- The failure is logged, not raised.
- Rows that were already committed stay intact.
- The pending in-memory changes are kept, and the next save retries them.

### Migrating legacy JSON caches

Older versions stored one `<func_name>_cache.json` file per function. If such a file exists, it is read only to migrate it into SQLite, at most once:

- Existing SQLite values take precedence over stale JSON values.
- Malformed or non-object files are renamed with a `.corrupt` suffix so you can recover them by hand.
- Unsupported nested structures are left in place, unmarked, for manual recovery.

### CacheManager reference

| Method | Parameters | What it does |
| --- | --- | --- |
| `load_function_cache(func_name)` | `func_name: str` | Returns the function's in-memory cache, loaded from SQLite. Creates the backend on first access and migrates any legacy JSON once. Returns an empty dictionary if the function has no entries. |
| `get_column_cache(func_name, col_name)` | `func_name: str`, `col_name: str` | Returns the mutable nested dictionary under `col_name`, creating it if needed. |
| `save_function_cache(func_name)` | `func_name: str` | Writes added, changed, and removed entries to SQLite in one transaction. Logs failures without raising and keeps pending changes for retry. |
| `delete_column_cache(func_name, col_name)` | `func_name: str`, `col_name: str` | Deletes a nested bucket and saves. It removes only rows the manager already knew about, so concurrent additions and unrelated buckets or functions are preserved. Logs an `INFO` message whether the bucket was absent or deleted. |

`_validate_cache_key` and `_get_file_path` are implementation helpers and not part of the public API.

---

## Advanced features

### Hierarchical statistics

Hierarchical statistics give you a typical value for each group at several levels of detail at once, for example per country and job title, then per country. bynat computes one statistic per group at every level of the hierarchy, from the full hierarchy down to its first column.

Pass one strategy or a list: `median`, `mean`, and `mode` (`mod` is accepted as an alias).

```python
import bynat
import pandas as pd

salaries = pd.DataFrame({
    "country": ["EG", "EG", "EG", "US", "US"],
    "title": ["Analyst", "Analyst", "Engineer", "Analyst", "Analyst"],
    "salary": [10.0, 14.0, 30.0, 70.0, 90.0],
})

stats = salaries.bynat.get_hierarchical_stats(
    "salary",
    strategy=["median", "mode"],
    hierarchy_cols=["country", "title"],
)
```

`stats` is returned as the caller's class (here `pandas.DataFrame`) with these columns:

- `hierarchy_level`
- `hierarchy_columns`
- `group_key`
- `target_column`
- `strategy`
- `statistic`

The median rows are:

| hierarchy_level | group_key | strategy | statistic |
| --- | --- | --- | --- |
| 2 | `("EG", "Analyst")` | median | 12.0 |
| 2 | `("EG", "Engineer")` | median | 30.0 |
| 2 | `("US", "Analyst")` | median | 80.0 |
| 1 | `("EG",)` | median | 14.0 |
| 1 | `("US",)` | median | 80.0 |

Details:

- `group_key` is always a tuple with one value per hierarchy column, including single-column levels such as `("EG",)`.
- Null group keys are kept.
- `mean` and `median` need numeric targets and raise pandas' `TypeError` otherwise.
- `mode` works for any hashable values. Ties default to pandas-compatible sorted mode output (`tie_breaker="sorted"`); pass `tie_breaker="first"` to select the tied value that appears earliest in the original data.
- Target columns cannot also be hierarchy columns.

```python
first_mode = salaries.bynat.get_hierarchical_stats(
    "title",
    strategy="mode",
    hierarchy_cols=["country"],
    tie_breaker="first",
)
```

#### Choosing the output type

Use `output_type` to choose the result container:

```python
as_frame = salaries.bynat.get_hierarchical_stats("salary", hierarchy_cols="country", output_type=pd.DataFrame)
as_dict = salaries.bynat.get_hierarchical_stats("salary", hierarchy_cols="country", output_type=dict)
# as_dict["group_key"] == [("EG",), ("US",)]; as_dict["statistic"] == [14.0, 80.0]
```

`output_type` accepts:

- `None` (default): the caller's class
- `pandas.DataFrame`
- `dict`: column name to list of values
- A `BaseData` subclass

### Enrichment with external services

Translation, geocoding, and currency conversion call external services, so use an appropriate cache directory and any service credentials or configuration that apply.

```python
import bynat
import pandas as pd

products = pd.DataFrame({"category": ["حذاء", "قميص", "حذاء"]})

translated = products.bynat.with_cache(".cache/bynat").translate_categorical_column(
    "category",
    target_lang="en",
    save_every=100,
)
```

#### Providers

These services are accessed through small provider protocols in `bynat.cleaning.enrich`. bynat uses a default provider unless a method receives `provider=`.

| Protocol | Method a provider defines | Default provider | Accepted by |
| --- | --- | --- | --- |
| `Translator` | `translate(text, target_lang) -> str \| None`, optionally `translate_batch(texts, target_lang) -> list` | `GoogleTranslatorProvider` (`deep-translator`) | `translate_categorical_column`, `translate_conditional_column` |
| `Geocoder` | `geocode(query) -> (latitude, longitude) \| None` | `NominatimGeocoder` (`geopy`, one request per second) | `fill_missing_coordinates` |
| `RateSource` | `yearly_rates(currency, start_year, end_year) -> {year: rate}` | `YFinanceRateSource` (`yfinance`) | `convert_to_usd` |

A provider is any object with the right method. No subclassing or monkeypatching is needed:

```python
import bynat
import pandas as pd

class UpperTranslator:
    def translate(self, text, target_lang):
        return text.upper()

df = pd.DataFrame({"status": ["pending", "done", "pending"]})

df = df.bynat.translate_categorical_column("status", provider=UpperTranslator())
```

#### How translation providers are called

- If the translator has `translate_batch`, it receives values in chunks of `save_every`.
- Otherwise `translate` runs in a thread pool. Its size comes from the provider's optional `max_workers` attribute (default 1). Request starts are spaced by its optional `min_interval` attribute, in seconds (default 0).
- `GoogleTranslatorProvider` uses four workers and at most five requests per second.
- If a translation is falsy or raises an exception, that value stays untranslated and is not cached.

#### How currency rates are fetched

`convert_to_usd` makes one `yearly_rates` call per currency. The call covers every year the look-back might need.

#### The shared lookup engine

The four cached enrichment methods and `extract_entities_nlp` all run through one engine:

1. Unique non-null values are looked up in the cache.
2. Cache misses are fetched.
3. The cache is checkpointed every `save_every` values.
4. Failures are logged and left uncached, so the next run retries them.

---

## Performance

Prebuilt wheels include native code written in C++20 for the hot paths, the parts of bynat that run most often on big tables. You can check it's active: `NATIVE_AVAILABLE` is `True`. The output is identical to the pure Python version.

bynat is not faster than `pandas` everywhere. Before we call a speedup an established claim, it has to be at least 1.5x faster, give the same output as the `pandas` version, and hold up across repeated runs (the interquartile ranges of the two timings must not overlap).

### Established performance claim

- **Keyword extraction with removal (`extract_keywords(..., remove_extracted=True)`):** **12.89x** faster at 100,000 rows (`n=25`) and **12.15x** faster at 500,000 rows (`n=9`) than an equivalent single-pass union-regex `pandas` implementation (`pandas_single_pass`). This holds on the test corpus (3–8 word cells, 15 keywords, 5,000 distinct texts) with the native code active. It does not hold below 100,000 rows, when `remove_extracted=False`, or on the pure Python fallback.

### Observed performance advantage (below the 1.5x bar)

- **Hierarchical IQR outlier handling (`handle_outliers(..., hierarchy_cols=...)`):** **1.35x** faster at 10,000 rows, **1.12x** faster at 100,000 rows, and **1.12x** faster at 500,000 rows (`n=25` each) than an equivalent vectorized `pandas` (`groupby.transform`) implementation. Outputs match and the interquartile ranges don't overlap. These ratios are below the 1.5x bar, so we report this as an advantage we observed on a 3-level workload, not as an established claim.

Results come from a single Windows 11 machine (`bynat 0.7.0` native wheel, `pandas 3.1.2`, `pyperf`), and they will vary with your hardware, OS, and data. See [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) for the full tables, methodology, exploratory results, caveats, and how to reproduce them.

---

## Cleaning method reference

The accessor and the supported classes expose the same cleaning methods, and both accept `inplace` for the same transformations; `inplace` works as described in [Cleaning](#cleaning). `get_hierarchical_stats`, `profile`, `validate`, `save_to_json`, `save_to_sql`, `clear_cache_for_column`, and `with_cache` do not transform the frame, so they do not accept `inplace`.

> **Always use the method's return value.** Most methods skip missing source or target columns with a logged warning and return an unchanged copy. Invalid arguments that would otherwise give silently wrong results raise instead: an unknown `strategy`, an empty `file_path`, invalid `save_to_sql` connection settings, or an unusable `extract_entities_nlp` configuration.

Methods are grouped by the kind of job they do:

- [Columns](#columns)
- [Text and language](#text-and-language)
- [Enrichment](#enrichment)
- [Outliers, missing values, and statistics](#outliers-missing-values-and-statistics)
- [Saving data](#saving-data)
- [Cache and object helpers](#cache-and-object-helpers)

### Columns

Rename, drop, reorder, and reshape columns.

| Method | Parameters | Purpose |
| --- | --- | --- |
| `drop_by_substring` | `substring` | Drops every column whose name contains `substring`. |
| `drop_CLASS_columns` | none | Drops columns containing the literal substring `__CLASS__`. |
| `rename_by_substring` | `old_substring`, `new_substring` | Replaces occurrences of one substring in column names. |
| `rename_all_DOTS` | `unified_separator="_"` | Replaces dots in all matching column names. |
| `reorder_columns` | `*first_cols` | Moves the named columns to the front and keeps the order of the others. Pass column names as positional arguments. |
| `move_column` | `col_to_move`, `col_target`, `position="after"` | Moves one column before or after another. `position` must be `"before"` or `"after"`. |
| `align_lat_lng` | none | Moves the exact, case-sensitive `longitude` column right after `latitude`. |
| `melt_transform_pivot` | `id_vars`, `value_vars=None`, `transform_func=None`, `aggfunc="first"`, `var_name="variable_name"`, `value_name="variable_value"`, `pivot_index=None`, `pivot_columns=None`, `**kwargs` | Melts selected columns, optionally transforms the melted values, and pivots back. `transform_func` must return the same number of values it receives. |
| `split_list_objects` | `source_col`, `remove_source_col=False`, `explode_rows=False`, `cartesian_explode=False`, `**target_cols_and_indices` | Extracts list elements by integer index, joins selected values, or explodes extracted lists in parallel or cartesian mode. Exploding rows changes the row count and resets the index. |

### Text and language

| Method | Parameters | Purpose |
| --- | --- | --- |
| `extract_keywords` | `*source_cols`, `remove_extracted=False`, `use_regex=False`, `**target_cols_and_keywords` | Searches the combined source text and writes matched keywords or regex results to named target columns. |
| `truncate_after_substring` | `regex=True`, `**target_cols_and_substrings` | Splits named columns at one or more substring or regex delimiters and keeps the text before the first delimiter. |
| `categorize_by_reference` | `*source_cols`, keyword-only `target_col`, `reference`, `default_category="Other"` | Searches the combined text with an Aho-Corasick automaton and assigns the category of the longest matching reference keyword. |
| `impute_by_language` | `reference_col`, `*target_cols`, `target_lang="en"` | Picks existing values by exact normalized match or language detection, then falls back to title-cased reference values. Uses deterministic `langdetect` seeding. |

Notes on `extract_keywords`:

- Keyword lists are passed as keyword arguments, one per target column.
- Literal matches are case-insensitive and title-cased.
- Each unique text is matched once, with a single combined pattern. For ASCII text, Aho-Corasick is used when `pyahocorasick` is installed.

### Enrichment

Translation, geocoding, currency conversion, and NLP. See [Enrichment with external services](#enrichment-with-external-services) for providers and the shared lookup engine.

| Method | Parameters | Purpose |
| --- | --- | --- |
| `translate_categorical_column` | `target_col`, `target_lang="en"`, `save_every=1000`, `provider=None` | Translates each unique non-null category once, caches the results, and maps them back. |
| `translate_conditional_column` | `partition_col`, `detect_col`, `target_col`, `target_lang="en"`, `sample_size=10`, `number_of_samples=3`, `threshold=0.5`, `save_every=1000`, `random_state=0`, `provider=None` | Samples each partition for language detection and translates the target values of partitions below the threshold. |
| `fill_missing_coordinates` | `*fallback_cols`, keyword-only `lat_col`, `long_col`, `save_every=1000`, `user_agent="data_cleaning_core_geocoder"`, `retry_not_found=False`, `provider=None` | Builds location queries from the fallback columns and geocodes missing coordinates with `geopy` and Nominatim. |
| `convert_to_usd` | `*target_cols`, keyword-only `country_col`, `year_col`, `new_cols=True`, `round_decimals=None`, `provider=None` | Infers each country's currency with `pycountry`, fetches yearly mean exchange rates, and divides the target values by the rate. |
| `extract_entities_nlp` | `*source_cols`, keyword-only `lexicon_source`, `spacy_model="en_core_web_sm"`, `exclude_pos=None`, `disable=("parser", "ner")`, `save_every=1000`, `noisy_terms=None`, `**target_cols_and_json_keys` | Loads lexicon data, processes text with spaCy, and writes entity lists to the target columns. |

#### `translate_conditional_column`

- Uses the translation provider and cached results.
- Partitions are processed with a single `groupby`.
- Sampling is reproducible for a given `random_state`. Pass `None` for unseeded sampling.
- `random_state` accepts an integer seed or a NumPy `Generator` or `RandomState`. One generator is drawn from for every sample, so repeated samples differ, while repeated calls with the same seed give the same results.

#### `fill_missing_coordinates`

- A failed query is retried with its leftmost part dropped: `"street, city, country"` → `"city, country"` → `"country"`.
- Results and not-found queries are cached. Pass `retry_not_found=True` to query the misses again.
- Set `user_agent` to identify your application, as Nominatim's usage policy requires.

#### `convert_to_usd`

- Rates come from the rate provider (Yahoo Finance by default), with one download per currency.
- If a year has no data, bynat looks back to earlier years.
- Lookups are cached. Unknown countries and past years without data are cached as misses. Network errors are not cached.

#### `extract_entities_nlp`

- Entity lists are cached per target, model, and pipeline configuration.
- `disable` accepts `None`, one component name, or an iterable. Components required for lemmatization are rejected, and unknown names produce a warning.
- The misspelled `noisey_terms` name remains as a separate, deprecated compatibility alias for `noisy_terms`.

### Outliers, missing values, and statistics

| Method | Parameters | Purpose |
| --- | --- | --- |
| `handle_outliers` | `*target_cols`, keyword-only `hierarchy_cols`, `min_samples=5`, `get_hierarchical_stats=False` | Replaces hierarchical-IQR outliers with `NaN`, relaxing the grouping hierarchy step by step. |
| `drop_outliers` | `*target_cols`, keyword-only `hierarchy_cols`, `min_samples=5`, `get_hierarchical_stats=False` | Drops rows that contain hierarchical-IQR outliers. Rows are dropped by position, so duplicated index labels are safe. |
| `fill_missing` | `*target_cols`, `strategy="median"`, `hierarchy_cols=None`, `min_samples=1`, `fallback_global=False`, `tie_breaker="sorted"`, `get_hierarchical_stats=False` | Fills missing values step by step through a grouping hierarchy, using `median`, `mean`, `mode`, or the alias `mod`. |
| `fill_missing_from` | `dataset`, `*target_cols`, `match_cols=None`, `strategy="median"`, `hierarchy_cols=None`, `min_samples=1`, `fallback_global=False`, `tie_breaker="sorted"`, `get_hierarchical_stats=False` | Imputes missing values using statistics calculated exclusively from a reference DataFrame. |
| `get_hierarchical_stats` | `*target_cols`, `strategy="median"`, `hierarchy_cols=None`, `tie_breaker="sorted"`, `output_type=None` | Returns one statistic row per group, hierarchy level, target, and strategy. See [Hierarchical statistics](#hierarchical-statistics) for the output schema and `output_type` values. |

#### Hierarchical missing value imputation

- `min_samples=1`: a group only supplies an imputation statistic if it has at least this many non-null observations; otherwise missing rows fall through to the next (coarser) hierarchy level.
- `fallback_global=False`: when `True`, any missing values that remain after the hierarchy is exhausted are filled using the column-wide statistic (same strategy).
- `tie_breaker="sorted"`: for `strategy="mode"` (and `"mod"`), `"sorted"` (default) matches pandas' sorted mode output, while `"first"` selects the tied value that appears earliest in the original data (or in the reference `dataset` for `fill_missing_from`).
- At least one imputation source must be configured: either specify one or more columns in `hierarchy_cols` or set `fallback_global=True`. Calling `fill_missing` or `fill_missing_from` with `hierarchy_cols=None` (or empty) and `fallback_global=False` raises `ValueError`.
- Calling `fill_missing` or `fill_missing_from` with `hierarchy_cols=None` and `fallback_global=True` performs plain column-wide imputation.
- All columns listed in `hierarchy_cols` must exist in the DataFrame (and in the reference DataFrame for `fill_missing_from`, respecting `match_cols`); missing hierarchy columns raise `ValueError`.
- Unfilled values remain `NaN` by default.

#### Reference-based missing value imputation (`fill_missing_from`)

In machine learning and analytical pipelines involving Train/Test splits, computing imputation statistics from the evaluation or test dataset causes data leakage. `fill_missing_from` calculates statistics exclusively from a separate reference DataFrame (`dataset`, such as training data) and applies them to the target DataFrame (`test_df`):

- **Statistical leakage prevention**: Target DataFrame values are never read when calculating group or column-wide statistics. Outliers, missingness, or distributions in the test dataset have zero influence on the learned statistics.
- **Reference immutability**: The reference `dataset` is never mutated or altered.
- **Hierarchical fallbacks**: If a peer group is absent or has fewer than `min_samples` observations in the reference dataset, rows progressively fall through to coarser hierarchy levels, and finally to `fallback_global`.
- **Column name mapping (`match_cols`)**: When reference and target DataFrames use different schemas, pass a dictionary mapping `{target_col: reference_col}`. This mapping applies seamlessly to both target columns and hierarchical grouping columns.

```python
import pandas as pd

# Training data (reference dataset)
train_df = pd.DataFrame({
    "country": ["EG", "EG", "US", "US"],
    "title": ["dev", "dev", "mgr", "mgr"],
    "salary": [10.0, 14.0, 70.0, 90.0],
})

# Testing data (target to impute)
test_df = pd.DataFrame({
    "country": ["EG", "US", "DE"],
    "title": ["dev", "mgr", "dev"],
    "salary": [None, None, None],
})

# 1. Impute test data using training statistics (zero test-set leakage)
imputed_test = test_df.bynat.fill_missing_from(
    train_df,
    "salary",
    strategy="median",
    hierarchy_cols=["country", "title"],
    fallback_global=True,
)
# EG/dev -> 12.0 (from train EG/dev)
# US/mgr -> 80.0 (from train US/mgr)
# DE/dev -> 42.0 (DE not in train -> falls through hierarchy to global train median)

# 2. Schema mapping with match_cols ({target_col: reference_col})
train_schema = pd.DataFrame({
    "nation": ["EG", "US"],
    "wage": [12.0, 80.0],
})
test_schema = pd.DataFrame({
    "country": ["EG", "US"],
    "salary": [None, None],
})
imputed = test_schema.bynat.fill_missing_from(
    train_schema,
    "salary",
    match_cols={"salary": "wage", "country": "nation"},
    hierarchy_cols=["country"],
)
```

#### Returning statistics from cleaning methods

For `handle_outliers`, `drop_outliers`, `fill_missing`, and `fill_missing_from`, passing `get_hierarchical_stats=True` reuses `get_hierarchical_stats()`. The statistics are computed from the original data, before the operation changes any values or rows.

- The return value is `(result, stats)`.
- With `inplace=True`, the operation changes the original object in place and returns `stats` directly. This applies to the class methods and to `df.bynat`.
- The outlier methods use the default hierarchical `median` statistic. `fill_missing` uses its requested `strategy`.

### Saving data

| Method | Parameters | Purpose |
| --- | --- | --- |
| `save_to_json` | `file_path`, `orient="records"`, `append=False`, `force_ascii=False`, `indent=4` | Writes JSON only when the content changed, or appends to and deduplicates existing JSON rows. |
| `save_to_sql` | `table_name`, `database_type`, `database_user`, `database_password`, `database_host`, `database_port`, `database_name`, `database_driver=None`, `columns_types=None`, `chunk_size=None`, `fast_executemany=False`, `if_exists="append"`, `index=False` | Builds a SQLAlchemy connection URL and writes the frame with `DataFrame.to_sql`. |

Notes:

- `save_to_json` deduplicates rows with list or dictionary values by their JSON content. Datetime columns are formatted as `%Y-%m-%d %H:%M:%S`.
- `save_to_sql` uses `database_name` as a file path for SQLite. SQL Server requires `database_driver`.

### Cache and object helpers

| Method | Parameters | Purpose |
| --- | --- | --- |
| `with_cache` (accessor only) | `cache` | Returns an accessor that caches in another directory or `CacheManager`. |
| `clear_cache_for_column` | `func_name`, `target_col` | Deletes one cache bucket through the attached `CacheManager`. |
| `view` (`BaseData` only) | none | Returns a plain `pandas.DataFrame` view or copy of the object. |

---

## Module layout

Use this table to find where things live if you want to read the source or import something specific.

| Module | Purpose | Contents |
| --- | --- | --- |
| `bynat.cleaning.base` | The class-based API | `BaseData`, `JsonFile`, `CsvFile` |
| `bynat._accessors.dataframe` | The `df.bynat` entry point (private integration boundary) | The `df.bynat` accessor |
| `bynat._accessors.dataframe.pyi` | Generated typing-only stub for the accessor | Typed `df.bynat` method signatures |
| `bynat.pandas_typing` | Typing bridge for `df.bynat` | `DataFrame`, the same object as `pandas.DataFrame` at runtime |
| `bynat.cleaning._stats` | Outliers, gaps, and group statistics | `handle_outliers`, `drop_outliers`, `fill_missing`, `fill_missing_from`, `get_hierarchical_stats` |
| `bynat.cleaning.enrich` | Adding information from outside the table | `_translate`, `_geocode`, `_currency`, `_nlp`, the shared cached-lookup `_engine`, and `providers` |
| `bynat.profiling` | Data quality profiling | `profile`, `ProfileReport`, `DatasetProfile`, `ColumnProfile` |
| `bynat.validation` | Rule-based data checks | `validate`, `suggest_rules`, the eight rule types, and `Violation`, `CheckResult`, `ValidationReport` |
| `bynat.cleaning._columns` | Tidying and reshaping columns | Column renaming, dropping, reordering, moving, `melt_transform_pivot`, `split_list_objects` |
| `bynat.cleaning._text` | Working with text | `extract_keywords`, `truncate_after_substring`, `categorize_by_reference` |
| `bynat.cleaning.io` | Reading and writing | `save_to_json`, `save_to_sql`, `read_json`, `read_csv` |
| `bynat.caching.manager` | Remembering results | `CacheManager` and `shared_cache_manager` |
| `bynat.analytics.analyzer` | Summarizing and aggregating data | `Analyzer` (distributions, numerical aggregations, time series, KPIs, histogram bins) |

---

## Limitations and operational notes

Read these before you rely on bynat in a pipeline.

### Optional integrations

Optional integrations are lazy-loaded, so basic `bynat.cleaning` imports and core DataFrame methods work with only `numpy` and `pandas`. A feature that needs an absent extra raises an `ImportError` with the exact `pip install 'bynat[...]'` command, as listed in [Optional integrations](#optional-integrations).

### Editor autocomplete

Editors don't run your code. They only know about `df.bynat` (The Accessor) when they can tell your DataFrame came from bynat.

- Suggestions might not show up when your DataFrame comes from somewhere else, like `pd.DataFrame(...)` or `pd.read_csv(...)`. Your code still runs fine. Your editor just can't see the `bynat` accessor on those frames.
- Why? A package can't change how another package (pandas) is described to editors, so we can't fix this from our side.
- Easy workaround: load your data with `bynat.read_csv()` or `bynat.read_json()`, or type your frame as `bynat.pandas_typing.DataFrame`.
- The accessor name is always `bynat`. Writing `import bynat as x` does not create `df.x`.

### External services

- Translation uses `deep-translator` by default and may make external requests.
- Geocoding uses Nominatim through `geopy`, with a one-second rate limit.
- Currency conversion uses Yahoo Finance history through `yfinance`.

These services can fail, rate-limit requests, or change their results. Cached values persist locally in SQLite.

### NLP extraction

- `extract_entities_nlp` needs a compatible spaCy model installed separately.
- `disable=...` accepts `None`, a component name, or an iterable. It defaults to disabling `parser` and `ner`, and rejects components required for lemmatization.
- If a requested component is not in the loaded pipeline, bynat warns and continues.
- A missing or unloadable model raises spaCy's `OSError`.

### SQL

- `save_to_sql` lets database exceptions propagate to the caller and always disposes its engine.
- It receives database credentials as ordinary arguments. Do not hard-code secrets in application code.

### Cache behavior

- Cache entries live in a single SQLite database, not one JSON file per function.
- Saves run inside SQLite transactions and WAL checkpoints. A failed or interrupted save is logged and rolled back without raising. Rows from earlier successful saves stay intact, and pending in-memory changes are retried on the next save.
- Concurrent managers sharing one database merge disjoint key updates. If more than one manager writes the same key, the last committed write wins.
- Values must be JSON-serializable.

### Logging

Messages go through the standard `logging` module under the `bynat` logger:

- Skipped columns and failed lookups are `WARNING` messages and appear on stderr by default.
- Progress and checkpoints are `INFO` messages.

```python
import logging

logging.basicConfig(level=logging.INFO)              # show progress
logging.getLogger("bynat").setLevel(logging.ERROR)   # or hide warnings
```

---

## Development and verification

The test suite uses `pytest`. It avoids network access, secrets, user files, and external services. Network-backed integrations (translation, geocoding, exchange rates, spaCy) are tested with fake modules.

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m compileall -q bynat
ruff check bynat tests benchmarks
python -m mypy
python tools/gen_accessor_stub.py --check
python -m tools.gen_agent_api --check
python tools/check_architecture.py
```

To also run the tests that use the real `pyahocorasick` and SQLAlchemy/SQLite, install `".[categorization,sql]"`. Those tests are skipped otherwise.

Contributors extending the package architecture should follow `.agents/skills/bynat-architecture/` and declare any new allowed edges or module classifications under `[tool.bynat_architecture]` in `pyproject.toml`.

CI runs the suite on Ubuntu and Windows with Python 3.11 and 3.13, plus Ruff, mypy, and an extras job.

### Type checking

Type checking is gradual. `python -m mypy` reads its scope from `[tool.mypy]` in `pyproject.toml`. That scope covers the cache manager and cache internals, the cleaning core, `_internal` helpers, I/O and enrichment packages, the analytics API, the accessor boundary (`_accessors`), the profiling API, and the validation API, checked against `pandas-stubs`. The supported classes in `bynat/cleaning/base.py` remain a separate gradual-typing boundary.

For typed `df.bynat` signatures, construct or annotate frames with `bynat.pandas_typing.DataFrame`, which is backed by a generated typing-only stub (`bynat/_accessors/dataframe.pyi`):

```python
from typing import cast

import pandas as pd
from bynat.pandas_typing import DataFrame

df = DataFrame({"value": [1, 2]})
df.bynat.drop_by_substring("unused")

existing_df = pd.DataFrame({"value": [1, 2]})
typed_df = cast(DataFrame, existing_df)
```

At runtime `DataFrame` is `pandas.DataFrame`, so behavior is unchanged. A bare `pd.DataFrame` still resolves `df.bynat` as `Series[Any]` because pandas-stubs declares `DataFrame.__getattr__` that way; use `cast(DataFrame, existing_df)` as shown above.

To bring a module into scope:

1. Add it to `files` in `[tool.mypy]`.
2. Fix what mypy reports with precise annotations, not `Any` or `# type: ignore`.
3. Keep the runtime behavior unchanged.

### Benchmarks

For comparative `pyperf` benchmarks, methodology, caveats, and reproduction steps, see [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) and [`benchmarks/compare/README.md`](benchmarks/compare/README.md). Legacy internal scripts comparing current implementations against `0.3.0` algorithms live in `benchmarks/`; see [`benchmarks/README.md`](benchmarks/README.md).

### Building packages

`bynat` uses `scikit-build-core` with `nanobind` as its build backend, compiling the native extension with CMake 3.25 or newer and a C++20 compiler. If the required compiler is unavailable or the native build fails, the build still produces a working pure-Python wheel instead of failing.

For the complete manual release and external verification procedure, see [the release runbook](docs/RELEASING.md).

---

## License

MIT. See [LICENSE](https://github.com/bynat-lab/bynat/blob/main/LICENSE).