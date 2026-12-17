"""Check how complete and clean your table is, without changing it.

`profile` reads your table and returns a report: missing values, duplicate
rows, column types, and statistics for each column. Your data stays untouched.
Use it before you clean or model a table, to see what you're dealing with.

- `profile`: builds the report.
- `ProfileReport`: the whole report. It has `.dataset` and `.columns`.
- `DatasetProfile`: table-level numbers, like row count, missing cells, and duplicate rows.
- `ColumnProfile`: one column's type, missing count, distinct count, and statistics.

Get the report as an object, a `dict`, or a `DataFrame` with `output_type`.
In Jupyter, a report shows up as formatted tables.

Quick try:
```python
import bynat

df = bynat.read_csv("data.csv")
report = df.bynat.profile()
print(report)
# ProfileReport(rows=5, columns=5, missing=1 (4.0%), duplicate_rows=1)
```
"""

from .profile import profile
from .report import ColumnProfile, DatasetProfile, ProfileReport

__all__ = ["profile", "ProfileReport", "DatasetProfile", "ColumnProfile"]
