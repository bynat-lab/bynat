"""Declarative DataFrame validation: rules, results, and the validate entry point.

The package exposes immutable rule configurations, the central ``validate``
function, and the initial structured result types. Rule evaluation is a later
phase; ``validate`` delegates to the private validation core, which currently
validates its arguments and raises :class:`NotImplementedError` instead of
returning an empty passing report.
"""

from .results import CheckResult, ValidationReport, Violation
from .rules import AllowedValues, NotNull, NumericRange, RequiredColumns, Unique
from .validate import validate

__all__ = [
    "validate",
    "RequiredColumns",
    "NotNull",
    "Unique",
    "NumericRange",
    "AllowedValues",
    "Violation",
    "CheckResult",
    "ValidationReport",
]
