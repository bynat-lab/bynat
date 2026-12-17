"""Key grouping helpers for uniqueness validation."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .._types import ColumnLabel

__all__ = ["UniqueKeyGroups", "unique_key_groups", "unique_violation_positions"]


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
    missing_mask = np.zeros(len(df), dtype=bool)
    for position in column_positions:
        missing_mask |= df.iloc[:, position].isna().to_numpy(dtype=bool, na_value=True)
    missing_rows = missing_mask.tolist()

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


def _is_vectorized_hashable_column(series: pd.Series) -> bool:
    """Return whether a column can use vectorized pandas duplicate detection.

    Args:
        series: A single DataFrame column, selected positionally.

    Returns:
        ``True`` when the column has a non-object dtype or contains only
        string/bytes/empty values so ``Series.duplicated`` / ``DataFrame.duplicated``
        matches Python tuple-hashing semantics without unhashable elements.
    """
    return series.dtype != object or pd.api.types.infer_dtype(series, skipna=True) in (
        "string",
        "bytes",
        "empty",
    )


def unique_violation_positions(
    df: pd.DataFrame,
    column_positions: Sequence[int],
) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    """Return missing, incompatible, and duplicate row positions for a key.

    Args:
        df: The DataFrame to inspect; it is never modified.
        column_positions: Zero-based column positions forming the key.

    Returns:
        ``(missing_positions, incompatible_positions, duplicate_positions)``
        in ascending zero-based row order.
    """
    missing_mask = np.zeros(len(df), dtype=bool)
    for pos in column_positions:
        missing_mask |= df.iloc[:, pos].isna().to_numpy(dtype=bool, na_value=True)
    missing_positions = tuple(missing_mask.nonzero()[0].tolist())

    if all(_is_vectorized_hashable_column(df.iloc[:, pos]) for pos in column_positions):
        if len(column_positions) == 1:
            dup_mask = (
                df.iloc[:, column_positions[0]]
                .duplicated(keep="first")
                .to_numpy(dtype=bool, na_value=False)
                & ~missing_mask
            )
        else:
            dup_mask = (
                df.iloc[:, list(column_positions)]
                .duplicated(keep="first")
                .to_numpy(dtype=bool, na_value=False)
                & ~missing_mask
            )
        return missing_positions, (), tuple(dup_mask.nonzero()[0].tolist())

    groups = unique_key_groups(df, column_positions)
    return missing_positions, tuple(groups.incompatible), tuple(groups.duplicates)
