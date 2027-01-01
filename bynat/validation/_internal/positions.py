"""Column-label and series position helpers."""

from collections.abc import Sequence
from typing import Literal

import numpy as np
import pandas as pd

from .._types import ColumnLabel

__all__ = [
    "ValidationFrameCache",
    "any_missing_mask",
    "locate_single_column",
    "missing_value_positions",
]


class ValidationFrameCache:
    """Per-validation cache of column positions, missing masks, and inferred dtypes."""

    __slots__ = ("df", "_column_positions", "_missing_masks", "_inferred_dtypes")

    def __init__(self, df: pd.DataFrame) -> None:
        """Bind the cache to a single DataFrame for one validation run.

        Args:
            df: The DataFrame being validated; it is never modified.
        """
        self.df = df
        self._column_positions: dict[tuple[type[object], ColumnLabel], tuple[int, ...]] | None = None
        self._missing_masks: dict[int, np.ndarray] = {}
        self._inferred_dtypes: dict[int, str] = {}

    def locate_single_column(
        self, column: ColumnLabel
    ) -> tuple[int | None, Literal["missing_column", "ambiguous_column"] | None]:
        """Return the single position of a column label using a cached lookup.

        Args:
            column: Exact column label to locate.

        Returns:
            Tuple of ``(position, None)`` when unique, or ``(None, reason)``
            when missing or ambiguous.
        """
        if self._column_positions is None:
            positions_map: dict[tuple[type[object], ColumnLabel], list[int]] = {}
            for index, label in enumerate(self.df.columns):
                key = (type(label), label)
                positions_map.setdefault(key, []).append(index)
            self._column_positions = {
                key: tuple(indices) for key, indices in positions_map.items()
            }
        positions = self._column_positions.get((type(column), column))
        if positions is None:
            return None, "missing_column"
        if len(positions) > 1:
            return None, "ambiguous_column"
        return positions[0], None

    def missing_mask(self, position: int) -> np.ndarray:
        """Return the cached boolean missing-value mask for a column position.

        Args:
            position: Zero-based column position in ``self.df``.

        Returns:
            One-dimensional boolean NumPy array where ``True`` marks missing
            entries.
        """
        cached = self._missing_masks.get(position)
        if cached is not None:
            return cached
        mask = self.df.iloc[:, position].isna().to_numpy(dtype=bool, na_value=True)
        self._missing_masks[position] = mask
        return mask

    def inferred_dtype(self, position: int) -> str:
        """Return the cached ``pandas.api.types.infer_dtype`` result for a column.

        Args:
            position: Zero-based column position in ``self.df``.

        Returns:
            The inferred dtype label computed with ``skipna=True``.
        """
        cached = self._inferred_dtypes.get(position)
        if cached is not None:
            return cached
        inferred = pd.api.types.infer_dtype(self.df.iloc[:, position], skipna=True)
        self._inferred_dtypes[position] = inferred
        return inferred


def _resolve_column_positions(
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
    positions = _resolve_column_positions(df, column)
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


def any_missing_mask(
    df: pd.DataFrame,
    column_positions: Sequence[int],
    *,
    frame_cache: ValidationFrameCache | None = None,
) -> np.ndarray:
    """Return a boolean row mask indicating missing values in any listed column.

    Args:
        df: The DataFrame to inspect; it is never modified.
        column_positions: Zero-based column positions to check.
        frame_cache: Optional per-validation cache for reusing column missing
            masks.

    Returns:
        One-dimensional boolean NumPy array aligned with ``df`` where ``True``
        marks rows with at least one missing value across ``column_positions``.
    """
    missing_mask = np.zeros(len(df), dtype=bool)
    if frame_cache is not None:
        for position in column_positions:
            missing_mask |= frame_cache.missing_mask(position)
        return missing_mask
    for position in column_positions:
        missing_mask |= df.iloc[:, position].isna().to_numpy(dtype=bool, na_value=True)
    return missing_mask
