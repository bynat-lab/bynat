"""Public validation facade.

This module owns the stable ``validate`` contract and delegates implementation
to the private validation core.
"""

from collections.abc import Iterable

import pandas as pd

from ._core import validate as _validate
from .results import ValidationReport
from .rules import Rule

__all__ = ["validate"]


def validate(df: pd.DataFrame, rules: Iterable[Rule]) -> ValidationReport:
    """Validate a DataFrame against a collection of declarative rules.

    This transitional implementation validates the top-level inputs and each
    rule configuration but does not evaluate rules yet. A valid call raises
    :class:`NotImplementedError` so callers cannot mistake the skeleton for a
    passing result.

    Args:
        df: The DataFrame to validate.
        rules: A non-empty iterable of rule objects.

    Returns:
        A :class:`ValidationReport` once rule evaluation is implemented.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, ``rules`` is not an
            iterable, a single rule is passed instead of a collection, or an
            element is not one of the supported rule objects.
        ValueError: If ``rules`` is empty.
        NotImplementedError: Always, until rule evaluation is implemented.
    """
    return _validate(df, rules)
