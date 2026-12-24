"""Shared aliases for validation schemas and suggestions.

The aliases in this module are runtime values (not ``TYPE_CHECKING``
placeholders) so ``typing.get_type_hints``, IDEs, and Sphinx can resolve them.
Keep the names private unless a user is likely to annotate with them; the public
schema and suggestion shapes are re-exported from :mod:`bynat.validation`.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from datetime import date, time, timedelta
from decimal import Decimal
from fractions import Fraction
from numbers import Real
from typing import TYPE_CHECKING, ForwardRef, Literal, TypeAlias, TypedDict

import numpy as np

__all__: list[str] = [
    "AllowedScalar",
    "AllowedValue",
    "ColumnLabel",
    "ColumnLabelInput",
    "ColumnRuleMap",
    "DEFAULT_MAX_ALLOWED_VALUES",
    "DEFAULT_MAX_EXAMPLES",
    "DEFAULT_MAX_ROWS",
    "DTypeKind",
    "MissingPolicy",
    "NumericBound",
    "RuleArgs",
    "RuleKey",
    "RuleSpec",
    "Schema",
    "SuggestionColumn",
    "SuggestionKey",
    "SuggestionSchema",
]

DEFAULT_MAX_EXAMPLES: int = 3
"""Default number of example values shown in a violation detail."""

DEFAULT_MAX_ROWS: int = 5
"""Default maximum row positions shown per violation in a summary."""

DEFAULT_MAX_ALLOWED_VALUES: int = 20
"""Default distinct-value cap before omitting allowed rules in suggest_rules."""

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

if TYPE_CHECKING:
    AllowedValue: TypeAlias = (
        AllowedScalar | tuple["AllowedValue", ...] | frozenset["AllowedValue"]
    )
else:
    _AllowedValueRef = ForwardRef("AllowedValue", module=__name__)
    AllowedValue: TypeAlias = (
        AllowedScalar | tuple[_AllowedValueRef, ...] | frozenset[_AllowedValueRef]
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

if TYPE_CHECKING:
    RuleArgs: TypeAlias = (
        None
        | bool
        | str
        | NumericBound
        | tuple[NumericBound | None, NumericBound | None]
        | Sequence[AllowedValue]
        | AbstractSet[AllowedValue]
        | Mapping[str, "RuleArgs"]
        | Callable[..., object]
    )
else:
    _RuleArgsRef = ForwardRef("RuleArgs", module=__name__)
    RuleArgs: TypeAlias = (
        None
        | bool
        | str
        | NumericBound
        | tuple[NumericBound | None, NumericBound | None]
        | Sequence[AllowedValue]
        | AbstractSet[AllowedValue]
        | Mapping[str, _RuleArgsRef]
        | Callable[..., object]
    )
"""The arguments accepted for one rule key; permissive only where the runtime accepts them."""


class ColumnRuleMap(TypedDict, total=False):
    """Typed schema mapping for one column's rule configuration.

    Each key corresponds to a rule name accepted by the column-first schema
    shorthand.
    """

    required: Literal[True] | None
    not_null: Literal[True] | None
    unique: Literal[True] | None | Mapping[str, RuleArgs]
    range: tuple[NumericBound | None, NumericBound | None] | Mapping[str, RuleArgs]
    allowed: Collection[AllowedValue] | Mapping[str, RuleArgs]
    matches: str | Mapping[str, RuleArgs]
    dtype: DTypeKind | Mapping[str, RuleArgs]
    custom: Callable[..., object] | Mapping[str, RuleArgs]


RuleSpec: TypeAlias = (
    RuleKey
    | ColumnRuleMap
    | Mapping[RuleKey, RuleArgs]
    | Sequence[RuleKey | ColumnRuleMap | Mapping[RuleKey, RuleArgs]]
)
"""A column rule specification: a key, a key-to-arguments mapping, or a sequence of those."""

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
