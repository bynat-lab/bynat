"""Exercise the server over stdio using the same dependencies as server.py."""

import asyncio
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    server = Path(__file__).with_name("server.py")
    params = StdioServerParameters(
        command="uv", args=["run", "--script", str(server.resolve())]
    )
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert "bynat_profile" in names
        rows = [{"id": "01", "pay": 10}, {"id": "02", "pay": None}]
        result = await client.call_tool("bynat_profile", {"rows": rows})
        assert not result.isError, result.content
        assert result.structuredContent["dataset"]["missing_count"] == 1
        assert result.structuredContent["columns"]["id"]["distinct_count"] == 2
        for invalid in ([], [{}], [{"a": 1}, {"b": 2}], [{"a": [1]}]):
            result = await client.call_tool("bynat_profile", {"rows": invalid})
            assert result.isError, invalid

        result = await client.call_tool("bynat_rename_dots", {"rows": [{"a.b": "001"}]})
        assert result.structuredContent == {"rows": [{"a_b": "001"}]}
        collision = await client.call_tool(
            "bynat_rename_dots", {"rows": [{"a.b": 1, "a_b": 2}]}
        )
        assert collision.isError

        sample = [{"team": "A", "pay": value} for value in (1, 2, None)]
        sample.append({"team": "B", "pay": None})
        args = {"rows": sample, "target": "pay", "group": "team"}
        result = await client.call_tool("bynat_fill_missing", args)
        assert not result.isError, result.content
        assert result.structuredContent["filled_count"] == 1
        assert [r["pay"] for r in result.structuredContent["rows"]] == [1, 2, 1.5, None]
        for target in ("unknown", "team"):
            error = await client.call_tool(
                "bynat_fill_missing", {**args, "target": target}
            )
            assert error.isError

        sample = [{"team": "A", "pay": value} for value in (1, 2, 3, 4, 5, None, 100)]
        result = await client.call_tool("bynat_find_outliers", {**args, "rows": sample})
        assert result.structuredContent == {"positions": [6]}


if __name__ == "__main__":
    asyncio.run(check())
