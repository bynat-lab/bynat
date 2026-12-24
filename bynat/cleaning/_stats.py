"""Hierarchical outlier handling, imputation, and statistics helpers."""

import logging
import warnings
from collections.abc import Callable, Iterable
from typing import Any, Literal, TypedDict, cast, get_args, overload

import numpy as np
import pandas as pd

from bynat._internal import native_hierarchical_modes
from bynat._internal.suggestions import suggest_closest

from ._internal import (
    HIERARCHICAL_STATS_COLUMNS,
    FrameT,
    convert_default_output,
    convert_output,
    hierarchical_outlier_masks,
    left_merge_aligned,
    normalize_hierarchy,
    validate_output_type,
)

__all__ = [
    "FillStrategy",
    "HierarchicalStatsDict",
    "ModeTieBreaker",
    "drop_outliers",
    "fill_missing",
    "fill_missing_from",
    "get_hierarchical_stats",
    "handle_outliers",
]

FillStrategy = Literal['median', 'mean', 'mode', 'mod']
_FILL_STRATEGIES: frozenset[str] = frozenset(get_args(FillStrategy))

ModeTieBreaker = Literal['sorted', 'first']
_MODE_TIE_BREAKERS: frozenset[str] = frozenset(get_args(ModeTieBreaker))

logger = logging.getLogger(__name__)


def _validate_tie_breaker(tie_breaker: object) -> ModeTieBreaker:
    """Validate the mode tie-breaking strategy.

    Args:
        tie_breaker: Candidate tie-breaking strategy value.

    Returns:
        ModeTieBreaker: The validated strategy (``'sorted'`` or ``'first'``).

    Raises:
        TypeError: If ``tie_breaker`` is not a string.
        ValueError: If ``tie_breaker`` is not ``'sorted'`` or ``'first'``.
    """
    if not isinstance(tie_breaker, str):
        raise TypeError(
            f"tie_breaker must be a string ('sorted' or 'first'), got {type(tie_breaker).__name__}."
        )
    if tie_breaker not in _MODE_TIE_BREAKERS:
        raise ValueError(
            f"Invalid tie_breaker {tie_breaker!r}. Use 'sorted' or 'first'."
        )
    return cast(ModeTieBreaker, tie_breaker)


def _take_codes_with_na(
    index: pd.Index,
    codes: np.ndarray,
    target_dtype: Any,
) -> pd.Series:
    """Take values from ``index`` by integer codes, mapping ``-1`` to NA across pandas versions.

    Args:
        index: Unique values indexed by non-negative integer codes.
        codes: Integer code array where ``-1`` denotes a missing value.
        target_dtype: Desired dtype of the resulting Series.

    Returns:
        pd.Series: Series populated from ``index`` with ``-1`` mapped to NA.
    """
    if codes.size == 0 or not bool((codes < 0).any()):
        return pd.Series(index.take(codes), dtype=target_dtype)
    dtype = index.dtype
    if (
        pd.api.types.is_datetime64_any_dtype(dtype)
        or pd.api.types.is_timedelta64_dtype(dtype)
        or isinstance(dtype, pd.PeriodDtype)
    ):
        fill_value: Any = pd.NaT
    elif isinstance(dtype, pd.api.extensions.ExtensionDtype) and not isinstance(
        dtype, pd.CategoricalDtype
    ):
        fill_value = pd.NA
    else:
        fill_value = np.nan
        if pd.api.types.is_integer_dtype(dtype):
            index = index.astype(np.float64)
    return pd.Series(
        index.take(codes, allow_fill=True, fill_value=fill_value),
        dtype=target_dtype if not (fill_value is np.nan and pd.api.types.is_integer_dtype(target_dtype)) else np.float64,
    )


def _iter_hierarchical_modes(
    source_df: pd.DataFrame,
    valid_group: list[Any],
    value_col: Any,
    tie_breaker: ModeTieBreaker,
    *,
    min_samples: int = 1,
) -> Iterable[tuple[list[Any], pd.DataFrame]]:
    """Yield `(group_cols, modes_df)` from finest to coarsest using bottom-up rollups.

    Computes level-L counts once from ``source_df``, then rolls up the compact
    count table to each coarser level and selects each group's winning mode via
    ``idxmax()`` instead of re-scanning raw rows and sorting every value.

    Args:
        source_df: DataFrame containing the grouping and target columns.
        valid_group: Ordered grouping columns from coarsest to finest.
        value_col: Target column name for mode computation.
        tie_breaker: ``'sorted'`` for pandas-compatible sorted mode output or
            ``'first'`` for first-occurrence order in ``source_df``.
        min_samples: Minimum number of non-null observations required for a
            group to emit a mode. Defaults to 1.

    Yields:
        tuple[list[Any], pd.DataFrame]: Current hierarchy column list and the
        winning mode frame with columns ``[*current_group, value_col]``.
    """
    if not valid_group:
        return

    grouping_columns = valid_group + [value_col]
    non_null = source_df.loc[source_df[value_col].notna(), grouping_columns]
    if non_null.empty:
        current_group = valid_group.copy()
        while current_group:
            yield current_group.copy(), pd.DataFrame(columns=current_group + [value_col])
            current_group.pop()
        return

    try:
        group_uniques: list[pd.Index] = []
        group_cols_codes: list[np.ndarray] = []
        for col in valid_group:
            codes, uniques = pd.factorize(non_null[col], sort=True, use_na_sentinel=True)
            group_cols_codes.append(np.asarray(codes, dtype=np.int64))
            group_uniques.append(pd.Index(uniques))
        val_codes, val_uniques = pd.factorize(
            non_null[value_col],
            sort=(tie_breaker == 'sorted'),
            use_na_sentinel=True,
        )
        val_uniques_idx = pd.Index(val_uniques)
        group_code_matrix = np.column_stack(group_cols_codes)
        native_levels = native_hierarchical_modes(
            group_code_matrix,
            np.asarray(val_codes, dtype=np.int64),
            min_samples,
            tie_breaker == 'first',
        )
    except TypeError:
        native_levels = None

    if native_levels is not None:
        total_levels = len(valid_group)
        for level_offset, (out_g_codes, out_v_codes) in enumerate(native_levels):
            level_len = total_levels - level_offset
            level_cols = valid_group[:level_len]
            if out_v_codes.size == 0:
                yield level_cols.copy(), pd.DataFrame(columns=level_cols + [value_col])
                continue
            data: dict[Any, Any] = {}
            for col_idx, col in enumerate(level_cols):
                data[col] = _take_codes_with_na(
                    group_uniques[col_idx],
                    out_g_codes[:, col_idx],
                    non_null[col].dtype,
                )
            data[value_col] = _take_codes_with_na(
                val_uniques_idx,
                out_v_codes,
                non_null[value_col].dtype,
            )
            yield level_cols.copy(), pd.DataFrame(data)
        return

    count_col = '_mode_count'
    while count_col in grouping_columns:
        count_col += '_'

    pos_col = '_mode_pos'
    while pos_col in grouping_columns or pos_col == count_col:
        pos_col += '_'

    if tie_breaker == 'sorted':
        level_counts = (
            non_null.groupby(
                grouping_columns,
                dropna=False,
                sort=True,
                observed=True,
            )
            .size()
            .reset_index(name=count_col)
        )
    else:
        positioned = non_null.copy(deep=False)
        positioned[pos_col] = np.arange(len(positioned), dtype=np.int64)
        level_counts = (
            positioned.groupby(
                grouping_columns,
                dropna=False,
                sort=False,
                observed=True,
            )[pos_col]
            .agg(['size', 'min'])
            .reset_index()
            .rename(columns={'size': count_col, 'min': pos_col})
        )

    current_group = valid_group.copy()
    while current_group:
        if len(current_group) < len(valid_group):
            if tie_breaker == 'sorted':
                level_counts = (
                    level_counts.groupby(
                        current_group + [value_col],
                        dropna=False,
                        sort=True,
                        observed=True,
                    )[count_col]
                    .sum()
                    .reset_index()
                )
            else:
                level_counts = (
                    level_counts.groupby(
                        current_group + [value_col],
                        dropna=False,
                        sort=False,
                        observed=True,
                    )
                    .agg({count_col: 'sum', pos_col: 'min'})
                    .reset_index()
                )

        if level_counts.empty:
            yield current_group.copy(), pd.DataFrame(columns=current_group + [value_col])
            current_group.pop()
            continue

        eligible = level_counts
        if min_samples > 1:
            group_totals = eligible.groupby(
                current_group, dropna=False, observed=True
            )[count_col].transform('sum')
            eligible = eligible[group_totals >= min_samples]

        if eligible.empty:
            yield current_group.copy(), pd.DataFrame(columns=current_group + [value_col])
            current_group.pop()
            continue

        if tie_breaker == 'first':
            eligible = eligible.sort_values(pos_col, ascending=True, kind='mergesort')

        idx = eligible.groupby(
            current_group, dropna=False, sort=True, observed=True
        )[count_col].idxmax()
        yield current_group.copy(), eligible.loc[idx, current_group + [value_col]]
        current_group.pop()


def _grouped_modes(
    source_df: pd.DataFrame,
    group_cols: list[Any],
    value_col: Any,
    tie_breaker: ModeTieBreaker,
    *,
    min_samples: int = 1,
) -> pd.DataFrame:
    """Compute one mode value per group with configurable tie-breaking.

    Args:
        source_df: DataFrame containing the grouping and target columns.
        group_cols: Grouping column names defining each peer group.
        value_col: Target column name for mode computation.
        tie_breaker: ``'sorted'`` for pandas-compatible sorted mode output or
            ``'first'`` for first-occurrence order in ``source_df``.
        min_samples: Minimum number of non-null observations required for a
            group to emit a mode. Defaults to 1.

    Returns:
        pd.DataFrame: DataFrame with columns ``[*group_cols, value_col]``
        containing one winning mode per eligible group.
    """
    grouping_columns = group_cols + [value_col]
    non_null = source_df.loc[source_df[value_col].notna(), grouping_columns]
    if non_null.empty:
        return pd.DataFrame(columns=grouping_columns)

    count_col = '_mode_count'
    while count_col in grouping_columns:
        count_col += '_'

    counts = (
        non_null.groupby(
            grouping_columns,
            dropna=False,
            sort=(tie_breaker == 'sorted'),
            observed=True,
        )
        .size()
        .reset_index(name=count_col)
    )
    if counts.empty:
        return pd.DataFrame(columns=grouping_columns)

    counts = counts.sort_values(
        group_cols + [count_col],
        ascending=[True] * len(group_cols) + [False],
        kind='mergesort',
    )
    if min_samples > 1:
        group_totals = counts.groupby(
            group_cols, dropna=False, observed=True
        )[count_col].transform('sum')
        counts = counts[group_totals >= min_samples]
        if counts.empty:
            return pd.DataFrame(columns=grouping_columns)

    return counts.drop_duplicates(subset=group_cols)[grouping_columns]


def _global_mode(
    source_df: pd.DataFrame,
    value_col: Any,
    tie_breaker: ModeTieBreaker,
) -> tuple[bool, Any]:
    """Compute the column-wide mode with configurable tie-breaking.

    Args:
        source_df: DataFrame containing the target column.
        value_col: Target column name for mode computation.
        tie_breaker: ``'sorted'`` for pandas-compatible sorted mode output or
            ``'first'`` for first-occurrence order in ``source_df``.

    Returns:
        tuple[bool, Any]: ``(True, mode_value)`` when at least one non-null
        value exists, otherwise ``(False, None)``.
    """
    non_null = source_df.loc[source_df[value_col].notna(), [value_col]]
    if non_null.empty:
        return False, None

    count_col = '_mode_count'
    while count_col == value_col:
        count_col += '_'

    counts = (
        non_null.groupby(
            [value_col],
            dropna=False,
            sort=(tie_breaker == 'sorted'),
            observed=True,
        )
        .size()
        .reset_index(name=count_col)
    )
    counts = counts.sort_values([count_col], ascending=[False], kind='mergesort')
    return True, counts.iloc[0][value_col]


class HierarchicalStatsDict(TypedDict):
    """Column-oriented dict form of the hierarchical statistics frame."""

    hierarchy_level: list[int]
    hierarchy_columns: list[tuple[str, ...]]
    group_key: list[tuple[Any, ...]]
    target_column: list[str]
    strategy: list[str]
    statistic: list[Any]


@overload
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: Literal[False] = False
) -> FrameT: ...
@overload
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: Literal[True]
) -> tuple[FrameT, pd.DataFrame]: ...
@overload
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: bool = False
) -> FrameT | tuple[FrameT, pd.DataFrame]: ...
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: bool = False
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    """Replace outlier values with missing values using hierarchical IQR rules.

    Notes:
        - The hierarchy is relaxed from most to least specific. Outliers
            blanked at one level are excluded from later quartiles.
        - Missing targets warn once with closest-column suggestions; valid
            targets continue. If none remain, a `ValueError` is raised.
        - `min_samples` must be an integer >= 1; booleans and strings are
            rejected. Hierarchy columns must exist and cannot overlap targets.
        - Empty hierarchy raises unless `fallback_global=True`. Global fallback
            evaluates leftover rows last using values remaining after
            hierarchy-level outliers are blanked. Returned statistics cover
            hierarchy levels only, not the global fallback.
        - The standalone function never modifies `df`.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Numeric columns to evaluate. Missing names warn with
            suggestions and are skipped when valid targets remain.
        hierarchy_cols (list): Ordered grouping columns. A string is treated
            as a one-item list.
        min_samples (int): Minimum non-null observations required for a group.
            Must be an integer >= 1; booleans are rejected. Defaults to 5.
        fallback_global (bool): If True, test leftover rows against each
            target's global 1.5 IQR as the final level. Defaults to False.
        get_hierarchical_stats (bool): If True, also return statistics for the
            original data's hierarchy levels. Defaults to False.

    Returns:
        A new cleaned dataframe, or `(cleaned_dataframe, statistics)` when
        `get_hierarchical_stats=True`; the input is not modified.

    Raises:
        ValueError: If `min_samples` is invalid, a hierarchy column is missing,
            no target column exists, targets overlap the hierarchy, or the
            hierarchy is empty while `fallback_global=False`.
    """
    if not isinstance(min_samples, int) or isinstance(min_samples, bool) or min_samples < 1:
        raise ValueError("min_samples must be an integer greater than or equal to 1.")
    norm_hierarchy = normalize_hierarchy(hierarchy_cols)
    missing_hierarchy = [col for col in norm_hierarchy if col not in df.columns]
    if missing_hierarchy:
        details = "; ".join(
            f"{col!r}{suggest_closest(col, df.columns)}" for col in missing_hierarchy
        )
        raise ValueError(f"Hierarchy columns do not exist in dataframe: {details}")
    missing_targets = [col for col in target_cols if col not in df.columns]
    valid_targets = [col for col in target_cols if col in df.columns]
    if missing_targets:
        details = "; ".join(
            f"{col!r}{suggest_closest(col, df.columns)}" for col in missing_targets
        )
        warnings.warn(f"Missing target columns: {details}.", UserWarning, stacklevel=2)
    if not valid_targets:
        names = ", ".join(repr(col) for col in missing_targets) or "(none supplied)"
        raise ValueError(f"No valid target columns remain; missing targets: {names}.")
    if not norm_hierarchy and not fallback_global:
        raise ValueError(
            "No hierarchy columns provided; set fallback_global=True to use the global IQR."
        )
    overlapping = sorted(set(valid_targets) & set(norm_hierarchy), key=str)
    if overlapping:
        raise ValueError(f"target columns cannot overlap hierarchy columns: {overlapping}")

    hierarchical_stats = (
        _compute_hierarchical_stats(df, *valid_targets, hierarchy_cols=norm_hierarchy)
        if get_hierarchical_stats
        else None
    )
    result = df.copy()
    masks = hierarchical_outlier_masks(
        result, valid_targets, norm_hierarchy, min_samples, fallback_global
    )
    for target_col, outliers in masks:
        if outliers.any():
            result.loc[outliers, target_col] = np.nan

    if get_hierarchical_stats:
        return result, cast(pd.DataFrame, hierarchical_stats)
    return result


@overload
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: Literal[False] = False
) -> FrameT: ...
@overload
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: Literal[True]
) -> tuple[FrameT, pd.DataFrame]: ...
@overload
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: bool = False
) -> FrameT | tuple[FrameT, pd.DataFrame]: ...
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    fallback_global: bool = False,
    get_hierarchical_stats: bool = False
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    """Remove rows that contain outlier values based on hierarchical IQR rules.

    Notes:
        - The hierarchy is relaxed from most to least specific; rows flagged
            at any level are accumulated into one positional drop mask.
        - Missing targets warn once with closest-column suggestions; valid
            targets continue. If none remain, a `ValueError` is raised.
        - `min_samples` must be an integer >= 1; booleans and strings are
            rejected. Hierarchy columns must exist and cannot overlap targets.
        - Empty hierarchy raises unless `fallback_global=True`. Global
            fallback evaluates leftover rows last against each target's global
            1.5 IQR. Returned statistics cover hierarchy levels only, not the
            global fallback.
        - The standalone function never modifies `df`.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Numeric columns to inspect. Missing names warn with
            suggestions and are skipped when valid targets remain.
        hierarchy_cols (list): Ordered grouping columns. A string is treated
            as a one-item list.
        min_samples (int): Minimum non-null observations required for a group.
            Must be an integer >= 1; booleans are rejected. Defaults to 5.
        fallback_global (bool): If True, test leftover rows against each
            target's global 1.5 IQR as the final level. Defaults to False.
        get_hierarchical_stats (bool): If True, also return statistics for the
            original data's hierarchy levels. Defaults to False.

    Returns:
        A new filtered dataframe, or `(filtered_dataframe, statistics)` when
        `get_hierarchical_stats=True`; the input is not modified.

    Raises:
        ValueError: If `min_samples` is invalid, a hierarchy column is missing,
            no target column exists, targets overlap the hierarchy, or the
            hierarchy is empty while `fallback_global=False`.
    """
    if not isinstance(min_samples, int) or isinstance(min_samples, bool) or min_samples < 1:
        raise ValueError("min_samples must be an integer greater than or equal to 1.")
    norm_hierarchy = normalize_hierarchy(hierarchy_cols)
    missing_hierarchy = [col for col in norm_hierarchy if col not in df.columns]
    if missing_hierarchy:
        details = "; ".join(
            f"{col!r}{suggest_closest(col, df.columns)}" for col in missing_hierarchy
        )
        raise ValueError(f"Hierarchy columns do not exist in dataframe: {details}")
    missing_targets = [col for col in target_cols if col not in df.columns]
    valid_targets = [col for col in target_cols if col in df.columns]
    if missing_targets:
        details = "; ".join(
            f"{col!r}{suggest_closest(col, df.columns)}" for col in missing_targets
        )
        warnings.warn(f"Missing target columns: {details}.", UserWarning, stacklevel=2)
    if not valid_targets:
        names = ", ".join(repr(col) for col in missing_targets) or "(none supplied)"
        raise ValueError(f"No valid target columns remain; missing targets: {names}.")
    if not norm_hierarchy and not fallback_global:
        raise ValueError(
            "No hierarchy columns provided; set fallback_global=True to use the global IQR."
        )
    overlapping = sorted(set(valid_targets) & set(norm_hierarchy), key=str)
    if overlapping:
        raise ValueError(f"target columns cannot overlap hierarchy columns: {overlapping}")
    hierarchical_stats = (
        _compute_hierarchical_stats(df, *valid_targets, hierarchy_cols=norm_hierarchy)
        if get_hierarchical_stats
        else None
    )
    result = df.copy()
    drop_mask = np.zeros(len(result), dtype = bool)
    masks = hierarchical_outlier_masks(
        result, valid_targets, norm_hierarchy, min_samples, fallback_global
    )
    for _, outliers in masks:
        drop_mask |= outliers
    if drop_mask.any():
        result = result.iloc[np.flatnonzero(~drop_mask)]

    if get_hierarchical_stats:
        return result, cast(pd.DataFrame, hierarchical_stats)
    return result


@overload
def fill_missing(
    df: FrameT,
    *target_cols: Any,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: Literal[False] = False
) -> FrameT: ...
@overload
def fill_missing(
    df: FrameT,
    *target_cols: Any,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: Literal[True]
) -> tuple[FrameT, pd.DataFrame]: ...
@overload
def fill_missing(
    df: FrameT,
    *target_cols: Any,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: bool = False
) -> FrameT | tuple[FrameT, pd.DataFrame]: ...
def fill_missing(
    df: FrameT,
    *target_cols: Any,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: bool = False
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    """Impute missing values by progressively relaxing a grouping hierarchy.

    Notes:
        - Supported strategies are `median`, `mean`, and `mode`. The method
            attempts imputation using the full hierarchy first, then removes the
            last grouping column one level at a time until no grouping columns
            remain or the column is fully imputed. The `mod` alias is
            normalized to `mode`.
        - For `mode` (and `mod`), `tie_breaker='sorted'` (default) selects the
            first value according to pandas' sorted mode output, while
            `tie_breaker='first'` selects the tied mode that appears earliest
            in the original data.
        - Unfilled values remain `NaN` by default unless `fallback_global=True`
            is set, in which case any remaining `NaN` values after exhausting the
            hierarchy are filled using the column-wide statistic.
        - A single string `hierarchy_cols` is treated as a one-item list.
            Every column listed in `hierarchy_cols` must exist in `df`.
        - At least one imputation source must be configured: either specify
            one or more columns in `hierarchy_cols` or set `fallback_global=True`.
        - Missing target columns warn once with closest-column suggestions; valid
            targets continue. At least one target column must exist in `df`.
        - The standalone function never modifies `df`. Statistics always come from `df`
            itself, so this method does not prevent leakage from a test set.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Columns whose missing values should be filled. Missing
            names warn with suggestions and are skipped when valid targets remain.
        strategy (str): Aggregation strategy to use. Supported values are
            `median`, `mean`, `mode`, and `mod`. The value is lowercased before
            validation. Defaults to `median`.
        hierarchy_cols (list | str, optional): Grouping columns that define
            the imputation hierarchy. A single string is treated as a
            one-item list. Defaults to None, which only imputes when
            `fallback_global=True`.
        min_samples (int): Minimum number of non-null observations required
            for a group to supply an imputation statistic. Groups with fewer
            observations fall through to coarser hierarchy levels. Defaults
            to 1.
        fallback_global (bool): If True, fill remaining missing values using
            the column-wide statistic after the hierarchy is exhausted, or
            perform column-wide imputation when `hierarchy_cols=None`.
            Defaults to False.
        tie_breaker (str): Tie-breaking strategy for `mode` (and `mod`). Use
            `'sorted'` (default) to match pandas' sorted mode output, or
            `'first'` to select the earliest occurring tied value in the
            original data.
        get_hierarchical_stats (bool): If True, also return the existing
            hierarchical statistics computed from the original data before
            imputation. The requested `strategy` is used. Defaults to
            False.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new imputed dataframe, or `(imputed_dataframe, statistics)` when
        `get_hierarchical_stats=True`; the input is not modified.

    Raises:
        TypeError: If `tie_breaker` is not a string, or if a target column has
            a non-numeric dtype with non-null values when `strategy` is
            `median` or `mean`.
        ValueError: If `strategy` is not one of the supported values, if
            `tie_breaker` is not `'sorted'` or `'first'`, if `min_samples`
            is not an integer greater than or equal to 1 (booleans are
            rejected), if any column in `hierarchy_cols` does not exist in
            `df`, if neither `hierarchy_cols` nor `fallback_global=True` is
            configured, if no valid target column exists, or if target and
            hierarchy columns overlap.

    Example:
    ```
        df.fill_missing(
            "salary_min",
            "salary_max",
            strategy="median",
            hierarchy_cols=["country", "title", "company_name"]
        )
    ```

    """
    if not isinstance(min_samples, int) or isinstance(min_samples, bool) or min_samples < 1:
        raise ValueError("min_samples must be an integer greater than or equal to 1.")

    tie_breaker = _validate_tie_breaker(tie_breaker)

    strategy = cast(FillStrategy, str(strategy).lower())
    if strategy not in _FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy '{strategy}'. Use 'median', 'mean', or 'mode'."
        )
    if strategy == 'mod':
        strategy = 'mode'

    norm_hierarchy = normalize_hierarchy(hierarchy_cols)
    for h_col in norm_hierarchy:
        if h_col not in df.columns:
            raise ValueError(
                f"Hierarchy column '{h_col}' does not exist in dataframe."
                + suggest_closest(h_col, df.columns)
            )

    if not norm_hierarchy and not fallback_global:
        raise ValueError(
            "No imputation source configured: specify at least one column in "
            "'hierarchy_cols' or set 'fallback_global=True'."
        )

    missing_targets = [col for col in target_cols if col not in df.columns]
    valid_targets = [col for col in target_cols if col in df.columns]
    if missing_targets:
        details = "; ".join(
            f"{col!r}{suggest_closest(col, df.columns)}" for col in missing_targets
        )
        warnings.warn(f"Missing target columns: {details}.", UserWarning, stacklevel=2)
    if not valid_targets:
        names = ", ".join(repr(col) for col in missing_targets) or "(none supplied)"
        raise ValueError(f"No valid target columns remain; missing targets: {names}.")

    result = df.copy()
    overlapping = sorted(set(valid_targets) & set(norm_hierarchy), key=str)
    if overlapping:
        raise ValueError(f"target columns cannot overlap hierarchy columns: {overlapping}")

    hierarchical_stats = (
        _compute_hierarchical_stats(
            df,
            *valid_targets,
            strategy=strategy,
            hierarchy_cols=norm_hierarchy,
            tie_breaker=tie_breaker,
        )
        if get_hierarchical_stats
        else None
    )

    for col in valid_targets:
        if not result[col].isna().any():
            continue

        if strategy in ['median', 'mean']:
            current_group = norm_hierarchy.copy()
            while len(current_group) > 0 and result[col].isna().any():
                missing_mask = result[col].isna()
                grouped = df.groupby(current_group, dropna=False, observed=True)[col]
                group_ids = grouped.ngroup().to_numpy()
                stats_tbl = grouped.agg(['count', strategy])
                valid_vals = (
                    stats_tbl[strategy]
                    .where(stats_tbl['count'] >= min_samples, np.nan)
                    .to_numpy()
                )
                missing_pos = np.flatnonzero(missing_mask.to_numpy())
                result.loc[missing_mask, col] = valid_vals[group_ids[missing_pos]]
                current_group.pop()
        else:
            for current_group, modes_df in _iter_hierarchical_modes(
                df, norm_hierarchy, col, tie_breaker, min_samples=min_samples
            ):
                missing_mask = result[col].isna()
                if not missing_mask.any():
                    break
                if modes_df.empty:
                    continue

                mode_col = '_mode_val'
                while mode_col in current_group:
                    mode_col += '_'

                modes_df = modes_df.rename(columns={col: mode_col})
                temp_df = left_merge_aligned(
                    result.loc[missing_mask],
                    modes_df[current_group + [mode_col]],
                    current_group,
                )
                result.loc[missing_mask, col] = temp_df[mode_col]

        if fallback_global and result[col].isna().any():
            if strategy in ['median', 'mean']:
                global_val = df[col].median() if strategy == 'median' else df[col].mean()
                if pd.notna(global_val):
                    result[col] = result[col].fillna(global_val)
            else:
                has_mode, global_val = _global_mode(df, col, tie_breaker)
                if has_mode:
                    result[col] = result[col].fillna(global_val)

    if get_hierarchical_stats:
        return result, cast(pd.DataFrame, hierarchical_stats)
    return result


@overload
def fill_missing_from(
    df: FrameT,
    dataset: Any,
    *target_cols: Any,
    match_cols: dict[str, str] | None = None,
    targets: Any = None,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: Literal[False] = False
) -> FrameT: ...
@overload
def fill_missing_from(
    df: FrameT,
    dataset: Any,
    *target_cols: Any,
    match_cols: dict[str, str] | None = None,
    targets: Any = None,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: Literal[True]
) -> tuple[FrameT, pd.DataFrame]: ...
@overload
def fill_missing_from(
    df: FrameT,
    dataset: Any,
    *target_cols: Any,
    match_cols: dict[str, str] | None = None,
    targets: Any = None,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: bool = False
) -> FrameT | tuple[FrameT, pd.DataFrame]: ...
def fill_missing_from(
    df: FrameT,
    dataset: Any,
    *target_cols: Any,
    match_cols: dict[str, str] | None = None,
    targets: Any = None,
    strategy: FillStrategy = 'median',
    hierarchy_cols: list | str | None = None,
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: ModeTieBreaker = 'sorted',
    get_hierarchical_stats: bool = False,
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    """Impute missing values using statistics calculated from a reference dataset.

    Statistics are computed exclusively from `dataset` to avoid statistical
    leakage from `df`, making this suitable for train/test workflows. The
    reference dataset is never modified, and the target DataFrame's index,
    row order, and un-imputed values are preserved.

    Notes:
        - Supported strategies are `median`, `mean`, and `mode` (with alias `mod`).
            When `hierarchy_cols` are specified, imputation evaluates the most
            specific grouping level first, then progressively drops grouping columns
            until the column is fully imputed or the hierarchy is exhausted.
        - For `mode` (and `mod`), `tie_breaker='sorted'` (default) selects the
            first value according to pandas' sorted mode output, while
            `tie_breaker='first'` selects the tied mode that appears earliest
            in `dataset`.
        - Groups in `dataset` with fewer than `min_samples` non-null observations
            do not supply an imputation statistic, falling through to coarser levels.
            If a group exists in `df` but has no matching rows (or insufficient samples)
            in `dataset`, it falls through to coarser levels.
        - Unfilled values remain `NaN` by default unless `fallback_global=True` is
            specified, in which case any remaining `NaN` values after exhausting the
            hierarchy are filled using the reference dataset's column-wide statistic.
            When `hierarchy_cols=None` and `fallback_global=True`, plain column-wide
            imputation is performed using reference statistics.
        - `target_cols` accepts individual names and nested lists/tuples/sets,
            which are flattened. Duplicates are removed in first-seen order. The
            `targets` keyword accepts a single name or an iterable and is combined
            with `*target_cols`.
        - `match_cols` maps target column names to reference column names and
            applies to both target and hierarchy columns. When omitted, identical
            column names are used. When `get_hierarchical_stats=True`, the
            returned statistics report target and hierarchy column names in the
            target `df` spelling.
        - Missing targets warn once with closest-column suggestions and are
            skipped when valid targets remain; at least one target must exist.
            Hierarchy columns must exist in both `df` and `dataset` (respecting
            `match_cols`).
        - At least one imputation source must be configured: either specify
            one or more columns in `hierarchy_cols` or set `fallback_global=True`.
        - The standalone function never modifies `df`, and `dataset` is never modified.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        dataset (pd.DataFrame | BaseData): Reference dataset used to compute
            imputation statistics. Must not be empty and is never modified.
        *target_cols: Columns in `df` whose missing values should be filled.
            May also be supplied via `targets`. Missing names warn with
            suggestions and are skipped when valid targets remain.
        match_cols (dict[str, str] | None, optional): Mapping of column names
            from target `df` to reference `dataset` in the format
            `{target_col: reference_col}`. Applied to both target columns
            and hierarchy columns. When omitted, identical column names are used.
            Defaults to None.
        targets (Any, optional): Alternative way to specify target columns
            (e.g., a single column name or iterable of column names). Defaults to None.
        strategy (str): Aggregation strategy to use. Supported values are
            `median`, `mean`, `mode`, and `mod`. The value is lowercased before
            validation. Defaults to `median`.
        hierarchy_cols (list | str, optional): Grouping columns that define
            the imputation hierarchy in `df`. A single string is treated as a
            one-item list.
        min_samples (int): Minimum number of non-null observations required
            in `dataset` for a reference group to supply an imputation
            statistic. Defaults to 1.
        fallback_global (bool): If True, fill remaining missing values using
            the column-wide reference statistic after the hierarchy is
            exhausted, or perform column-wide imputation when `hierarchy_cols=None`.
            Defaults to False.
        tie_breaker (str): Tie-breaking strategy for `mode` (and `mod`). Use
            `'sorted'` (default) to match pandas' sorted mode output, or
            `'first'` to select the earliest occurring tied value in the
            reference dataset.
        get_hierarchical_stats (bool): If True, also return the hierarchical
            statistics computed from `dataset`. Defaults to False.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new imputed dataframe, or `(imputed_dataframe, statistics)` when
        `get_hierarchical_stats=True`; neither `df` nor `dataset` is modified.

    Raises:
        ValueError: If `dataset` is missing or empty, contains duplicate column
            names, if `df` contains duplicate column names, if specified
            columns are missing from either dataset, if neither
            `hierarchy_cols` nor `fallback_global=True` is configured, if no
            valid target column exists, if target and hierarchy columns overlap,
            if `tie_breaker` is invalid, or if `min_samples` is less than 1.
        TypeError: If `dataset` is not a DataFrame, if `match_cols` is not a
            dict or contains non-string keys/values, if `tie_breaker` is not a
            string, or if columns have incompatible data types for numeric
            strategies.

    Examples:
    ```
        # Impute test data using median statistics from train data
        test_imputed = test_df.bynat.fill_missing_from(
            train_df,
            "salary",
            strategy="median",
            hierarchy_cols=["country", "title"],
            fallback_global=True,
        )

        # Impute when schemas use different column names
        test_imputed = test_df.bynat.fill_missing_from(
            train_df,
            "salary",
            match_cols={"salary": "wage", "country": "nation"},
            strategy="mean",
            hierarchy_cols=["country"],
        )
    ```

    """
    if dataset is None:
        raise ValueError("Reference dataset is required and cannot be None.")
    if not isinstance(dataset, pd.DataFrame):
        raise TypeError(
            f"Reference dataset must be a pandas DataFrame or BaseData instance, got {type(dataset).__name__}."
        )
    if dataset.empty:
        raise ValueError("Reference dataset cannot be empty.")
    if len(dataset.columns) != len(set(dataset.columns)):
        raise ValueError("Reference dataset contains duplicate column names.")

    if len(df.columns) != len(set(df.columns)):
        raise ValueError("Target dataframe contains duplicate column names.")

    if match_cols is not None:
        if not isinstance(match_cols, dict):
            raise TypeError("match_cols must be a dictionary of {target_col: ref_col} or None.")
        for tgt_col, ref_col in match_cols.items():
            if not isinstance(tgt_col, str) or not isinstance(ref_col, str):
                raise TypeError("match_cols keys and values must be strings representing column names.")
            if not tgt_col.strip() or not ref_col.strip():
                raise ValueError("match_cols keys and values cannot be empty strings.")
            if tgt_col in df.columns and ref_col not in dataset.columns:
                raise ValueError(
                    f"Reference column '{ref_col}' specified in match_cols does not exist in reference dataset."
                    + suggest_closest(ref_col, dataset.columns)
                )

    strategy = cast(FillStrategy, str(strategy).lower())
    if strategy not in _FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy '{strategy}'. Use 'median', 'mean', or 'mode'."
        )
    if strategy == 'mod':
        strategy = 'mode'

    if not isinstance(min_samples, int) or isinstance(min_samples, bool) or min_samples < 1:
        raise ValueError("min_samples must be an integer greater than or equal to 1.")

    tie_breaker = _validate_tie_breaker(tie_breaker)

    resolved_targets: list[Any] = []
    for col in target_cols:
        if isinstance(col, (list, tuple, set)):
            resolved_targets.extend(col)
        else:
            resolved_targets.append(col)
    if targets is not None:
        if isinstance(targets, str):
            resolved_targets.append(targets)
        elif isinstance(targets, Iterable):
            resolved_targets.extend(targets)
        else:
            resolved_targets.append(targets)
    resolved_targets = list(dict.fromkeys(resolved_targets))

    missing_targets = [col for col in resolved_targets if col not in df.columns]
    if missing_targets:
        details = "; ".join(
            f"{col!r}{suggest_closest(col, df.columns)}" for col in missing_targets
        )
        warnings.warn(f"Missing target columns: {details}.", UserWarning, stacklevel=2)
    resolved_targets = [col for col in resolved_targets if col in df.columns]
    if not resolved_targets:
        names = ", ".join(repr(col) for col in missing_targets) or "(none supplied)"
        raise ValueError(f"No valid target columns remain; missing targets: {names}.")

    result = df.copy()

    for col in resolved_targets:
        ref_col = match_cols[col] if (match_cols and col in match_cols) else col
        if ref_col not in dataset.columns:
            raise ValueError(
                f"Reference column '{ref_col}' for target '{col}' does not exist in reference dataset."
                + suggest_closest(ref_col, dataset.columns)
            )

    norm_hierarchy = normalize_hierarchy(hierarchy_cols)
    for h_col in norm_hierarchy:
        if h_col not in result.columns:
            raise ValueError(
                f"Hierarchy column '{h_col}' does not exist in target dataframe."
                + suggest_closest(h_col, result.columns)
            )
        ref_h_col = match_cols[h_col] if (match_cols and h_col in match_cols) else h_col
        if ref_h_col not in dataset.columns:
            raise ValueError(
                f"Hierarchy column '{ref_h_col}' (mapped from '{h_col}') does not exist in reference dataset."
                + suggest_closest(ref_h_col, dataset.columns)
            )

    if not norm_hierarchy and not fallback_global:
        raise ValueError(
            "No imputation source configured: specify at least one column in "
            "'hierarchy_cols' or set 'fallback_global=True'."
        )

    overlapping = sorted(set(resolved_targets) & set(norm_hierarchy))
    if overlapping:
        raise ValueError(f"target columns cannot overlap hierarchy columns: {overlapping}")

    for col in resolved_targets:
        ref_col = match_cols[col] if (match_cols and col in match_cols) else col
        if strategy in ['median', 'mean']:
            if not pd.api.types.is_numeric_dtype(dataset[ref_col]):
                raise TypeError(
                    f"Reference column '{ref_col}' must have a numeric dtype for strategy '{strategy}', got {dataset[ref_col].dtype}."
                )
            if not pd.api.types.is_numeric_dtype(result[col]) and not result[col].isna().all():
                raise TypeError(
                    f"Target column '{col}' must have a numeric dtype for strategy '{strategy}', got {result[col].dtype}."
                )

    hierarchical_stats: Any = None
    if get_hierarchical_stats:
        ref_resolved_targets = [match_cols.get(c, c) if match_cols else c for c in resolved_targets]
        ref_norm_hierarchy = [match_cols.get(c, c) if match_cols else c for c in norm_hierarchy]
        hierarchical_stats = _compute_hierarchical_stats(
            dataset,
            *ref_resolved_targets,
            strategy=strategy,
            hierarchy_cols=ref_norm_hierarchy,
            tie_breaker=tie_breaker,
        )
        if match_cols and hierarchical_stats is not None and not hierarchical_stats.empty:
            rev_match = {v: k for k, v in match_cols.items()}
            hierarchical_stats['target_column'] = hierarchical_stats['target_column'].map(
                lambda c: rev_match.get(c, c)
            )
            hierarchical_stats['hierarchy_columns'] = hierarchical_stats['hierarchy_columns'].map(
                lambda cols: tuple(rev_match.get(c, c) for c in cols)
            )

    if result.empty:
        if get_hierarchical_stats:
            return result, cast(pd.DataFrame, hierarchical_stats)
        return result

    for col in resolved_targets:
        if not result[col].isna().any():
            continue

        ref_col = match_cols[col] if (match_cols and col in match_cols) else col
        if strategy in ['median', 'mean']:
            current_group = norm_hierarchy.copy()
            while len(current_group) > 0 and result[col].isna().any():
                missing_mask = result[col].isna()
                ref_current_group = [match_cols.get(c, c) if match_cols else c for c in current_group]
                grouped = dataset.groupby(ref_current_group, dropna=False, observed=True)[ref_col]
                group_counts = grouped.count()
                stats_s = grouped.agg(strategy).where(group_counts >= min_samples, np.nan)
                stats_df = stats_s.reset_index(name='_impute_val')
                if match_cols:
                    rename_map = {ref: tgt for tgt, ref in zip(current_group, ref_current_group)}
                    stats_df = stats_df.rename(columns=rename_map)

                temp_df = left_merge_aligned(
                    result.loc[missing_mask],
                    stats_df[current_group + ['_impute_val']],
                    current_group,
                )
                result.loc[missing_mask, col] = temp_df['_impute_val']
                current_group.pop()
        else:
            ref_norm_hierarchy = [match_cols.get(c, c) if match_cols else c for c in norm_hierarchy]
            ref_to_tgt = {
                match_cols.get(c, c) if match_cols else c: c for c in norm_hierarchy
            }
            for ref_current_group, modes_df in _iter_hierarchical_modes(
                dataset,
                ref_norm_hierarchy,
                ref_col,
                tie_breaker,
                min_samples=min_samples,
            ):
                missing_mask = result[col].isna()
                if not missing_mask.any():
                    break
                if modes_df.empty:
                    continue

                current_group = [ref_to_tgt[c] for c in ref_current_group]
                mode_col = '_mode_val'
                while mode_col in current_group:
                    mode_col += '_'

                modes_df = modes_df.rename(columns={ref_col: mode_col})
                if match_cols:
                    rename_map = {ref: tgt for tgt, ref in zip(current_group, ref_current_group)}
                    modes_df = modes_df.rename(columns=rename_map)

                temp_df = left_merge_aligned(
                    result.loc[missing_mask],
                    modes_df[current_group + [mode_col]],
                    current_group,
                )
                result.loc[missing_mask, col] = temp_df[mode_col]

        if fallback_global and result[col].isna().any():
            if strategy in ['median', 'mean']:
                global_val = dataset[ref_col].median() if strategy == 'median' else dataset[ref_col].mean()
                if pd.notna(global_val):
                    result[col] = result[col].fillna(global_val)
            else:
                has_mode, global_val = _global_mode(dataset, ref_col, tie_breaker)
                if has_mode:
                    result[col] = result[col].fillna(global_val)

    if get_hierarchical_stats:
        return result, cast(pd.DataFrame, hierarchical_stats)
    return result

@overload
def get_hierarchical_stats(
    df: pd.DataFrame,
    *target_cols: Any,
    strategy: str | Iterable[str] = 'median',
    hierarchy_cols: list | str | None = None,
    tie_breaker: ModeTieBreaker = 'sorted',
    output_type: type[pd.DataFrame] | None = None
) -> pd.DataFrame: ...
@overload
def get_hierarchical_stats(
    df: pd.DataFrame,
    *target_cols: Any,
    strategy: str | Iterable[str] = 'median',
    hierarchy_cols: list | str | None = None,
    tie_breaker: ModeTieBreaker = 'sorted',
    output_type: type[dict]
) -> HierarchicalStatsDict: ...
@overload
def get_hierarchical_stats(
    df: pd.DataFrame,
    *target_cols: Any,
    strategy: str | Iterable[str] = 'median',
    hierarchy_cols: list | str | None = None,
    tie_breaker: ModeTieBreaker = 'sorted',
    output_type: type | None = None
) -> pd.DataFrame | HierarchicalStatsDict: ...
def get_hierarchical_stats(
    df: pd.DataFrame,
    *target_cols: Any,
    strategy: str | Iterable[str] = 'median',
    hierarchy_cols: list | str | None = None,
    tie_breaker: ModeTieBreaker = 'sorted',
    output_type: Any = None,
) -> pd.DataFrame | HierarchicalStatsDict:
    """Extract statistics for each progressively relaxed hierarchy level.

    The full valid hierarchy is aggregated first, then its last grouping
    column is removed for each subsequent level. No global level is added,
    matching :meth:`fill_missing`. ``group_key`` is always a tuple,
    including for one-column hierarchies. The source object is not modified.

    ``strategy`` accepts one string or an iterable of strings. Supported
    values are ``median``, ``mean``, ``mode``, and the ``mod`` alias for
    ``mode``. Requested strategies are normalized to canonical values,
    deduplicated in first-seen order, and emitted in strategy-then-target-
    then-hierarchy order. Every emitted row has one unique logical key:
    ``(hierarchy_level, hierarchy_columns, group_key, target_column,
    strategy)``.

    By default, ``output_type`` is ``None`` and the result uses the same
    ``BaseData``-family type as ``df`` when its constructor signature can
    bind ``data=``. A signature-incompatible default subclass falls back to
    a plain ``pandas.DataFrame``. If the signature accepts ``data=`` but the
    constructor raises, that original constructor exception propagates.
    Explicit output types propagate construction errors directly. Supported
    explicit types are ``pandas.DataFrame``, ``dict``, and BaseData-family
    classes. Dict conversion derives keys from the actual dataframe columns.

    Missing target values are ignored by ``mean`` and ``median``; groups
    containing only null targets still produce a row with a null statistic.
    ``mode`` excludes null target values and performs one grouped count per
    target and hierarchy level, avoiding an N*T melt intermediate at the
    cost of additional groupby operations. Groups without a non-null target
    have no mode row, and ties use pandas-compatible sorted mode ordering
    by default (``tie_breaker="sorted"``) or first-occurrence ordering in
    the original data when ``tie_breaker="first"``. Null hierarchy values
    remain valid grouping keys.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Target columns from which statistics are extracted.
            Columns that are not present are ignored; if none are valid,
            an empty result is returned.
        strategy (str | iterable[str]): One strategy or an ordered iterable
            of strategies. ``mod`` is normalized to ``mode`` and repeated
            canonical values are emitted once. Defaults to ``median``.
        hierarchy_cols (list | str, optional): Grouping columns defining
            the hierarchy. A single string is normalized to a one-item
            list, and missing columns are ignored. Duplicate valid names
            are removed while preserving their first-seen order. Each
            successive level removes the last remaining grouping column.
            Target columns may not overlap the valid hierarchy columns.
        tie_breaker (str): Tie-breaking strategy for ``mode`` (and ``mod``).
            Use ``'sorted'`` (default) to match pandas' sorted mode output,
            or ``'first'`` to select the earliest occurring tied value in
            the original data.
        output_type (type | None, optional): Result type. ``None`` uses
            the type of ``df`` when supported, with a plain DataFrame
            fallback. ``pandas.DataFrame``, ``dict``, and BaseData-family
            classes are supported. Defaults to ``None``.

    Returns:
        pandas.DataFrame | BaseData | dict: Statistics in the requested
        output schema. Empty and invalid-result cases use the requested
        output type whenever possible.

    Raises:
        TypeError: If `strategy` is neither a string nor an iterable of
            strings, if `tie_breaker` is not a string, or if `output_type` is
            not a supported type.
        ValueError: If a requested strategy is not supported, if a strategy
            iterable is empty, if `tie_breaker` is not `'sorted'` or
            `'first'`, or if a target column overlaps a valid hierarchy
            column. Construction errors from an explicitly requested
            `output_type` propagate unchanged.

        AssertionError: If emitted statistics contain duplicate logical keys.

    Examples:
    ```
        default_stats = df.get_hierarchical_stats(
            "salary_min",
            hierarchy_cols=["country", "title", "company_name"],
        )
        dataframe_stats = df.get_hierarchical_stats(
            "salary_min",
            strategy="mean",
            hierarchy_cols="country",
            output_type=pd.DataFrame,
        )
        dict_stats = df.get_hierarchical_stats(
            "salary_min",
            hierarchy_cols="country",
            output_type=dict,
        )
        first_mode_stats = df.get_hierarchical_stats(
            "title",
            strategy="mode",
            hierarchy_cols="country",
            tie_breaker="first",
        )
    ```

    """
    validate_output_type(output_type)
    default_output = output_type is None
    resolved_output_type = type(df) if default_output else output_type
    validate_output_type(resolved_output_type)

    stats_df = pd.DataFrame(columns=HIERARCHICAL_STATS_COLUMNS)

    if isinstance(strategy, str):
        requested_strategies = [strategy]
    else:
        if not isinstance(strategy, Iterable):
            raise TypeError(
                "strategy must be a string or an iterable of strings."
            )
        requested_strategies = list(strategy)

    if not requested_strategies:
        raise ValueError("strategy iterable must contain at least one strategy.")

    for requested_strategy in requested_strategies:
        if not isinstance(requested_strategy, str):
            raise TypeError(
                "strategy must be a string or an iterable of strings."
            )

    canonical_strategies = []
    for requested_strategy in requested_strategies:
        normalized_strategy = requested_strategy.lower()
        if normalized_strategy == 'mod':
            normalized_strategy = 'mode'
        if normalized_strategy not in ['median', 'mean', 'mode']:
            raise ValueError(
                f"Invalid strategy '{normalized_strategy}'. Use 'median', 'mean', or 'mode'."
            )
        if normalized_strategy not in canonical_strategies:
            canonical_strategies.append(normalized_strategy)

    tie_breaker = _validate_tie_breaker(tie_breaker)

    resolved_targets = list(dict.fromkeys(col for col in target_cols if col in df.columns))
    if not resolved_targets:
        logger.warning("No valid target columns found for statistics extraction.")
        if default_output:
            return convert_default_output(stats_df, resolved_output_type)
        return convert_output(stats_df, resolved_output_type)

    if isinstance(hierarchy_cols, str):
        hierarchy_cols = [hierarchy_cols]
    valid_group = list(
        dict.fromkeys(col for col in hierarchy_cols if col in df.columns)
    ) if hierarchy_cols else []
    overlapping_cols = [col for col in resolved_targets if col in valid_group]
    if overlapping_cols:
        raise ValueError(
            "target columns cannot overlap hierarchy columns: "
            f"{overlapping_cols}"
        )
    if not valid_group or df.empty:
        if default_output:
            return convert_default_output(stats_df, resolved_output_type)
        return convert_output(stats_df, resolved_output_type)

    source_df = pd.DataFrame(df)
    strategy_rows: dict[str, list[dict[str, Any]]] = {
        current_strategy: [] for current_strategy in canonical_strategies
    }
    numeric_strategies = [
        current_strategy
        for current_strategy in canonical_strategies
        if current_strategy in ['median', 'mean']
    ]

    if numeric_strategies:
        aggregation_cols = resolved_targets.copy()
        level_aggregates = []
        current_group = valid_group.copy()
        while current_group:
            grouped = (
                source_df.groupby(current_group, dropna=False)[aggregation_cols]
                .agg(numeric_strategies)
                .reset_index()
            )
            level_aggregates.append((tuple(current_group), grouped))
            current_group.pop()

        for current_strategy in canonical_strategies:
            if current_strategy not in numeric_strategies:
                continue
            for col in resolved_targets:
                for hierarchy_columns, grouped in level_aggregates:
                    group_keys = list(
                        zip(*(grouped[group_col].tolist() for group_col in hierarchy_columns))
                    )
                    statistics = grouped[(col, current_strategy)].tolist()
                    for group_key, statistic in zip(group_keys, statistics):
                        strategy_rows[current_strategy].append(
                            {
                                'hierarchy_level': len(hierarchy_columns),
                                'hierarchy_columns': hierarchy_columns,
                                'group_key': group_key,
                                'target_column': col,
                                'strategy': current_strategy,
                                'statistic': statistic,
                            }
                        )

    if 'mode' in canonical_strategies:
        for col in resolved_targets:
            for current_group, modes_df in _iter_hierarchical_modes(
                source_df, valid_group, col, tie_breaker
            ):
                if not modes_df.empty:
                    group_keys = list(
                        zip(*(modes_df[group_col].tolist() for group_col in current_group))
                    )
                    statistics = modes_df[col].tolist()
                    for group_key, statistic in zip(group_keys, statistics):
                        strategy_rows['mode'].append(
                            {
                                'hierarchy_level': len(current_group),
                                'hierarchy_columns': tuple(current_group),
                                'group_key': group_key,
                                'target_column': col,
                                'strategy': 'mode',
                                'statistic': statistic,
                            }
                        )

    rows = []
    for current_strategy in canonical_strategies:
        rows.extend(strategy_rows[current_strategy])

    stats_df = pd.DataFrame(rows, columns=HIERARCHICAL_STATS_COLUMNS)
    logical_key_columns = [
        'hierarchy_level',
        'hierarchy_columns',
        'group_key',
        'target_column',
        'strategy',
    ]
    if stats_df.duplicated(subset=logical_key_columns).any():
        raise AssertionError(
            "hierarchical statistics produced duplicate logical keys"
        )
    if default_output:
        return convert_default_output(stats_df, resolved_output_type)
    return convert_output(stats_df, resolved_output_type)

_compute_hierarchical_stats = cast(
    Callable[..., pd.DataFrame],
    get_hierarchical_stats,
)
