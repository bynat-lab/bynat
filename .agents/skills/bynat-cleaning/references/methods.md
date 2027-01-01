# Choosing a method

Import `bynat` once. These calls use the pandas accessor on `df`.

| Task | Call | Check |
| --- | --- | --- |
| Inspect missing values, types and duplicate counts | `df.bynat.profile()` | Returns a report. Keep the frame for cleaning. |
| Replace dots in column names | `df.bynat.rename_all_DOTS()` | Check for collisions such as `a.b` and `a_b` first. |
| Remove matching columns | `df.bynat.drop_by_substring("temp_")` | Preview all matches. The substring can occur anywhere. |
| Extract keywords from text | `df.bynat.extract_keywords("description", colors=["blue", "red"])` | Choose a new output column. Source text is retained by default. |
| Fill missing salaries | `df.bynat.fill_missing("salary", hierarchy_cols=["department"])` | Median by default. Use `strategy="mode"` for categories. |
| Use training data for imputation | `df.bynat.fill_missing_from(train, "salary", hierarchy_cols=["department"])` | Supply the reference frame first. |
| Replace group outliers with missing values | `df.bynat.handle_outliers("pay", hierarchy_cols=["team"])` | Uses IQR and defaults to five samples. |
| Remove rows with outliers | `df.bynat.drop_outliers("pay", hierarchy_cols=["team"])` | Use only when row deletion is requested. |
| Check required values | `df["salary"].notna().all()` | A wheel published before 0.8.0, such as 0.7.0, has no validation. If the installed accessor supports schema validation, use `df.bynat.validate({"salary": "not_null"}).passed`. |

For optional enrichment, use `translate_categorical_column` with `bynat[translation]`, `fill_missing_coordinates` with `bynat[geocoding]`, or `convert_to_usd` with `bynat[currency]`. Inspect the installed signature and provider before calling.
