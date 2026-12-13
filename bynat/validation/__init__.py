"""Check your table against rules and see what fails.

`validate` runs your rules on a table and returns a `ValidationReport`.
Each rule gets its own check, and a failing rule doesn't stop the others.
Your data is never changed. Wrong inputs (not a DataFrame, bad rules) raise
`TypeError` or `ValueError`. Problems in the data itself show up in the report.

Write the rules as a schema, one entry per column, or as rule classes:
- `RequiredColumns`: the column exists.
- `NotNull`: no missing values.
- `Unique`: no repeats, for one column or a combination.
- `NumericRange`: numbers stay within your limits.
- `AllowedValues`: values come from your list.
- `Matches`: text matches a regular expression.
- `DType`: the column is a kind you expect (`numeric`, `string`, `datetime`...).
- `Custom`: rows pass a function you write.

Not sure what to write? `suggest_rules` drafts a starter schema from your data.

Reading the result:
- `ValidationReport`: `.passed`, `.checks`, and helpers like `.to_frame()`,
  `.failed_rows(df)`, and `.raise_if_failed()`.
- `CheckResult`: the result of one rule.
- `Violation`: one problem, with its reason, columns, row positions, and a short detail.
- `ValidationError`: what `.raise_if_failed()` raises. Its `.report` has the report.

`Schema` and `SuggestionSchema` are the types of the schema shorthand and of
what `suggest_rules` returns.

Quick try:
```python
import bynat

df = bynat.read_csv("data.csv")
report = df.bynat.validate({"id": ["required", "unique"]})
print(report)
```
"""

from ._types import Schema, SuggestionSchema
from .results import CheckResult, ValidationError, ValidationReport, Violation
from .rules import (
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Rule,
    Unique,
)
from .suggest import suggest_rules
from .validate import validate

__all__ = [
    "validate",
    "suggest_rules",
    "Schema",
    "SuggestionSchema",
    "RequiredColumns",
    "NotNull",
    "Unique",
    "NumericRange",
    "AllowedValues",
    "Matches",
    "DType",
    "Custom",
    "Violation",
    "CheckResult",
    "ValidationReport",
    "ValidationError",
    "Rule",
]
