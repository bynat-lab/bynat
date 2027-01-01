"""Exercise the bynat MCP server over stdio against the local checkout."""

import argparse
import asyncio
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED_TOOLS = {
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
}


async def check(use_pypi: bool = False) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    if use_pypi:
        server = Path(__file__).with_name("server.py")
        params = StdioServerParameters(
            command="uv", args=["run", "--script", str(server.resolve())]
        )
    else:
        params = StdioServerParameters(
            command="uv",
            args=[
                "run",
                "--no-project",
                "--with-editable",
                str(repo_root),
                "--with",
                "mcp>=1.12,<2",
                "python",
                "-m",
                "bynat._mcp",
            ],
        )

    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        tools = (await client.list_tools()).tools
        names = {tool.name for tool in tools}
        assert EXPECTED_TOOLS <= names, f"Missing tools: {EXPECTED_TOOLS - names}"
        for tool in tools:
            ann = tool.annotations
            assert ann is not None, tool.name
            assert ann.readOnlyHint is True, tool.name
            assert ann.destructiveHint is False, tool.name
            assert ann.idempotentHint is True, tool.name
            assert ann.openWorldHint is False, tool.name

        # Resources & prompts (Tier 3)
        resources = (await client.list_resources()).resources
        assert any(str(r.uri) == "bynat://validation-schema-guide" for r in resources)
        prompts = {p.name for p in (await client.list_prompts()).prompts}
        assert {"clean_table", "audit_table"} <= prompts

        # Tier 1: profile
        rows = [{"id": "01", "pay": 10}, {"id": "02", "pay": None}]
        result = await client.call_tool("bynat_profile", {"rows": rows})
        assert not result.isError, result.content
        assert result.structuredContent["dataset"]["missing_count"] == 1
        assert result.structuredContent["columns"]["id"]["distinct_count"] == 2
        for invalid in ([], [{}], [{"a": 1}, {"b": 2}], [{"a": [1]}]):
            result = await client.call_tool("bynat_profile", {"rows": invalid})
            assert result.isError, invalid

        # Tier 1: rename_dots
        result = await client.call_tool("bynat_rename_dots", {"rows": [{"a.b": "001"}]})
        assert not result.isError, result.content
        assert result.structuredContent["rows"] == [{"a_b": "001"}]
        assert result.structuredContent["renamed"] == {"a.b": "a_b"}
        collision = await client.call_tool(
            "bynat_rename_dots", {"rows": [{"a.b": 1, "a_b": 2}]}
        )
        assert collision.isError

        # Tier 1: fill_missing (single & hierarchical + mode)
        sample = [{"team": "A", "pay": value} for value in (1, 2, None)]
        sample.append({"team": "B", "pay": None})
        args = {"rows": sample, "target": "pay", "group": "team"}
        result = await client.call_tool("bynat_fill_missing", args)
        assert not result.isError, result.content
        assert result.structuredContent["filled_count"] == 1
        assert result.structuredContent["remaining_nulls"] == 1
        assert [r["pay"] for r in result.structuredContent["rows"]] == [1, 2, 1.5, None]
        for target in ("unknown", "team"):
            error = await client.call_tool(
                "bynat_fill_missing", {**args, "target": target}
            )
            assert error.isError

        # Tier 1: find_outliers (flag + mask + drop)
        sample = [{"team": "A", "pay": value} for value in (1, 2, 3, 4, 5, None, 100)]
        result = await client.call_tool("bynat_find_outliers", {**args, "rows": sample})
        assert not result.isError, result.content
        assert result.structuredContent == {"positions": [6]}
        masked = await client.call_tool(
            "bynat_find_outliers", {**args, "rows": sample, "action": "mask"}
        )
        assert masked.structuredContent["rows"][6]["pay"] is None

        # Tier 1: suggest_rules + validate round-trip
        clean = [{"id": "01", "pay": 10}, {"id": "02", "pay": 20}]
        suggested = await client.call_tool("bynat_suggest_rules", {"rows": clean})
        assert not suggested.isError, suggested.content
        schema = suggested.structuredContent["schema"]
        validated = await client.call_tool(
            "bynat_validate", {"rows": clean, "schema": schema}
        )
        assert not validated.isError, validated.content
        assert validated.structuredContent["passed"] is True

        # Tier 2: text/column + analytics
        renamed = await client.call_tool(
            "bynat_rename_by_substring",
            {
                "rows": [{"user_id": "1", "user_role": "eng"}],
                "old_substring": "user_",
                "new_substring": "",
            },
        )
        assert not renamed.isError, renamed.content
        assert renamed.structuredContent["rows"] == [{"id": "1", "role": "eng"}]

        dist = await client.call_tool(
            "bynat_distribution",
            {
                "rows": [{"team": "A"}, {"team": "A"}, {"team": "B"}],
                "column": "team",
            },
        )
        assert not dist.isError, dist.content
        assert dist.structuredContent["data"][0]["y"] == 2

        # Issue #85: batch pipeline
        pipe = await client.call_tool(
            "bynat_pipeline",
            {
                "rows": [
                    {"user.id": "01", "team": "A", "pay": 10},
                    {"user.id": "02", "team": "A", "pay": 20},
                    {"user.id": "03", "team": "A", "pay": None},
                ],
                "steps": [
                    {"op": "rename_dots"},
                    {"op": "fill_missing", "args": {"target": "pay", "group": "team"}},
                    {
                        "op": "validate",
                        "args": {"schema": {"user_id": "unique", "pay": "not_null"}},
                    },
                ],
            },
        )
        assert not pipe.isError, pipe.content
        assert pipe.structuredContent["rows"][2]["pay"] == 15.0
        assert pipe.structuredContent["steps"][2]["result"]["passed"] is True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pypi",
        action="store_true",
        help="Launch via tools/bynat_mcp/server.py using PyPI instead of local checkout.",
    )
    args = parser.parse_args()
    asyncio.run(check(use_pypi=args.pypi))


if __name__ == "__main__":
    main()
