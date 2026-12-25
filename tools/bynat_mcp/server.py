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


def _grouped(rows: Rows, target: str, group: str) -> pd.DataFrame:
    frame = _table(rows)
    if target == group or target not in frame or group not in frame:
        raise ValueError("Choose distinct existing target and group columns.")
    if not pd.api.types.is_numeric_dtype(frame[target]) or pd.api.types.is_bool_dtype(
        frame[target]
    ):
        raise ValueError(
            "Supply numeric target values with at least one non-null number."
        )
    if frame[group].isna().any():
        raise ValueError("Resolve missing group labels first.")
    return frame


@server.tool(annotations=LOCAL)
def bynat_fill_missing(rows: Rows, target: str, group: str) -> dict[str, Any]:
    """Fill null numeric values with the group median. Leave unsupported groups null."""
    frame = _grouped(rows, target, group)
    filled = frame.bynat.fill_missing(target, hierarchy_cols=[group])
    output = [row.copy() for row in rows]
    changed = frame[target].isna() & filled[target].notna()
    for i in frame.index[changed]:
        output[i][target] = float(filled.at[i, target])
    return {"rows": output, "filled_count": int(changed.sum())}


@server.tool(annotations=LOCAL)
def bynat_find_outliers(rows: Rows, target: str, group: str) -> dict[str, Any]:
    """Return zero-based IQR outlier positions in groups with at least five samples."""
    frame = _grouped(rows, target, group)
    masked = frame.bynat.handle_outliers(target, hierarchy_cols=[group], min_samples=5)
    flagged = frame[target].notna() & masked[target].isna()
    return {"positions": frame.index[flagged].tolist()}


if __name__ == "__main__":
    server.run(transport="stdio")
