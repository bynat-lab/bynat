"""Key grouping helpers for uniqueness validation."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .._types import ColumnLabel
from .positions import missing_value_positions

__all__ = ["UniqueKeyGroups", "unique_key_groups"]


@dataclass(slots=True)
class UniqueKeyGroups:
    """Intermediate key groups shared by evaluation and row lookup."""

    seen: dict[tuple[object, ...], int]
    values: np.ndarray
    duplicates: list[int]
    incompatible: list[int]
    missing_rows: list[bool]


def unique_key_groups(
    df: pd.DataFrame,
    positions: Mapping[ColumnLabel, int] | Sequence[int],
) -> UniqueKeyGroups:
    """Build first-occurrence and duplicate positions for one unique key.

    Args:
        df: The DataFrame to inspect; it is never modified.
        positions: Mapping from key column label to its zero-based column
            position, or a sequence of zero-based column positions in the
            configured key order.

    Returns:
        The first-position lookup, the object-array key values, later duplicate
        positions, incompatible (unhashable) positions, and a per-row flag for
        any missing key component.
    """
    column_positions = (
        list(positions.values())
        if isinstance(positions, Mapping)
        else list(positions)
    )
    missing_rows = [False] * len(df)
    for position in column_positions:
        for row_position in missing_value_positions(df.iloc[:, position]):
            missing_rows[row_position] = True

    values = df.iloc[:, column_positions].to_numpy(dtype=object)
    seen: dict[tuple[object, ...], int] = {}
    duplicates: list[int] = []
    incompatible: list[int] = []
    for row_position, row in enumerate(values):
        if missing_rows[row_position]:
            continue
        key = tuple(row)
        try:
            hash(key)
        except TypeError:
            incompatible.append(row_position)
            continue
        if key in seen:
            duplicates.append(row_position)
        else:
            seen[key] = row_position

    return UniqueKeyGroups(
        seen=seen,
        values=values,
        duplicates=duplicates,
        incompatible=incompatible,
        missing_rows=missing_rows,
    )
