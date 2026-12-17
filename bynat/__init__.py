"""bynat: a Python toolkit for simplifying data workflows.

Importing `bynat` adds a `bynat` accessor to every pandas `DataFrame`
(a table of rows and columns), so you can write `df.bynat.<method>(...)`.

Where to start:
- `bynat.cleaning`: tidy columns, fix text, fill gaps, and enrich values.
- `bynat.profiling`: see how complete and clean your table is, without changing it.
- `bynat.validation`: check your table against rules and see what fails.
- `bynat.analytics`: turn a table into summaries ready for charts and dashboards.
- `bynat.caching`: save slow lookups so they aren't repeated.

Also at the top level: `bynat.read_csv` and `bynat.read_json`.

Quick try:
```python
import bynat

df = bynat.read_csv("data.csv")
df.bynat.profile()
df.bynat.validate({"id": ["required", "unique"]})
```

Docs: https://github.com/bynat-lab/bynat
"""

import logging

from . import _accessors as _accessor_registration
from . import analytics, caching, cleaning, profiling, validation
from .cleaning.io import read_csv, read_json

__all__ = [
    "cleaning",
    "caching",
    "analytics",
    "profiling",
    "validation",
    "read_csv",
    "read_json",
]

logging.getLogger("bynat").addHandler(logging.NullHandler())
