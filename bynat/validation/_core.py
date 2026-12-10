"""Private implementation of the declarative validation entry point.

This module owns the substantive input/rule validation and the temporary
Phase-3 limitation. The public ``bynat.validation.validate`` facade delegates
here and stays a stable public contract.
"""

from collections.abc import Iterable

import pandas as pd

from .results import ValidationReport
from .rules import (
    AllowedValues,
    NotNull,
    NumericRange,
    RequiredColumns,
    Rule,
    Unique,
)

__all__ = ["validate"]

_RULE_TYPES: tuple[type[Rule], ...] = (
    RequiredColumns,
    NotNull,
    Unique,
    NumericRange,
    AllowedValues,
)


def validate(df: pd.DataFrame, rules: Iterable[Rule]) -> ValidationReport:
    """Validate top-level inputs and rule configurations.

    This private implementation is intentionally transitional: it validates
    the DataFrame and rule collection but does not evaluate rules yet. A valid
    call raises :class:`NotImplementedError` so callers cannot mistake the
    skeleton for a passing result.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame or a rule is not one of
            the supported rule objects.
        ValueError: If ``rules`` is empty.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"df must be a pandas.DataFrame, got {type(df).__name__}")
    if isinstance(rules, (str, bytes)):
        raise TypeError("rules must be an iterable of rule objects, not a string")
    if isinstance(rules, _RULE_TYPES):
        raise TypeError("rules must be an iterable of rule objects, not a single rule")

    try:
        rule_tuple = tuple(rules)
    except TypeError as exc:
        raise TypeError("rules must be an iterable of rule objects") from exc

    if not rule_tuple:
        raise ValueError("rules must contain at least one rule")

    for index, rule in enumerate(rule_tuple):
        if not isinstance(rule, _RULE_TYPES):
            raise TypeError(
                f"rules[{index}] must be a rule object, got {type(rule).__name__}"
            )

    raise NotImplementedError(
        "Validation rule evaluation is not implemented yet (Phase 3); "
        f"validated {len(rule_tuple)} rule(s) against {len(df.columns)} column(s)."
    )
