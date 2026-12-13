"""Shared aliases for validation schemas and suggestions.

The aliases in this module are runtime values (not ``TYPE_CHECKING``
placeholders) so ``typing.get_type_hints``, IDEs, and Sphinx can resolve them.
Keep the names private unless a user is likely to annotate with them; the public
schema and suggestion shapes are re-exported from :mod:`bynat.validation`.
"""

from collections.abc import Callable, Mapping
from datetime import date, time, timedelta
from decimal import Decimal
from fractions import Fraction
from numbers import Real
from typing import Literal, TypeAlias

import numpy as np

__all__: list[str] = [
    "AllowedScalar",
    "AllowedValue",
    "ColumnLabel",
    "ColumnLabelInput",
    "DEFAULT_MAX_EXAMPLES",
    "DTypeKind",
    "MissingPolicy",
    "NumericBound",
    "RuleArgs",
    "RuleKey",
    "RuleSpec",
    "Schema",
    "SuggestionColumn",
    "SuggestionSchema",
]

DEFAULT_MAX_EXAMPLES: int = 3
"""Default number of example values shown in a violation detail."""

NumericBound: TypeAlias = int | float | Real
"""A numeric bound accepted by range rules: an int, float, or numbers.Real."""

ColumnLabel: TypeAlias = str | int
"""A normalized DataFrame column label: str or plain int."""

ColumnLabelInput: TypeAlias = str | int | np.integer
"""A column label accepted by public constructors; NumPy integers are normalized to plain int."""

MissingPolicy: TypeAlias = Literal["ignore", "fail"]
"""The missing-value policy: skip incomplete rows (``"ignore"``) or report them (``"fail"``)."""

AllowedScalar: TypeAlias = (
    None
    | bool
    | int
    | float
    | complex
    | str
    | bytes
    | date
    | time
    | timedelta
    | Decimal
    | Fraction
    | np.generic
)
"""A single immutable scalar accepted by allowed-value rules; mutable containers are excluded."""

AllowedValue: TypeAlias = (
    AllowedScalar | tuple["AllowedValue", ...] | frozenset["AllowedValue"]
)
"""A complete allowed-value candidate: a scalar, or a tuple/frozenset of AllowedValue values."""

DTypeKind: TypeAlias = Literal[
    "numeric",
    "integer",
    "float",
    "bool",
    "string",
    "datetime",
    "category",
]
"""A dtype rule key accepted by DType: a dtype family such as ``"numeric"``."""

RuleKey: TypeAlias = Literal[
    "required",
    "not_null",
    "unique",
    "range",
    "allowed",
    "matches",
    "dtype",
    "custom",
]
"""A rule name accepted by the schema shorthand."""

RuleArgs: TypeAlias = (
    None
    | bool
    | str
    | NumericBound
    | tuple[NumericBound, NumericBound]
    | tuple[AllowedValue, ...]
    | list[AllowedValue]
    | set[AllowedValue]
    | frozenset[AllowedValue]
    | Mapping[str, "RuleArgs"]
    | Callable[..., object]
)
"""The arguments accepted for one rule key; permissive only where the runtime accepts them."""

RuleSpec: TypeAlias = (
    RuleKey
    | Mapping[RuleKey, RuleArgs]
    | list[RuleKey | Mapping[RuleKey, RuleArgs]]
    | tuple[RuleKey | Mapping[RuleKey, RuleArgs], ...]
)
"""A column rule specification: a key, a key-to-arguments mapping, or a list/tuple of those."""

Schema: TypeAlias = Mapping[ColumnLabelInput, RuleSpec]
"""A column-first schema: a mapping of column labels to RuleSpec values."""

SuggestionKey: TypeAlias = Literal[
    "required",
    "dtype",
    "not_null",
    "unique",
    "range",
    "allowed",
]
"""A rule key emitted by suggest_rules."""

SuggestionColumn: TypeAlias = dict[SuggestionKey, RuleArgs]
"""One suggested column's mapping of SuggestionKey to RuleArgs; a fresh dict."""

SuggestionSchema: TypeAlias = dict[ColumnLabel, SuggestionColumn]
"""A suggested column-first schema: a mapping of column labels to SuggestionColumn."""
