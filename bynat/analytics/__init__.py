"""Summarize a table into data for charts and dashboards.

`Analyzer` takes a pandas `DataFrame` and returns plain dictionaries like
`{"data": ...}`, ready to feed a chart, a dashboard, or an API.
It never changes your table.

The five methods:
- `get_categorical_distribution`: how many rows fall in each category.
- `get_numerical_aggregation`: one number per group, like total revenue per region.
- `get_time_series`: values over time (day, month, year...), with empty periods filled in.
- `get_kpi_value`: a single number for a KPI card, like total revenue.
- `get_bins`: the counts behind a histogram.

Use `Analyzer(df)`, or call the same methods on `df.bynat` after
`import bynat`. Both give the same results.

Quick try:
```python
import bynat

df = bynat.read_csv("sales.csv")
df.bynat.get_numerical_aggregation("region", "revenue", agg_func="sum")
```
"""

from .analyzer import Analyzer

__all__ = ["Analyzer"]
