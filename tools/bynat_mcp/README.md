# Run bynat as a local MCP server

Use this server when your MCP client has a small table of JSON records. It runs over standard input and output. It accepts records directly and has no file or network tools. Only send data you can share with your client and its model. Profiles may include actual values.

## Connect a client

Check out the `dev` branch of this repository and install [uv](https://docs.astral.sh/uv/). In a client that accepts an `mcpServers` configuration, add this entry and replace the path with the absolute path to the script. On Windows, a path such as `D:/projects/bynat/tools/bynat_mcp/server.py` works.

```json
{
  "mcpServers": {
    "bynat": {
      "command": "uv",
      "args": ["run", "--script", "/absolute/path/to/bynat/tools/bynat_mcp/server.py"]
    }
  }
}
```

The first launch downloads bynat 0.7.0 and the MCP SDK into an isolated environment. Restart the client and check that it lists the four tools below. The server works independently of the agent skill.

## Try it

Ask your agent to fill the missing pay using the team median. The arguments for `bynat_fill_missing` look like this.

```json
{
  "rows": [{"team": "A", "pay": 10}, {"team": "A", "pay": 20}, {"team": "A", "pay": null}],
  "target": "pay",
  "group": "team"
}
```

The third row gets 15 and `filled_count` is 1. Each call is independent. Pass the returned rows into the next tool to continue cleaning.

| Tool | Inputs | Result |
| --- | --- | --- |
| `bynat_profile` | `rows` | Dataset summary and per-column statistics |
| `bynat_rename_dots` | `rows` | Rows with dots replaced by underscores in column names. Conflicting names raise an error. |
| `bynat_fill_missing` | `rows`, `target`, `group` | Rows and a count of values filled. Groups without observed values keep their nulls. |
| `bynat_find_outliers` | `rows`, `target`, `group` | Zero-based row positions flagged by the IQR method with a five-sample minimum |

Send 1–500 rows with the same 1–50 nonblank column names. Use strings, numbers, booleans and explicit nulls. Keep identifiers as strings. Grouped operations need a numeric target with at least one observed number and a separate group column with no missing labels. Use the Python library for larger tables so statistics cover the entire dataset.

## Verify the connection

From the repository root, run the client check. It launches the server, lists tools, checks results and verifies error handling.

```bash
uv run --no-project --with "mcp>=1.12,<2" python -I tools/bynat_mcp/check_server.py
```
