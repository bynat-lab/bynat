"""Optional local MCP server exposing bynat tools over stdio.

Install with ``pip install 'bynat[mcp]'`` and launch with ``bynat-mcp``.
"""

from .server import main

__all__ = ["main"]
