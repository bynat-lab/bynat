"""Static-only mypy sample for the typed ``DataFrame.bynat`` accessor.

This file is deliberately not named ``test_*`` so pytest never collects it.
It exists so ``mypy`` proves the generated accessor stub exposes precise
parameter types while the runtime alias remains plain pandas.
"""

from __future__ import annotations

from typing import Any, assert_type, reveal_type

import pandas as pd

from bynat.pandas_typing import DataFrame
from bynat.validation._types import RuleKey, Schema

frame = DataFrame({
    "keep": [1, 2, 3],
    "unused": [4, 5, 6],
    "salary": [100.0, 200.0, 300.0],
    "country": ["US", "EG", "US"],
    "year": [2020, 2021, 2022],
    "value": [1.0, 2.0, 3.0],
})

# A literal False (explicit or default) returns a frame.
assert_type(frame.bynat.drop_by_substring("unused"), pd.DataFrame)
assert_type(frame.bynat.drop_by_substring("unused", False), pd.DataFrame)

# Positional `inplace` slot, then the keyword form: both mutate and return None.
assert_type(frame.bynat.drop_by_substring("unused", True), None)
assert_type(frame.bynat.drop_by_substring("unused", inplace=True), None)

# A non-literal flag falls back to the union overload.
dynamic_inplace: bool = bool("non-empty")
assert_type(
    frame.bynat.drop_by_substring("unused", dynamic_inplace), pd.DataFrame | None
)

# A cached accessor method and a statistics accessor method.
frame.bynat.convert_to_usd("salary", country_col="country", year_col="year")
frame.bynat.get_hierarchical_stats("value")

# The default result is a frame, so downstream attribute access works.
cleaned = frame.bynat.drop_by_substring("unused")
assert_type(cleaned, pd.DataFrame)
_ = cleaned.shape

# Negative checks: with warn_unused_ignores each ignore must be required.
frame.bynat.drop_by_substring(123)  # type: ignore[call-overload]
frame.bynat.drop_by_substring("unused", bogus=True)  # type: ignore[call-overload]

# --- Fixed-choice literals and inplace on the accessor surface ---
assert_type(frame.bynat.fill_missing("value", strategy="mean"), pd.DataFrame)
assert_type(frame.bynat.fill_missing("value", strategy="mod", tie_breaker="first", inplace=True), None)
assert_type(
    frame.bynat.get_hierarchical_stats("value", strategy="mode", tie_breaker="sorted"),
    pd.DataFrame,
)
assert_type(
    frame.bynat.get_hierarchical_stats("value", strategy="mode", tie_breaker="first"),
    pd.DataFrame,
)
assert_type(
    frame.bynat.move_column("value", "country", position="before"), pd.DataFrame
)
assert_type(
    frame.bynat.get_categorical_distribution("country", orient="records"),
    dict[str, Any],
)
reveal_type(frame.bynat.fill_missing("value", strategy="median"))

# --- The same contracts on the BaseData surface ---
from bynat.cleaning import BaseData  # noqa: E402

base = BaseData(frame)
assert_type(base.fill_missing("value", strategy="mean"), BaseData)
assert_type(base.fill_missing("value", strategy="mean", inplace=True), None)
assert_type(base.fill_missing("value", strategy="mode", tie_breaker="first"), BaseData)
assert_type(base.get_hierarchical_stats("value", strategy="mode", tie_breaker="first"), pd.DataFrame)
assert_type(base.move_column("value", "country", position="after"), BaseData)
assert_type(base.drop_by_substring("unused", False), BaseData)
assert_type(base.drop_by_substring("unused", True), None)

# --- A submodule-level function with the same Literal alias ---
from bynat.cleaning import _stats  # noqa: E402

assert_type(_stats.fill_missing(frame, "value", strategy="median"), DataFrame)
assert_type(_stats.fill_missing(frame, "value", strategy="mode", tie_breaker="first"), DataFrame)
assert_type(_stats.get_hierarchical_stats(frame, "value", strategy="mode", tie_breaker="sorted"), pd.DataFrame)


# --- Validation facades return a ValidationReport, not a frame ---
from bynat.validation import (  # noqa: E402
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    ValidationReport,
)

validation_rules: list[
    RequiredColumns | NotNull | Unique | NumericRange | AllowedValues
] = [
    RequiredColumns("salary"),
    NotNull("salary"),
    Unique("country"),
    NumericRange("year", minimum=2000, maximum=2030),
    AllowedValues("country", ["US", "EG"]),
]

assert_type(frame.bynat.validate(validation_rules), ValidationReport)
assert_type(base.validate(validation_rules), ValidationReport)


id_rules: tuple[RuleKey, ...] = ("required", "unique")
schema: Schema = {
    "id": id_rules,
    "salary": {"range": (100.0, 500.0)},
}

assert_type(frame.bynat.validate(schema), ValidationReport)
