"""FastMCP server wiring for local bynat tabular tools, resources, and prompts."""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING, Annotated, Any, TypeAlias, cast

from ._analytics import (
    bins_rows,
    categorical_distribution_rows,
    kpi_value_rows,
    numerical_aggregation_rows,
    time_series_rows,
)
from ._cleaning import (
    categorize_by_reference_rows,
    drop_by_substring_rows,
    extract_keywords_rows,
    fill_missing_from_rows,
    fill_missing_rows,
    find_outliers_rows,
    hierarchical_stats_rows,
    move_column_rows,
    rename_by_substring_rows,
    rename_dots_rows,
    reorder_columns_rows,
    truncate_text_rows,
)
from ._pipeline import pipeline_rows
from ._quality import profile_rows, suggest_rules_rows, validate_rows
from ._types import (
    MAX_COLUMNS,
    MAX_PIPELINE_STEPS,
    MAX_ROWS,
    VALIDATION_SCHEMA_GUIDE,
    AggFunc,
    CategorizeResult,
    DropColumnsResult,
    ExtractKeywordsResult,
    FillMissingResult,
    FillStrategy,
    ModeTieBreaker,
    MovePosition,
    OutlierAction,
    PipelineResult,
    RenameResult,
    RowsResult,
    ValidateResult,
)

try:
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations
    from pydantic import Field, FiniteFloat, StrictBool, StrictInt, StrictStr

    _MCP_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised in core-only environments
    _MCP_AVAILABLE = False

__all__ = ["build_server", "main", "server"]

_SERVER_INSTRUCTIONS = (
    f"Local in-memory bynat tools for small flat JSON tables (1-{MAX_ROWS} rows, "
    f"1-{MAX_COLUMNS} nonblank columns). No file or network tools are exposed. "
    "Keep identifiers as strings and supply null for missing values. "
    "Each call is stateless: pass returned 'rows' into the next tool to chain operations. "
    "For tables larger than 500 rows, use the Python bynat library directly."
)

if TYPE_CHECKING:
    Cell: TypeAlias = str | int | float | bool | None
    Rows: TypeAlias = list[dict[str, Any]]
    TargetCols: TypeAlias = str | list[str]
    GroupCols: TypeAlias = str | list[str]
elif _MCP_AVAILABLE:
    Cell = (
        StrictStr
        | StrictInt
        | Annotated[FiniteFloat, Field(strict=True)]
        | StrictBool
        | None
    )
    Rows = Annotated[
        list[dict[str, Cell]],
        Field(
            min_length=1,
            max_length=MAX_ROWS,
            description=(
                f"1 to {MAX_ROWS} flat JSON records sharing the same "
                f"1 to {MAX_COLUMNS} nonblank column names."
            ),
        ),
    ]
    TargetCols = Annotated[
        str | list[str],
        Field(
            description=(
                "One target column name or a non-empty list of distinct target "
                "column names."
            ),
        ),
    ]
    GroupCols = Annotated[
        str | list[str],
        Field(
            description=(
                "One grouping column name or an ordered list of up to 10 "
                "grouping columns for hierarchical fallback."
            ),
        ),
    ]


def _tool_annotations(title: str) -> Any:
    """Create standard read-only, idempotent local tool annotations.

    Args:
        title: Human-readable title displayed by MCP clients.

    Returns:
        Configured :class:`mcp.types.ToolAnnotations` instance.
    """
    return ToolAnnotations(
        title=title,
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )


def build_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    stateless_http: bool = False,
) -> Any:
    """Create and configure the ``bynat_mcp`` FastMCP server instance.

    Args:
        host: Bind address for Streamable HTTP transport.
        port: Port for Streamable HTTP transport.
        stateless_http: Whether Streamable HTTP runs in stateless mode.

    Returns:
        Configured :class:`mcp.server.fastmcp.FastMCP` server.

    Raises:
        ImportError: If the optional ``mcp`` extra is not installed.
    """
    if not _MCP_AVAILABLE:  # pragma: no cover - exercised in core-only environments
        raise ImportError(
            "The bynat MCP server requires the 'mcp' extra. "
            "Install it with: pip install 'bynat[mcp]'"
        )

    mcp_server = FastMCP(
        "bynat_mcp",
        instructions=_SERVER_INSTRUCTIONS,
        host=host,
        port=port,
        stateless_http=stateless_http,
    )

    @mcp_server.tool(annotations=_tool_annotations("Profile Table"))
    def bynat_profile(rows: Rows) -> dict[str, Any]:
        """Profile 1 to 500 flat JSON records for missing values, types, and duplicates.

        Args:
            rows: Flat JSON records sharing the same column names.

        Returns:
            Dataset summary and per-column statistics dictionary.
        """
        return profile_rows(rows)

    @mcp_server.tool(annotations=_tool_annotations("Rename Dots in Columns"))
    def bynat_rename_dots(
        rows: Rows,
        separator: Annotated[
            StrictStr,
            Field(
                min_length=1, description="Replacement string for dots in column names."
            ),
        ] = "_",
    ) -> RenameResult:
        """Replace dots in column names with a separator. Reject duplicate output names.

        Args:
            rows: Flat JSON records sharing the same column names.
            separator: Replacement text for dots. Defaults to ``"_"``.

        Returns:
            Dictionary with updated ``rows`` and ``renamed`` column mapping.
        """
        return rename_dots_rows(rows, separator=separator)

    @mcp_server.tool(annotations=_tool_annotations("Fill Missing Values"))
    def bynat_fill_missing(
        rows: Rows,
        target: TargetCols,
        group: GroupCols,
        strategy: Annotated[
            FillStrategy,
            Field(description="Imputation statistic: 'median', 'mean', or 'mode'."),
        ] = "median",
        min_samples: Annotated[
            StrictInt,
            Field(ge=1, description="Minimum observed rows required inside a group."),
        ] = 1,
        fallback_global: Annotated[
            StrictBool,
            Field(description="Fall back to global statistic when no group qualifies."),
        ] = False,
        tie_breaker: Annotated[
            ModeTieBreaker,
            Field(description="Tie-breaking rule for mode imputation."),
        ] = "sorted",
    ) -> FillMissingResult:
        """Fill null values using hierarchical group statistics.

        Supports single or multiple target columns, numeric imputation
        (``median``, ``mean``), and categorical/general imputation (``mode``).
        Groups without enough observed values stay null unless ``fallback_global``
        is true.

        Args:
            rows: Flat JSON records sharing the same column names.
            target: Target column name or list of distinct target column names.
            group: Single grouping column or ordered hierarchy of grouping columns.
            strategy: Imputation statistic (``median``, ``mean``, or ``mode``).
            min_samples: Minimum observed rows required in a group.
            fallback_global: Whether to use the global statistic as final fallback.
            tie_breaker: Mode tie-breaking strategy (``sorted`` or ``first``).

        Returns:
            Dictionary with ``rows``, ``filled_count``, and ``remaining_nulls``.
        """
        return fill_missing_rows(
            rows,
            target=target,
            group=group,
            strategy=strategy,
            min_samples=min_samples,
            fallback_global=fallback_global,
            tie_breaker=tie_breaker,
        )

    @mcp_server.tool(annotations=_tool_annotations("Find IQR Outliers"))
    def bynat_find_outliers(
        rows: Rows,
        target: TargetCols,
        group: GroupCols,
        min_samples: Annotated[
            StrictInt,
            Field(ge=1, description="Minimum observed rows required in a group."),
        ] = 5,
        fallback_global: Annotated[
            StrictBool,
            Field(description="Fall back to global IQR when no group qualifies."),
        ] = False,
        action: Annotated[
            OutlierAction,
            Field(
                description=(
                    "'flag' returns positions only; 'mask' sets flagged cells to null; "
                    "'drop' removes outlier rows."
                ),
            ),
        ] = "flag",
    ) -> dict[str, Any]:
        """Return zero-based IQR outlier positions and optionally mask or drop them.

        Supports single or multiple numeric target columns. For ``mask``, only
        flagged cells are replaced with ``null``; for ``drop``, rows flagged in
        any target column are removed.

        Args:
            rows: Flat JSON records sharing the same column names.
            target: Numeric column name or list of distinct numeric column names.
            group: Single grouping column or ordered hierarchy of grouping columns.
            min_samples: Minimum observed rows required in a group.
            fallback_global: Whether to fall back to global IQR.
            action: Handling mode (``flag``, ``mask``, or ``drop``).

        Returns:
            Dictionary with ``positions`` and (for ``mask``/``drop``) ``rows``.
        """
        return cast(
            dict[str, Any],
            find_outliers_rows(
                rows,
                target=target,
                group=group,
                min_samples=min_samples,
                fallback_global=fallback_global,
                action=action,
            ),
        )

    @mcp_server.tool(annotations=_tool_annotations("Suggest Validation Rules"))
    def bynat_suggest_rules(
        rows: Rows,
        max_allowed_values: Annotated[
            StrictInt,
            Field(
                ge=0,
                description="Maximum distinct values before omitting 'allowed' rules.",
            ),
        ] = 20,
    ) -> dict[str, Any]:
        """Draft a starter column-first validation schema from the table.

        Args:
            rows: Flat JSON records sharing the same column names.
            max_allowed_values: Maximum distinct values for ``allowed`` suggestions.

        Returns:
            Dictionary with ``schema`` suitable for ``bynat_validate``.
        """
        return cast(
            dict[str, Any],
            suggest_rules_rows(rows, max_allowed_values=max_allowed_values),
        )

    @mcp_server.tool(annotations=_tool_annotations("Validate Table"))
    def bynat_validate(
        rows: Rows,
        schema: Annotated[
            dict[str, Any] | None,
            Field(
                description=(
                    "Column-first validation schema mapping column names to rule "
                    "keys or mappings (required, not_null, unique, range, allowed, "
                    "matches, dtype). Required unless composite_unique is provided."
                ),
            ),
        ] = None,
        max_examples: Annotated[
            StrictInt,
            Field(ge=1, description="Maximum example values shown per violation."),
        ] = 3,
        composite_unique: Annotated[
            list[list[str] | dict[str, Any]] | None,
            Field(
                description=(
                    "Optional multi-column uniqueness checks, each a list of >= 2 "
                    "column names or {'columns': [...], 'missing_policy': 'ignore'|'fail'}."
                ),
            ),
        ] = None,
    ) -> ValidateResult:
        """Validate JSON records against a declarative schema and/or composite keys.

        Args:
            rows: Flat JSON records sharing the same column names.
            schema: Column-first validation schema. Required when
                ``composite_unique`` is omitted.
            max_examples: Maximum examples returned per violation.
            composite_unique: Optional composite uniqueness specifications.

        Returns:
            Dictionary with ``passed``, ``summary``, and ``checks``.
        """
        return validate_rows(
            rows,
            schema=schema,
            max_examples=max_examples,
            composite_unique=composite_unique,
        )

    @mcp_server.tool(annotations=_tool_annotations("Rename Columns by Substring"))
    def bynat_rename_by_substring(
        rows: Rows,
        old_substring: Annotated[
            StrictStr, Field(min_length=1, description="Literal text to replace.")
        ],
        new_substring: Annotated[StrictStr, Field(description="Replacement text.")],
    ) -> RenameResult:
        """Replace a literal substring in all matching column names.

        Args:
            rows: Flat JSON records sharing the same column names.
            old_substring: Literal substring to search for.
            new_substring: Replacement text.

        Returns:
            Dictionary with updated ``rows`` and ``renamed`` mapping.
        """
        return rename_by_substring_rows(
            rows, old_substring=old_substring, new_substring=new_substring
        )

    @mcp_server.tool(annotations=_tool_annotations("Drop Columns by Substring"))
    def bynat_drop_by_substring(
        rows: Rows,
        substring: Annotated[
            StrictStr,
            Field(
                min_length=1,
                description="Literal substring identifying columns to drop.",
            ),
        ],
    ) -> DropColumnsResult:
        """Drop columns whose names contain a literal substring.

        Args:
            rows: Flat JSON records sharing the same column names.
            substring: Literal substring to match against column names.

        Returns:
            Dictionary with updated ``rows`` and ``dropped`` column list.
        """
        return drop_by_substring_rows(rows, substring=substring)

    @mcp_server.tool(annotations=_tool_annotations("Extract Keywords"))
    def bynat_extract_keywords(
        rows: Rows,
        source_cols: Annotated[
            list[str],
            Field(min_length=1, description="Existing text columns to search."),
        ],
        keywords_by_column: Annotated[
            dict[str, list[str]],
            Field(description="Mapping of new column names to ordered keyword lists."),
        ],
        remove_extracted: Annotated[
            StrictBool,
            Field(description="Remove matched keywords from source columns."),
        ] = False,
        use_regex: Annotated[
            StrictBool,
            Field(description="Treat keyword entries as regular expressions."),
        ] = False,
    ) -> ExtractKeywordsResult:
        """Extract case-insensitive keyword or regex matches into new columns.

        Args:
            rows: Flat JSON records sharing the same column names.
            source_cols: Columns to search.
            keywords_by_column: Mapping of output column names to keyword lists.
            remove_extracted: Whether to strip matched text from source columns.
            use_regex: Whether to treat entries as regex patterns.

        Returns:
            Dictionary with ``rows`` and ``added_columns``.
        """
        return extract_keywords_rows(
            rows,
            source_cols=source_cols,
            keywords_by_column=keywords_by_column,
            remove_extracted=remove_extracted,
            use_regex=use_regex,
        )

    @mcp_server.tool(annotations=_tool_annotations("Truncate Text Columns"))
    def bynat_truncate_text(
        rows: Rows,
        delimiters_by_column: Annotated[
            dict[str, str],
            Field(
                description="Mapping of column names to delimiter strings or regexes."
            ),
        ],
        regex: Annotated[
            StrictBool,
            Field(description="Treat delimiters as regular expressions."),
        ] = True,
    ) -> RowsResult:
        """Truncate column text after the first matching delimiter or regex.

        Args:
            rows: Flat JSON records sharing the same column names.
            delimiters_by_column: Mapping of target column names to delimiters.
            regex: Whether delimiters are regular expressions.

        Returns:
            Dictionary with truncated ``rows``.
        """
        return truncate_text_rows(
            rows, delimiters_by_column=delimiters_by_column, regex=regex
        )

    @mcp_server.tool(annotations=_tool_annotations("Categorize by Reference"))
    def bynat_categorize_by_reference(
        rows: Rows,
        source_cols: Annotated[
            list[str],
            Field(min_length=1, description="Existing text columns to scan."),
        ],
        target_col: Annotated[
            StrictStr,
            Field(min_length=1, description="Output column for matched categories."),
        ],
        reference: Annotated[
            dict[str, list[str]],
            Field(
                description="Mapping of category names to non-empty keyword lists."
            ),
        ],
        default_category: Annotated[
            StrictStr,
            Field(description="Fallback category when no keyword matches."),
        ] = "Other",
    ) -> CategorizeResult:
        """Categorize text rows using a reference keyword lexicon.

        Requires the optional ``categorization`` extra (``pyahocorasick``).

        Args:
            rows: Flat JSON records sharing the same column names.
            source_cols: Existing text columns to search.
            target_col: Output column name for categories.
            reference: Mapping of category names to keyword lists.
            default_category: Fallback category when no keyword matches.

        Returns:
            Dictionary with ``rows``, ``target_col``, ``categorized_count``, and
            ``default_count``.
        """
        return categorize_by_reference_rows(
            rows,
            source_cols=source_cols,
            target_col=target_col,
            reference=reference,
            default_category=default_category,
        )

    @mcp_server.tool(annotations=_tool_annotations("Categorical Distribution"))
    def bynat_distribution(
        rows: Rows,
        column: Annotated[str, Field(description="Categorical column to count.")],
        top_n: Annotated[
            StrictInt | None,
            Field(ge=1, description="Optional limit for top categories."),
        ] = None,
        show_others: Annotated[
            StrictBool,
            Field(description="Collapse categories beyond top_n into 'Others'."),
        ] = False,
        filters: Annotated[
            dict[str, Any] | None,
            Field(description="Optional column-value filters applied before counting."),
        ] = None,
    ) -> dict[str, Any]:
        """Return descending value counts for a categorical column.

        Args:
            rows: Flat JSON records sharing the same column names.
            column: Categorical column name.
            top_n: Optional maximum number of top categories.
            show_others: Whether to collapse remaining categories into ``"Others"``.
            filters: Optional pre-aggregation filters.

        Returns:
            Distribution dictionary with ``"data"`` rows.
        """
        return cast(
            dict[str, Any],
            categorical_distribution_rows(
                rows,
                column=column,
                top_n=top_n,
                show_others=show_others,
                filters=filters,
            ),
        )

    @mcp_server.tool(annotations=_tool_annotations("Numerical Aggregation"))
    def bynat_aggregate(
        rows: Rows,
        group_col: Annotated[str, Field(description="Category column to group by.")],
        value_col: Annotated[str, Field(description="Numeric column to aggregate.")],
        agg_func: Annotated[
            AggFunc,
            Field(description="Aggregation function to apply."),
        ] = "mean",
        round_value: Annotated[
            StrictInt,
            Field(ge=0, description="Decimal places for rounding."),
        ] = 2,
        top_n: Annotated[
            StrictInt | None,
            Field(ge=1, description="Optional limit for top groups."),
        ] = None,
        show_others: Annotated[
            StrictBool,
            Field(description="Collapse groups beyond top_n into 'Others'."),
        ] = False,
        filters: Annotated[
            dict[str, Any] | None,
            Field(
                description="Optional column-value filters applied before aggregating."
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Aggregate a numeric column by a categorical grouping column.

        Args:
            rows: Flat JSON records sharing the same column names.
            group_col: Grouping column name.
            value_col: Numeric column name.
            agg_func: Aggregation function.
            round_value: Decimal rounding precision.
            top_n: Optional top-group limit.
            show_others: Whether to collapse tail groups into ``"Others"``.
            filters: Optional pre-aggregation filters.

        Returns:
            Aggregation dictionary with ``"data"`` rows.
        """
        return cast(
            dict[str, Any],
            numerical_aggregation_rows(
                rows,
                group_col=group_col,
                value_col=value_col,
                agg_func=agg_func,
                round_value=round_value,
                top_n=top_n,
                show_others=show_others,
                filters=filters,
            ),
        )

    @mcp_server.tool(annotations=_tool_annotations("KPI Summary Value"))
    def bynat_kpi(
        rows: Rows,
        column: Annotated[str, Field(description="Column to summarize.")],
        agg_func: Annotated[
            AggFunc,
            Field(description="Aggregation function for the KPI value."),
        ] = "count",
        round_value: Annotated[
            StrictInt,
            Field(ge=0, description="Decimal places for rounding."),
        ] = 2,
        filters: Annotated[
            dict[str, Any] | None,
            Field(
                description="Optional column-value filters applied before summarizing."
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Compute a single scalar KPI value for a column.

        Args:
            rows: Flat JSON records sharing the same column names.
            column: Target column name.
            agg_func: Aggregation function.
            round_value: Decimal rounding precision.
            filters: Optional pre-aggregation filters.

        Returns:
            KPI dictionary containing ``"data"`` and ``"title"``.
        """
        return cast(
            dict[str, Any],
            kpi_value_rows(
                rows,
                column=column,
                agg_func=agg_func,
                round_value=round_value,
                filters=filters,
            ),
        )

    @mcp_server.tool(annotations=_tool_annotations("Histogram Bins"))
    def bynat_bins(
        rows: Rows,
        column: Annotated[
            str, Field(description="Numeric column to bin into a histogram.")
        ],
        bins: Annotated[
            StrictInt,
            Field(ge=1, description="Number of histogram bins."),
        ] = 10,
        filters: Annotated[
            dict[str, Any] | None,
            Field(description="Optional column-value filters applied before binning."),
        ] = None,
    ) -> dict[str, Any]:
        """Compute histogram bin counts for a numeric column.

        Args:
            rows: Flat JSON records sharing the same column names.
            column: Numeric column name.
            bins: Number of bins.
            filters: Optional pre-aggregation filters.

        Returns:
            Histogram dictionary containing ``"data"`` rows.
        """
        return cast(
            dict[str, Any],
            bins_rows(rows, column=column, bins=bins, filters=filters),
        )

    @mcp_server.tool(annotations=_tool_annotations("Time Series Aggregation"))
    def bynat_time_series(
        rows: Rows,
        date_col: Annotated[str, Field(description="Date/timestamp column name.")],
        time_period: Annotated[
            str,
            Field(
                description="Pandas period alias such as 'D', 'W', 'M', 'Q', or 'Y'."
            ),
        ] = "M",
        value_col: Annotated[
            str | None,
            Field(
                description="Optional numeric column to aggregate; counts rows if null."
            ),
        ] = None,
        agg_func: Annotated[
            AggFunc,
            Field(description="Aggregation function applied per period."),
        ] = "count",
        filters: Annotated[
            dict[str, Any] | None,
            Field(description="Optional column-value filters applied before grouping."),
        ] = None,
    ) -> dict[str, Any]:
        """Aggregate records over time periods with empty periods filled in.

        Args:
            rows: Flat JSON records sharing the same column names.
            date_col: Date/timestamp column name.
            time_period: Period alias (e.g. ``"D"``, ``"W"``, ``"M"``, ``"Q"``, ``"Y"``).
            value_col: Optional numeric column to aggregate.
            agg_func: Aggregation function.
            filters: Optional pre-aggregation filters.

        Returns:
            Time-series dictionary containing ``"data"`` rows.
        """
        return cast(
            dict[str, Any],
            time_series_rows(
                rows,
                date_col=date_col,
                time_period=time_period,
                value_col=value_col,
                agg_func=agg_func,
                filters=filters,
            ),
        )

    @mcp_server.tool(annotations=_tool_annotations("Reorder Columns"))
    def bynat_reorder_columns(
        rows: Rows,
        first_cols: Annotated[
            list[str],
            Field(
                min_length=1,
                description="Ordered list of existing column names to move to the front.",
            ),
        ],
    ) -> RowsResult:
        """Move specified columns to the front of the table.

        Args:
            rows: Flat JSON records sharing the same column names.
            first_cols: Distinct column names to place first.

        Returns:
            Dictionary with reordered ``rows``.
        """
        return reorder_columns_rows(rows, first_cols=first_cols)

    @mcp_server.tool(annotations=_tool_annotations("Move Column"))
    def bynat_move_column(
        rows: Rows,
        col_to_move: Annotated[str, Field(description="Column name to reposition.")],
        col_target: Annotated[str, Field(description="Anchor column name.")],
        position: Annotated[
            MovePosition,
            Field(description="Place column 'before' or 'after' col_target."),
        ] = "after",
    ) -> RowsResult:
        """Move a column immediately before or after another column.

        Args:
            rows: Flat JSON records sharing the same column names.
            col_to_move: Column to move.
            col_target: Target anchor column.
            position: Placement relative to ``col_target`` (``before`` or ``after``).

        Returns:
            Dictionary with reordered ``rows``.
        """
        return move_column_rows(
            rows,
            col_to_move=col_to_move,
            col_target=col_target,
            position=position,
        )

    @mcp_server.tool(annotations=_tool_annotations("Hierarchical Statistics"))
    def bynat_hierarchical_stats(
        rows: Rows,
        target: Annotated[str, Field(description="Target column to summarize.")],
        group: GroupCols,
        strategy: Annotated[
            FillStrategy,
            Field(description="Summary statistic: 'median', 'mean', or 'mode'."),
        ] = "median",
        tie_breaker: Annotated[
            ModeTieBreaker,
            Field(description="Tie-breaking rule for mode."),
        ] = "sorted",
    ) -> dict[str, Any]:
        """Compute hierarchical group summary statistics for a column.

        Args:
            rows: Flat JSON records sharing the same column names.
            target: Column to summarize.
            group: Single grouping column or ordered hierarchy list.
            strategy: Summary statistic (``median``, ``mean``, or ``mode``).
            tie_breaker: Mode tie-breaking rule (``sorted`` or ``first``).

        Returns:
            Dictionary with ``stats`` entries.
        """
        return hierarchical_stats_rows(
            rows,
            target=target,
            group=group,
            strategy=strategy,
            tie_breaker=tie_breaker,
        )

    @mcp_server.tool(annotations=_tool_annotations("Fill Missing From Reference"))
    def bynat_fill_missing_from(
        rows: Rows,
        reference_rows: Rows,
        target: Annotated[str, Field(description="Target column to fill.")],
        group: Annotated[
            str | list[str] | None,
            Field(description="Optional grouping column or hierarchy list."),
        ] = None,
        match_cols: Annotated[
            list[str] | None,
            Field(
                description="Optional exact-match key columns shared by both tables."
            ),
        ] = None,
        strategy: Annotated[
            FillStrategy,
            Field(description="Imputation statistic: 'median', 'mean', or 'mode'."),
        ] = "median",
        min_samples: Annotated[
            StrictInt,
            Field(
                ge=1, description="Minimum observed rows required in reference group."
            ),
        ] = 1,
        fallback_global: Annotated[
            StrictBool,
            Field(description="Fall back to reference global statistic."),
        ] = False,
        tie_breaker: Annotated[
            ModeTieBreaker,
            Field(description="Tie-breaking rule for mode imputation."),
        ] = "sorted",
    ) -> FillMissingResult:
        """Fill missing values in ``rows`` using statistics from ``reference_rows``.

        Args:
            rows: Target table with missing values.
            reference_rows: Reference table supplying observed statistics.
            target: Column to impute.
            group: Optional hierarchy grouping column(s).
            match_cols: Optional exact-match key columns.
            strategy: Imputation statistic.
            min_samples: Minimum observed reference rows per group.
            fallback_global: Whether to fall back to the reference global statistic.
            tie_breaker: Mode tie-breaking strategy.

        Returns:
            Dictionary with ``rows``, ``filled_count``, and ``remaining_nulls``.
        """
        return fill_missing_from_rows(
            rows,
            reference_rows=reference_rows,
            target=target,
            group=group,
            match_cols=match_cols,
            strategy=strategy,
            min_samples=min_samples,
            fallback_global=fallback_global,
            tie_breaker=tie_breaker,
        )

    @mcp_server.tool(annotations=_tool_annotations("Run Batch Pipeline"))
    def bynat_pipeline(
        rows: Rows,
        steps: Annotated[
            list[dict[str, Any]],
            Field(
                min_length=1,
                max_length=MAX_PIPELINE_STEPS,
                description=(
                    f"1 to {MAX_PIPELINE_STEPS} ordered step objects "
                    "{'op': '<name>', 'args': {...}} executed without sending rows "
                    "back between steps. Supported ops: rename_dots, "
                    "rename_by_substring, drop_by_substring, reorder_columns, "
                    "move_column, fill_missing, fill_missing_from, find_outliers, "
                    "extract_keywords, truncate_text, categorize_by_reference, "
                    "hierarchical_stats, distribution, aggregate, kpi, bins, "
                    "time_series, profile, suggest_rules, validate. Summary steps "
                    "record results without replacing current rows."
                ),
            ),
        ],
    ) -> PipelineResult:
        """Execute multiple cleaning, analytics, and validation steps in one call.

        Steps returning ``rows`` replace the working table for subsequent steps.
        Summary steps (``hierarchical_stats``, ``distribution``, ``aggregate``,
        ``kpi``, ``bins``, ``time_series``, ``profile``, ``suggest_rules``,
        ``validate``) leave the working table unchanged so chaining can continue.
        If a step leaves zero rows and another step follows, an error is raised.

        Args:
            rows: Flat JSON records sharing the same column names.
            steps: Ordered list of ``{"op": ..., "args": {...}}`` step specs.

        Returns:
            Dictionary with final ``rows`` and compact per-step ``steps`` summaries.
        """
        return pipeline_rows(rows, steps=steps)

    @mcp_server.resource("bynat://validation-schema-guide")
    def validation_schema_guide() -> str:
        """Return the concise reference guide for JSON validation schemas.

        Returns:
            Markdown guide describing supported ``bynat_validate`` rules.
        """
        return VALIDATION_SCHEMA_GUIDE

    @mcp_server.prompt()
    def clean_table(goal: str = "profile, validate, and clean the table") -> str:
        """Guide an agent through a complete bynat cleaning workflow.

        Args:
            goal: Description of the desired cleaning outcome.

        Returns:
            Step-by-step prompt instructing the agent how to chain MCP tools.
        """
        return (
            f"Clean the provided JSON table with goal: {goal}.\n"
            "1. Call `bynat_profile` to inspect row counts, missing values, types, and duplicates.\n"
            "2. Call `bynat_suggest_rules` to draft a starter validation schema.\n"
            "3. Review and adjust the schema, then call `bynat_validate`.\n"
            "4. Apply targeted cleaning tools (`bynat_rename_dots`, `bynat_rename_by_substring`, "
            "`bynat_fill_missing`, `bynat_find_outliers`, `bynat_extract_keywords`, `bynat_truncate_text`).\n"
            "5. Re-run `bynat_profile` and `bynat_validate` on the returned rows and summarize changes."
        )

    @mcp_server.prompt()
    def audit_table(focus: str = "missing values, duplicates, and outliers") -> str:
        """Guide an agent through a read-only data quality audit.

        Args:
            focus: Quality dimensions to emphasize during the audit.

        Returns:
            Step-by-step audit prompt using non-modifying MCP tools.
        """
        return (
            f"Audit the provided JSON table focusing on: {focus}.\n"
            "1. Call `bynat_profile` to summarize completeness, types, and duplicates.\n"
            "2. Call `bynat_suggest_rules` and inspect the inferred constraints for anomalies.\n"
            "3. For numeric columns with a valid grouping column, call `bynat_find_outliers` with `action='flag'`.\n"
            "4. Use `bynat_distribution` or `bynat_kpi` to check skew and unexpected categories.\n"
            "5. Report findings without modifying rows."
        )

    return mcp_server


server = build_server() if _MCP_AVAILABLE else None


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for ``bynat-mcp``.

    Args:
        argv: Optional argument list; defaults to ``sys.argv[1:]``.

    Returns:
        Parsed CLI namespace.
    """
    parser = argparse.ArgumentParser(
        prog="bynat-mcp",
        description="Run the local bynat MCP server.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="MCP transport protocol (default: stdio).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host bind address for streamable-http (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for streamable-http (default: 8000).",
    )
    parser.add_argument(
        "--stateless",
        action="store_true",
        default=False,
        help="Run streamable-http in stateless mode.",
    )
    args = parser.parse_args(argv)
    if not (1 <= args.port <= 65535):
        parser.error("--port must be between 1 and 65535.")
    return args


def main(argv: list[str] | None = None) -> None:
    """Run the bynat MCP server over stdio or Streamable HTTP.

    Args:
        argv: Optional CLI argument list.

    Raises:
        ImportError: If the optional ``mcp`` extra is not installed.
    """
    args = _parse_args(argv)
    use_default = args.host == "127.0.0.1" and args.port == 8000 and not args.stateless
    if use_default and server is not None:
        app = server
    else:
        app = build_server(
            host=args.host,
            port=args.port,
            stateless_http=args.stateless,
        )
    app.run(transport=args.transport)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
