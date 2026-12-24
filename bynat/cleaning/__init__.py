"""Tidy, fix, and enrich a table with the class-based API.

This module gives you three classes. `BaseData` is a pandas `DataFrame` with
bynat's cleaning methods on it. `CsvFile` and `JsonFile` do the same, but
load your data from a file first. They have the same methods as `df.bynat`.

What the methods do:
- Columns: rename, drop, reorder, move, and reshape columns, and split list values.
- Text: extract keywords, cut text at a delimiter, and categorize rows.
- Missing values and outliers: fill gaps or flag outliers by comparing each row
  with similar rows (grouped by the columns you choose).
- Enrichment: translate values, geocode coordinates, convert amounts to USD,
  and extract entities. These need an extra, for example `pip install 'bynat[translation]'`.
- Saving: write the result to JSON or a SQL database.

Methods return a new object and leave the original unchanged.
Pass `inplace=True` to change the original instead.

Quick try:
```python
from bynat.cleaning import BaseData

df = BaseData(raw)
df = df.rename_all_DOTS().drop_by_substring("user")
```
"""

from .base import BaseData, CsvFile, JsonFile

__all__ = ['BaseData', 'CsvFile', 'JsonFile']
