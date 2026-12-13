"""Numeric-kind predicates used by the DType rule evaluator."""

import numpy as np
import pandas as pd
from pandas.api.extensions import ExtensionDtype

from .._types import DTypeKind

__all__ = ["is_real_numeric_dtype", "matches_dtype_kind"]


def is_real_numeric_dtype(
    dtype: ExtensionDtype | np.dtype,
) -> bool:
    """Return whether a dtype supports exact numeric range comparisons.

    Args:
        dtype: A pandas or NumPy dtype.

    Returns:
        ``True`` for real integer or floating dtypes, including nullable
        integer/float extensions; ``False`` for boolean, complex, and all other
        dtypes such as text/object and datetime.
    """
    if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
        return False
    return pd.api.types.is_integer_dtype(dtype) or pd.api.types.is_float_dtype(dtype)


def matches_dtype_kind(
    dtype: ExtensionDtype | np.dtype,
    series: pd.Series,
    kind: DTypeKind,
) -> bool:
    """Return whether a column dtype satisfies a ``DType`` kind.

    Args:
        dtype: The column dtype to inspect.
        series: The column values, used for the object/string exception.
        kind: The requested dtype kind.

    Returns:
        ``True`` when the dtype matches the kind. Booleans never count as
        numeric or integer. ``"string"`` accepts pandas string dtype or object
        dtype whose non-missing values are all strings; ``"datetime"`` accepts
        datetime64 (including timezone-aware) dtypes; ``"category"`` accepts
        categorical dtypes.
    """
    if kind == "numeric":
        return not pd.api.types.is_bool_dtype(dtype) and (
            pd.api.types.is_integer_dtype(dtype) or pd.api.types.is_float_dtype(dtype)
        )
    if kind == "integer":
        return pd.api.types.is_integer_dtype(dtype) and not pd.api.types.is_bool_dtype(
            dtype
        )
    if kind == "float":
        return pd.api.types.is_float_dtype(dtype)
    if kind == "bool":
        return pd.api.types.is_bool_dtype(dtype)
    if kind == "string":
        if isinstance(dtype, pd.StringDtype):
            return True
        if pd.api.types.is_object_dtype(dtype):
            return all(isinstance(value, str) for value in series.dropna())
        return False
    if kind == "datetime":
        return pd.api.types.is_datetime64_any_dtype(dtype)
    if kind == "category":
        return isinstance(dtype, pd.CategoricalDtype)
    return False
