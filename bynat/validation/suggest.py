"""Public entry point for deriving a starter validation schema.

This module owns the stable ``suggest_rules`` contract and delegates
implementation to the private suggestions core.
"""

from typing import Any

import pandas as pd

from ._suggestions import build_suggestion, can_build_allowed_values

__all__ = ["suggest_rules", "can_build_allowed_values"]


def suggest_rules(
    df: pd.DataFrame, *, max_allowed_values: int = 20
) -> dict[str, dict[str, Any]]:
    """Build a readable, copy-pasteable starter schema for a DataFrame.

    Each column maps to a rule mapping in a fixed order: ``required``,
    ``dtype`` (when one applies), ``not_null``, ``unique``, ``range``, and
    ``allowed``. Suggestions reflect the sample they came from and should be
    reviewed before use; observed minima and maxima are starting points, not
    business rules.

    Args:
        df: The DataFrame to suggest a schema for. It is never modified.
        max_allowed_values: Maximum distinct values before ``allowed`` is
            omitted. Defaults to 20.

    Returns:
        A column-first schema mapping suitable for ``validate``. Column order
        follows ``df.columns`` and rule order follows the order above. A column
        name that appears twice raises ``ValueError``, consistent with
        ambiguous columns. An empty frame (no rows) contains only ``required``
        and ``dtype`` per column; a frame with no columns returns ``{}``.
        Object columns holding date, time, timedelta, or container values are
        left out of ``allowed`` because those values clean to strings/lists and
        would not match the originals on a round-trip.

    Raises:
        TypeError: If ``df`` is not a pandas DataFrame, ``max_allowed_values``
            is not an integer, or a column name is not a string.
        ValueError: If ``df`` contains duplicate column names or
            ``max_allowed_values`` is negative.

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"id": [1, 2], "age": [20, 30]})
        >>> suggest_rules(df)["id"]["unique"]
        True
    """
    return build_suggestion(df, max_allowed_values=max_allowed_values)
