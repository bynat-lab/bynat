# /// script
# requires-python = ">=3.11"
# dependencies = ["bynat>=0.7.0", "mcp>=1.12,<2"]
# ///
"""Standalone launcher for the local bynat MCP server."""

from bynat._mcp.server import main, server

__all__ = ["main", "server"]

if __name__ == "__main__":
    main()
