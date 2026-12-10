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

    The function validates the DataFrame and rule collection, then evaluates every
    rule in the order supplied. Each rule produces exactly one
    :class:`~bynat.validation.CheckResult`, and results are collected independently
    so a failing data check does not stop later rules. ``ValidationReport.passed``
    is ``True`` only when every check passed.

    Malformed inputs raise before any evaluation: a non-DataFrame ``df``, a
    non-iterable or string ``rules`` value, a single rule instead of a collection,
    an empty collection, or a non-rule element raises ``TypeError`` or
    ``ValueError``. Data problems are reported instead: missing or ambiguous target
    columns and missing values appear as violations in the report.

    Currently implemented rule families are ``RequiredColumns`` (column presence)
    and ``NotNull`` (no missing values). Evaluation for ``Unique``,
    ``NumericRange``, and ``AllowedValues`` is deferred; a valid call that includes
    any of them raises :class:`NotImplementedError` before evaluation, so mixed rule
    lists never return a partial report.

    The input DataFrame is never modified.

    Args:
        df: The DataFrame to validate.
        rules: A non-empty iterable of rule objects.

    Returns:
        A :class:`~bynat.validation.ValidationReport` with one check per rule.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, ``rules`` is not an
            iterable, a single rule is passed instead of a collection, or an
            element is not a rule object.
        ValueError: If ``rules`` is empty.
        NotImplementedError: If any rule is ``Unique``, ``NumericRange``, or
            ``AllowedValues``, whose evaluation is deferred to a later phase.
    """
    return _validate(df, rules)
