"""Hierarchical outlier handling, imputation, and statistics helpers."""

import logging
from collections.abc import Callable, Iterable
from typing import Any, Literal, TypedDict, cast, get_args, overload

import numpy as np
import pandas as pd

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
    get_hierarchical_stats: Literal[False] = False
) -> FrameT: ...
@overload
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    get_hierarchical_stats: Literal[True]
) -> tuple[FrameT, pd.DataFrame]: ...
@overload
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    get_hierarchical_stats: bool = False
) -> FrameT | tuple[FrameT, pd.DataFrame]: ...
def handle_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    get_hierarchical_stats: bool = False
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    """Replace outlier values with missing values using hierarchical IQR rules.

    Notes:
        - The method starts with the full grouping hierarchy and progressively
            relaxes it by removing the last grouping column at each pass. Within
            every valid group, values outside the 1.5 IQR bounds are converted
            to `NaN`. Values replaced at one level are excluded from the
            quartiles of later levels.
        - A row is judged only at the most specific level where its group has
            at least `min_samples` non-null values. Groups that are too small
            fall through to the next coarser level.
        - Target columns that are not present in `df` are ignored.
        - `min_samples` is not validated; it is compared against group sizes
            as given. When `hierarchy_cols` is empty a warning is logged and
            the values are returned unchanged.
        - The standalone function never modifies `df`.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Numeric columns to evaluate for outliers. Names that do
            not exist in `df` are ignored.
        hierarchy_cols (list): Ordered grouping columns used to define peer
            groups. A single string is treated as a one-item list.
        min_samples (int): Minimum number of non-null rows required for a group
            to be considered valid. Defaults to 5.
        get_hierarchical_stats (bool): If True, also return the hierarchical
            statistics computed from the original data before outliers are
            replaced. The default `median` strategy is used. Defaults to
            False.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new cleaned dataframe, or `(cleaned_dataframe, statistics)` when
        `get_hierarchical_stats=True`; the input is not modified.
    """
    hierarchical_stats = (
        _compute_hierarchical_stats(
            df,
            *target_cols,
            hierarchy_cols=hierarchy_cols,
        )
        if get_hierarchical_stats
        else None
    )

    result = df.copy()

    if not hierarchy_cols:
        logger.warning("No hierarchy columns provided.")
    else:
        masks = hierarchical_outlier_masks(
            result, target_cols, normalize_hierarchy(hierarchy_cols), min_samples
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
    get_hierarchical_stats: Literal[False] = False
) -> FrameT: ...
@overload
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    get_hierarchical_stats: Literal[True]
) -> tuple[FrameT, pd.DataFrame]: ...
@overload
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    get_hierarchical_stats: bool = False
) -> FrameT | tuple[FrameT, pd.DataFrame]: ...
def drop_outliers(
    df: FrameT,
    *target_cols: Any,
    hierarchy_cols: list,
    min_samples: int = 5,
    get_hierarchical_stats: bool = False
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    """Remove rows that contain outlier values based on hierarchical IQR rules.

    Notes:
        - This method shares the same grouping logic as `handle_outliers`, but
            instead of replacing detected outliers with `NaN`, it drops the
            affected rows after scanning all requested target columns. Rows are
            dropped by position, so a duplicated index label never removes its
            twin row.
        - Outliers are accumulated across every target column, so a row is
            dropped when any requested column flags it.
        - Target columns that are not present in `df` are ignored.
        - `min_samples` is not validated; it is compared against group sizes
            as given. When `hierarchy_cols` is empty a warning is logged and
            no rows are dropped.
        - The standalone function never modifies `df`.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Numeric columns to inspect for outliers. Names that do
            not exist in `df` are ignored.
        hierarchy_cols (list): Ordered grouping columns used to define peer
            groups. A single string is treated as a one-item list.
        min_samples (int): Minimum number of non-null rows required for a group
            to be considered valid. Defaults to 5.
        get_hierarchical_stats (bool): If True, also return the hierarchical
            statistics computed from the original data before outlier rows are
            dropped. The default `median` strategy is used. Defaults to
            False.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new filtered dataframe, or `(filtered_dataframe, statistics)` when
        `get_hierarchical_stats=True`; the input is not modified.
    """
    hierarchical_stats = (
        _compute_hierarchical_stats(
            df,
            *target_cols,
            hierarchy_cols=hierarchy_cols,
        )
        if get_hierarchical_stats
        else None
    )

    result = df.copy()

    if not hierarchy_cols:
        logger.warning("No hierarchy columns provided.")
    else:
        drop_mask = np.zeros(len(result), dtype = bool)
        masks = hierarchical_outlier_masks(
            result, target_cols, normalize_hierarchy(hierarchy_cols), min_samples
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
            Hierarchy columns that are not present in `df` are ignored.
        - Target columns that are not present in `df` are ignored; when none are
            valid a warning is logged and an unchanged copy is returned.
        - The standalone function never modifies `df`. Statistics always come from `df`
            itself, so this method does not prevent leakage from a test set.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        *target_cols: Columns whose missing values should be filled. Names that
            do not exist in `df` are ignored.
        strategy (str): Aggregation strategy to use. Supported values are
            `median`, `mean`, `mode`, and `mod`. The value is lowercased before
            validation. Defaults to `median`.
        hierarchy_cols (list | str, optional): Grouping columns that define
            the imputation hierarchy. A single string is treated as a
            one-item list, and missing columns are ignored. Defaults to None,
            which skips the hierarchy and only imputes when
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
        TypeError: If `tie_breaker` is not a string.
        ValueError: If `strategy` is not one of the supported values, if
            `tie_breaker` is not `'sorted'` or `'first'`, or if `min_samples`
            is not an integer greater than or equal to 1 (booleans are
            rejected).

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

    result = df.copy()

    valid_cols = [col for col in target_cols if col in result.columns]
    if not valid_cols:
        logger.warning("No valid target columns found for imputation.")
        if get_hierarchical_stats:
            hierarchical_stats: pd.DataFrame | None = _compute_hierarchical_stats(
                df,
                *target_cols,
                strategy=strategy,
                hierarchy_cols=hierarchy_cols,
                tie_breaker=tie_breaker,
            )
            return result, cast(pd.DataFrame, hierarchical_stats)
        return result

    strategy = cast(FillStrategy, str(strategy).lower())
    if strategy not in _FILL_STRATEGIES:
        raise ValueError(
            f"Invalid strategy '{strategy}'. Use 'median', 'mean', or 'mode'."
        )
    if strategy == 'mod':
        strategy = 'mode'

    if isinstance(hierarchy_cols, str):
        hierarchy_cols = [hierarchy_cols]

    valid_group = [col for col in hierarchy_cols if col in result.columns] if hierarchy_cols else []

    hierarchical_stats = (
        _compute_hierarchical_stats(
            df,
            *target_cols,
            strategy=strategy,
            hierarchy_cols=valid_group,
            tie_breaker=tie_breaker,
        )
        if get_hierarchical_stats
        else None
    )

    for col in valid_cols:
        if result[col].isna().sum() == 0:
            continue

        current_group = valid_group.copy()

        while len(current_group) > 0 and result[col].isna().sum() > 0:
            if strategy in ['median', 'mean']:
                grouped = df.groupby(current_group, dropna = False)[col]
                group_counts = grouped.transform('count')
                fill_vals = grouped.transform(strategy)
                fill_vals = fill_vals.where(group_counts >= min_samples, np.nan)
                result[col] = result[col].fillna(fill_vals)

            else:
                modes_df = _grouped_modes(
                    df, current_group, col, tie_breaker, min_samples=min_samples
                )
                if modes_df.empty:
                    current_group.pop()
                    continue

                mode_col = '_mode_val'
                while mode_col in current_group:
                    mode_col += '_'

                modes_df = modes_df.rename(columns={col: mode_col})
                temp_df = left_merge_aligned(
                    result, modes_df[current_group + [mode_col]], current_group
                )
                result[col] = result[col].fillna(temp_df[mode_col])

            current_group.pop()

        if fallback_global and result[col].isna().sum() > 0:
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
        - Target columns that are not present in `df` are ignored; when none are
            valid a warning is logged and an unchanged copy is returned. Hierarchy
            columns must exist in both `df` and `dataset`.
        - The standalone function never modifies `df`, and `dataset` is never modified.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        dataset (pd.DataFrame | BaseData): Reference dataset used to compute
            imputation statistics. Must not be empty and is never modified.
        *target_cols: Columns in `df` whose missing values should be filled.
            May also be supplied via the `targets` keyword argument.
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
            columns are missing from either dataset, if target and hierarchy
            columns overlap, if `tie_breaker` is not `'sorted'` or `'first'`,
            or if `min_samples < 1`.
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
            if tgt_col not in df.columns:
                raise ValueError(
                    f"Target column '{tgt_col}' specified in match_cols does not exist in target dataframe."
                    + suggest_closest(tgt_col, df.columns)
                )
            if ref_col not in dataset.columns:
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

    result = df.copy()

    if not resolved_targets:
        logger.warning("No valid target columns found for imputation.")
        if get_hierarchical_stats:
            stats_df = pd.DataFrame(columns=HIERARCHICAL_STATS_COLUMNS)
            return result, stats_df
        return result

    valid_cols = [col for col in resolved_targets if col in result.columns]
    if not valid_cols:
        logger.warning("No valid target columns found for imputation.")
        if get_hierarchical_stats:
            stats_df = pd.DataFrame(columns=HIERARCHICAL_STATS_COLUMNS)
            return result, stats_df
        return result

    for col in valid_cols:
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

    overlapping = sorted(set(valid_cols) & set(norm_hierarchy))
    if overlapping:
        raise ValueError(f"target columns cannot overlap hierarchy columns: {overlapping}")

    for col in valid_cols:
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
        ref_valid_cols = [match_cols.get(c, c) if match_cols else c for c in valid_cols]
        ref_norm_hierarchy = [match_cols.get(c, c) if match_cols else c for c in norm_hierarchy]
        hierarchical_stats = _compute_hierarchical_stats(
            dataset,
            *ref_valid_cols,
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

    for col in valid_cols:
        if result[col].isna().sum() == 0:
            continue

        ref_col = match_cols[col] if (match_cols and col in match_cols) else col
        current_group = norm_hierarchy.copy()

        while len(current_group) > 0 and result[col].isna().sum() > 0:
            ref_current_group = [match_cols.get(c, c) if match_cols else c for c in current_group]

            if strategy in ['median', 'mean']:
                grouped = dataset.groupby(ref_current_group, dropna=False)[ref_col]
                group_counts = grouped.count()
                stats_s = grouped.agg(strategy).where(group_counts >= min_samples, np.nan)
                stats_df = stats_s.reset_index(name='_impute_val')
                if match_cols:
                    rename_map = {ref: tgt for tgt, ref in zip(current_group, ref_current_group)}
                    stats_df = stats_df.rename(columns=rename_map)

                temp_df = left_merge_aligned(
                    result, stats_df[current_group + ['_impute_val']], current_group
                )
                result[col] = result[col].fillna(temp_df['_impute_val'])

            else:
                modes_df = _grouped_modes(
                    dataset,
                    ref_current_group,
                    ref_col,
                    tie_breaker,
                    min_samples=min_samples,
                )
                if modes_df.empty:
                    current_group.pop()
                    continue

                mode_col = '_mode_val'
                while mode_col in current_group:
                    mode_col += '_'

                modes_df = modes_df.rename(columns={ref_col: mode_col})
                if match_cols:
                    rename_map = {ref: tgt for tgt, ref in zip(current_group, ref_current_group)}
                    modes_df = modes_df.rename(columns=rename_map)

                temp_df = left_merge_aligned(
                    result, modes_df[current_group + [mode_col]], current_group
                )
                result[col] = result[col].fillna(temp_df[mode_col])

            current_group.pop()

        if fallback_global and result[col].isna().sum() > 0:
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

    valid_cols = list(dict.fromkeys(col for col in target_cols if col in df.columns))
    if not valid_cols:
        logger.warning("No valid target columns found for statistics extraction.")
        if default_output:
            return convert_default_output(stats_df, resolved_output_type)
        return convert_output(stats_df, resolved_output_type)

    if isinstance(hierarchy_cols, str):
        hierarchy_cols = [hierarchy_cols]
    valid_group = list(
        dict.fromkeys(col for col in hierarchy_cols if col in df.columns)
    ) if hierarchy_cols else []
    overlapping_cols = [col for col in valid_cols if col in valid_group]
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
        aggregation_cols = valid_cols.copy()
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
            for col in valid_cols:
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
        for col in valid_cols:
            current_group = valid_group.copy()
            while current_group:
                modes_df = _grouped_modes(
                    source_df, current_group, col, tie_breaker
                )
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
                current_group.pop()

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
