"""Type stubs for the compiled C++20 nanobind accelerator module."""

import numpy as np
from numpy.typing import NDArray

def numeric_stats(
    values: NDArray[np.float64],
) -> tuple[
    int,
    float,
    float,
    float,
    float,
    bool,
    float,
    float,
    float,
    int,
    int,
    bool,
]:
    """Compute single-pass numeric statistics and quartiles."""
    ...

def grouped_iqr_outliers(
    group_ids: NDArray[np.int64],
    values: NDArray[np.float64],
    unprocessed: NDArray[np.uint8],
    num_groups: int,
    min_samples: int,
) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """Compute per-group IQR outlier masks."""
    ...

def first_literal_matches(
    texts: list[str],
    keywords: list[str],
) -> NDArray[np.int64]:
    """Find highest-priority whole-word ASCII literal match indices."""
    ...

def remove_literal_keywords(
    texts: list[str],
    keyword_groups: list[list[str]],
) -> tuple[list[str], list[int]]:
    """Sequentially remove whole-word ASCII literal keyword groups."""
    ...

def hierarchical_modes(
    group_codes: NDArray[np.int64],
    val_codes: NDArray[np.int64],
    min_samples: int,
    break_by_first: bool,
) -> list[tuple[NDArray[np.int64], NDArray[np.int64]]]:
    """Compute bottom-up hierarchical mode rollups over integer codes."""
    ...

def numeric_range_scan(
    values: NDArray[np.float64],
    missing_mask: NDArray[np.uint8],
    has_min: bool,
    min_val: float,
    min_inclusive: bool,
    has_max: bool,
    max_val: float,
    max_inclusive: bool,
) -> tuple[bool, bool, NDArray[np.int64]]:
    """Scan contiguous float64 values against range bounds."""
    ...
