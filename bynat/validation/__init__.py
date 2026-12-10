"""Declarative DataFrame validation: rules, results, and the validate entry point.

The package exposes immutable rule configurations, the central ``validate``
function, and the structured result types. ``validate`` validates its inputs,
evaluates every rule in declared order, and returns a
:class:`~bynat.validation.ValidationReport` with one check per rule; data
problems are reported as violations rather than stopping later rules, and the
input DataFrame is never modified. Malformed inputs raise ``TypeError`` or
``ValueError``.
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
