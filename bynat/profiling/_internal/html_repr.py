"""HTML rendering helpers for profiling report models.

The escaping and table-building logic lives here so ``profiling/report.py``
contains only the public report models and their thin ``_repr_html_`` methods.
No third-party dependency or JavaScript is used.
"""

import html
from typing import Any

__all__ = ["MAX_REPR_COLUMNS", "REPR_STYLE", "escape_value", "html_table"]

MAX_REPR_COLUMNS = 50
REPR_STYLE = "border-collapse:collapse;font-family:sans-serif"


def escape_value(value: Any) -> str:
    """Escape a value for safe inclusion in an HTML cell.

    Returns:
        str: The HTML-escaped string form of ``value``.
    """
    return html.escape(str(value))


def html_table(headers: tuple[str, ...], rows: list[list[Any]]) -> str:
    """Build a small escaped HTML table with inline styling only.

    Returns:
        str: An HTML table with escaped headers and cells.
    """
    head = "".join(f"<th>{escape_value(name)}</th>" for name in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape_value(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return f'<table style="{REPR_STYLE}"><tr>{head}</tr>{body}</table>'
