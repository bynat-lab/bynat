"""Compute per-column statistics used by the profiling report."""

from typing import Any

import numpy as np
import pandas as pd

from .keys import dedupe_key, equality_key
from .native_kernels import native_numeric_stats
from .scalars import clean_scalar

__all__ = [
    "compute_numeric_stats",
    "compute_categorical_stats",
    "compute_categorical_summary",
    "compute_boolean_stats",
    "compute_datetime_stats",
    "compute_other_stats",
    "compute_other_summary",
    "compute_distinct_count",
    "compute_duplicate_rows",
]

def compute_numeric_stats(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> dict[str, Any]:
    """Compute descriptive statistics for a numeric column.

    Calculates central tendency, dispersion, quartiles, zero-value prevalence,
    and 1.5*IQR outlier counts over all non-null numeric values in ``series``.

    Notes:
        - ``std`` requires at least 2 non-null numeric observations; otherwise
          it is ``None``.
        - ``outliers_count`` uses the standard Tukey 1.5*IQR rule
          (``< q25 - 1.5 * iqr`` or ``> q75 + 1.5 * iqr``) and requires at least
          5 non-null numeric values; otherwise it is ``None``.
        - When the column has no valid numeric values, summary statistics default
          to ``None`` while ``zeros_count`` is ``0`` and ``zeros_proportion`` is
          ``0.0``.

    Args:
        series (pd.Series): A Series classified with ``kind == 'numeric'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        dict[str, Any]: Dictionary with keys:
            - ``min`` (int | float | None): Minimum non-null value.
            - ``max`` (int | float | None): Maximum non-null value.
            - ``mean`` (float | None): Arithmetic mean of non-null values.
            - ``std`` (float | None): Sample standard deviation (``ddof=1``).
            - ``median`` (float | None): 50th percentile (median).
            - ``q25`` (float | None): 25th percentile (first quartile).
            - ``q75`` (float | None): 75th percentile (third quartile).
            - ``iqr`` (float | None): Interquartile range (``q75 - q25``).
            - ``zeros_count`` (int): Number of non-null values equal to zero.
            - ``zeros_proportion`` (float): Fraction of non-null values equal to zero.
            - ``outliers_count`` (int | None): Count of values outside 1.5*IQR bounds.
    """
    non_null = series.dropna() if non_null is None else non_null
    empty_stats: dict[str, Any] = {
        "min": None,
        "max": None,
        "mean": None,
        "std": None,
        "median": None,
        "q25": None,
        "q75": None,
        "iqr": None,
        "zeros_count": 0,
        "zeros_proportion": 0.0,
        "outliers_count": None,
    }
    if non_null.empty:
        return empty_stats

    try:
        if pd.api.types.is_numeric_dtype(non_null.dtype) and not pd.api.types.is_bool_dtype(
            non_null.dtype
        ):
            raw_arr = non_null.to_numpy(copy=False)
            is_plain_int = pd.api.types.is_integer_dtype(non_null.dtype) and not isinstance(
                non_null.dtype, pd.api.extensions.ExtensionDtype
            )
            if is_plain_int:
                min_raw = raw_arr.min()
                max_raw = raw_arr.max()
                arr = raw_arr.astype(np.float64, copy=False)
                native_result = native_numeric_stats(arr)
                if native_result is not None:
                    (
                        n_native,
                        _n_min,
                        _n_max,
                        mean_native,
                        std_native,
                        q25_native,
                        median_native,
                        q75_native,
                        zeros_native,
                        outliers_native,
                    ) = native_result
                    if n_native == 0:
                        return empty_stats
                    q25_cleaned = clean_scalar(q25_native)
                    q75_cleaned = clean_scalar(q75_native)
                    iqr_native: float | None = (
                        float(q75_cleaned - q25_cleaned)
                        if q25_cleaned is not None and q75_cleaned is not None
                        else None
                    )
                    return {
                        "min": clean_scalar(min_raw),
                        "max": clean_scalar(max_raw),
                        "mean": clean_scalar(mean_native),
                        "std": clean_scalar(std_native) if std_native is not None else None,
                        "median": clean_scalar(median_native),
                        "q25": q25_cleaned,
                        "q75": q75_cleaned,
                        "iqr": iqr_native,
                        "zeros_count": zeros_native,
                        "zeros_proportion": float(zeros_native / n_native),
                        "outliers_count": outliers_native,
                    }
                zeros_count = int((raw_arr == 0).sum())
            else:
                arr = non_null.to_numpy(dtype=np.float64, copy=False)
                if not pd.api.types.is_integer_dtype(non_null.dtype):
                    native_result = native_numeric_stats(arr)
                    if native_result is not None:
                        (
                            n_native,
                            min_native,
                            max_native,
                            mean_native,
                            std_native,
                            q25_native,
                            median_native,
                            q75_native,
                            zeros_native,
                            outliers_native,
                        ) = native_result
                        if n_native == 0:
                            return empty_stats
                        q25_cleaned = clean_scalar(q25_native)
                        q75_cleaned = clean_scalar(q75_native)
                        iqr_native = (
                            float(q75_cleaned - q25_cleaned)
                            if q25_cleaned is not None and q75_cleaned is not None
                            else None
                        )
                        return {
                            "min": clean_scalar(min_native),
                            "max": clean_scalar(max_native),
                            "mean": clean_scalar(mean_native),
                            "std": clean_scalar(std_native) if std_native is not None else None,
                            "median": clean_scalar(median_native),
                            "q25": q25_cleaned,
                            "q75": q75_cleaned,
                            "iqr": iqr_native,
                            "zeros_count": zeros_native,
                            "zeros_proportion": float(zeros_native / n_native),
                            "outliers_count": outliers_native,
                        }
                if np.isnan(arr).any():
                    arr = arr[~np.isnan(arr)]
                if arr.size == 0:
                    return empty_stats
                if pd.api.types.is_integer_dtype(non_null.dtype):
                    min_raw = non_null.min()
                    max_raw = non_null.max()
                else:
                    min_raw = np.min(arr)
                    max_raw = np.max(arr)
                zeros_count = int((arr == 0).sum())
        else:
            numeric = pd.to_numeric(non_null, errors="coerce").dropna()
            if numeric.empty:
                return empty_stats
            min_raw = numeric.min()
            max_raw = numeric.max()
            zeros_count = int((numeric == 0).sum())
            arr = numeric.to_numpy(dtype=np.float64, copy=False)
    except Exception:
        return empty_stats

    n = int(arr.size)
    if n == 0:
        return empty_stats

    min_val = clean_scalar(min_raw)
    max_val = clean_scalar(max_raw)
    mean_val = clean_scalar(arr.mean())
    std_val = clean_scalar(arr.std(ddof=1)) if n > 1 else None

    try:
        q25_raw, median_raw, q75_raw = np.quantile(arr, [0.25, 0.5, 0.75])
        if not np.isfinite(arr).all():
            median_raw = np.median(arr)
        median_val = clean_scalar(median_raw)
        q25_val = clean_scalar(q25_raw)
        q75_val = clean_scalar(q75_raw)
    except Exception:
        median_val = clean_scalar(np.median(arr))
        q25_val = None
        q75_val = None

    if q25_val is not None and q75_val is not None:
        iqr_val: float | None = float(q75_val - q25_val)
    else:
        iqr_val = None

    zeros_proportion = float(zeros_count / n)

    outliers_count: int | None = None
    if n >= 5 and iqr_val is not None and q25_val is not None and q75_val is not None:
        lower_bound = q25_val - 1.5 * iqr_val
        upper_bound = q75_val + 1.5 * iqr_val
        outliers_count = int(((arr < lower_bound) | (arr > upper_bound)).sum())

    return {
        "min": min_val,
        "max": max_val,
        "mean": mean_val,
        "std": std_val,
        "median": median_val,
        "q25": q25_val,
        "q75": q75_val,
        "iqr": iqr_val,
        "zeros_count": zeros_count,
        "zeros_proportion": zeros_proportion,
        "outliers_count": outliers_count,
    }


def compute_categorical_summary(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> tuple[dict[str, Any], int]:
    """Compute categorical descriptive statistics and distinct count in one pass.

    Args:
        series (pd.Series): A Series classified with ``kind == 'categorical'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        tuple[dict[str, Any], int]: ``(stats, distinct_count)`` where ``stats``
        matches :func:`compute_categorical_stats`.
    """
    non_null = series.dropna() if non_null is None else non_null
    if non_null.empty:
        return (
            {
                "top": None,
                "top_frequency": None,
                "top_proportion": None,
                "min_length": None,
                "max_length": None,
                "mean_length": None,
            },
            0,
        )

    n = len(non_null)
    had_unhashable = False
    try:
        counts = non_null.value_counts()
        top_val = counts.index[0]
        top_freq = int(counts.iloc[0])
    except TypeError:
        had_unhashable = True
        deduped = non_null.map(dedupe_key)
        counts = deduped.value_counts()
        top_repr = counts.index[0]
        top_freq = int(counts.iloc[0])
        first_idx = int(np.flatnonzero((deduped == top_repr).to_numpy())[0])
        top_val = non_null.iloc[first_idx]

    top_prop = float(top_freq / n)
    counts_arr = counts.to_numpy(dtype=np.int64)
    is_categorical_dtype = isinstance(non_null.dtype, pd.CategoricalDtype)
    distinct_count = (
        int((counts_arr > 0).sum()) if is_categorical_dtype else int(len(counts_arr))
    )

    min_len: int | None = None
    max_len: int | None = None
    mean_len: float | None = None
    if not had_unhashable:
        if is_categorical_dtype:
            mask = counts_arr > 0
            observed_values = np.asarray(counts.index, dtype=object)[mask]
            observed_counts = counts_arr[mask]
        else:
            observed_values = counts.index.to_numpy()
            observed_counts = counts_arr

        is_all_str = len(observed_values) > 0 and (
            isinstance(non_null.dtype, pd.StringDtype)
            or pd.api.types.infer_dtype(observed_values, skipna=False) == "string"
        )
        if is_all_str:
            unique_lengths = pd.Index(observed_values).str.len()
            min_len = int(unique_lengths.min())
            max_len = int(unique_lengths.max())
            total_len = int(
                (unique_lengths.to_numpy(dtype=np.int64) * observed_counts).sum()
            )
            mean_len = float(total_len / n)

    return (
        {
            "top": clean_scalar(top_val),
            "top_frequency": top_freq,
            "top_proportion": top_prop,
            "min_length": min_len,
            "max_length": max_len,
            "mean_length": mean_len,
        },
        distinct_count,
    )


def compute_categorical_stats(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> dict[str, Any]:
    """Compute descriptive statistics for a categorical or string column.

    Determines the most frequent value (mode), its frequency and proportion
    among non-null values, and character length statistics when all non-null
    values are strings.

    Notes:
        - If the column contains unhashable objects, values are normalized
          through :func:`_dedupe_key` before counting frequencies.
        - Character length metrics (``min_length``, ``max_length``,
          ``mean_length``) are computed only when every non-null value is a
          ``str``; for non-string categoricals they are ``None``.

    Args:
        series (pd.Series): A Series classified with ``kind == 'categorical'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        dict[str, Any]: Dictionary with keys:
            - ``top`` (Any | None): Most frequent non-null value.
            - ``top_frequency`` (int | None): Occurrence count of ``top``.
            - ``top_proportion`` (float | None): ``top_frequency / count``.
            - ``min_length`` (int | None): Minimum string character length.
            - ``max_length`` (int | None): Maximum string character length.
            - ``mean_length`` (float | None): Mean string character length.
    """
    stats, _ = compute_categorical_summary(series, non_null=non_null)
    return stats


def compute_boolean_stats(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> dict[str, Any]:
    """Compute descriptive statistics for a boolean column.

    Counts the number of ``True`` and ``False`` values and calculates the
    proportion of non-null values that are ``True``.

    Args:
        series (pd.Series): A Series classified with ``kind == 'boolean'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        dict[str, Any]: Dictionary with keys:
            - ``true_count`` (int): Number of non-null ``True`` values.
            - ``false_count`` (int): Number of non-null ``False`` values.
            - ``true_proportion`` (float | None): ``true_count / count``, or
              ``None`` if the column has no non-null values.
    """
    non_null = series.dropna() if non_null is None else non_null
    if non_null.empty:
        return {
            "true_count": 0,
            "false_count": 0,
            "true_proportion": None,
        }

    n = len(non_null)
    true_count = int((non_null == True).sum())  # noqa: E712
    false_count = int((non_null == False).sum())  # noqa: E712
    true_prop = float(true_count / n) if n > 0 else None

    return {
        "true_count": true_count,
        "false_count": false_count,
        "true_proportion": true_prop,
    }


def compute_datetime_stats(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> dict[str, Any]:
    """Compute descriptive statistics for a datetime or date column.

    Identifies the earliest and latest timestamps (formatted as ISO-8601 strings)
    and computes the time span between them in fractional days.

    Args:
        series (pd.Series): A Series classified with ``kind == 'datetime'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        dict[str, Any]: Dictionary with keys:
            - ``min`` (str | None): Earliest timestamp as an ISO-8601 string.
            - ``max`` (str | None): Latest timestamp as an ISO-8601 string.
            - ``range_days`` (float | None): Total span ``(max - min)`` in days,
              or ``None`` if the column contains no valid timestamps.
    """
    non_null = series.dropna() if non_null is None else non_null
    if non_null.empty:
        return {
            "min": None,
            "max": None,
            "range_days": None,
        }

    try:
        dt_series = pd.to_datetime(non_null)
        min_dt = dt_series.min()
        max_dt = dt_series.max()
        if pd.isna(min_dt) or pd.isna(max_dt):
            return {
                "min": None,
                "max": None,
                "range_days": None,
            }
        min_iso = min_dt.isoformat()
        max_iso = max_dt.isoformat()
        range_days = float((max_dt - min_dt).total_seconds() / 86400.0)
        return {
            "min": min_iso,
            "max": max_iso,
            "range_days": range_days,
        }
    except Exception:
        return {
            "min": None,
            "max": None,
            "range_days": None,
        }


def compute_other_summary(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> tuple[dict[str, Any], int]:
    """Compute mixed/untyped column statistics and distinct count in one pass.

    Args:
        series (pd.Series): A Series classified with ``kind == 'other'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        tuple[dict[str, Any], int]: ``(stats, distinct_count)`` where ``stats``
        matches :func:`compute_other_stats`.
    """
    non_null = series.dropna() if non_null is None else non_null
    if non_null.empty:
        return (
            {
                "top": None,
                "top_frequency": None,
                "top_proportion": None,
            },
            0,
        )

    n = len(non_null)
    try:
        counts = non_null.value_counts()
        top_val = counts.index[0]
        top_freq = int(counts.iloc[0])
    except TypeError:
        deduped = non_null.map(dedupe_key)
        counts = deduped.value_counts()
        top_repr = counts.index[0]
        top_freq = int(counts.iloc[0])
        first_idx = int(np.flatnonzero((deduped == top_repr).to_numpy())[0])
        top_val = non_null.iloc[first_idx]

    top_prop = float(top_freq / n)
    distinct_count = int(len(counts))
    return (
        {
            "top": clean_scalar(top_val),
            "top_frequency": top_freq,
            "top_proportion": top_prop,
        },
        distinct_count,
    )


def compute_other_stats(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> dict[str, Any]:
    """Compute descriptive statistics for mixed or untyped columns.

    Finds the most frequent non-null value and its frequency/proportion, using
    :func:`_dedupe_key` as a fallback when elements are unhashable
    (such as ``list``, ``dict``, or ``set`` cells).

    Args:
        series (pd.Series): A Series classified with ``kind == 'other'``.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        dict[str, Any]: Dictionary with keys:
            - ``top`` (Any | None): Most frequent non-null value (cleaned via
              :func:`_clean_scalar`).
            - ``top_frequency`` (int | None): Occurrence count of ``top``.
            - ``top_proportion`` (float | None): ``top_frequency / count``, or
              ``None`` when empty.
    """
    stats, _ = compute_other_summary(series, non_null=non_null)
    return stats


def compute_distinct_count(
    series: pd.Series, *, non_null: pd.Series | None = None
) -> int:
    """Count the number of unique non-null values in a Series.

    Uses ``series.nunique(dropna=True)`` for hashable elements and falls back
    to :func:`_dedupe_key` when the Series contains unhashable objects
    such as lists, dictionaries, sets, or NumPy arrays.

    Args:
        series (pd.Series): The column Series whose distinct values should be counted.
        non_null (pd.Series | None): Optional precomputed non-null slice of
            ``series``. When ``None``, ``series.dropna()`` is computed.

    Returns:
        int: Number of unique non-null values (``0`` if all values are missing).
    """
    non_null = series.dropna() if non_null is None else non_null
    if non_null.empty:
        return 0
    try:
        return int(non_null.nunique(dropna=True))
    except TypeError:
        return int(non_null.map(dedupe_key).nunique(dropna=True))


def _column_needs_key(
    series: pd.Series, *, missing_mask: np.ndarray | None = None
) -> bool:
    """Return whether an object column must be keyed before ``duplicated``.

    A column needs the key when it holds an unhashable cell, a missing value,
    or a tuple/frozenset cell whose nested contents may include missing values.

    Args:
        series (pd.Series): An object-dtype column.
        missing_mask (np.ndarray | None): Optional precomputed top-level missing
            mask, converted to a NumPy boolean array.

    Returns:
        bool: True when the column must be canonicalised.
    """
    if missing_mask is None:
        missing_mask = series.isna().to_numpy(dtype=bool)
    needs_keys, _ = _column_key_requirements(series, missing_mask)
    return needs_keys


def _column_key_requirements(
    series: pd.Series, missing_mask: np.ndarray
) -> tuple[bool, bool]:
    """Return whether to key a column and whether its non-missing cells need keys.

    Args:
        series (pd.Series): An object-dtype column.
        missing_mask (np.ndarray): Precomputed top-level missing mask.

    Returns:
        tuple[bool, bool]: ``(needs_key, needs_value_keys)``.
    """
    values = series.to_numpy(dtype=object, copy=False)
    non_missing_values = values[~missing_mask]
    if non_missing_values.size and isinstance(
        non_missing_values[0], (list, tuple, dict, set, frozenset, np.ndarray)
    ):
        needs_value_keys = True
    else:
        inferred_kind = pd.api.types.infer_dtype(non_missing_values, skipna=False)
        if inferred_kind in {"mixed", "mixed-integer"}:
            try:
                hash(tuple(non_missing_values))
            except TypeError:
                needs_value_keys = True
            else:
                needs_value_keys = any(
                    isinstance(value, (tuple, frozenset))
                    for value in non_missing_values
                )
        else:
            needs_value_keys = False
    return needs_value_keys or bool(missing_mask.any()), needs_value_keys


def _canonicalise_columns(
    df: pd.DataFrame,
    positions: list[int],
    *,
    missing_masks: dict[int, np.ndarray] | None = None,
    value_key_positions: set[int] | None = None,
) -> pd.DataFrame:
    """Return a shallow copy with selected columns keyed by :func:`equality_key`.

    Args:
        df (pd.DataFrame): The DataFrame to copy.
        positions (list[int]): Positional indices of the columns to key.
        missing_masks (dict[int, np.ndarray] | None): Optional precomputed masks
            for top-level missing values.
        value_key_positions (set[int] | None): Positions whose non-missing values
            must also be keyed.

    Returns:
        pd.DataFrame: A new frame whose selected columns hold hashable keys.
    """
    keyed_df = df.copy(deep=False)
    for position in positions:
        series = keyed_df.iloc[:, position]
        missing_mask = (
            series.isna().to_numpy(dtype=bool)
            if missing_masks is None
            else missing_masks[position]
        )
        missing_key = equality_key(pd.NA)
        if value_key_positions is not None and position not in value_key_positions:
            keyed_values = np.where(
                missing_mask,
                missing_key,
                series.to_numpy(dtype=object, copy=False),
            )
        elif not missing_mask.any():
            keyed_values = series.map(equality_key).to_numpy(dtype=object)
        else:
            keyed_values = np.empty(len(series), dtype=object)
            keyed_values[missing_mask] = missing_key
            non_missing_positions = np.flatnonzero(~missing_mask)
            keyed_values[non_missing_positions] = (
                series.iloc[non_missing_positions]
                .map(equality_key)
                .to_numpy(dtype=object)
            )
        keyed_df.isetitem(
            position,
            keyed_values,
        )
    return keyed_df


def compute_duplicate_rows(df: pd.DataFrame) -> int:
    """Count duplicate rows in a DataFrame using ``keep='first'`` semantics.

    The first occurrence of each unique row is treated as canonical and not
    counted; every subsequent identical row is counted as a duplicate.

    Rows are duplicates when their cell values compare equal under Python ``==``.
    Container kinds are distinct except that sets and frozensets share a kind;
    missing values normalize together, including inside containers. Selected
    object columns are keyed using one vectorized missing mask per column.

    Args:
        df (pd.DataFrame): The DataFrame to inspect for duplicate rows.

    Returns:
        int: Total number of duplicate rows (``0`` for empty or zero-column DataFrames).
    """
    if df.empty or len(df.columns) == 0:
        return 0
    object_positions = [
        position
        for position, dtype in enumerate(df.dtypes)
        if pd.api.types.is_object_dtype(dtype)
    ]
    missing_masks = {
        position: df.iloc[:, position].isna().to_numpy(dtype=bool)
        for position in object_positions
    }
    requirements = {
        position: _column_key_requirements(
            df.iloc[:, position], missing_masks[position]
        )
        for position in object_positions
    }
    positions = [position for position, (needs_key, _) in requirements.items() if needs_key]
    value_key_positions = {
        position for position, (_, needs_value_keys) in requirements.items() if needs_value_keys
    }
    if positions:
        return int(
            _canonicalise_columns(
                df,
                positions,
                missing_masks=missing_masks,
                value_key_positions=value_key_positions,
            ).duplicated(keep="first").sum()
        )
    return int(df.duplicated(keep="first").sum())
