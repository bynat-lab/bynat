"""Analytics operations backing the local bynat MCP server."""

from __future__ import annotations

from typing import Any, cast

from bynat.analytics import Analyzer

from ._internal import (
    require_columns,
    require_numeric_target,
    require_positive_int,
    rows_to_frame,
    to_json_scalar,
    validate_agg_func,
    validate_filters,
)
from ._types import AnalyticsResult

__all__ = [
    "bins_rows",
    "categorical_distribution_rows",
    "kpi_value_rows",
    "numerical_aggregation_rows",
    "time_series_rows",
]


def categorical_distribution_rows(
    rows: list[dict[str, Any]],
    column: str,
    top_n: int | None = None,
    show_others: bool = False,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Compute value counts for a categorical column.

    Args:
        rows: Input JSON record list.
        column: Categorical column name.
        top_n: Optional maximum number of top categories to keep.
        show_others: Whether to collapse remaining categories into ``"Others"``.
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable distribution payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [column], "distribution")
    validate_filters(frame, filters)
    if top_n is not None:
        require_positive_int(top_n, "top_n")
    result = Analyzer(frame).get_categorical_distribution(
        x_col=column,
        top_n=top_n,
        show_others=show_others,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def numerical_aggregation_rows(
    rows: list[dict[str, Any]],
    group_col: str,
    value_col: str,
    agg_func: str = "mean",
    round_value: int = 2,
    top_n: int | None = None,
    show_others: bool = False,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Aggregate a numeric column grouped by a categorical column.

    Args:
        rows: Input JSON record list.
        group_col: Grouping column name.
        value_col: Numeric column to aggregate.
        agg_func: Aggregation function (``count``, ``nunique``, ``sum``,
            ``mean``, ``median``, ``min``, or ``max``).
        round_value: Decimal places for rounding aggregated values.
        top_n: Optional limit for top groups.
        show_others: Whether to collapse remaining groups into ``"Others"``.
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable aggregation payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [group_col], "group")
    require_columns(frame, [value_col], "value")
    validate_filters(frame, filters)
    validated_agg = validate_agg_func(agg_func)
    if top_n is not None:
        require_positive_int(top_n, "top_n")
    result = Analyzer(frame).get_numerical_aggregation(
        x_col=group_col,
        y_col=value_col,
        agg_func=validated_agg,
        round_value=round_value,
        top_n=top_n,
        show_others=show_others,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def kpi_value_rows(
    rows: list[dict[str, Any]],
    column: str,
    agg_func: str = "count",
    round_value: int = 2,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Compute a single scalar KPI summary for a column.

    Args:
        rows: Input JSON record list.
        column: Column to summarize.
        agg_func: Aggregation function (``count``, ``nunique``, ``sum``,
            ``mean``, ``median``, ``min``, or ``max``).
        round_value: Decimal places for rounding.
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable KPI payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [column], "kpi")
    validate_filters(frame, filters)
    validated_agg = validate_agg_func(agg_func)
    result = Analyzer(frame).get_kpi_value(
        column=column,
        agg_func=validated_agg,
        round_value=round_value,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))


def bins_rows(
    rows: list[dict[str, Any]],
    column: str,
    bins: int = 10,
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Compute histogram bin counts for a numeric column.

    Args:
        rows: Input JSON record list.
        column: Numeric column to bin.
        bins: Number of histogram bins (>= 1).
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable histogram payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_numeric_target(frame, column)
    validate_filters(frame, filters)
    require_positive_int(bins, "bins")
    result = Analyzer(frame).get_bins(col=column, bins=bins, filters=filters)
    return cast(AnalyticsResult, to_json_scalar(result))


def time_series_rows(
    rows: list[dict[str, Any]],
    date_col: str,
    time_period: str = "M",
    value_col: str | None = None,
    agg_func: str = "count",
    filters: dict[str, Any] | None = None,
) -> AnalyticsResult:
    """Aggregate records over time periods with empty periods filled in.

    Args:
        rows: Input JSON record list.
        date_col: Column containing date/timestamp strings.
        time_period: Pandas offset/period alias (e.g. ``"D"``, ``"W"``, ``"M"``,
            ``"Q"``, ``"Y"``).
        value_col: Optional numeric column to aggregate; counts rows if omitted.
        agg_func: Aggregation function (``count``, ``nunique``, ``sum``,
            ``mean``, ``median``, ``min``, or ``max``).
        filters: Optional pre-aggregation column filters.

    Returns:
        JSON-serializable time-series payload from :class:`~bynat.analytics.Analyzer`.
    """
    frame = rows_to_frame(rows)
    require_columns(frame, [date_col], "date")
    if value_col is not None:
        require_columns(frame, [value_col], "value")
    validate_filters(frame, filters)
    validated_agg = validate_agg_func(agg_func)
    result = Analyzer(frame).get_time_series(
        date_col=date_col,
        time_period=time_period,
        num_col=value_col,
        agg_func=validated_agg,
        filters=filters,
    )
    return cast(AnalyticsResult, to_json_scalar(result))
