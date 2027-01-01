"""Golden-output capture for the bynat.validation refactor.

Run before and after the refactor and diff the JSON files. This script lives
outside the package and is not committed.
"""

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bynat.validation import (  # noqa: E402
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    suggest_rules,
    validate,
)

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_validation.json")


def _violations(report):
    return [
        {
            "reason": v.reason,
            "columns": list(v.columns),
            "row_positions": list(v.row_positions),
            "detail": v.detail,
            "repr": repr(v),
        }
        for check in report.checks
        for v in check.violations
    ]


def _capture(label, df, rules):
    report = validate(df, rules)
    return {
        "label": label,
        "passed": report.passed,
        "str": str(report),
        "frame": report.to_frame().to_dict("list"),
        "checks": [
            {
                "rule_index": c.rule_index,
                "rule_type": c.rule_type,
                "columns": list(c.columns),
                "passed": c.passed,
            }
            for c in report.checks
        ],
        "violations": _violations(report),
    }


def _capture_error(label, func):
    try:
        result = func()
    except Exception as exc:  # noqa: BLE001 - golden captures every error contract
        return {"label": label, "error": f"{type(exc).__name__}: {exc}"}
    return {"label": label, "result": repr(result)}


def _capture_suggest(label, df, **kwargs):
    try:
        result = suggest_rules(df, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return {"label": label, "error": f"{type(exc).__name__}: {exc}"}
    return {"label": label, "result": result}


def main():
    frames = {}

    frames["clean"] = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "score": [0.5, 1.5, 2.5],
            "active": [True, False, True],
            "name": ["alpha", "beta", "gamma"],
            "when": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01"]),
            "bucket": pd.Categorical(["a", "b", "a"]),
            "meta": [{"x": 1}, [2, 3], None],
        }
    )

    frames["missing_values"] = pd.DataFrame(
        {
            "id": [1, None, 3, None],
            "score": [1.0, None, 99.0, -5.0],
            "status": ["a", None, "c", "a"],
            "code": ["123", "x45", None, "789"],
        }
    )

    frames["duplicates"] = pd.DataFrame(
        {
            "id": [1, 1, 2, 2, 2],
            "pair": ["a", "a", "b", "b", "c"],
            "obj": [[1], [1], [2], [3], [4]],
        }
    )

    frames["mixed"] = pd.DataFrame(
        {
            "a": [1, "2", 3.0, None],
            "b": [True, False, None, True],
            "c": [{"k": 1}, [1], "s", 2],
            "arr": [np.array([1, 2]), np.array([3]), "s", None],
        }
    )

    frames["empty"] = pd.DataFrame(
        {
            "id": pd.Series([], dtype="int64"),
            "value": pd.Series([], dtype="float64"),
            "status": pd.Series([], dtype="object"),
            "when": pd.Series([], dtype="datetime64[ns]"),
            "flag": pd.Series([], dtype="bool"),
            "cat": pd.Series([], dtype="category"),
        }
    )

    frames["all_null"] = pd.DataFrame(
        {
            "id": pd.Series([None, None, None], dtype="object"),
            "value": pd.Series([None, None, None], dtype="float64"),
            "status": pd.Series([None, None, None], dtype="string"),
            "when": pd.Series([None, None, None], dtype="datetime64[ns]"),
        }
    )

    frames["long_values"] = pd.DataFrame(
        {
            "code": ["x" * 100, "y" * 60, "z" * 40, "w" * 39],
            "note": ["n" * 200] * 4,
        }
    )

    frames["nullable"] = pd.DataFrame(
        {
            "i": pd.Series([1, None, 3], dtype="Int64"),
            "f": pd.Series([1.5, None, 3.5], dtype="Float64"),
            "s": pd.Series(["a", None, "c"], dtype="string"),
        }
    )

    frames["datetime"] = pd.DataFrame(
        {
            "when": pd.to_datetime(["2020-01-01", "2021-06-15", None]),
            "ts": pd.to_datetime(
                ["2020-01-01T00:00:00Z", "2021-01-01T00:00:00+02:00", None],
                utc=True,
            ),
        }
    )

    frames["bool_dtype"] = pd.DataFrame({"flag": [True, False, None]})
    frames["complex_dtype"] = pd.DataFrame({"z": [1 + 2j, 3 + 4j, None]})
    frames["object_numbers"] = pd.DataFrame({"v": [1, 2.5, "3", None]})
    frames["category"] = pd.DataFrame({"cat": pd.Categorical(["a", "b", "a", None])})
    frames["datetime_only"] = pd.DataFrame(
        {"when": pd.to_datetime(["2020-01-01", "2020-01-02"])}
    )

    rules_by_frame = {
        "clean": [
            RequiredColumns(["id", "score", "name"]),
            NotNull("id"),
            Unique("id"),
            NumericRange("score", minimum=0, maximum=10),
            AllowedValues("status", ["a", "b", "c"]),
            Matches("code", r"^\d+$"),
            DType("id", "integer"),
            DType("score", "float"),
            DType("active", "bool"),
            DType("name", "string"),
            DType("when", "datetime"),
            DType("bucket", "category"),
            Custom("id", lambda s: s > 0, reason="non_positive_id"),
        ],
        "missing_values": [
            NotNull(["id", "score", "status"]),
            NumericRange("score", minimum=0, maximum=10, missing_policy="fail"),
            AllowedValues("status", ["a", "b"], missing_policy="fail"),
            Matches("code", r"^\d+$", missing_policy="fail"),
            Unique(["id", "status"], missing_policy="fail"),
            Custom("status", lambda s: s != "z", reason="bad_status"),
        ],
        "duplicates": [
            Unique("id"),
            Unique(["id", "pair"]),
            Unique("obj", missing_policy="ignore"),
            AllowedValues("pair", ["a", "b"]),
        ],
        "mixed": [
            DType("a", "integer"),
            DType("b", "bool"),
            DType("c", "string"),
            NumericRange("a", minimum=0, maximum=100),
            AllowedValues("c", ["s", 2], missing_policy="fail"),
            AllowedValues("arr", [(1, 2)], missing_policy="fail"),
            Matches("b", r"True"),
        ],
        "empty": [
            RequiredColumns(["id", "value", "status"]),
            NotNull("id"),
            Unique("id"),
            NumericRange("value", minimum=0, maximum=10),
            AllowedValues("status", ["a"]),
            Matches("when", r"^\d{4}$"),
            DType("id", "integer"),
            DType("value", "float"),
            DType("status", "string"),
            DType("when", "datetime"),
            DType("flag", "bool"),
            DType("cat", "category"),
        ],
        "all_null": [
            NotNull("id"),
            NotNull("value"),
            NotNull("status"),
            NotNull("when"),
            Unique("id", missing_policy="fail"),
            NumericRange("value", minimum=0, maximum=10, missing_policy="fail"),
            AllowedValues("status", ["a"], missing_policy="fail"),
            Matches("when", r"^\d{4}$", missing_policy="fail"),
            DType("id", "integer"),
            DType("value", "float"),
            DType("status", "string"),
            DType("when", "datetime"),
        ],
        "long_values": [
            Matches("code", r"^x"),
            Matches("note", r"^n", full=False),
            AllowedValues("note", ["n" * 200]),
        ],
        "nullable": [
            NotNull("i"),
            NumericRange("i", minimum=0, maximum=5, missing_policy="fail"),
            NumericRange("f", minimum=0, maximum=5, missing_policy="fail"),
            AllowedValues("s", ["a", "c"], missing_policy="fail"),
            DType("i", "integer"),
            DType("f", "float"),
            DType("s", "string"),
        ],
        "datetime": [
            DType("when", "datetime"),
            DType("ts", "datetime"),
            Matches("when", r"^\d{4}-\d{2}-\d{2}$"),
        ],
        "bool_dtype": [DType("flag", "bool"), NumericRange("flag", minimum=0, maximum=1)],
        "complex_dtype": [NumericRange("z", minimum=0, maximum=10), DType("z", "numeric")],
        "object_numbers": [
            DType("v", "numeric"),
            NumericRange("v", minimum=0, maximum=10),
            AllowedValues("v", [1, 2.5, "3"], missing_policy="fail"),
        ],
        "category": [DType("cat", "category"), AllowedValues("cat", ["a", "b"])],
        "datetime_only": [DType("when", "datetime"), NumericRange("when", minimum=0)],
    }

    schema_cases = {
        "schema_shorthand": {
            "id": ["required", "unique"],
            "score": {"range": (0, 10), "not_null": True},
            "status": {"allowed": ["a", "b"], "dtype": "string"},
        },
        "schema_list_mixed": {
            "id": ["required", {"unique": True}, "not_null"],
            "score": [{"range": {"minimum": 0, "maximum": 10}}, {"dtype": "float"}],
        },
        "schema_empty_columns": {},
    }

    results = {}
    for name, df in frames.items():
        results[f"validate:{name}"] = _capture(name, df, rules_by_frame.get(name, []))
        if name in ("clean", "missing_values", "duplicates", "mixed", "long_values", "nullable", "datetime", "bool_dtype", "complex_dtype", "object_numbers", "category", "datetime_only"):
            results[f"suggest:{name}"] = _capture_suggest(name, df)
        if name in ("empty", "all_null"):
            results[f"suggest:{name}"] = _capture_suggest(name, df)

    results["suggest:empty_frame_no_columns"] = _capture_suggest(
        "suggest:empty_frame_no_columns", pd.DataFrame()
    )
    results["suggest:max_allowed_zero"] = _capture_suggest(
        "suggest:max_allowed_zero", frames["clean"], max_allowed_values=0
    )
    results["suggest:max_allowed_negative"] = _capture_error(
        "suggest:max_allowed_negative",
        lambda: suggest_rules(frames["clean"], max_allowed_values=-1),
    )
    results["suggest:not_dataframe"] = _capture_error(
        "suggest:not_dataframe", lambda: suggest_rules([1, 2])
    )
    results["suggest_bool_max"] = _capture_error(
        "suggest_bool_max", lambda: suggest_rules(frames["clean"], max_allowed_values=True)
    )
    results["suggest_duplicate_columns"] = _capture_error(
        "suggest_duplicate_columns",
        lambda: suggest_rules(pd.DataFrame([[1, 2]], columns=["a", "a"])),
    )
    results["suggest_non_string_columns"] = _capture_error(
        "suggest_non_string_columns",
        lambda: suggest_rules(pd.DataFrame([[1, 2]], columns=[1, 2])),
    )
    results["suggest_schema_shorthand"] = _capture(
        "schema_shorthand", frames["clean"], schema_cases["schema_shorthand"]
    )
    results["suggest_schema_list_mixed"] = _capture(
        "schema_list_mixed", frames["clean"], schema_cases["schema_list_mixed"]
    )
    results["schema_empty_columns"] = _capture_error(
        "schema_empty_columns", lambda: validate(frames["clean"], {})
    )
    results["schema_unknown_key"] = _capture_error(
        "schema_unknown_key",
        lambda: validate(frames["clean"], {"id": "nope"}),
    )
    results["schema_composite_unique"] = _capture_error(
        "schema_composite_unique",
        lambda: validate(frames["clean"], {"id": {"unique": ["a", "b"]}}),
    )
    results["schema_invalid_range"] = _capture_error(
        "schema_invalid_range",
        lambda: validate(frames["clean"], {"score": {"range": (10, 0)}}),
    )
    results["schema_invalid_allowed_type"] = _capture_error(
        "schema_invalid_allowed_type",
        lambda: validate(frames["clean"], {"status": {"allowed": "abc"}}),
    )
    results["schema_non_string_column"] = _capture_error(
        "schema_non_string_column",
        lambda: validate(frames["clean"], {1: "required"}),
    )
    results["schema_empty_column"] = _capture_error(
        "schema_empty_column",
        lambda: validate(frames["clean"], {"id": []}),
    )

    results["errors"] = {
        "non_dataframe": _capture_error(
            "non_dataframe", lambda: validate([1, 2], [RequiredColumns("id")])
        ),
        "string_rules": _capture_error(
            "string_rules", lambda: validate(frames["clean"], "required")
        ),
        "single_rule": _capture_error(
            "single_rule", lambda: validate(frames["clean"], RequiredColumns("id"))
        ),
        "empty_rules": _capture_error(
            "empty_rules", lambda: validate(frames["clean"], [])
        ),
        "non_rule_element": _capture_error(
            "non_rule_element",
            lambda: validate(frames["clean"], [RequiredColumns("id"), "bad"]),
        ),
        "non_iterable_rules": _capture_error(
            "non_iterable_rules", lambda: validate(frames["clean"], 42)
        ),
        "missing_column_only": _capture(
            "missing_column_only",
            frames["clean"],
            [RequiredColumns("absent")],
        ),
        "ambiguous_column": _capture(
            "ambiguous_column",
            pd.DataFrame([[1, 2]], columns=["id", "id"]),
            [NotNull("id")],
        ),
        "custom_raises": _capture(
            "custom_raises",
            frames["clean"],
            [Custom("id", lambda s: 1 / 0, reason="boom")],
        ),
        "custom_wrong_length": _capture(
            "custom_wrong_length",
            frames["clean"],
            [Custom("id", lambda s: [True] * 2, reason="short")],
        ),
        "custom_nan_result": _capture(
            "custom_nan_result",
            frames["clean"],
            [Custom("id", lambda s: pd.Series([float("nan")] * len(s)), reason="nan")],
        ),
        "custom_non_array": _capture(
            "custom_non_array",
            frames["clean"],
            [Custom("id", lambda s: "yes", reason="string")],
        ),
        "custom_non_bool": _capture(
            "custom_non_bool",
            frames["clean"],
            [Custom("id", lambda s: s.astype(float) + 0.5, reason="floats")],
        ),
        "custom_reason_failure": _capture(
            "custom_reason_failure",
            frames["clean"],
            [Custom("id", lambda s: s > 1, reason="id_too_small")],
        ),
        "custom_multi_column": _capture(
            "custom_multi_column",
            frames["clean"],
            [Custom(["id", "score"], lambda d: d["id"] > 0, reason="bad_pair")],
        ),
        "custom_multi_column_error": _capture(
            "custom_multi_column_error",
            frames["clean"],
            [Custom(["id", "score"], lambda d: d["id"].iloc[0] / 0, reason="boom")],
        ),
        "allowed_uncomparable": _capture(
            "allowed_uncomparable",
            frames["mixed"],
            [AllowedValues("arr", [(1, 2)], missing_policy="fail")],
        ),
        "allowed_unhashable_key": _capture_error(
            "allowed_unhashable_key",
            lambda: validate(
                frames["clean"], [AllowedValues("meta", [[1], {"x": 1}])]
            ),
        ),
        "matches_non_string": _capture(
            "matches_non_string",
            frames["clean"],
            [Matches("id", r"\d+")],
        ),
        "unique_unhashable": _capture(
            "unique_unhashable",
            frames["clean"],
            [Unique("meta")],
        ),
        "range_inclusive_exclusive": _capture(
            "range_inclusive_exclusive",
            frames["clean"],
            [
                NumericRange("score", minimum=0, maximum=10, inclusive_minimum=False,
                             inclusive_maximum=False),
                NumericRange("score", minimum=0, maximum=10, missing_policy="fail"),
            ],
        ),
        "range_both_sides": _capture(
            "range_both_sides",
            pd.DataFrame({"v": [-1.0, 11.0, 5.0]}),
            [NumericRange("v", minimum=0, maximum=10)],
        ),
        "range_empty": _capture(
            "range_empty",
            pd.DataFrame({"v": pd.Series([], dtype="float64")}),
            [NumericRange("v", minimum=0, maximum=10)],
        ),
        "range_object_dtype": _capture(
            "range_object_dtype",
            pd.DataFrame({"v": ["1", "2", None]}),
            [NumericRange("v", minimum=0, maximum=10, missing_policy="fail")],
        ),
        "dtype_all_kinds_wrong": _capture(
            "dtype_all_kinds_wrong",
            frames["clean"],
            [
                DType("id", "float"),
                DType("score", "integer"),
                DType("active", "string"),
                DType("name", "datetime"),
                DType("when", "category"),
                DType("bucket", "numeric"),
                DType("id", "bool"),
            ],
        ),
        "pattern_full_and_search": _capture(
            "pattern_full_and_search",
            frames["clean"],
            [
                Matches("name", r"^a"),
                Matches("name", r"^a", full=False),
                Matches("name", r"^b", case=False),
            ],
        ),
    }

    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=2, sort_keys=False, default=str)
    print(f"wrote {OUT} with {len(results)} entries")


if __name__ == "__main__":
    main()
