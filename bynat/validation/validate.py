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

    Every rule is evaluated in the order supplied, and each rule produces exactly
    one :class:`~bynat.validation.CheckResult`; results are collected independently
    so a failing data check does not stop later rules. ``ValidationReport.passed``
    is ``True`` only when every check passed. Data problems such as missing or
    ambiguous target columns, missing values under ``missing_policy="fail"``,
    duplicates, range violations, incompatible numeric dtypes, and disallowed
    values are reported as violations instead of raised. The input DataFrame is
    never modified.

    Args:
        df: The DataFrame to validate.
        rules: A non-empty iterable of rule objects.

    Returns:
        A :class:`~bynat.validation.ValidationReport` with one check per rule.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, if ``rules`` is a string
            or bytes, a single rule object, or otherwise not iterable, or if any
            element is not a rule object.
        ValueError: If ``rules`` is empty.

    Example:
        >>> import pandas as pd
        >>> from bynat.validation import NotNull, RequiredColumns, validate
        >>> df = pd.DataFrame({"status": ["ok", "bad"]})
        >>> report = validate(df, [RequiredColumns("id"), NotNull("status")])
        >>> report.passed
        False
        >>> report.checks[0].violations[0].reason
        'missing_column'
        >>> report.checks[1].passed
        True
    """
    return _validate(df, rules)
