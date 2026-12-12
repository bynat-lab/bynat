"""Column-label and series position helpers."""

import pandas as pd

from .._types import ColumnLabel


def resolve_column_positions(
    df: pd.DataFrame, column: ColumnLabel
) -> tuple[int, ...] | None:
    """Return positions of an exact column label without choosing among matches.

    Args:
        df: The DataFrame whose columns are inspected.
        column: Exact column label to locate.

    Returns:
        Sorted zero-based positions of every column labeled ``column``, or
        ``None`` when the label does not occur. A label occurring more than
        once returns all positions so callers can classify ambiguity instead
        of selecting one arbitrarily.
    """
    matches = df.columns == column
    positions = tuple(int(position) for position in matches.nonzero()[0])
    return positions or None


def missing_value_positions(series: pd.Series) -> tuple[int, ...]:
    """Return zero-based positions of missing values in a column.

    Args:
        series: A single DataFrame column, selected positionally.

    Returns:
        Zero-based integer positions of every value pandas treats as missing
        (``None``, NaN, ``pd.NA``, or ``NaT``); empty when the column is
        complete or has no rows.
    """
    mask = series.isna().to_numpy()
    return tuple(int(position) for position in mask.nonzero()[0])


__all__ = [
    "missing_value_positions",
    "resolve_column_positions",
]
