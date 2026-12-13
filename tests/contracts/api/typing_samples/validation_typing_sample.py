"""Static typing sample for the Phase 2 declarative validation API.

This file is deliberately not named ``test_*`` so pytest never collects it.
It exists so pyright/mypy prove the public rule and result contracts without
executing validation; the helper below is never invoked.
"""

from __future__ import annotations

from numbers import Real
from typing import Literal, assert_type

import numpy as np
import pandas as pd

from bynat import validation
from bynat.cleaning import BaseData
from bynat.pandas_typing import DataFrame
from bynat.validation._schema import compile_schema
from bynat.validation._types import ColumnLabel, ColumnLabelInput, RuleKey, RuleSpec

frame = DataFrame({
    "id": [1, 2],
    "value": [1.5, 2.5],
    "status": ["a", "b"],
})

required = validation.RequiredColumns("id")
assert_type(required, validation.RequiredColumns)
assert_type(required.columns, tuple[ColumnLabel, ...])

not_null = validation.NotNull(["id", "value"])
assert_type(not_null, validation.NotNull)
assert_type(not_null.columns, tuple[ColumnLabel, ...])

unique = validation.Unique("id", missing_policy="fail")
assert_type(unique, validation.Unique)
assert_type(unique.columns, tuple[ColumnLabel, ...])
assert_type(unique.missing_policy, Literal["ignore", "fail"])

numeric = validation.NumericRange("value", minimum=0, maximum=10)
assert_type(numeric, validation.NumericRange)
assert_type(numeric.column, ColumnLabel)
assert_type(numeric.minimum, int | float | Real | None)
assert_type(numeric.maximum, int | float | Real | None)
assert_type(numeric.inclusive_minimum, bool)
assert_type(numeric.inclusive_maximum, bool)
assert_type(numeric.missing_policy, Literal["ignore", "fail"])

allowed = validation.AllowedValues("status", ["a", "b"])
assert_type(allowed, validation.AllowedValues)
assert_type(allowed.column, ColumnLabel)
assert_type(
    allowed.allowed_values,
    tuple[validation._types.AllowedValue, ...],
)
assert_type(allowed.missing_policy, Literal["ignore", "fail"])

matches = validation.Matches("status", r"^[a-z]+$")
assert_type(matches, validation.Matches)
assert_type(matches.pattern, str)
assert_type(matches.full, bool)
assert_type(matches.case, bool)
assert_type(matches.missing_policy, Literal["ignore", "fail"])

dtype_rule = validation.DType("value", "integer")
assert_type(dtype_rule, validation.DType)
assert_type(dtype_rule.kind, validation.rules.DTypeKind)

integer_required = validation.RequiredColumns(0)
assert_type(integer_required, validation.RequiredColumns)
assert_type(integer_required.columns, tuple[ColumnLabel, ...])
integer_numeric = validation.NumericRange(0, minimum=0)
assert_type(integer_numeric.column, ColumnLabel)
numpy_integer_required = validation.RequiredColumns(np.int64(0))
assert_type(numpy_integer_required, validation.RequiredColumns)
assert_type(numpy_integer_required.columns, tuple[ColumnLabel, ...])
numpy_integer_numeric = validation.NumericRange(np.int64(0), minimum=0)
assert_type(numpy_integer_numeric.column, ColumnLabel)


def _positive(series: pd.Series | pd.DataFrame) -> pd.Series:
    if isinstance(series, pd.DataFrame):
        return series.loc[:, "value"] > 0
    return series > 0


def _custom(series: pd.Series | pd.DataFrame) -> pd.Series:
    if isinstance(series, pd.DataFrame):
        series = series.loc[:, "value"]
    return series.astype(str).str.len() > 0


integer_custom = validation.Custom(0, _custom)
assert_type(integer_custom.columns, tuple[ColumnLabel, ...])


custom = validation.Custom("value", _custom)
assert_type(custom, validation.Custom)
assert_type(custom.columns, tuple[ColumnLabel, ...])
assert_type(custom.reason, str)
assert_type(custom.missing_policy, Literal["ignore", "fail"])

Rules = (
    validation.RequiredColumns
    | validation.NotNull
    | validation.Unique
    | validation.NumericRange
    | validation.AllowedValues
    | validation.Matches
    | validation.DType
    | validation.Custom
)
rules: list[Rules] = [
    required,
    not_null,
    unique,
    numeric,
    allowed,
    matches,
    dtype_rule,
    custom,
]


def _typing_contract(frame: pd.DataFrame, rules: list[Rules]) -> None:
    # Never invoked: this keeps validate static-only in the sample.
    report = validation.validate(frame, rules)
    assert_type(report, validation.ValidationReport)
    assert_type(report.passed, bool)
    assert_type(report.checks, tuple[validation.CheckResult, ...])
    assert_type(report.summary(), str)
    assert_type(report.summary(show_passed=True), str)
    assert_type(report.summary(max_rows=3), str)
    assert_type(report.summary(show_hint=False), str)

    legacy_report = validation.validate(
        frame, rules, unique_examples=False, max_examples=2
    )
    assert_type(legacy_report, validation.ValidationReport)

    basedata_report = BaseData(frame).validate(
        [
            validation.RequiredColumns("id"),
            validation.NotNull("value"),
            validation.Unique("id"),
            validation.NumericRange("value", 0, 120),
            validation.AllowedValues("status", ["a", "b"]),
        ],
        unique_examples=False,
        max_examples=2,
    )
    assert_type(basedata_report, validation.ValidationReport)

    check = report.checks[0]
    assert_type(check, validation.CheckResult)
    assert_type(check.rule_index, int)
    assert_type(check.rule_type, str)
    assert_type(check.columns, tuple[ColumnLabel, ...])
    assert_type(check.passed, bool)
    assert_type(check.violations, tuple[validation.Violation, ...])

    violation = check.violations[0]
    assert_type(violation, validation.Violation)
    assert_type(violation.reason, validation.results.ViolationReason)
    assert_type(violation.columns, tuple[ColumnLabel, ...])
    assert_type(violation.row_positions, tuple[int, ...])
    assert_type(violation.detail, str | None)


def _result_constructor_contract() -> None:
    # Never invoked: constructor list acceptance and tuple-only stored fields.
    violation = validation.Violation(
        reason="missing_value",
        columns=["value"],
        row_positions=[0],
    )
    assert_type(violation, validation.Violation)
    assert_type(violation.columns, tuple[ColumnLabel, ...])
    assert_type(violation.row_positions, tuple[int, ...])

    check = validation.CheckResult(0, "NotNull", ["value"], False, [violation])
    assert_type(check, validation.CheckResult)
    assert_type(check.columns, tuple[ColumnLabel, ...])
    assert_type(check.violations, tuple[validation.Violation, ...])

    numpy_violation = validation.Violation("missing_value", [np.int64(0)], [0])
    assert_type(numpy_violation.columns, tuple[ColumnLabel, ...])

    report = validation.ValidationReport([check])
    assert_type(report, validation.ValidationReport)
    assert_type(report.checks, tuple[validation.CheckResult, ...])


def _negative_contract(frame: pd.DataFrame) -> None:
    # Negative: a scalar is not an Iterable[Rule]. The ignore is required so
    # warn_unused_ignores cannot silently accept an invalid validation contract.
    validation.validate(frame, 42)  # type: ignore[call-overload]


def _negative_allowed_values_contract() -> None:
    # Negative: a list-valued mutable candidate is not an AllowedValue, so the
    # collection argument is rejected. The ignore is required so
    # warn_unused_ignores cannot silently accept an invalid allowed-values type.
    mutable_values: list[list[str]] = [["a"]]
    validation.AllowedValues("status", mutable_values)  # type: ignore[arg-type]


def _schema_contract(frame: DataFrame) -> None:
    # Never invoked: keeps the column-first schema and report methods static.
    id_rules: tuple[RuleKey, ...] = ("required", "unique")
    schema: dict[ColumnLabelInput, RuleSpec] = {
        0: "required",
        "id": id_rules,
        "age": {"range": (18, 99)},
        "status": {"allowed": ["active", "paused"]},
        "code": {"matches": r"^[a-z]+$"},
        "value": {"dtype": "integer"},
        "note": {"custom": _custom},
    }
    assert_type(compile_schema(schema), list[validation.rules.Rule])

    suggested = validation.suggest_rules(frame)
    assert_type(suggested, validation.SuggestionSchema)
    report = validation.validate(frame, suggested)
    assert_type(report, validation.ValidationReport)

    report = validation.validate(frame, schema)
    assert_type(report, validation.ValidationReport)
    report = validation.validate(frame, schema, unique_examples=True, max_examples=1)
    assert_type(report, validation.ValidationReport)
    assert_type(report.to_frame(), pd.DataFrame)
    assert_type(report.failed_rows(frame), pd.DataFrame)
    assert_type(
        report.failed_rows(frame, include_originals=True),
        pd.DataFrame,
    )
    assert_type(
        report.failed_rows(frame, include_originals=False),
        pd.DataFrame,
    )
    assert_type(
        report.failed_rows(frame, rule_index=0, reason="not_allowed"),
        pd.DataFrame,
    )
    assert_type(report.raise_if_failed(), validation.ValidationReport)

    accessor_schema = frame.bynat.suggest_rules()
    assert_type(
        validation.validate(frame, accessor_schema), validation.ValidationReport
    )


def _check_series(s: pd.Series) -> pd.Series:
    return s > 0


def _check_df(d: pd.DataFrame) -> pd.Series:
    return d.iloc[:, 0].notna()


def _extended_schema_and_custom_contract(frame: pd.DataFrame) -> None:
    # Never invoked: covers Schema annotations, BaseData facades, and typed Custom callbacks.
    schema: validation.Schema = {
        0: ["required", "unique"],
        "age": ["not_null", {"range": (18, 99)}],
        "upper_bound": {"range": (None, 99)},
        "status": {"allowed": {"active", "paused"}},
    }
    assert_type(validation.validate(frame, schema), validation.ValidationReport)
    assert_type(BaseData(frame).validate(schema), validation.ValidationReport)
    assert_type(
        BaseData(frame).validate([
            validation.Matches("status", r"^[a-z]+$"),
            validation.DType("value", "float"),
            validation.Custom("value", _positive),
        ]),
        validation.ValidationReport,
    )

    base_suggested = BaseData(frame).suggest_rules()
    assert_type(base_suggested, validation.SuggestionSchema)
    assert_type(validation.validate(frame, base_suggested), validation.ValidationReport)
    assert_type(BaseData(frame).validate(base_suggested), validation.ValidationReport)

    series_custom = validation.Custom("value", _check_series)
    df_custom = validation.Custom(["id", "value"], _check_df)
    assert_type(series_custom, validation.Custom)
    assert_type(df_custom, validation.Custom)
