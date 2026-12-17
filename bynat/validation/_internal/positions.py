"""Column-label and series position helpers."""

from collections.abc import Sequence
from typing import Literal

import numpy as np
import pandas as pd

from .._types import ColumnLabel

__all__ = [
    "any_missing_mask",
    "locate_single_column",
    "missing_value_positions",
    "resolve_column_positions",
]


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


def locate_single_column(
    df: pd.DataFrame, column: ColumnLabel
) -> tuple[int | None, Literal["missing_column", "ambiguous_column"] | None]:
    """Return the single position of a column label, or why it cannot be used.

    Args:
        df: The DataFrame whose columns are inspected.
        column: Exact column label to locate.

    Returns:
        The zero-based position of the unique column labeled ``column`` with
        ``None`` as the reason, or ``None`` with ``"missing_column"`` when
        the label does not occur and ``"ambiguous_column"`` when it occurs
        more than once.
    """
    positions = resolve_column_positions(df, column)
    if positions is None:
        return None, "missing_column"
    if len(positions) > 1:
        return None, "ambiguous_column"
    return positions[0], None


def missing_value_positions(series: pd.Series) -> tuple[int, ...]:
    """Return zero-based positions of missing values in a column.

    Args:
        series: A single DataFrame column, selected positionally.

    Returns:
        Zero-based integer positions of every value pandas treats as missing
        (``None``, NaN, ``pd.NA``, or ``NaT``); empty when the column is
        complete or has no rows.
    """
    mask = series.isna().to_numpy(dtype=bool, na_value=True)
    return tuple(mask.nonzero()[0].tolist())


def any_missing_mask(df: pd.DataFrame, column_positions: Sequence[int]) -> np.ndarray:
    """Return a boolean row mask indicating missing values in any listed column.

    Args:
        df: The DataFrame to inspect; it is never modified.
        column_positions: Zero-based column positions to check.

    Returns:
        One-dimensional boolean NumPy array aligned with ``df`` where ``True``
        marks rows with at least one missing value across ``column_positions``.
    """
    missing_mask = np.zeros(len(df), dtype=bool)
    for position in column_positions:
        missing_mask |= df.iloc[:, position].isna().to_numpy(dtype=bool, na_value=True)
    return missing_mask
