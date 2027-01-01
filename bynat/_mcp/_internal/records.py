"""JSON record validation, DataFrame conversion, and scalar sanitization helpers."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from .._types import MAX_COLUMNS, MAX_ROWS

__all__ = ["rows_to_frame", "to_json_scalar"]


def to_json_scalar(value: Any) -> Any:
    """Convert NumPy, pandas, and container values into JSON-safe Python objects.

    Args:
        value: Arbitrary scalar, mapping, sequence, or nested structure.

    Returns:
        A JSON-serializable Python value with ``NaN``/``Inf``/``pd.NA`` mapped
        to ``None``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (float, np.floating)):
        numeric = float(value)
        return None if not math.isfinite(numeric) else numeric
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): to_json_scalar(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_scalar(item) for item in value]
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return value
    if isinstance(missing, (bool, np.bool_)) and missing:
        return None
    return value


def _validate_cell(value: Any, row_index: int, column: str) -> None:
    """Validate that a single cell is a flat JSON scalar.

    Args:
        value: Candidate cell value.
        row_index: Zero-based row position for error reporting.
        column: Column name for error reporting.

    Raises:
        ValueError: If the cell contains a non-finite float or unsupported type.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(
                f"Row {row_index}, column {column!r} has non-finite number {value!r}. "
                "Use null for missing values."
            )
        return
    raise ValueError(
        f"Row {row_index}, column {column!r} has unsupported value type "
        f"{type(value).__name__}. Use strings, finite numbers, booleans, or null."
    )


def rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Validate flat JSON records and convert them into a pandas DataFrame.

    Args:
        rows: Sequence of 1 to 500 record mappings sharing the same 1 to 50
            nonblank column names.

    Returns:
        A ``pandas.DataFrame`` constructed from the validated records.

    Raises:
        ValueError: If row count, column count, column names, key consistency,
            or cell value types violate the MCP table contract.
    """
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Supply 1 to {MAX_ROWS} JSON record objects.")
    if len(rows) > MAX_ROWS:
        raise ValueError(
            f"Received {len(rows)} rows; maximum is {MAX_ROWS}. "
            "Use the Python bynat library for larger tables."
        )
    if not isinstance(rows[0], dict):
        raise ValueError("Row 0 must be a JSON object mapping column names to values.")

    keys = rows[0].keys()
    if not keys or len(keys) > MAX_COLUMNS:
        raise ValueError(f"Supply 1 to {MAX_COLUMNS} nonblank column names.")
    for key in keys:
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"Column names must be nonblank strings; got {key!r}.")

    expected_cols = list(keys)
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                f"Row {idx} must be a JSON object mapping column names to values."
            )
        if row.keys() != keys:
            missing = [col for col in expected_cols if col not in row]
            extra = [col for col in row if col not in keys]
            details: list[str] = []
            if missing:
                details.append(f"missing {missing}")
            if extra:
                details.append(f"unexpected {extra}")
            raise ValueError(
                f"Row {idx} has different columns ({', '.join(details)}). "
                "Use the same columns in every row and supply null for missing values."
            )
        for col, value in row.items():
            _validate_cell(value, idx, col)

    return pd.DataFrame(rows)
