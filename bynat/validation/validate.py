"""Public validation facade.

This module owns the stable ``validate`` contract and delegates implementation
to the private validation core.
"""

from collections.abc import Iterable
from typing import overload

import pandas as pd

from . import _core
from ._types import Schema, SuggestionSchema
from .results import ValidationReport
from .rules import Rule

__all__ = ["validate"]


@overload
def validate(
    df: pd.DataFrame,
    rules: Schema,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> ValidationReport: ...


@overload
def validate(
    df: pd.DataFrame,
    rules: SuggestionSchema,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> ValidationReport: ...


@overload
def validate(
    df: pd.DataFrame,
    rules: Iterable[Rule],
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> ValidationReport: ...


def validate(
    df: pd.DataFrame,
    rules: Iterable[Rule] | Schema | SuggestionSchema,
    *,
    unique_examples: bool = True,
    max_examples: int = 3,
) -> ValidationReport:
    """Validate a DataFrame against rules or a column-first schema.

    Every rule is evaluated in the order supplied, and each rule produces exactly
    one :class:`~bynat.validation.CheckResult`; results are collected independently
    so a failing data check does not stop later rules. ``ValidationReport.passed``
    is ``True`` only when every check passes. Data problems such as missing or
    ambiguous target columns, missing values under ``missing_policy="fail"``,
    duplicates, range violations, incompatible numeric dtypes, and disallowed
    values are reported as violations instead of raised. The input DataFrame is
    never modified.

    A column-first schema mapping is also accepted. Its keys are column labels and
    its values are a rule key (``"unique"``), a mapping of rule keys to arguments
    (``{"range": (18, 99)}``), or a list mixing those forms. The schema is
    compiled in schema order, so a schema report equals the report from the
    equivalent explicit rule list. Composite ``Unique`` keys are not expressible
    in the shorthand.

    Args:
        df: The DataFrame to validate.
        rules: A non-empty iterable of rule objects, or a non-empty schema
            mapping.
        unique_examples: Whether to select distinct examples by their original
            repr before applying ``max_examples``. Defaults to True.
        max_examples: Maximum number of examples per violation. Defaults to 3.

    Returns:
        A :class:`~bynat.validation.ValidationReport` with one check per rule.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, if ``rules`` is a string
            or bytes, a single rule object, or otherwise not iterable, or if any
            element is not a rule object. DataFrame column labels or schema
            arguments with unsupported types also raise ``TypeError``.
            ``unique_examples`` must be a bool.
        ValueError: If ``rules`` or a schema column is empty, or a schema rule
            key is unknown or its arguments are invalid, or ``max_examples``
            is not a non-bool integer greater than or equal to 1.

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
    return _core.run_validation(
        df,
        rules,
        unique_examples=unique_examples,
        max_examples=max_examples,
    )
