"""Optional loader and typed wrappers for native C++20 accelerator kernels."""

import importlib
import logging
import warnings
from pathlib import Path
from types import ModuleType
from typing import Any, Literal

import numpy as np

NativeLoadStatus = Literal["loaded", "unavailable", "failed"]

logger = logging.getLogger(__name__)


def _has_native_binary() -> bool:
    """Return whether a compiled ``_native_ext`` binary sits next to this module.

    Returns:
        ``True`` if a ``_native_ext*.pyd`` or ``_native_ext*.so`` file exists
        in ``bynat/_internal/``, otherwise ``False``.
    """
    package_dir = Path(__file__).resolve().parent
    return any(package_dir.glob("_native_ext*.pyd")) or any(
        package_dir.glob("_native_ext*.so")
    )


def _load_native_ext() -> tuple[ModuleType | None, NativeLoadStatus, str | None]:
    """Import the optional compiled extension and classify its load state.

    Returns:
        A tuple ``(module, status, error)`` where ``status`` is ``"loaded"``
        when the binary imported cleanly, ``"unavailable"`` when no compiled
        binary is installed, and ``"failed"`` when a binary is present or a
        transitive import/shared-library error occurred.
    """
    try:
        return importlib.import_module("bynat._internal._native_ext"), "loaded", None
    except ModuleNotFoundError as exc:
        if exc.name == "bynat._internal._native_ext" and not _has_native_binary():
            return None, "unavailable", None
        message = (
            f"Native extension bynat._internal._native_ext could not be loaded ({exc}); "
            "falling back to pure-Python implementation."
        )
        logger.warning("%s", message)
        warnings.warn(message, RuntimeWarning, stacklevel=2)
        return None, "failed", str(exc)
    except (ImportError, OSError) as exc:
        message = (
            f"Native extension bynat._internal._native_ext could not be loaded ({exc}); "
            "falling back to pure-Python implementation."
        )
        logger.warning("%s", message)
        warnings.warn(message, RuntimeWarning, stacklevel=2)
        return None, "failed", str(exc)


_native_ext: ModuleType | None
NATIVE_LOAD_STATUS: NativeLoadStatus
NATIVE_LOAD_ERROR: str | None
_native_ext, NATIVE_LOAD_STATUS, NATIVE_LOAD_ERROR = _load_native_ext()

NATIVE_AVAILABLE: bool = _native_ext is not None

__all__ = [
    "NATIVE_AVAILABLE",
    "NATIVE_LOAD_ERROR",
    "NATIVE_LOAD_STATUS",
    "NativeLoadStatus",
    "native_first_literal_matches",
    "native_grouped_iqr_outliers",
    "native_hierarchical_modes",
    "native_numeric_range_scan",
    "native_numeric_stats",
    "native_remove_literal_keywords",
]


def native_numeric_stats(
    arr: np.ndarray,
) -> tuple[int, float, float, float, float | None, float, float, float, int, int | None] | None:
    """Compute single-pass numeric statistics with the native kernel.

    Args:
        arr: One-dimensional float64 NumPy array.

    Returns:
        Tuple ``(count, min_val, max_val, mean_val, std_val, q25, median, q75,
        zeros_count, outliers_count)``, or ``None`` when the native extension
        is unavailable.
    """
    ext: Any = _native_ext
    if ext is None:
        return None
    contiguous = np.ascontiguousarray(arr, dtype=np.float64)
    (
        count,
        min_val,
        max_val,
        mean_val,
        std_val,
        has_std,
        q25,
        median,
        q75,
        zeros_count,
        outliers_count,
        has_outliers,
    ) = ext.numeric_stats(contiguous)
    return (
        int(count),
        float(min_val),
        float(max_val),
        float(mean_val),
        float(std_val) if has_std else None,
        float(q25),
        float(median),
        float(q75),
        int(zeros_count),
        int(outliers_count) if has_outliers else None,
    )


def native_grouped_iqr_outliers(
    group_ids: np.ndarray,
    values: np.ndarray,
    unprocessed: np.ndarray,
    num_groups: int,
    min_samples: int,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Compute per-group IQR outlier masks with the native kernel.

    Args:
        group_ids: Dense group identifiers aligned with ``values``.
        values: Float64 target column values with NaN for missing entries.
        unprocessed: Boolean mask of rows eligible to be flagged.
        num_groups: Total number of dense groups.
        min_samples: Minimum non-null observations required per group.

    Returns:
        ``(valid_mask, outlier_mask)`` boolean NumPy arrays, or ``None`` when
        the native extension is unavailable.
    """
    ext: Any = _native_ext
    if ext is None:
        return None
    g_arr = np.ascontiguousarray(group_ids, dtype=np.int64)
    v_arr = np.ascontiguousarray(values, dtype=np.float64)
    u_arr = np.ascontiguousarray(unprocessed, dtype=np.uint8)
    valid, outliers = ext.grouped_iqr_outliers(
        g_arr,
        v_arr,
        u_arr,
        int(num_groups),
        int(min_samples),
    )
    return np.asarray(valid, dtype=bool), np.asarray(outliers, dtype=bool)


def native_first_literal_matches(
    texts: list[str],
    keywords: list[str],
) -> np.ndarray | None:
    """Return highest-priority ASCII literal keyword indices with the native kernel.

    Args:
        texts: Input strings to search.
        keywords: Non-empty ASCII literal keywords ordered by priority.

    Returns:
        One-dimensional ``int64`` array containing match priorities (``-1`` for
        no match, ``-2`` when Python fallback is required), or ``None`` when
        the native extension is unavailable.
    """
    ext: Any = _native_ext
    if ext is None:
        return None
    return np.asarray(ext.first_literal_matches(texts, keywords), dtype=np.int64)


def native_remove_literal_keywords(
    texts: list[str],
    keyword_groups: list[list[str]],
) -> tuple[list[str], list[int]] | None:
    """Sequentially remove whole-word ASCII literal keyword groups natively.

    Args:
        texts: Unique strings to clean.
        keyword_groups: Ordered keyword groups matching extraction targets.

    Returns:
        ``(cleaned_texts, fallback_indices)`` where ``fallback_indices`` lists
        positions requiring Python regex fallback, or ``None`` when the native
        extension is unavailable.
    """
    ext: Any = _native_ext
    if ext is None:
        return None
    cleaned, fallback = ext.remove_literal_keywords(texts, keyword_groups)
    return list(cleaned), [int(index) for index in fallback]


def native_hierarchical_modes(
    group_codes: np.ndarray,
    val_codes: np.ndarray,
    min_samples: int,
    break_by_first: bool,
) -> list[tuple[np.ndarray, np.ndarray]] | None:
    """Compute bottom-up hierarchical mode rollups with the native kernel.

    Args:
        group_codes: Two-dimensional ``int64`` array of shape ``(N, L)`` with
            ``-1`` marking missing group keys.
        val_codes: One-dimensional ``int64`` array of non-null value codes.
        min_samples: Minimum non-null observations required per group.
        break_by_first: When ``True``, break ties by earliest row position;
            otherwise break ties by smallest ``val_code``.

    Returns:
        Ordered list of ``(group_code_matrix, mode_value_codes)`` pairs from
        finest level ``L`` to coarsest level ``1``, or ``None`` when the native
        extension is unavailable.
    """
    ext: Any = _native_ext
    if ext is None:
        return None
    g_arr = np.ascontiguousarray(group_codes, dtype=np.int64)
    v_arr = np.ascontiguousarray(val_codes, dtype=np.int64)
    raw = ext.hierarchical_modes(g_arr, v_arr, int(min_samples), bool(break_by_first))
    return [(np.asarray(g, dtype=np.int64), np.asarray(v, dtype=np.int64)) for g, v in raw]


def native_numeric_range_scan(
    values: np.ndarray,
    missing_mask: np.ndarray,
    min_val: float | None,
    min_inclusive: bool,
    max_val: float | None,
    max_inclusive: bool,
) -> tuple[bool, bool, np.ndarray] | None:
    """Scan contiguous float64 values against numeric range bounds natively.

    Args:
        values: One-dimensional float64 column values.
        missing_mask: Boolean mask of missing entries aligned with ``values``.
        min_val: Lower bound as float, or ``None`` when unbounded below.
        min_inclusive: Whether the lower bound is inclusive.
        max_val: Upper bound as float, or ``None`` when unbounded above.
        max_inclusive: Whether the upper bound is inclusive.

    Returns:
        ``(has_below, has_above, violating_positions)`` or ``None`` when the
        native extension is unavailable.
    """
    ext: Any = _native_ext
    if ext is None:
        return None
    v_arr = np.ascontiguousarray(values, dtype=np.float64)
    m_arr = np.ascontiguousarray(missing_mask, dtype=np.uint8)
    has_below, has_above, positions = ext.numeric_range_scan(
        v_arr,
        m_arr,
        min_val is not None,
        0.0 if min_val is None else float(min_val),
        bool(min_inclusive),
        max_val is not None,
        0.0 if max_val is None else float(max_val),
        bool(max_inclusive),
    )
    return bool(has_below), bool(has_above), np.asarray(positions, dtype=np.intp)
