# Cleaning decisions

## File cleanup

Check delimiters, JSON orientation and identifier types before loading. For example, pass `dtype={"id": "string"}` to `bynat.read_csv` to preserve leading zeros. Check for duplicate column names after renaming. For a CSV without a meaningful index, use `cleaned.to_csv(output_path, index=False)`. Read the output back with the same parsing options and check the schema and row count.

## Missing values

Choose groups that match the requested comparison. With a department-only median, leave an all-missing department unresolved. Use `fallback_global=True` only if a table-wide estimate is appropriate. For evaluation data use `fill_missing_from` with the training frame to avoid learning from test rows.

## Outlier detection

For detection alone, run `handle_outliers` on a separate result and compare missing-value masks before and after. Count only newly missing values. Report the grouping and sample threshold. Keep original values available for review.

## External enrichment

Default providers may send data outside the project. Confirm the data may be shared with that provider before use. If sharing is disallowed, use an approved local provider or leave enrichment pending.
