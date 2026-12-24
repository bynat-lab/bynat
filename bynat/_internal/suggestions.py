"""Column-name suggestions used in missing-column error messages."""

import difflib
from typing import Any

__all__ = ["suggest_closest"]


def suggest_closest(name: Any, columns: Any, cutoff: float = 0.6) -> str:
    """Return a " Did you mean 'x'?" suffix for a close column name, or "".

    This helper is called while building an error message, so it must never
    raise: invalid names, empty or non-string column labels, and unexpected
    container types all return "".
    """
    try:
        if not isinstance(name, str) or not name:
            return ""
        if columns is None or isinstance(columns, str):
            return ""
        candidates = [
            column
            for column in columns
            if isinstance(column, str) and column and column != name
        ]
        if not candidates:
            return ""
        matches = difflib.get_close_matches(name, candidates, n=1, cutoff=cutoff)
        return f" Did you mean '{matches[0]}'?" if matches else ""
    except BaseException:  # an error-message helper must never mask the original error
        return ""
