"""Unit tests for the optional bynat local MCP server package."""

from __future__ import annotations

import asyncio
import math
import sys
import types
from typing import Any

import numpy as np
import pandas as pd
import pytest

from bynat._mcp._analytics import (
    bins_rows,
    categorical_distribution_rows,
    kpi_value_rows,
    numerical_aggregation_rows,
    time_series_rows,
)
from bynat._mcp._cleaning import (
    categorize_by_reference_rows,
    drop_by_substring_rows,
    extract_keywords_rows,
    fill_missing_from_rows,
    fill_missing_rows,
    find_outliers_rows,
    hierarchical_stats_rows,
    move_column_rows,
    rename_by_substring_rows,
    rename_dots_rows,
    reorder_columns_rows,
    truncate_text_rows,
)
from bynat._mcp._internal import rows_to_frame, to_json_scalar
from bynat._mcp._pipeline import pipeline_rows
from bynat._mcp._quality import (
    profile_rows,
    suggest_rules_rows,
    validate_rows,
)
from bynat._mcp._types import MAX_COLUMNS, MAX_ROWS, VALIDATION_SCHEMA_GUIDE

pytestmark = pytest.mark.unit


def test_to_json_scalar_normalizes_numpy_and_missing_values() -> None:
    payload = {
        "flag": np.bool_(True),
        "count": np.int64(3),
        "finite": np.float64(1.5),
        "nan": float("nan"),
        "inf": float("inf"),
        "na": pd.NA,
        "ts": pd.Timestamp("2025-01-02T03:04:05"),
        "seq": (np.int32(1), np.float32("nan")),
    }
    converted = to_json_scalar(payload)
    assert converted == {
        "flag": True,
        "count": 3,
        "finite": 1.5,
        "nan": None,
        "inf": None,
        "na": None,
        "ts": "2025-01-02T03:04:05",
        "seq": [1, None],
    }
    assert type(converted["flag"]) is bool
    assert type(converted["count"]) is int


@pytest.mark.parametrize(
    ("rows", "match"),
    [
        ([], "1 to 500"),
        ([{"a": 1}] * (MAX_ROWS + 1), "maximum is 500"),
        (["not-a-dict"], "Row 0 must be a JSON object"),
        ([{}], "1 to 50"),
        ([{f"c{i}": i for i in range(MAX_COLUMNS + 1)}], "1 to 50"),
        ([{" ": 1}], "nonblank"),
        ([{"a": 1}, "bad"], "Row 1 must be a JSON object"),
        (
            [{"a": 1, "b": 2}, {"a": 1, "c": 3}],
            "missing \\['b'\\], unexpected \\['c'\\]",
        ),
        ([{"a": math.nan}], "non-finite"),
        ([{"a": [1, 2]}], "unsupported value type"),
    ],
)
def test_rows_to_frame_rejects_invalid_tables(rows: list, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        rows_to_frame(rows)


def test_profile_rows_preserves_string_ids_and_counts_missing() -> None:
    result = profile_rows([{"id": "01", "pay": 10}, {"id": "02", "pay": None}])
    assert result["dataset"]["missing_count"] == 1
    assert result["columns"]["id"]["distinct_count"] == 2


def test_rename_dots_supports_separator_and_rejects_collisions() -> None:
    rows = [{"a.b": "001", "c": 2}]
    result = rename_dots_rows(rows, separator="__")
    assert result == {"rows": [{"a__b": "001", "c": 2}], "renamed": {"a.b": "a__b"}}

    with pytest.raises(ValueError, match="non-empty"):
        rename_dots_rows(rows, separator="")
    with pytest.raises(ValueError, match="blank"):
        rename_dots_rows([{".": "001"}], separator="   ")
    with pytest.raises(ValueError, match="conflicting"):
        rename_dots_rows([{"a.b": 1, "a_b": 2}])


def test_fill_missing_supports_hierarchy_strategies_and_mode() -> None:
    rows: list[dict[str, Any]] = [
        {"region": "N", "team": "A", "pay": 10},
        {"region": "N", "team": "A", "pay": 20},
        {"region": "N", "team": "A", "pay": None},
        {"region": "N", "team": "B", "pay": None},
        {"region": "S", "team": "C", "pay": 100},
    ]
    res = fill_missing_rows(
        rows, target="pay", group=["region", "team"], strategy="mean"
    )
    assert res["filled_count"] == 2
    assert res["remaining_nulls"] == 0
    assert [r["pay"] for r in res["rows"]] == [10, 20, 15.0, 15.0, 100]

    # Mode imputation on strings
    cat_rows: list[dict[str, Any]] = [
        {"team": "A", "role": "eng"},
        {"team": "A", "role": "eng"},
        {"team": "A", "role": "pm"},
        {"team": "A", "role": None},
        {"team": "B", "role": None},
    ]
    cat_res = fill_missing_rows(
        cat_rows,
        target="role",
        group="team",
        strategy="mode",
        fallback_global=True,
    )
    assert cat_res["filled_count"] == 2
    assert [r["role"] for r in cat_res["rows"]][3:] == ["eng", "eng"]


def test_fill_missing_error_messages_are_actionable() -> None:
    rows: list[dict[str, Any]] = [
        {"team": "A", "pay": 10},
        {"team": "A", "pay": None},
    ]
    with pytest.raises(ValueError, match="Available columns"):
        fill_missing_rows(rows, target="salary", group="team")
    with pytest.raises(ValueError, match="cannot also be used"):
        fill_missing_rows(rows, target="team", group="team")
    with pytest.raises(ValueError, match="Resolve missing labels"):
        fill_missing_rows([{"team": None, "pay": 10}], target="pay", group="team")
    with pytest.raises(ValueError, match="numeric values"):
        fill_missing_rows(
            [{"team": "A", "pay": True}, {"team": "A", "pay": False}],
            target="pay",
            group="team",
        )
    with pytest.raises(ValueError, match="Invalid strategy"):
        fill_missing_rows(rows, target="pay", group="team", strategy="invalid")
    with pytest.raises(ValueError, match="Invalid tie_breaker"):
        fill_missing_rows(rows, target="pay", group="team", tie_breaker="random")
    with pytest.raises(ValueError, match="min_samples"):
        fill_missing_rows(rows, target="pay", group="team", min_samples=0)
    with pytest.raises(ValueError, match="no non-null values"):
        fill_missing_rows(
            [{"team": "A", "role": None}],
            target="role",
            group="team",
            strategy="mode",
        )


def test_find_outliers_flag_mask_and_drop() -> None:
    rows = [{"team": "A", "pay": v} for v in (1, 2, 3, 4, 5, None, 100)]
    flagged = find_outliers_rows(rows, target="pay", group="team")
    assert flagged == {"positions": [6]}

    masked = find_outliers_rows(rows, target="pay", group="team", action="mask")
    assert masked["positions"] == [6]
    assert masked["rows"][6]["pay"] is None
    assert len(masked["rows"]) == 7

    dropped = find_outliers_rows(rows, target="pay", group="team", action="drop")
    assert dropped["positions"] == [6]
    assert len(dropped["rows"]) == 6

    with pytest.raises(ValueError, match="Invalid action"):
        find_outliers_rows(rows, target="pay", group="team", action="clip")


def test_suggest_and_validate_round_trip_and_errors() -> None:
    rows = [{"id": "01", "pay": 10}, {"id": "02", "pay": 20}]
    suggested = suggest_rules_rows(rows)
    schema = suggested["schema"]
    assert "id" in schema and "pay" in schema

    passed = validate_rows(rows, schema)
    assert passed["passed"] is True
    assert len(passed["checks"]) >= 2

    failed = validate_rows(
        [{"id": "01", "pay": 10}, {"id": "01", "pay": 999}],
        {"id": "unique", "pay": {"range": [0, 100]}},
    )
    assert failed["passed"] is False
    assert all(not c["passed"] for c in failed["checks"])

    with pytest.raises(ValueError, match="non-empty"):
        validate_rows(rows, {})
    with pytest.raises(ValueError, match="custom"):
        validate_rows(rows, {"id": "custom"})
    with pytest.raises(ValueError, match="non-negative"):
        suggest_rules_rows(rows, max_allowed_values=-1)


def test_text_and_column_operations() -> None:
    rows = [
        {"user_id": "1", "user_note": "Blue shoes (draft)"},
        {"user_id": "2", "user_note": "Red hat (final)"},
    ]
    renamed = rename_by_substring_rows(rows, "user_", "")
    assert renamed["renamed"] == {"user_id": "id", "user_note": "note"}
    assert renamed["rows"][0]["id"] == "1"

    dropped = drop_by_substring_rows(rows, "user_id")
    assert dropped["dropped"] == ["user_id"]
    assert list(dropped["rows"][0].keys()) == ["user_note"]
    with pytest.raises(ValueError, match="would drop all columns"):
        drop_by_substring_rows(rows, "user_")

    extracted = extract_keywords_rows(
        rows,
        source_cols=["user_note"],
        keywords_by_column={"color": ["blue", "red"]},
    )
    assert extracted["added_columns"] == ["color"]
    assert [r["color"] for r in extracted["rows"]] == ["Blue", "Red"]

    truncated = truncate_text_rows(rows, {"user_note": r"\("}, regex=True)
    assert truncated["rows"][0]["user_note"].strip() == "Blue shoes"


def test_analytics_operations() -> None:
    rows = [
        {"team": "A", "pay": 10, "date": "2025-01-05"},
        {"team": "A", "pay": 20, "date": "2025-01-20"},
        {"team": "B", "pay": 30, "date": "2025-02-10"},
    ]
    dist = categorical_distribution_rows(rows, column="team")
    assert dist["data"][0]["y"] == 2

    agg = numerical_aggregation_rows(
        rows, group_col="team", value_col="pay", agg_func="sum"
    )
    assert {r["x"]: r["y"] for r in agg["data"]} == {"A": 30, "B": 30}

    kpi = kpi_value_rows(rows, column="pay", agg_func="mean")
    assert kpi["data"] == 20.0

    binned = bins_rows(rows, column="pay", bins=2)
    assert "data" in binned

    ts = time_series_rows(
        rows, date_col="date", time_period="M", value_col="pay", agg_func="sum"
    )
    assert len(ts["data"]) == 2

    with pytest.raises(ValueError, match="Unsupported agg_func"):
        kpi_value_rows(rows, column="pay", agg_func="drop_table")
    with pytest.raises(ValueError, match="Available columns"):
        categorical_distribution_rows(rows, column="missing")


def test_reorder_move_stats_and_fill_missing_from() -> None:
    rows = [
        {"a": 1, "b": 2, "c": 3},
        {"a": 4, "b": 5, "c": 6},
    ]
    reordered = reorder_columns_rows(rows, ["c", "a"])
    assert list(reordered["rows"][0].keys()) == ["c", "a", "b"]
    with pytest.raises(ValueError, match="distinct"):
        reorder_columns_rows(rows, ["a", "a"])

    moved = move_column_rows(rows, "c", "a", position="before")
    assert list(moved["rows"][0].keys()) == ["c", "a", "b"]
    with pytest.raises(ValueError, match="Invalid position"):
        move_column_rows(rows, "c", "a", position="middle")

    stat_rows = [
        {"team": "A", "pay": 10},
        {"team": "A", "pay": 20},
        {"team": "B", "pay": 100},
    ]
    stats = hierarchical_stats_rows(stat_rows, target="pay", group="team")
    assert "stats" in stats

    ref_rows = [
        {"team": "A", "pay": 10},
        {"team": "A", "pay": 30},
    ]
    target_rows = [
        {"team": "A", "pay": None},
        {"team": "B", "pay": None},
    ]
    filled = fill_missing_from_rows(
        target_rows,
        reference_rows=ref_rows,
        target="pay",
        group="team",
        fallback_global=False,
    )
    assert filled["filled_count"] == 1
    assert filled["remaining_nulls"] == 1
    assert [r["pay"] for r in filled["rows"]] == [20.0, None]
    with pytest.raises(ValueError, match="fallback_global"):
        fill_missing_from_rows(target_rows, ref_rows, target="pay")


def test_pipeline_rows_chains_steps_and_validates_inputs() -> None:
    rows: list[dict[str, Any]] = [
        {"user.id": "01", "team": "A", "pay": 10},
        {"user.id": "02", "team": "A", "pay": 20},
        {"user.id": "03", "team": "A", "pay": None},
    ]
    result = pipeline_rows(
        rows,
        steps=[
            {"op": "rename_dots"},
            {"op": "fill_missing", "args": {"target": "pay", "group": "team"}},
            {
                "op": "validate",
                "args": {"schema": {"user_id": "unique", "pay": "not_null"}},
            },
        ],
    )
    assert result["rows"][2]["pay"] == 15.0
    assert "user_id" in result["rows"][0]
    assert len(result["steps"]) == 3
    assert result["steps"][1]["result"]["filled_count"] == 1
    assert result["steps"][2]["result"]["passed"] is True
    assert "rows" not in result["steps"][0]["result"]

    with pytest.raises(ValueError, match="unsupported op"):
        pipeline_rows(rows, [{"op": "nonexistent"}])
    with pytest.raises(ValueError, match="maximum is 20"):
        pipeline_rows(rows, [{"op": "profile"}] * 21)
    with pytest.raises(ValueError, match="do not pass 'rows'"):
        pipeline_rows(rows, [{"op": "profile", "args": {"rows": rows}}])


def test_fastmcp_registration_and_metadata() -> None:
    pytest.importorskip("mcp")
    from bynat._mcp.server import build_server

    app = build_server(host="127.0.0.1", port=8765, stateless_http=True)
    assert app.settings.port == 8765
    assert app.settings.stateless_http is True
    tools = asyncio.run(app.list_tools())
    names = {tool.name for tool in tools}
    assert {
        "bynat_profile",
        "bynat_rename_dots",
        "bynat_fill_missing",
        "bynat_find_outliers",
        "bynat_suggest_rules",
        "bynat_validate",
        "bynat_rename_by_substring",
        "bynat_drop_by_substring",
        "bynat_extract_keywords",
        "bynat_truncate_text",
        "bynat_categorize_by_reference",
        "bynat_distribution",
        "bynat_aggregate",
        "bynat_kpi",
        "bynat_bins",
        "bynat_time_series",
        "bynat_reorder_columns",
        "bynat_move_column",
        "bynat_hierarchical_stats",
        "bynat_fill_missing_from",
        "bynat_pipeline",
    } <= names
    assert len(names) == 21
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert tool.annotations.idempotentHint is True
        assert tool.annotations.openWorldHint is False

    tools_by_name = {tool.name: tool for tool in tools}
    fill_schema = tools_by_name["bynat_fill_missing"].outputSchema
    assert fill_schema is not None
    assert {"rows", "filled_count", "remaining_nulls"} <= set(
        fill_schema.get("properties", {})
    )
    validate_schema = tools_by_name["bynat_validate"].outputSchema
    assert validate_schema is not None
    assert {"passed", "summary", "checks"} <= set(validate_schema.get("properties", {}))
    pipeline_schema = tools_by_name["bynat_pipeline"].outputSchema
    assert pipeline_schema is not None
    assert {"rows", "steps"} <= set(pipeline_schema.get("properties", {}))

    resources = asyncio.run(app.list_resources())
    assert any(str(r.uri) == "bynat://validation-schema-guide" for r in resources)
    assert "bynat_validate" in VALIDATION_SCHEMA_GUIDE

    prompts = asyncio.run(app.list_prompts())
    assert {"clean_table", "audit_table"} <= {p.name for p in prompts}


def _install_fake_ahocorasick(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeAutomaton:
        def __init__(self) -> None:
            self._words: list[tuple[str, Any]] = []

        def add_word(self, word: str, value: Any) -> None:
            self._words.append((word, value))

        def make_automaton(self) -> None:
            return None

        def iter(self, text: str) -> list[tuple[int, Any]]:
            matches: list[tuple[int, Any]] = []
            for word, value in self._words:
                start = 0
                while True:
                    pos = text.find(word, start)
                    if pos == -1:
                        break
                    matches.append((pos + len(word) - 1, value))
                    start = pos + 1
            return matches

    fake_mod = types.ModuleType("ahocorasick")
    fake_mod.Automaton = _FakeAutomaton  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ahocorasick", fake_mod)


def test_categorize_by_reference_valid_unmatched_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"title": "Senior Data Analyst", "desc": "SQL"},
        {"title": "Python Developer", "desc": "APIs"},
        {"title": "Office Manager", "desc": "Admin"},
    ]
    reference = {
        "Data": ["data analyst"],
        "Software": ["python developer"],
    }

    # Missing extra raises ImportError while unrelated tools still work.
    monkeypatch.setitem(sys.modules, "ahocorasick", None)
    with pytest.raises(ImportError, match="pyahocorasick"):
        categorize_by_reference_rows(
            rows,
            source_cols=["title", "desc"],
            target_col="field",
            reference=reference,
        )
    assert profile_rows(rows)["dataset"]["row_count"] == 3

    # Validation happens before optional dependency import.
    with pytest.raises(ValueError, match="non-empty object"):
        categorize_by_reference_rows(
            rows, source_cols=["title"], target_col="field", reference={}
        )
    with pytest.raises(ValueError, match="Keywords for category"):
        categorize_by_reference_rows(
            rows, source_cols=["title"], target_col="field", reference={"Data": []}
        )
    with pytest.raises(ValueError, match="Available columns"):
        categorize_by_reference_rows(
            rows, source_cols=["missing"], target_col="field", reference=reference
        )

    _install_fake_ahocorasick(monkeypatch)
    result = categorize_by_reference_rows(
        rows,
        source_cols=["title", "desc"],
        target_col="field",
        reference=reference,
        default_category="Unmatched",
    )
    assert result["target_col"] == "field"
    assert result["categorized_count"] == 2
    assert result["default_count"] == 1
    assert [r["field"] for r in result["rows"]] == ["Data", "Software", "Unmatched"]


def test_fill_missing_and_find_outliers_multiple_targets() -> None:
    rows: list[dict[str, Any]] = [
        {"team": "A", "pay": 10, "bonus": 2},
        {"team": "A", "pay": 20, "bonus": 4},
        {"team": "A", "pay": None, "bonus": 6},
        {"team": "A", "pay": 30, "bonus": None},
    ]
    single = fill_missing_rows(rows, target="pay", group="team", strategy="mean")
    assert single["filled_count"] == 1
    assert single["remaining_nulls"] == 0

    multi = fill_missing_rows(
        rows, target=["pay", "bonus"], group="team", strategy="mean"
    )
    assert multi["filled_count"] == 2
    assert multi["remaining_nulls"] == 0
    assert multi["rows"][2]["pay"] == 20.0
    assert multi["rows"][3]["bonus"] == 4.0

    with pytest.raises(ValueError, match="cannot also be used"):
        fill_missing_rows(rows, target=["pay", "team"], group="team")
    with pytest.raises(ValueError, match="Available columns"):
        fill_missing_rows(rows, target=["pay", "missing"], group="team")
    with pytest.raises(ValueError, match="distinct"):
        fill_missing_rows(rows, target=["pay", "pay"], group="team")

    outlier_rows = [
        {"team": "A", "pay": 1, "bonus": 10},
        {"team": "A", "pay": 2, "bonus": 11},
        {"team": "A", "pay": 3, "bonus": 12},
        {"team": "A", "pay": 4, "bonus": 13},
        {"team": "A", "pay": 5, "bonus": 14},
        {"team": "A", "pay": 100, "bonus": 15},
        {"team": "A", "pay": 3, "bonus": 500},
    ]
    flagged = find_outliers_rows(
        outlier_rows, target=["pay", "bonus"], group="team", action="flag"
    )
    assert flagged == {"positions": [5, 6]}

    masked = find_outliers_rows(
        outlier_rows, target=["pay", "bonus"], group="team", action="mask"
    )
    assert masked["positions"] == [5, 6]
    assert masked["rows"][5]["pay"] is None
    assert masked["rows"][5]["bonus"] == 15
    assert masked["rows"][6]["pay"] == 3
    assert masked["rows"][6]["bonus"] is None

    dropped = find_outliers_rows(
        outlier_rows, target=["pay", "bonus"], group="team", action="drop"
    )
    assert dropped["positions"] == [5, 6]
    assert len(dropped["rows"]) == 5


def test_validate_rows_composite_unique() -> None:
    rows = [
        {"customer_id": "c1", "day": "2025-01-01", "amount": 10},
        {"customer_id": "c1", "day": "2025-01-02", "amount": 20},
        {"customer_id": "c2", "day": "2025-01-01", "amount": 30},
    ]
    # Individual columns repeat, but (customer_id, day) is unique.
    passed = validate_rows(
        rows,
        schema={"amount": {"range": [0, 100]}},
        composite_unique=[["customer_id", "day"]],
    )
    assert passed["passed"] is True
    assert len(passed["checks"]) == 2
    assert passed["checks"][1]["rule_type"] == "Unique"
    assert passed["checks"][1]["columns"] == ["customer_id", "day"]

    # Repeated combination fails.
    dup_rows = [*rows, {"customer_id": "c1", "day": "2025-01-02", "amount": 40}]
    failed = validate_rows(
        dup_rows,
        composite_unique=[
            {"columns": ["customer_id", "day"], "missing_policy": "fail"}
        ],
    )
    assert failed["passed"] is False
    assert failed["checks"][0]["violations"][0]["row_positions"] == [3]

    with pytest.raises(ValueError, match="at least 2 distinct columns"):
        validate_rows(rows, composite_unique=[["customer_id"]])
    with pytest.raises(ValueError, match="missing_policy"):
        validate_rows(
            rows,
            composite_unique=[
                {"columns": ["customer_id", "day"], "missing_policy": "drop"}
            ],
        )


def test_pipeline_chains_analytics_fill_missing_from_and_categorize(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_ahocorasick(monkeypatch)
    rows: list[dict[str, Any]] = [
        {"team": "A", "pay": 10, "date": "2025-01-05", "title": "Data Analyst"},
        {"team": "A", "pay": None, "date": "2025-01-20", "title": "Python Developer"},
        {"team": "B", "pay": 30, "date": "2025-02-10", "title": "Office Clerk"},
    ]
    ref_rows = [
        {"team": "A", "pay": 20},
        {"team": "A", "pay": 40},
    ]
    result = pipeline_rows(
        rows,
        steps=[
            {
                "op": "fill_missing_from",
                "args": {
                    "reference_rows": ref_rows,
                    "target": "pay",
                    "group": "team",
                },
            },
            {
                "op": "categorize_by_reference",
                "args": {
                    "source_cols": ["title"],
                    "target_col": "role",
                    "reference": {"Data": ["data analyst"]},
                },
            },
            {
                "op": "hierarchical_stats",
                "args": {"target": "pay", "group": "team", "strategy": "mean"},
            },
            {"op": "distribution", "args": {"column": "role"}},
            {
                "op": "aggregate",
                "args": {"group_col": "team", "value_col": "pay", "agg_func": "sum"},
            },
            {"op": "kpi", "args": {"column": "pay", "agg_func": "mean"}},
            {"op": "bins", "args": {"column": "pay", "bins": 2}},
            {
                "op": "time_series",
                "args": {
                    "date_col": "date",
                    "time_period": "M",
                    "value_col": "pay",
                    "agg_func": "sum",
                },
            },
        ],
    )
    assert len(result["steps"]) == 8
    filled_rows = result["rows"]
    assert filled_rows[1]["pay"] == 30.0
    assert [r["role"] for r in filled_rows] == ["Data", "Other", "Other"]

    # Compare summary steps against direct calls.
    assert result["steps"][2]["result"] == hierarchical_stats_rows(
        filled_rows, target="pay", group="team", strategy="mean"
    )
    assert result["steps"][3]["result"] == categorical_distribution_rows(
        filled_rows, column="role"
    )
    assert result["steps"][4]["result"] == numerical_aggregation_rows(
        filled_rows, group_col="team", value_col="pay", agg_func="sum"
    )
    assert result["steps"][5]["result"] == kpi_value_rows(
        filled_rows, column="pay", agg_func="mean"
    )
    assert result["steps"][6]["result"] == bins_rows(filled_rows, column="pay", bins=2)
    assert result["steps"][7]["result"] == time_series_rows(
        filled_rows,
        date_col="date",
        time_period="M",
        value_col="pay",
        agg_func="sum",
    )

    # Incompatible next step after dropping a required column fails cleanly.
    with pytest.raises(ValueError, match="Available columns"):
        pipeline_rows(
            [{"team": "A", "pay": 1}, {"team": "A", "pay": 2}],
            steps=[
                {"op": "drop_by_substring", "args": {"substring": "pay"}},
                {"op": "kpi", "args": {"column": "pay", "agg_func": "mean"}},
            ],
        )

    # Empty intermediate rows block subsequent steps.
    from bynat._mcp import _pipeline as mcp_pipeline

    monkeypatch.setitem(
        mcp_pipeline.PIPELINE_OPS, "empty_stub", lambda _rows: {"rows": []}
    )
    with pytest.raises(ValueError, match="left 0 rows"):
        pipeline_rows(
            [{"team": "A", "pay": 1}],
            steps=[{"op": "empty_stub"}, {"op": "profile"}],
        )
