# /// script
# requires-python = ">=3.11"
# dependencies = ["bynat==0.7.0", "mcp>=1.12,<2"]
# ///
"""Local bynat tools for small tables passed directly by an MCP client."""

from typing import Annotated, Any

import pandas as pd
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, FiniteFloat, StrictBool, StrictInt, StrictStr

import bynat

Cell = (
    StrictStr
    | StrictInt
    | Annotated[FiniteFloat, Field(strict=True)]
    | StrictBool
    | None
)
Rows = Annotated[list[dict[str, Cell]], Field(min_length=1, max_length=500)]
server = FastMCP("bynat")
LOCAL = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def _table(rows: Rows) -> pd.DataFrame:
    keys = rows[0].keys()
    if not keys or len(keys) > 50 or any(not key.strip() for key in keys):
        raise ValueError("Supply 1 to 50 nonblank column names.")
    if any(row.keys() != keys for row in rows):
        raise ValueError(
            "Use the same columns in each row. Supply null for missing values."
        )
    return pd.DataFrame(rows)


@server.tool(annotations=LOCAL)
def bynat_profile(rows: Rows) -> dict[str, Any]:
    """Profile 1 to 500 flat JSON records for missing values, types and duplicates."""
    return bynat.profiling.profile(_table(rows)).to_dict()


@server.tool(annotations=LOCAL)
def bynat_rename_dots(rows: Rows) -> dict[str, Any]:
    """Replace dots in column names with underscores. Reject duplicate output names."""
    frame = _table(rows)
    names = frame.bynat.rename_all_DOTS().columns
    if not names.is_unique:
        raise ValueError("Rename conflicting columns before replacing dots.")
    mapping = dict(zip(frame.columns, names, strict=True))
    return {"rows": [{mapping[k]: v for k, v in row.items()} for row in rows]}


if __name__ == "__main__":
    server.run(transport="stdio")
