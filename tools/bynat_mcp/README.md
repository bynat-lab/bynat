# Run bynat as a local MCP server

Use this server when your MCP client has a small table of JSON records. It runs over standard input and output, accepts records directly, and exposes no file or network tools. Only send data you can share with your client and its model. Profiles may include actual values.

## Install and connect a client

### Option 1: Install the optional `mcp` extra (recommended)

```bash
pip install 'bynat[mcp]'
```

Then configure your MCP client to launch the `bynat-mcp` CLI:

```json
{
  "mcpServers": {
    "bynat": {
      "command": "bynat-mcp"
    }
  }
}
```

Or run it ephemerally with [uv](https://docs.astral.sh/uv/):

```json
{
  "mcpServers": {
    "bynat": {
      "command": "uvx",
      "args": ["--from", "bynat[mcp]", "bynat-mcp"]
    }
  }
}
```

### Option 2: Run from a local checkout

From a repository checkout, configure your client to run `tools/bynat_mcp/server.py` via `uv`:

```json
{
  "mcpServers": {
    "bynat": {
      "command": "uv",
      "args": [
        "run",
        "--no-project",
        "--with-editable", "/absolute/path/to/bynat",
        "--with", "mcp>=1.12,<2",
        "python", "-m", "bynat._mcp"
      ]
    }
  }
}
```

On Windows, forward slashes work (for example, `D:/projects/bynat`).

## Tools

Each call is stateless and idempotent (`readOnlyHint=True`, `destructiveHint=False`, `idempotentHint=True`, `openWorldHint=False`). Pass returned `rows` into the next tool to chain operations.

### Tier 1 — Profiling, cleaning & validation

| Tool | Inputs | Result |
| --- | --- | --- |
| `bynat_profile` | `rows` | Dataset summary and per-column statistics |
| `bynat_rename_dots` | `rows`, `separator="_"` | Rows with dots replaced and a `renamed` mapping. Rejects collisions. |
| `bynat_fill_missing` | `rows`, `target`, `group`, `strategy="median"`, `min_samples=1`, `fallback_global=False`, `tie_breaker="sorted"` | Imputed rows, `filled_count`, and `remaining_nulls`. `target` accepts one column name or a list; `group` accepts a string or an ordered hierarchy list. `strategy="mode"` supports categorical columns. |
| `bynat_find_outliers` | `rows`, `target`, `group`, `min_samples=5`, `fallback_global=False`, `action="flag"` | Zero-based IQR outlier `positions`, plus `rows` when `action` is `"mask"` or `"drop"`. `target` accepts one column name or a list; `mask` clears only flagged cells and `drop` removes rows flagged in any target. |
| `bynat_suggest_rules` | `rows`, `max_allowed_values=20` | Starter column-first JSON validation `schema`. |
| `bynat_validate` | `rows`, `schema=None`, `max_examples=3`, `composite_unique=None` | Validation result with `passed`, `summary`, and per-rule `checks`. Pass `composite_unique` for multi-column `Unique` checks. |

### Tier 2 — Text, columns & analytics

| Tool | Inputs | Result |
| --- | --- | --- |
| `bynat_rename_by_substring` | `rows`, `old_substring`, `new_substring` | Rows with matching column substrings replaced and a `renamed` mapping. |
| `bynat_drop_by_substring` | `rows`, `substring` | Rows with matching columns removed and a `dropped` list. |
| `bynat_extract_keywords` | `rows`, `source_cols`, `keywords_by_column`, `remove_extracted=False`, `use_regex=False` | Rows with extracted columns and `added_columns`. |
| `bynat_truncate_text` | `rows`, `delimiters_by_column`, `regex=True` | Rows with text truncated after the first match. |
| `bynat_categorize_by_reference` | `rows`, `source_cols`, `target_col`, `reference`, `default_category="Other"` | Rows with assigned category column, `target_col`, `categorized_count`, and `default_count` (requires `bynat[categorization]`). |
| `bynat_distribution` | `rows`, `column`, `top_n=None`, `show_others=False`, `filters=None` | Descending categorical value counts (`data`). |
| `bynat_aggregate` | `rows`, `group_col`, `value_col`, `agg_func="mean"`, `round_value=2`, `top_n=None`, `show_others=False`, `filters=None` | Grouped numerical aggregation (`data`). |
| `bynat_kpi` | `rows`, `column`, `agg_func="count"`, `round_value=2`, `filters=None` | Single KPI summary (`data`, `title`). |
| `bynat_bins` | `rows`, `column`, `bins=10`, `filters=None` | Histogram bin counts (`data`). |
| `bynat_time_series` | `rows`, `date_col`, `time_period="M"`, `value_col=None`, `agg_func="count"`, `filters=None` | Period-filled time series aggregation (`data`). |
| `bynat_reorder_columns` | `rows`, `first_cols` | Rows with specified columns moved to the front. |
| `bynat_move_column` | `rows`, `col_to_move`, `col_target`, `position="after"` | Rows with one column moved before or after another. |
| `bynat_hierarchical_stats` | `rows`, `target`, `group`, `strategy="median"`, `tie_breaker="sorted"` | Hierarchical group summary `stats` for a column. |
| `bynat_fill_missing_from` | `rows`, `reference_rows`, `target`, `group=None`, `match_cols=None`, `strategy="median"`, `min_samples=1`, `fallback_global=False`, `tie_breaker="sorted"` | Imputed rows, `filled_count`, and `remaining_nulls` using reference rows. |
| `bynat_pipeline` | `rows`, `steps` | Execute 1–20 ordered cleaning, analytics, and validation steps in one call (including `fill_missing_from`, `categorize_by_reference`, `hierarchical_stats`, `distribution`, `aggregate`, `kpi`, `bins`, and `time_series`); returns final `rows` and compact per-step `steps` summaries. Summary steps leave current rows unchanged for chaining. |

### Transport options

`bynat-mcp` defaults to `stdio`. For remote or multi-client setups, run Streamable HTTP:

```bash
bynat-mcp --transport streamable-http --host 127.0.0.1 --port 8000 --stateless
```

### Tier 3 — Resources & prompts

- **Resource**: `bynat://validation-schema-guide` — concise Markdown reference for JSON validation schemas.
- **Prompts**: `clean_table(goal)` and `audit_table(focus)` — guided multi-step workflows chaining the tools above.

Send 1–500 rows with the same 1–50 nonblank column names. Use strings, finite numbers, booleans, and explicit nulls. Keep identifiers as strings. Use the Python library for larger tables so statistics cover the entire dataset.

## Verify the connection

From the repository root, run the stdio client check against the local checkout:

```bash
uv run --no-project --with "mcp>=1.12,<2" python -I tools/bynat_mcp/check_server.py
```

Pass `--pypi` to verify the standalone PEP 723 script against PyPI instead.
