"""The `df.bynat` pandas accessor for plain `pandas.DataFrame` objects.

This module owns pandas registration, the accessor class, and the
accessor-specific adaptation of profiling output. Every transformation is
delegated to the functional packages (`cleaning`, `profiling`, `caching`);
no domain algorithm lives here.
"""

import os
from typing import TYPE_CHECKING, Any, cast, get_type_hints

import pandas as pd

from bynat._internal import is_named_type_from_module
from bynat.analytics._insights import (
    AnalyticsOrient,
    build_bins,
    build_categorical_distribution,
    build_kpi_value,
    build_numerical_aggregation,
    build_time_series,
)
from bynat.caching._registry import resolve_cache_manager
from bynat.cleaning import _columns, _stats, _text
from bynat.cleaning._writers import IfExists, JsonOrient, write_json, write_sql
from bynat.cleaning.enrich import _currency, _geocode, _nlp, _translate
from bynat.profiling._builders import ProfileReport, build_report

from ._binding import _cached_frame_method, _frame_method

if TYPE_CHECKING:
    # The registry declares CacheManager as Any; the public module owns the class.
    from bynat.caching import CacheManager
    from bynat.profiling.report import ProfileReportDict
else:
    from bynat.caching._registry import CacheManager
    # R2 forbids importing the public bynat.profiling.report module here.
    # Bind the same TypedDict from the already-imported ProfileReport model so
    # string annotations resolve under get_type_hints(); static checkers use
    # the TYPE_CHECKING import above and keep the precise type.
    ProfileReportDict = get_type_hints(ProfileReport.to_dict)["return"]

__all__ = ['BynatAccessor']


def profile(
    df: pd.DataFrame,
    *columns: Any,
    output_type: Any = None,
) -> 'ProfileReport | ProfileReportDict | pd.DataFrame':
    """Generate a structured data quality profile for a DataFrame.

    Computes dataset-wide metrics (row count, column count, total cells, missing
    cell count and proportion, duplicate row count and proportion using
    ``keep='first'`` semantics, empty column count, memory usage, and dtype
    distribution) alongside per-column profiles (declared dtype, inferred type,
    analytical kind, non-null count, missing count/proportion, distinct
    count/proportion, uniqueness flag, and kind-specific descriptive statistics).

    Notes:
        - This function never mutates the input DataFrame ``df``.
        - Duplicate rows are counted using ``keep='first'`` semantics: the first
          occurrence of a unique row is not counted, and each subsequent identical
          row is counted as a duplicate.
        - Columns containing unhashable values (e.g., ``list``, ``dict``, ``set``)
          are handled safely via deterministic key normalization.
        - Unavailable or inapplicable statistics (such as ``std`` for a single
          observation or ``outliers_count`` when ``count < 5``) are represented
          as ``None``.
        - Column metrics are always computed over the selected columns, so
          proportions are relative to the profiled subset rather than the
          whole frame.

    Args:
        df (pd.DataFrame): The DataFrame (or ``BaseData`` instance) to profile.
        *columns: Optional column name(s) to restrict profiling to a subset of
            columns. Can be passed as positional arguments
            (``profile(df, 'col1', 'col2')``) or as a single collection
            (``profile(df, ['col1', 'col2'])``). When omitted, all columns in
            ``df`` are profiled.
        output_type (type | None, optional): Desired return type for the report:
            - ``None`` (default) or :class:`ProfileReport`: returns a
              :class:`ProfileReport` instance.
            - ``dict``: returns ``report.to_dict()`` (nested Python ``dict``).
            - ``pandas.DataFrame``: returns ``report.to_dataframe()`` (one row
              per profiled column).
            - :class:`~bynat.cleaning.base.BaseData` (or subclass): returns the
              summary DataFrame wrapped in that ``BaseData`` class.

    Returns:
        ProfileReport | ProfileReportDict | pd.DataFrame | BaseData: The generated
        data quality report in the requested ``output_type``.

    Raises:
        TypeError: If ``df`` is not a ``pandas.DataFrame`` or if ``output_type``
            is not one of the supported types.
        KeyError: If any column specified in ``*columns`` does not exist in ``df``.

    Example:
    ```
        import bynat
        import pandas as pd

        df = pd.DataFrame({
            "age": [25, 30, None, 40, 30],
            "city": ["Cairo", "Alex", "Cairo", "Giza", "Alex"],
        })

        # Via pandas accessor
        report = df.bynat.profile()
        print(report.dataset.missing_count)
        print(report.columns["age"].stats["median"])

        # Export as a summary DataFrame or dictionary
        summary_df = df.bynat.profile(output_type=pd.DataFrame)
        summary_dict = df.bynat.profile("age", output_type=dict)
    ```
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"Expected a pandas DataFrame, got {type(df).__name__}")

    is_basedata = is_named_type_from_module(output_type, "BaseData", "bynat.cleaning.base")

    if output_type not in (None, ProfileReport, dict, pd.DataFrame) and not is_basedata:
        raise TypeError(
            f"Unsupported output_type: {output_type}. Expected None, ProfileReport, "
            "dict, or pandas.DataFrame."
        )

    report = build_report(df, columns)

    if is_basedata:
        return cast(pd.DataFrame, output_type(data = report.to_dataframe()))
    if output_type is dict:
        return report.to_dict()
    if output_type is pd.DataFrame:
        return report.to_dataframe()
    return report


def _reject_inplace(method_name: str, kwargs: dict[str, Any]) -> None:
    """Reject the reserved `inplace` keyword on non-mutating analytics methods.

    Args:
        method_name (str): Accessor method name used in the error message.
        kwargs (dict[str, Any]): Caller keyword arguments to inspect.

    Raises:
        TypeError: If `kwargs` contains `inplace`, so it can never leak into
            an analyzer response as metadata.
    """
    if "inplace" in kwargs:
        raise TypeError(f"{method_name}() got an unexpected keyword argument 'inplace'")


def _get_categorical_distribution(
    df: pd.DataFrame,
    x_col: str,
    top_n: int | None = None,
    show_others: bool = False,
    filters: dict[str, Any] | None = None,
    rules: list[dict[str, Any]] | None = None,
    orient: AnalyticsOrient = "records",
    **kwargs: Any,
) -> dict[str, Any]:
    """Return distribution counts for a categorical column.

    Rows are counted with `value_counts()` and returned in descending
    count order. With `show_others=True` the rows beyond `top_n` are
    collapsed into a single `"Others"` row carrying `is_others=True` and
    an `others_breakdown` list of the collapsed `{"x", "y"}` rows; the
    retained rows get `is_others=False` and `others_breakdown=None`.
    `show_others` has no effect when `top_n` is None or the number of
    categories does not exceed it.

    Notes:
        - An empty filtered frame returns `{"data": []}`. A missing
          `x_col` also returns `{"data": []}` and is logged as a warning.
        - The response `data` value is `DataFrame.to_dict(orient=orient)`,
          so `orient` changes the shape of every row mapping.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        x_col (str): Categorical column to aggregate.
        top_n (int | None): Optional limit for top categories. Defaults to
            None (no limit).
        show_others (bool): If True, collapse categories outside `top_n`
            into an `"Others"` row with a breakdown payload. Defaults to
            False.
        filters (dict[str, Any] | None): Optional pre-aggregation filters.
            Defaults to None.
        rules (list[dict[str, Any]] | None): Optional computed rules applied to the result.
            Defaults to None.
        orient (str): Output orientation for `DataFrame.to_dict`.
            Defaults to `"records"`.
        **kwargs: Extra metadata merged into the returned response object.

    Returns:
        dict[str, Any]: Response object with a `"data"` key containing the
        serialized distribution rows, plus any `kwargs` entries.


    Raises:
        TypeError: If `df` is not a `pandas.DataFrame`.

    Example:
    ```
        analyzer.get_categorical_distribution(
            x_col="country",
            top_n=10,
            filters={"contract_type": "Permanent"}
        )
    ```


    """
    _reject_inplace("get_categorical_distribution", kwargs)
    if not isinstance(df, pd.DataFrame):
        raise TypeError("dataframe must be a pandas DataFrame.")
    return build_categorical_distribution(
        df.copy(),

        x_col,
        top_n=top_n,
        show_others=show_others,
        filters=filters,
        rules=rules,
        orient=orient,
        **kwargs,
    )


def _get_numerical_aggregation(
    df: pd.DataFrame,
    x_col: str,
    y_col: str,
    agg_func: str = "mean",
    round_value: int = 2,
    top_n: int | None = None,
    show_others: bool = False,
    filters: dict[str, Any] | None = None,
    rules: list[dict[str, Any]] | None = None,
    orient: AnalyticsOrient = "records",
    **kwargs: Any,
) -> dict[str, Any]:
    """Aggregate a numeric column by category.

    Rows with a null `y_col` are dropped before grouping, and the groups
    are returned sorted by aggregated value in descending order. Numeric
    results are rounded to `round_value` decimals. With
    `show_others=True` the groups beyond `top_n` are collapsed into one
    `"Others"` row whose value is recomputed from the underlying rows (not
    summed from the rounded group values) and whose `others_breakdown`
    lists the collapsed `{"x", "y"}` rows; the retained rows get
    `is_others=False` and `others_breakdown=None`.

    Notes:
        - An empty filtered frame returns `{"data": []}`. A missing
          `x_col` or `y_col`, or a failing `agg_func`, also returns
          `{"data": []}` and is logged as a warning.
        - `round_value` is applied to the group values and, separately, to
          the recomputed `"Others"` value.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        x_col (str): Grouping column.
        y_col (str): Numeric column to aggregate.
        agg_func (str): Aggregation function name (common values: `mean`, `sum`, `median`, `min`, `max`, `count`). Defaults to `"mean"`.
        round_value (int): Decimal places used when the aggregated value is
            numeric. Defaults to 2.
        top_n (int | None): Optional cap for highest `y` rows. Defaults to
            None (no cap).
        show_others (bool): If True, collapse categories outside `top_n`
            into an `"Others"` row while preserving a breakdown payload.
            Defaults to False.
        filters (dict[str, Any] | None): Optional filters applied before aggregation.
            Defaults to None.
        rules (list[dict[str, Any]] | None): Optional computed rules on output rows.
            Defaults to None.
        orient (str): Output orientation for `DataFrame.to_dict`.
            Defaults to `"records"`.
        **kwargs: Extra metadata merged into the returned response object.

    Returns:
        dict[str, Any]: Response object with a `"data"` key containing the
        serialized aggregation rows, plus any `kwargs` entries.



    Raises:
        TypeError: If `df` is not a `pandas.DataFrame`.

    """
    _reject_inplace("get_numerical_aggregation", kwargs)
    if not isinstance(df, pd.DataFrame):
        raise TypeError("dataframe must be a pandas DataFrame.")
    return build_numerical_aggregation(
        df.copy(),

        x_col,
        y_col,
        agg_func=agg_func,
        round_value=round_value,
        top_n=top_n,
        show_others=show_others,
        filters=filters,
        rules=rules,
        orient=orient,
        **kwargs,
    )


def _get_time_series(
    df: pd.DataFrame,
    date_col: str,
    time_period: str = "M",
    num_col: str | None = None,
    agg_func: str = "count",
    filters: dict[str, Any] | None = None,
    rules: list[dict[str, Any]] | None = None,
    orient: AnalyticsOrient = "records",
    **kwargs: Any,
) -> dict[str, Any]:
    """Build a time-series aggregation from a date/datetime column.

    The date column is parsed with `pd.to_datetime(errors="coerce")` and
    rows whose date is missing or unparseable are dropped. timezone-aware
    values are converted to naive local time before bucketing. The result
    is reindexed onto a complete date range between the first and last
    bucket, so gaps appear as rows with `y=0`, and the `x` labels are
    sorted ascending.

    Notes:
        Accepted `time_period` values (matched case-insensitively):
        - `M`: Monthly buckets (`YYYY-MM`)
        - `Y`: Yearly buckets (`YYYY`)
        - `H`: Hourly Buckets (`YYYY-MM-DD HH:00`)
        - Any other value: Daily buckets (`YYYY-MM-DD`)

        With `num_col` set and `agg_func != "count"`, the numeric column is
        aggregated per bucket and rounded to whole numbers. Otherwise the
        bucket row count is used. An empty frame returns `{"data": []}`.
        A missing `date_col` or `num_col`, or a failing `agg_func`, also
        returns `{"data": []}` and is logged as a warning.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        date_col (str): Source datetime/date column used for time bucketing.
        time_period (str): Time bucket granularity. Defaults to `"M"`.
        num_col (str | None): Optional numeric column for non-count
            aggregation. Defaults to None (count rows).
        agg_func (str): Aggregation function for `num_col` (common values: `mean`, `sum`, `median`, `min`, `max`, `count`). Defaults to
            `"count"`.
        filters (dict[str, Any] | None): Optional filters applied before aggregation.
            Defaults to None.
        rules (list[dict[str, Any]] | None): Optional computed rules on output rows.
            Defaults to None.
        orient (str): Output orientation for `DataFrame.to_dict`.
            Defaults to `"records"`.
        **kwargs: Extra metadata merged into the returned response object.

    Returns:
        dict[str, Any]: Response object with a `"data"` key containing the
        serialized time-series rows, plus any `kwargs` entries.



    Raises:
        TypeError: If `df` is not a `pandas.DataFrame`.

    """
    _reject_inplace("get_time_series", kwargs)
    if not isinstance(df, pd.DataFrame):
        raise TypeError("dataframe must be a pandas DataFrame.")
    return build_time_series(
        df.copy(),

        date_col,
        time_period=time_period,
        num_col=num_col,
        agg_func=agg_func,
        filters=filters,
        rules=rules,
        orient=orient,
        **kwargs,
    )


def _get_kpi_value(
    df: pd.DataFrame,
    column: str,
    agg_func: str = "count",
    round_value: int = 2,
    filters: dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Compute a single KPI metric.

    With `agg_func="count"` the value is the number of filtered rows and
    `column` is only used as the default title. Otherwise the value is
    `data[column].agg(agg_func)`; a missing column, a failing aggregation,
    or a non-scalar result yields `None` (each logged as a warning).
    NumPy scalars are converted to Python scalars, a null
    value becomes `None`, a float is rounded to `round_value` when that is
    non-zero, and other numeric values are converted to `int`.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        column (str): Source column used when `agg_func` is not `count`.
            Also the default card title.
        agg_func (str): Aggregation function name (common values: `mean`, `sum`, `median`, `min`, `max`, `count`); `count` uses row count.
            Defaults to `"count"`.
        round_value (int): Decimal places used when the KPI result is a
            floating-point value. A value of 0 skips rounding. Defaults
            to 2.
        filters (dict[str, Any] | None): Optional filters applied before KPI
            computation. Defaults to None.
        **kwargs: Optional metadata fields for the response card. `title`
            customizes the KPI title and is removed from the extra
            metadata; every other entry is copied into the card.

    Returns:
        dict[str, Any]: KPI payload containing `"data"`, `"title"`, and
        any additional metadata.



    Raises:
        TypeError: If `df` is not a `pandas.DataFrame`.

    """
    _reject_inplace("get_kpi_value", kwargs)
    if not isinstance(df, pd.DataFrame):
        raise TypeError("dataframe must be a pandas DataFrame.")
    return build_kpi_value(
        df.copy(),

        column,
        agg_func=agg_func,
        round_value=round_value,
        filters=filters,
        **kwargs,
    )


def _get_bins(
    df: pd.DataFrame,
    col: str,
    bins: int = 10,
    filters: dict[str, Any] | None = None,
    rules: list[dict[str, Any]] | None = None,
    orient: AnalyticsOrient = "records",
    **kwargs: Any,
) -> dict[str, Any]:
    """Create histogram bins for a numeric column.

    The column is coerced with `pd.to_numeric(errors="coerce")` and nulls
    are dropped, so non-numeric text is ignored rather than raising. Bins
    come from `numpy.histogram`, and each row's `x` label is the
    `"<lower>-<upper>"` bin range formatted to two decimals.

    Notes:
        - An empty filtered frame, a non-positive or non-integer `bins`
          (booleans included), or no numeric values returns
          `{"data": []}`. A missing `col` also returns `{"data": []}` and
          is logged as a warning.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        col (str): Numeric source column.
        bins (int): Number of histogram bins. Defaults to 10.
        filters (dict[str, Any] | None): Optional filters applied before binning.
            Defaults to None.
        rules (list[dict[str, Any]] | None): Optional computed rules on output rows.
            Defaults to None.
        orient (str): Output orientation for `DataFrame.to_dict`.
            Defaults to `"records"`.
        **kwargs: Extra metadata merged into the returned response object.

    Returns:
        dict[str, Any]: Response object with a `"data"` key containing the
        serialized histogram rows, plus any `kwargs` entries.



    Raises:
        TypeError: If `df` is not a `pandas.DataFrame`.

    """
    _reject_inplace("get_bins", kwargs)
    if not isinstance(df, pd.DataFrame):
        raise TypeError("dataframe must be a pandas DataFrame.")
    return build_bins(
        df.copy(),

        col,
        bins=bins,
        filters=filters,
        rules=rules,
        orient=orient,
        **kwargs,
    )



def _save_to_json(
    df: pd.DataFrame,
    file_path: str | os.PathLike,
    orient: JsonOrient = 'records',
    append: bool = False,
    force_ascii: bool = False,
    indent: int = 4,
) -> None:
    """Save the dataframe to a JSON file only when content has changed.

    Notes:
        Before writing, the method compares the current dataframe payload to
        the existing file contents when possible. This avoids unnecessary
        rewrites and keeps the output directory stable across unchanged runs.
        Datetime columns are serialized as `%Y-%m-%d %H:%M:%S` strings to
        keep the JSON output human-readable and stable across environments.
        Paths without a directory component, such as `output.json`, are
        written to the current working directory.

        The input `df` is never modified; datetime values are reformatted on
        an internal copy. An existing file that cannot be read for comparison
        is overwritten, except with `append=True`, where an unreadable file
        raises instead of being destroyed. Missing parent directories are
        created.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        file_path (str | os.PathLike): Destination JSON file path.
        orient (str): JSON orientation passed to `pandas.DataFrame.to_json`.
            Defaults to `"records"`.
        append (bool): If True and the target file exists, appends current
            rows to the existing JSON data and removes duplicate rows before
            writing. Duplicate detection compares list and dictionary cell
            values by their JSON content. Defaults to False.
        force_ascii (bool): Whether to escape non-ASCII characters in the
            output. Defaults to False.
        indent (int): Indentation width used when writing to disk. Defaults
            to 4.

    Raises:
        ValueError: If `file_path` is empty, or if `append=True` and the
            existing file cannot be read with the given `orient`.

    """
    file_path = os.fspath(file_path).strip() if file_path is not None else ""

    if not file_path:
        raise ValueError("file_path cannot be empty.")

    write_json(
        df,
        file_path,
        orient = orient,
        append = append,
        force_ascii = force_ascii,
        indent = indent,
    )


def _save_to_sql(
    df: pd.DataFrame,
    table_name: str,
    database_type: str,
    database_user: str,
    database_password: str,
    database_host: str,
    database_port: str,
    database_name: str,
    database_driver: str | None = None,
    columns_types: dict | None = None,
    chunk_size: int | None = None,
    fast_executemany: bool = False,
    if_exists: IfExists = 'append',
    index: bool = False,
) -> None:
    """Save the dataframe to a SQL database table using SQLAlchemy. Requires the `sql` extra (`pip install 'bynat[sql]'`) plus a driver for the database URL.

    Notes:
        The method supports standard SQLAlchemy URL styles and includes
        dedicated handling for SQL Server drivers and SQLite paths. For
        SQL Server, `database_driver` is required and is URL-encoded.
        For SQLite, only `database_name` is required.

        Credentials are URL-encoded before being placed in the connection
        URL. Timezone-aware datetime columns are converted to naive datetimes
        on an internal copy, so the input `df` is never modified. The engine
        is disposed of after the write, whether it succeeds or fails.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        table_name (str): The name of the SQL table to write to.
        database_type (str): SQLAlchemy dialect/driver, for example
            `"postgresql+psycopg2"`, `"mysql+pymysql"`, `"mssql+pyodbc"`,
            or `"sqlite"`.
        database_user (str): Database username.
        database_password (str): Database password.
        database_host (str): Database host address.
        database_port (str): Database port.
        database_name (str): Database/schema name, or SQLite file path. The
            special value `":memory:"` targets an in-memory SQLite database.
        database_driver (str | None): ODBC driver name for SQL Server
            dialects. Defaults to None.
        columns_types (dict | None): Optional SQLAlchemy dtype mapping to
            control target SQL column types. Defaults to None.
        chunk_size (int | None): Optional number of rows per write chunk.
            Defaults to None (single batch).
        fast_executemany (bool): Enables `fast_executemany` for SQL Server
            pyodbc connections when supported. Defaults to False.
        if_exists (str): How to behave if the table already exists.
            Options: 'fail', 'replace', 'append'. Defaults to 'append'.
        index (bool): Whether to write the DataFrame index as a SQL column.
            Defaults to False.

    Raises:
        ValueError: If `table_name` or `database_type` is empty, if
            `if_exists` is not one of 'fail', 'replace', or 'append', or if
            the credentials required by the selected dialect are missing
            (`database_name` for SQLite, `database_driver` and all
            connection fields for SQL Server).
        ImportError: If the optional `SQLAlchemy` dependency is not
            installed.

    Example:
    ```
        df.save_to_sql(
            table_name="cleaned_search_data",
            database_type="postgresql+psycopg2",
            database_user="postgres",
            database_password="secret",
            database_host="localhost",
            database_port="5432",
            database_name="analytics_db",
            if_exists="replace",
            index=False
        )
    ```

    """
    db_type = str(database_type or '').strip().lower()
    db_user = str(database_user or '').strip()
    db_pass = str(database_password or '').strip()
    db_host = str(database_host or '').strip()
    db_port = str(database_port or '').strip()
    db_name = str(database_name or '').strip()
    db_driver = str(database_driver or '').strip() or None
    table_name = str(table_name or '').strip()

    if not table_name:
        raise ValueError("table_name cannot be empty.")

    if if_exists not in ['fail', 'replace', 'append']:
        raise ValueError(f"Invalid if_exists value '{if_exists}'. Use 'fail', 'replace', or 'append'.")

    if not db_type:
        raise ValueError("database_type cannot be empty.")

    write_sql(
        df,
        table_name,
        db_type,
        db_user,
        db_pass,
        db_host,
        db_port,
        db_name,
        db_driver,
        columns_types,
        chunk_size,
        fast_executemany,
        if_exists,
        index,
    )


@pd.api.extensions.register_dataframe_accessor("bynat")
class BynatAccessor:
    """bynat cleaning, enrichment, and export methods for any `pandas.DataFrame`.

    Notes:
        Every transformation returns a new DataFrame and leaves the original
        untouched by default. The in-place capable transformations accept
        `inplace` with the same calling convention as the corresponding
        `BaseData` method (same parameter kind and positional slot);
        `inplace=True` mutates the wrapped DataFrame in place and returns `None`
        (or the hierarchical statistics DataFrame for `handle_outliers`,
        `drop_outliers`, `fill_missing`, and `fill_missing_from` when
        `get_hierarchical_stats=True`), while `inplace=False` leaves the
        original untouched. Cached methods (translation, geocoding, currency
        conversion, and NLP) use one shared `CacheManager` per cache directory:
        the `BYNAT_CACHE_DIR` environment variable or the default directory,
        unless `with_cache(...)` selects another one.

    Example:
    ```
        import bynat
        import pandas as pd

        df = pd.DataFrame({"user.name": ["Ada"], "status": ["مكتمل"]})

        df = df.bynat.rename_all_DOTS()
        df = df.bynat.with_cache("cache").translate_categorical_column("status")
    ```
    """

    def __init__(self, pandas_obj: pd.DataFrame, cache_manager: CacheManager | None = None) -> None:
        """Bind the accessor to a frame and an optional cache manager.

        Notes:
            pandas constructs the accessor with only the frame; the cache
            manager is supplied by `with_cache(...)`. A None manager is
            resolved lazily to the shared manager for the default directory on
            first cached call.

        Args:
            pandas_obj (pd.DataFrame): Frame the accessor wraps. It is stored
                by reference, so `inplace=True` mutates this object.
            cache_manager (CacheManager | None): Manager for cached methods.
                Defaults to None.
        """
        self._obj = pandas_obj
        self._cache_manager = cache_manager

    @property
    def cache_manager(self) -> CacheManager:
        """The `CacheManager` used by cached methods, created on first use.

        The manager is stored on the accessor, so every cached method bound to
        this frame shares it. `with_cache(...)` supplies an explicit manager or
        a cache directory; otherwise the shared manager for the default
        directory is resolved on first access.

        Returns:
            CacheManager: The manager for this accessor's cache directory.
        """
        if self._cache_manager is None:
            self._cache_manager = resolve_cache_manager(None)

        return self._cache_manager

    def with_cache(self, cache: str | os.PathLike | CacheManager | None) -> "BynatAccessor":
        """Return an accessor for the same frame that caches in another place.

        Args:
            cache (str | os.PathLike | CacheManager | None): A cache directory
                (resolved to its shared manager), an explicit manager, or None
                for the default directory.

        Returns:
            BynatAccessor: An accessor bound to that cache.
        """
        manager = resolve_cache_manager(cache)
        return BynatAccessor(self._obj, cache_manager = manager)

    def clear_cache_for_column(self, func_name: str, target_col: str) -> None:
        """Delete a cached column bucket for one of the cached methods.

        Args:
            func_name (str): Name of the cached method.
            target_col (str): Nested cache key to remove, usually a column name.
        """
        self.cache_manager.delete_column_cache(func_name, target_col)

    drop_by_substring = _frame_method(
        _columns.drop_by_substring, inplace = True,
        doc = """Drop all columns that contain a specific substring within their names.

        Columns are matched with a plain ``substring in col`` test, so the value is
        literal text rather than a regular expression. A column whose name does not
        contain `substring` is kept unchanged. When no column matches, a copy of
        `df` is returned rather than `df` itself.

        Args:
            substring (str): The text to search for; any column containing this
                string will be removed.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe without the matching columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Example:
        ```
            Column Removal:
                'user_id'         ->  (dropped)
                'user_metadata'   ->  (dropped)
                'created_at'      ->  'created_at' (kept)

            Usage:
                df.bynat.drop_by_substring("user")
        ```""",
    )
    drop_CLASS_columns = _frame_method(
        _columns.drop_CLASS_columns, inplace = True,
        doc = """Drop all columns that contain the substring "__CLASS__" from the data.

        Equivalent to `df.bynat.drop_by_substring("__CLASS__")`; the marker is matched
        literally.

        Args:
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe without the matching columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Example:
        ```
            Column Removal:
                'metadata.__CLASS__'  ->  (dropped)
                'object.__CLASS__id'  ->  (dropped)
                'user_name'           ->  'user_name' (kept)

            Usage:
                df.bynat.drop_CLASS_columns()
        ```""",
    )
    rename_by_substring = _frame_method(
        _columns.rename_by_substring, inplace = True,
        doc = """Rename columns by replacing a specific substring with a new one.

        Args:
            old_substring (str): The text to search for within the column names.
                Matched literally and replaced everywhere it occurs.
            new_substring (str): The text to replace the old substring with.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe with renamed columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            Columns without the substring are kept unchanged, and when no column name contains `old_substring` a copy of the input is returned.

        Example:
        ```
            Column Transformation:
                'user_display_name'  ->  'user_name'
                'post_display_name'  ->  'post_name'
                'created_at'         ->  'created_at' (unchanged)

            Usage:
                df.bynat.rename_by_substring("display_name", "name")
        ```""",
    )
    rename_all_DOTS = _frame_method(
        _columns.rename_all_DOTS, inplace = True,
        doc = """Replace dots in column names with a unified separator.

        Args:
            unified_separator (str): The new string to replace dots with.
                Defaults to "_".
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe with renamed columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            Column names without a dot are kept unchanged.

        Example:
        ```
            Column Transformation:
                'location.display_name'  ->  'location_display_name'
                'user.id'                ->  'user_id'
                'status'                 ->  'status' (unchanged)

            Usage:
                df.bynat.rename_all_DOTS(unified_separator = "_")
        ```""",
    )
    reorder_columns = _frame_method(
        _columns.reorder_columns, inplace = True,
        doc = """Reorder the dataframe by moving a specified list of columns to the front.

        Any columns not mentioned in `first_cols` will be appended to the end
        preserving their original relative order.

        Args:
            first_cols (tuple): Column names that should appear first. Names that
                are not present in `df.columns` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe with reordered columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            Unlisted columns keep their relative order at the end, and when none of `first_cols` exist a copy of the input is returned.

        Example:
        ```
            Initial Columns: ['C', 'A', 'D', 'B']

            Operation: df.bynat.reorder_columns('A', 'B')
            Result:    ['A', 'B', 'C', 'D']

            Usage:
                df.bynat.reorder_columns("id", "timestamp")
        ```""",
    )
    melt_transform_pivot = _frame_method(
        _columns.melt_transform_pivot, inplace = True,
        doc = """Reshape, transform, and pivot selected columns back to wide form.

        Notes:
            This helper is useful when the same vectorized operation should be
            applied to several value columns through one temporary long-form
            series. Duplicate identifier/value-column pairs are resolved with
            `aggfunc`, so the output can have fewer rows than the input and has a
            fresh RangeIndex. By default, the method pivots back using `id_vars`
            as rows and the melted variable column (`var_name`) as output columns.
            Use `pivot_index` and `pivot_columns` only when you want a different
            pivot layout from the melted dataframe.

            With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place.

        Args:
            id_vars (list | str): Column(s) to use as identifier variables.
            value_vars (list | str | None): Column(s) to unpivot. If None, uses all columns
                that are not set as `id_vars`.
            transform_func (Callable | None): Function applied to the melted
                value series before pivoting back. The function should accept a
                pandas Series and return a same-length array-like or Series.
                Defaults to None.
            aggfunc (str | callable): Aggregation function to use when pivoting back
                in case of duplicate identifiers. Defaults to 'first'.
            var_name (str): Name to use for the 'variable' column. Defaults to 'variable_name'.
            value_name (str): Name to use for the 'value' column. Defaults to 'variable_value'.
            pivot_index (list | str | None): Column(s) from the melted dataframe
                to use as pivot index. Allowed columns are `id_vars` and
                `var_name`. Defaults to `id_vars`, unless `pivot_columns` is
                provided, then it uses the remaining `id_vars` plus `var_name`.
            pivot_columns (list | str | None): Column(s) from the melted
                dataframe to use as pivot columns. Allowed columns are `id_vars`
                and `var_name`. Defaults to `var_name`.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            **kwargs: Additional keyword arguments to pass to `transform_func`.

        Returns:
            With `inplace=False` (default), a new, reshaped dataframe; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            TypeError: If a column argument has an invalid type, if `aggfunc`
                is invalid, or if `transform_func` is provided but is not
                callable.
            ValueError: If `id_vars`, `value_vars`, `var_name`, or
                `value_name` is invalid, if identifier/value/pivot columns
                overlap incorrectly, or if `transform_func` returns invalid
                output. A failure raised by `pandas.DataFrame.pivot_table` is
                also reported as `ValueError`.
            RuntimeError: If `transform_func` raises an exception.

        Example:
        ```
            # Bulk clean 3 columns simultaneously by making them uppercase
            df.bynat.melt_transform_pivot(
                id_vars="user_id",
                value_vars=["col1", "col2", "col3"],
                transform_func=lambda s: s.str.upper()
            )
        ```""",
    )
    move_column = _frame_method(
        _columns.move_column, inplace = True,
        doc = """Move a specific column to a new position relative to a target column.

        Args:
            col_to_move (str): The name of the column you want to relocate.
            col_target (str): The reference column where the move will happen.
            position (str): Whether to place the column "after" or "before" the
                target column. Defaults to "after".
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe with the column moved; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            If either column is absent, an unchanged copy is returned.

        Raises:
            ValueError: If the `position` argument is not 'after' or 'before'.
                The check runs after the missing-column check, so an unknown
                column returns a copy rather than raising.

        Example:
        ```
            Initial Columns: ['A', 'B', 'C', 'D']

            Operation: df.bynat.move_column(col_to_move='A', col_target='C', position='after')
            Result:    ['B', 'C', 'A', 'D']

            Usage:
                df.bynat.move_column("user_id", "user_name", position="before")
        ```""",
    )
    align_lat_lng = _frame_method(
        _columns.align_lat_lng, inplace = True,
        doc = """Place the longitude column immediately after the latitude column.

        .. note::
        This method strictly expects the column names to be exactly **'latitude'**
        and **'longitude'** (case-sensitive). If the columns are named differently
        (e.g., 'lat' or 'LONG'), the alignment will not occur.

        Args:
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.

        Returns:
            With `inplace=False` (default), a new dataframe with aligned coordinate columns; the input is not modified, and when either column is absent an unchanged copy is returned; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Example:
        ```
            Column Reordering:
                ['longitude', 'id', 'latitude']  ->  ['id', 'latitude', 'longitude']

            Usage:
                df.bynat.align_lat_lng()
        ```""",
    )
    split_list_objects = _frame_method(
        _columns.split_list_objects, inplace = True,
        doc = """Extract specific elements from lists stored within a column into new columns.

        This method allows you to pull items out of list-like objects by their index.
        It can either join multiple indices into a string, explode them into parallel
        separate rows, or perform a sequential cartesian product explosion.

        Notes:
            - **String Joining**: When providing a list of indices with
              `explode_rows=False`, valid extracted elements are joined
              into a single comma-separated string (NaNs are ignored).
            - **Cartesian vs. Parallel Explode**: When exploding multiple columns,
              `cartesian_explode=False` (default) explodes them in parallel (requires
              lists to be of equal length). `cartesian_explode=True` explodes them
              sequentially, creating a cross-join (cartesian product) of all elements.
            - **Scalar Indices**: A scalar index extracts one element per row and
              does not explode, even when `explode_rows=True`.
            - **Sentinel Values**: An index of `None` or `'all'` copies the whole
              source list into the target column.
            - Exploding rows changes the row count and resets the index.
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. A missing `source_col` returns an
              unchanged copy.

        Args:
            source_col (str): The name of the column containing list-like objects.
            remove_source_col (bool): If True, deletes the original source column after
                extraction. Defaults to False.
            explode_rows (bool): If True, and an index list is provided, expands the
                dataframe so each extracted element gets its own row. With no target
                columns it explodes `source_col` itself. Defaults to False.
            cartesian_explode (bool): If True and multiple target columns are exploded,
                performs a sequential explode resulting in a cartesian product. Defaults to False.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            **target_cols_and_indices: Keyword arguments where the key is the new
                column name and the value is the index (int), the sentinel `None` or
                `'all'`, or a list of indices (list) to extract from the source list.

        Returns:
            With `inplace=False` (default), a new dataframe with the extracted columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Example:
        ```
            Initial Data:
                'data_list': [['A', 'B', 'C'], ['X', 'Y']]

            Operation:
                split_list_objects('data_list', first_val=0, second_val=1)

            Result:
                'data_list': [['A', 'B', 'C'], ['X', 'Y']]
                'first_val': ['A', 'X']
                'second_val': ['B', 'Y']

            Usage:
                # Extract index 0 and 1 into 2 new columns 'lat' and 'long'
                df.bynat.split_list_objects("coordinates", remove_source_col=True, lat=[0], long=[1])

                # Extract and explode in parallel
                df.bynat.split_list_objects("skills", explode_rows=True, tech=[0, 1], soft=[2, 3])

                # Extract and explode generating all combinations (Cartesian Product)
                df.bynat.split_list_objects("attributes", explode_rows=True, cartesian_explode=True, colors=[0, 1], sizes=[2, 3])
        ```""",
    )

    extract_keywords = _frame_method(
        _text.extract_keywords, inplace = True,
        doc = """Extract case-insensitive keyword matches into Title Case columns. Works without any extra via a regex fallback; install the `categorization` extra (`pip install 'bynat[categorization]'`) for Aho-Corasick literal matching.

        Notes:
            - **Keyword Priority**: Keywords are extracted based on list order. The first item in the list has the highest precedence.
            - **Non-Destructive Updates**: If this method is called multiple times targeting the exact same output column.
                Subsequent calls will only populate empty cells (NaNs) and will NEVER overwrite previously extracted values.
            - **Literal Matching**: Keywords are treated as literal text (e.g., `C++`, `.NET`),
              and will not be interpreted as regular expressions unless `use_regex` is set to True.
            - **Title-Casing**: The extracted value is the matched keyword rendered in
              Title Case. Under `use_regex=True` the first capture group of the match
              is used instead; a pattern with no capture group is wrapped so the whole
              pattern is captured, and a pattern with a group yields that group only.
            - **Text Coercion**: Source columns are converted to strings only
              for matching, so numeric/object columns do not break text search.
            - **Performance**: Each unique combined text is matched once and the
              results are mapped back to every row. Literal keywords are matched
              with one combined pattern (or an Aho-Corasick automaton when the
              optional `pyahocorasick` dependency is installed).
            - **Optional Dependency**: Literal matching uses `pyahocorasick` when
              it is installed and every keyword is ASCII; otherwise it falls back to
              one combined regular expression. Both paths return the same result and
              neither raises when the dependency is missing.
            - Source columns that are absent from `df` are ignored. When none of
              them are present, an unchanged copy of `df` is returned.
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place.

        Args:
            *source_cols: Variable number of column names to search within. Column
                names that do not exist in `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            remove_extracted (bool): If True, removes the matched keywords from the
                original source columns to clean the text. Defaults to False.
            use_regex (bool): If True, treats the input strings in **target_cols_and_keywords
                as regular expressions for pattern extraction. Defaults to False.
            **target_cols_and_keywords: Keyword arguments where the key is the new
                column name and the value is a list of strings to search for. A
                single string is treated as a one-item list.

        Returns:
            With `inplace=False` (default), a new dataframe with the extracted columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Example:
        ```
            Initial Column:
                'description': ["Blue Suede Shoes", "Red Cotton Shirt"]

            Operation:
                extract_keywords('description', colors=['blue', 'red'], remove_extracted=True)

            Result:
                'description': ["Suede Shoes", "Cotton Shirt"]
                'colors':      ["Blue", "Red"]

            Usage:
                df.bynat.extract_keywords("comments", "tags", categories=["urgent", "review"])
        ```""",
    )
    truncate_after_substring = _frame_method(
        _text.truncate_after_substring, inplace = True,
        doc = """Remove specific substrings and everything following them from target columns.

        Each named column is processed independently. The first occurrence of each
        substring cuts the text, and the remaining text is stripped of surrounding
        whitespace. Column names that are absent from `df` are ignored, and with no
        keyword arguments an unchanged copy of `df` is returned.

        Args:
            regex (bool): Passed to `pandas.Series.str.split`. When True,
                substring values are interpreted as regular expressions.
                Defaults to True.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            **target_cols_and_substrings: Keyword arguments where the key is the column
                name and the value is a string or a list of strings at which to cut off the text.

        Returns:
            With `inplace=False` (default), a new dataframe with truncated columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Example:
        ```
            Initial Data:
                'title': ['Software Engineer - Remote', 'Data Analyst (Junior)']
                'company': ['Tech Corp, LLC', 'Data Inc.']

            Operation:
                df.bynat.truncate_after_substring(
                    regex=False,
                    title=['-', '('],
                    company=','
                )

            Result:
                'title': ['Software Engineer', 'Data Analyst']
                'company': ['Tech Corp', 'Data Inc']
        ```""",
    )
    categorize_by_reference = _frame_method(
        _text.categorize_by_reference, inplace = True,
        doc = """Categorize text into broader groups using a reference lexicon. Requires the `categorization` extra (`pip install 'bynat[categorization]'`).

        This method scans one or more source text columns for specific keywords defined in a
        lexicon dictionary. If a match is found, the dictionary's key (the category)
        is assigned to a new target column.

        Notes:
            - Matching is case-insensitive and restricted to whole words, so
              'React' does not trigger on 'Reactor' and 'score' does not trigger
              on 'under_score'.
            - The implementation builds an Aho-Corasick automaton and evaluates
              each unique combined text once, then maps results back to all rows.
            - Longer keywords take precedence over shorter ones (e.g., "Data Analyst"
              matches before "Data"). On an equal-length tie the category listed
              later in `reference` wins.
            - Empty keyword lists and blank keyword values are ignored safely.
            - A keyword value that is not a list is treated as a one-item list.
            - A missing `reference` column match, an empty `reference`, or a
              `reference` that is not a dictionary assigns `default_category` to
              every row.
            - Source columns that are absent from `df` are ignored. When none of
              them are present, an unchanged copy of `df` is returned.
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place.

        Args:
            *source_cols (str): Source columns containing the raw text to search.
                Names that do not exist in `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            target_col (str): The new or existing column where categories will be saved.
            reference (dict): A dictionary where keys are category names and values
                are lists of keywords to search for. A non-list value is treated as
                a one-item list, and a non-dictionary value is treated as empty.
            default_category (str): The fallback value if no keywords are matched.
                Defaults to 'Other'.

        Returns:
            With `inplace=False` (default), a new dataframe with the category column; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ImportError: If the optional `pyahocorasick` dependency is not
                installed. The dependency is required for this method; there is no
                regex fallback.

        Example:
        ```
            reference = {
                "Data": ["data analyst", "business intelligence"],
                "Software": ["python developer", "backend engineer"]
            }

            jobs.bynat.categorize_by_reference(
                "title",
                "description",
                target_col = "field_label",
                reference = reference
            )
        ```""",
    )

    handle_outliers = _frame_method(
        _stats.handle_outliers, inplace = True, stats = True,
        doc = """Replace outlier values with missing values using hierarchical IQR rules.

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
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place.

        Args:
            *target_cols: Numeric columns to evaluate for outliers. Names that do
                not exist in `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame, or `(frame, statistics)` when `get_hierarchical_stats=True`. With True, mutate the wrapped DataFrame in place and return None, or the hierarchical statistics DataFrame when `get_hierarchical_stats=True`.
            hierarchy_cols (list): Ordered grouping columns used to define peer
                groups. A single string is treated as a one-item list.
            min_samples (int): Minimum number of non-null rows required for a group
                to be considered valid. Defaults to 5.
            get_hierarchical_stats (bool): If True, also return the hierarchical
                statistics computed from the original data before outliers are
                replaced. The default `median` strategy is used. Defaults to
                False.

        Returns:
            With `inplace=False` (default), a new cleaned dataframe, or `(cleaned_dataframe, statistics)` when `get_hierarchical_stats=True`; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            With `get_hierarchical_stats=True` and `inplace=False`, a `(frame, statistics)` tuple is returned; with `inplace=True` the wrapped DataFrame is mutated and the statistics DataFrame is returned instead of None.""",
    )
    drop_outliers = _frame_method(
        _stats.drop_outliers, inplace = True, stats = True,
        doc = """Remove rows that contain outlier values based on hierarchical IQR rules.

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
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place.

        Args:
            *target_cols: Numeric columns to inspect for outliers. Names that do
                not exist in `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame, or `(frame, statistics)` when `get_hierarchical_stats=True`. With True, mutate the wrapped DataFrame in place and return None, or the hierarchical statistics DataFrame when `get_hierarchical_stats=True`.
            hierarchy_cols (list): Ordered grouping columns used to define peer
                groups. A single string is treated as a one-item list.
            min_samples (int): Minimum number of non-null rows required for a group
                to be considered valid. Defaults to 5.
            get_hierarchical_stats (bool): If True, also return the hierarchical
                statistics computed from the original data before outlier rows are
                dropped. The default `median` strategy is used. Defaults to
                False.

        Returns:
            With `inplace=False` (default), a new filtered dataframe, or `(filtered_dataframe, statistics)` when `get_hierarchical_stats=True`; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            With `get_hierarchical_stats=True` and `inplace=False`, a `(frame, statistics)` tuple is returned; with `inplace=True` the wrapped DataFrame is mutated and the statistics DataFrame is returned instead of None.""",
    )
    fill_missing = _frame_method(
        _stats.fill_missing, inplace = True, stats = True,
        doc = """Impute missing values by progressively relaxing a grouping hierarchy.

        Notes:
            - Supported strategies are `median`, `mean`, and `mode`. The method
                attempts imputation using the full hierarchy first, then removes the
                last grouping column one level at a time until no grouping columns
                remain or the column is fully imputed. The `mod` alias is
                normalized to `mode`.
            - Unfilled values remain `NaN` by default unless `fallback_global=True`
                is set, in which case any remaining `NaN` values after exhausting the
                hierarchy are filled using the column-wide statistic.
            - A single string `hierarchy_cols` is treated as a one-item list.
                Hierarchy columns that are not present in `df` are ignored.
            - Target columns that are not present in `df` are ignored; when none are
                valid a warning is logged and an unchanged copy is returned.
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. Statistics always come from `df`
                itself, so this method does not prevent leakage from a test set.

        Args:
            *target_cols: Columns whose missing values should be filled. Names that
                do not exist in `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame, or `(frame, statistics)` when `get_hierarchical_stats=True`. With True, mutate the wrapped DataFrame in place and return None, or the hierarchical statistics DataFrame when `get_hierarchical_stats=True`.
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
            get_hierarchical_stats (bool): If True, also return the existing
                hierarchical statistics computed from the original data before
                imputation. The requested `strategy` is used. Defaults to
                False.

        Returns:
            With `inplace=False` (default), a new imputed dataframe, or `(imputed_dataframe, statistics)` when `get_hierarchical_stats=True`; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            With `get_hierarchical_stats=True` and `inplace=False`, a `(frame, statistics)` tuple is returned; with `inplace=True` the wrapped DataFrame is mutated and the statistics DataFrame is returned instead of None.

        Raises:
            ValueError: If `strategy` is not one of the supported values, or if
                `min_samples` is not an integer greater than or equal to 1
                (booleans are rejected).

        Example:
        ```
            df.bynat.fill_missing(
                "salary_min",
                "salary_max",
                strategy="median",
                hierarchy_cols=["country", "title", "company_name"]
            )
        ```""",
    )
    fill_missing_from = _frame_method(
        _stats.fill_missing_from, inplace = True, stats = True,
        doc = """Impute missing values using statistics calculated from a reference dataset.

        Statistics are computed exclusively from `dataset` to avoid statistical
        leakage from `df`, making this suitable for train/test workflows. The
        reference dataset is never modified, and the target DataFrame's index,
        row order, and un-imputed values are preserved.

        Notes:
            - Supported strategies are `median`, `mean`, and `mode` (with alias `mod`).
                When `hierarchy_cols` are specified, imputation evaluates the most
                specific grouping level first, then progressively drops grouping columns
                until the column is fully imputed or the hierarchy is exhausted.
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
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. The reference `dataset` is never modified.

        Args:
            dataset (pd.DataFrame | BaseData): Reference dataset used to compute
                imputation statistics. Must not be empty and is never modified.
            *target_cols: Columns in `df` whose missing values should be filled.
                May also be supplied via the `targets` keyword argument.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame, or `(frame, statistics)` when `get_hierarchical_stats=True`. With True, mutate the wrapped DataFrame in place and return None, or the hierarchical statistics DataFrame when `get_hierarchical_stats=True`.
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
            get_hierarchical_stats (bool): If True, also return the hierarchical
                statistics computed from `dataset`. Defaults to False.

        Returns:
            With `inplace=False` (default), a new imputed dataframe, or `(imputed_dataframe, statistics)` when `get_hierarchical_stats=True`; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.
            The reference `dataset` is never modified in either mode.
            With `get_hierarchical_stats=True` and `inplace=False`, a `(frame, statistics)` tuple is returned; with `inplace=True` the wrapped DataFrame is mutated and the statistics DataFrame is returned instead of None.

        Raises:
            ValueError: If `dataset` is missing or empty, contains duplicate column
                names, if `df` contains duplicate column names, if specified
                columns are missing from either dataset, if target and hierarchy
                columns overlap, or if `min_samples < 1`.
            TypeError: If `dataset` is not a DataFrame, if `match_cols` is not a
                dict or contains non-string keys/values, or if columns have
                incompatible data types for numeric strategies.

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
        ```""",
    )
    get_hierarchical_stats = _frame_method(
        _stats.get_hierarchical_stats,
        doc = """Extract statistics for each progressively relaxed hierarchy level.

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
        have no mode row, and ties use deterministic group-count ordering.
        Null hierarchy values remain valid grouping keys.

        Args:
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
                strings, or if `output_type` is not a supported type.
            ValueError: If a requested strategy is not supported, if a strategy
                iterable is empty, or if a target column overlaps a valid
                hierarchy column. Construction errors from an explicitly
                requested `output_type` propagate unchanged.

            AssertionError: If emitted statistics contain duplicate logical keys.

        Examples:
        ```
            default_stats = df.bynat.get_hierarchical_stats(
                "salary_min",
                hierarchy_cols=["country", "title", "company_name"],
            )
            dataframe_stats = df.bynat.get_hierarchical_stats(
                "salary_min",
                strategy="mean",
                hierarchy_cols="country",
                output_type=pd.DataFrame,
            )
            dict_stats = df.bynat.get_hierarchical_stats(
                "salary_min",
                hierarchy_cols="country",
                output_type=dict,
            )
        ```""",
    )
    profile = _frame_method(
        profile,
        doc = """Generate a structured data quality profile for a DataFrame.

        Computes dataset-wide metrics (row count, column count, total cells, missing
        cell count and proportion, duplicate row count and proportion using
        ``keep='first'`` semantics, empty column count, memory usage, and dtype
        distribution) alongside per-column profiles (declared dtype, inferred type,
        analytical kind, non-null count, missing count/proportion, distinct
        count/proportion, uniqueness flag, and kind-specific descriptive statistics).

        Notes:
            - This method never mutates the wrapped DataFrame.
            - Duplicate rows are counted using ``keep='first'`` semantics: the first
              occurrence of a unique row is not counted, and each subsequent identical
              row is counted as a duplicate.
            - Columns containing unhashable values (e.g., ``list``, ``dict``, ``set``)
              are handled safely via deterministic key normalization.
            - Unavailable or inapplicable statistics (such as ``std`` for a single
              observation or ``outliers_count`` when ``count < 5``) are represented
              as ``None``.
            - Column metrics are always computed over the selected columns, so
              proportions are relative to the profiled subset rather than the
              whole frame.

        Args:
            *columns: Optional column name(s) to restrict profiling to a subset of
                columns. Can be passed as positional arguments
                (``profile(df, 'col1', 'col2')``) or as a single collection
                (``profile(df, ['col1', 'col2'])``). When omitted, all columns in
                ``df`` are profiled.
            output_type (type | None, optional): Desired return type for the report:
                - ``None`` (default) or :class:`ProfileReport`: returns a
                  :class:`ProfileReport` instance.
                - ``dict``: returns ``report.to_dict()`` (nested Python ``dict``).
                - ``pandas.DataFrame``: returns ``report.to_dataframe()`` (one row
                  per profiled column).
                - :class:`~bynat.cleaning.base.BaseData` (or subclass): returns the
                  summary DataFrame wrapped in that ``BaseData`` class.

        Returns:
            ProfileReport | ProfileReportDict | pd.DataFrame | BaseData: The generated
            data quality report in the requested ``output_type``.

        Raises:
            TypeError: If ``df`` is not a ``pandas.DataFrame`` or if ``output_type``
                is not one of the supported types.
            KeyError: If any column specified in ``*columns`` does not exist in ``df``.

        Example:
        ```
            import bynat
            import pandas as pd

            df = pd.DataFrame({
                "age": [25, 30, None, 40, 30],
                "city": ["Cairo", "Alex", "Cairo", "Giza", "Alex"],
            })

            # Via pandas accessor
            report = df.bynat.profile()
            print(report.dataset.missing_count)
            print(report.columns["age"].stats["median"])

            # Export as a summary DataFrame or dictionary
            summary_df = df.bynat.profile(output_type=pd.DataFrame)
            summary_dict = df.bynat.profile("age", output_type=dict)
        ```""",
    )

    get_categorical_distribution = _frame_method(
        _get_categorical_distribution,
        doc = """Return distribution counts for a categorical column.

        Rows are counted with `value_counts()` and returned in descending
        count order. With `show_others=True` the rows beyond `top_n` are
        collapsed into a single `"Others"` row carrying `is_others=True` and
        an `others_breakdown` list of the collapsed `{"x", "y"}` rows; the
        retained rows get `is_others=False` and `others_breakdown=None`.
        `show_others` has no effect when `top_n` is None or the number of
        categories does not exceed it.

        Notes:
            - An empty filtered frame returns `{"data": []}`. A missing
              `x_col` also returns `{"data": []}` and is logged as a warning.
            - The response `data` value is `DataFrame.to_dict(orient=orient)`,
              so `orient` changes the shape of every row mapping.

        Args:
            x_col (str): Categorical column to aggregate.
            top_n (int | None): Optional limit for top categories. Defaults to
                None (no limit).
            show_others (bool): If True, collapse categories outside `top_n`
                into an `"Others"` row with a breakdown payload. Defaults to
                False.
            filters (dict[str, Any] | None): Optional pre-aggregation filters.
                Defaults to None.
            rules (list[dict[str, Any]] | None): Optional computed rules applied to the result.
                Defaults to None.
            orient (str): Output orientation for `DataFrame.to_dict`.
                Defaults to `"records"`.
            **kwargs: Extra metadata merged into the returned response object.

        Returns:
            dict[str, Any]: Response object with a `"data"` key containing the
            serialized distribution rows, plus any `kwargs` entries.

        Raises:
            TypeError: If `df` is not a `pandas.DataFrame`.

        Example:
        ```
            df.bynat.get_categorical_distribution(
                x_col="country",
                top_n=10,
                filters={"contract_type": "Permanent"}
            )
        ```""",
    )
    get_numerical_aggregation = _frame_method(
        _get_numerical_aggregation,
        doc = """Aggregate a numeric column by category.

        Rows with a null `y_col` are dropped before grouping, and the groups
        are returned sorted by aggregated value in descending order. Numeric
        results are rounded to `round_value` decimals. With
        `show_others=True` the groups beyond `top_n` are collapsed into one
        `"Others"` row whose value is recomputed from the underlying rows (not
        summed from the rounded group values) and whose `others_breakdown`
        lists the collapsed `{"x", "y"}` rows; the retained rows get
        `is_others=False` and `others_breakdown=None`.

        Notes:
            - An empty filtered frame returns `{"data": []}`. A missing
              `x_col` or `y_col`, or a failing `agg_func`, also returns
              `{"data": []}` and is logged as a warning.
            - `round_value` is applied to the group values and, separately, to
              the recomputed `"Others"` value.

        Args:
            x_col (str): Grouping column.
            y_col (str): Numeric column to aggregate.
            agg_func (str): Aggregation function name (common values: `mean`, `sum`, `median`, `min`, `max`, `count`). Defaults to `"mean"`.
            round_value (int): Decimal places used when the aggregated value is
                numeric. Defaults to 2.
            top_n (int | None): Optional cap for highest `y` rows. Defaults to
                None (no cap).
            show_others (bool): If True, collapse categories outside `top_n`
                into an `"Others"` row while preserving a breakdown payload.
                Defaults to False.
            filters (dict[str, Any] | None): Optional filters applied before aggregation.
                Defaults to None.
            rules (list[dict[str, Any]] | None): Optional computed rules on output rows.
                Defaults to None.
            orient (str): Output orientation for `DataFrame.to_dict`.
                Defaults to `"records"`.
            **kwargs: Extra metadata merged into the returned response object.

        Returns:
            dict[str, Any]: Response object with a `"data"` key containing the
            serialized aggregation rows, plus any `kwargs` entries.

        Raises:
            TypeError: If `df` is not a `pandas.DataFrame`.""",
    )
    get_time_series = _frame_method(
        _get_time_series,
        doc = """Build a time-series aggregation from a date/datetime column.

        The date column is parsed with `pd.to_datetime(errors="coerce")` and
        rows whose date is missing or unparseable are dropped. timezone-aware
        values are converted to naive local time before bucketing. The result
        is reindexed onto a complete date range between the first and last
        bucket, so gaps appear as rows with `y=0`, and the `x` labels are
        sorted ascending.

        Notes:
            Accepted `time_period` values (matched case-insensitively):
            - `M`: Monthly buckets (`YYYY-MM`)
            - `Y`: Yearly buckets (`YYYY`)
            - `H`: Hourly Buckets (`YYYY-MM-DD HH:00`)
            - Any other value: Daily buckets (`YYYY-MM-DD`)

            With `num_col` set and `agg_func != "count"`, the numeric column is
            aggregated per bucket and rounded to whole numbers. Otherwise the
            bucket row count is used. An empty frame returns `{"data": []}`.
            A missing `date_col` or `num_col`, or a failing `agg_func`, also
            returns `{"data": []}` and is logged as a warning.

        Args:
            date_col (str): Source datetime/date column used for time bucketing.
            time_period (str): Time bucket granularity. Defaults to `"M"`.
            num_col (str | None): Optional numeric column for non-count
                aggregation. Defaults to None (count rows).
            agg_func (str): Aggregation function for `num_col` (common values: `mean`, `sum`, `median`, `min`, `max`, `count`). Defaults to
                `"count"`.
            filters (dict[str, Any] | None): Optional filters applied before aggregation.
                Defaults to None.
            rules (list[dict[str, Any]] | None): Optional computed rules on output rows.
                Defaults to None.
            orient (str): Output orientation for `DataFrame.to_dict`.
                Defaults to `"records"`.
            **kwargs: Extra metadata merged into the returned response object.

        Returns:
            dict[str, Any]: Response object with a `"data"` key containing the
            serialized time-series rows, plus any `kwargs` entries.

        Raises:
            TypeError: If `df` is not a `pandas.DataFrame`.""",
    )
    get_kpi_value = _frame_method(
        _get_kpi_value,
        doc = """Compute a single KPI metric.

        With `agg_func="count"` the value is the number of filtered rows and
        `column` is only used as the default title. Otherwise the value is
        `data[column].agg(agg_func)`; a missing column, a failing aggregation,
        or a non-scalar result yields `None` (each logged as a warning).
        NumPy scalars are converted to Python scalars, a null
        value becomes `None`, a float is rounded to `round_value` when that is
        non-zero, and other numeric values are converted to `int`.

        Args:
            column (str): Source column used when `agg_func` is not `count`.
                Also the default card title.
            agg_func (str): Aggregation function name (common values: `mean`, `sum`, `median`, `min`, `max`, `count`); `count` uses row count.
                Defaults to `"count"`.
            round_value (int): Decimal places used when the KPI result is a
                floating-point value. A value of 0 skips rounding. Defaults
                to 2.
            filters (dict[str, Any] | None): Optional filters applied before KPI
                computation. Defaults to None.
            **kwargs: Optional metadata fields for the response card. `title`
                customizes the KPI title and is removed from the extra
                metadata; every other entry is copied into the card.

        Returns:
            dict[str, Any]: KPI payload containing `"data"`, `"title"`, and
            any additional metadata.

        Raises:
            TypeError: If `df` is not a `pandas.DataFrame`.""",
    )
    get_bins = _frame_method(
        _get_bins,
        doc = """Create histogram bins for a numeric column.

        The column is coerced with `pd.to_numeric(errors="coerce")` and nulls
        are dropped, so non-numeric text is ignored rather than raising. Bins
        come from `numpy.histogram`, and each row's `x` label is the
        `"<lower>-<upper>"` bin range formatted to two decimals.

        Notes:
            - An empty filtered frame, a non-positive or non-integer `bins`
              (booleans included), or no numeric values returns
              `{"data": []}`. A missing `col` also returns `{"data": []}` and
              is logged as a warning.

        Args:
            col (str): Numeric source column.
            bins (int): Number of histogram bins. Defaults to 10.
            filters (dict[str, Any] | None): Optional filters applied before binning.
                Defaults to None.
            rules (list[dict[str, Any]] | None): Optional computed rules on output rows.
                Defaults to None.
            orient (str): Output orientation for `DataFrame.to_dict`.
                Defaults to `"records"`.
            **kwargs: Extra metadata merged into the returned response object.

        Returns:
            dict[str, Any]: Response object with a `"data"` key containing the
            serialized histogram rows, plus any `kwargs` entries.

        Raises:
            TypeError: If `df` is not a `pandas.DataFrame`.""",
    )

    impute_by_language = _frame_method(
        _translate.impute_by_language, inplace = True,
        doc = """Impute target values from a reference column and preferred language. Requires the `translation` extra (`pip install 'bynat[translation]'`).

        Notes:
            - **Dependencies**: This method requires the `langdetect` library.
                It will raise an ImportError if not installed.
            - **Resolution Hierarchy**: The method determines the correct translation using a 3-pass fallback strategy:
                1. Exact Match: Checks if the target value matches the reference column (ignoring hyphens and case).
                2. AI Detection: Uses `langdetect` to verify if the text matches the `target_lang`.
                3. Auto-Generation: If no valid translation is found, it generates a fallback name by title-casing the reference column.
            - **Deterministic Output**:
                The `langdetect` seed is fixed to 0 to ensure consistent results across multiple runs.
            - With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. A missing `reference_col` or a
                target column that is not present in `df` is skipped, and a frame
                with no valid target column is returned unchanged.

        Args:
            reference_col (str): The column used as a key (e.g., 'category_slug').
            *target_cols: One or more columns to be updated/imputed (e.g., 'category_name').
                Names that do not exist in `df` are skipped.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            target_lang (str): The ISO 639-1 language code to prefer. Defaults to 'en'.

        Returns:
            With `inplace=False` (default), a new dataframe with imputed columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ImportError: If the optional `langdetect` dependency is not
                installed.

        Example:
        ```
            Initial Data:
                'slug': ['red-apple', 'red-apple', 'green-pear']
                'name': [NaN,         'Red Apple', 'Pear (FR)']

            Operation:
                df.bynat.impute_by_language('slug', 'name', target_lang='en')

            Result:
                'name': ['Red Apple', 'Red Apple', 'Green Pear']

            Usage:
                df.bynat.impute_by_language("city_id", "city_name", target_lang="ar")
        ```""",
    )
    translate_conditional_column = _cached_frame_method(
        _translate.translate_conditional_column, inplace = True, inplace_before = "random_state",
        doc = """Translate a target column when sampled text is in another language. Requires the `translation` extra (`pip install 'bynat[translation]'`).

        This method groups data by `partition_col`, samples text from `detect_col` to determine
        if the language matches `target_lang`. If the percentage of matches is below the
        `threshold`, the unique values in `target_col` for that partition are translated.
        Results are cached to minimize API calls.

        A partition is skipped when it has no detectable text, and its rows keep
        their original values. A translated value is Title-Cased, and a value
        that came back empty or as an error string is left untranslated and
        uncached. With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place; when any of the three
        required columns is missing an unchanged copy is returned.

        Args:
            partition_col (str): The column used to group or partition the data (e.g., 'category' or 'group_id').
            detect_col (str): The column used to sample text for language detection.
            target_col (str): The column containing the values that need translation.
            target_lang (str): The ISO language code to check for and translate into. Defaults to 'en'.
            sample_size (int): Number of rows to sample from each partition for detection. Defaults to 10.
            number_of_samples (int): Number of independent language-detection
                samples to run per partition. Defaults to 3.
            threshold (float): The required ratio (0.0 to 1.0) of `target_lang` matches to skip translation.
                Defaults to 0.5.
            save_every (int): Cache checkpoint frequency while translating.
                Defaults to 1000.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            random_state (int | numpy.random.Generator | numpy.random.RandomState | None):
                Seed or generator for partition sampling. One generator is drawn
                from for every sample, so repeated samples differ while repeated
                calls with the same seed are reproducible. Pass None for
                unseeded sampling. Defaults to 0.
            provider (Translator | None): Translation provider. Defaults to
                Google Translate through `deep-translator`.

        Returns:
            With `inplace=False` (default), a new dataframe with translated values; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ValueError: If `threshold` is not between 0.0 and 1.0.
            ValueError: If `sample_size`, `number_of_samples`, or `save_every`
                is not a positive integer.
            ImportError: If the optional `langdetect` dependency is not
                installed. The default provider also requires `deep-translator`,
                imported lazily when a translation is actually needed.

        Example:
        ```
            Scenario:
                Translate 'category_name' only for groups where the 'description'
                is not primarily in English.

            Usage:
                df.bynat.translate_conditional_column(
                    partition_col="group_id",
                    detect_col="description",
                    target_col="category_name",
                    target_lang="en",
                    threshold=0.7
                )
        ```""",
    )
    translate_categorical_column = _cached_frame_method(
        _translate.translate_categorical_column, inplace = True,
        doc = """Translate all unique categories in one column automatically. Requires the `translation` extra (`pip install 'bynat[translation]'`).

        This method optimizes performance and API usage by translating only unique
        values (categories) and utilizing a caching mechanism to avoid re-translating
        previously processed strings.

        Notes:
            Cache keys are stored as strings so non-string categories remain
            reusable after the cache is saved and loaded again.
            With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. A missing `target_col` or a column
            with no non-null values returns an unchanged copy, and a translation
            that came back empty is left untranslated and uncached.

        Args:
            target_col (str): The name of the column containing categorical text to translate.
            target_lang (str): The ISO language code for the target language.
                Defaults to 'en'.
            save_every (int): Cache checkpoint frequency while translating.
                Defaults to 1000.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            provider (Translator | None): Translation provider. Defaults to
                Google Translate through `deep-translator`.

        Returns:
            With `inplace=False` (default), a new dataframe with translated values; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ValueError: If `save_every` is not a positive integer.
            ImportError: If the default provider's optional `deep-translator`
                dependency is not installed and no `provider` is given.

        Example:
        ```
            Initial Column:
                'status': ["مكتمل", "قيد الانتظار", "مكتمل"]

            Operation:
                translate_categorical_column(target_col='status', target_lang='en')

            Result:
                'status': ["Completed", "Pending", "Completed"]

            Usage:
                df.bynat.translate_categorical_column("product_category", target_lang="fr")
        ```""",
    )
    fill_missing_coordinates = _cached_frame_method(
        _geocode.fill_missing_coordinates, inplace = True,
        doc = """Fill missing latitude and longitude values by geocoding fallback location text. Requires the `geocoding` extra (`pip install 'bynat[geocoding]'`) when rows need geocoding.

        Notes:
            The method builds a location query from the supplied fallback
            columns, caches geocoding results, and progressively drops the
            leftmost (most specific) part of a failed query, e.g.
            `"street, city, country"` -> `"city, country"` -> `"country"`.
            Existing valid coordinates are preserved and only missing
            coordinate fields are updated.

            Queries that cannot be resolved are cached as `null`, so later runs
            do not re-query them. Network or service errors are not cached.

            The query is built from the fallback columns in order, joined with
            `", "`, skipping null, empty, `"nan"`/`"none"`, and purely numeric
            values. A failed query drops its leftmost comma-separated part and is
            retried until it resolves or runs out of parts.

            With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. A missing coordinate column or no
            usable fallback column returns an unchanged copy; an internal helper
            query column is always removed before returning.

        Args:
            *fallback_cols: Ordered columns used to build the geocoding query.
                Names that do not exist in `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            lat_col (str): Latitude column name.
            long_col (str): Longitude column name.
            save_every (int): Cache checkpoint frequency while geocoding.
                Defaults to 1000.
            user_agent (str): User agent sent to Nominatim by the default
                provider. Its usage policy asks for one that identifies your
                application. Defaults to `"data_cleaning_core_geocoder"`.
            retry_not_found (bool): If True, re-query locations previously
                cached as not found. Defaults to False.
            provider (Geocoder | None): Geocoding provider. Defaults to
                Nominatim through `geopy`, rate-limited to one request per
                second.

        Returns:
            With `inplace=False` (default), a new dataframe with completed coordinates; the input is not modified and existing valid coordinates are preserved; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ValueError: If `save_every` is not a positive integer.
            ImportError: If the default provider's optional `geopy` dependency
                is not installed and no `provider` is given.""",
    )
    convert_to_usd = _cached_frame_method(
        _currency.convert_to_usd, inplace = True,
        doc = """Convert salary-like columns to USD using country and year rates. Requires the `currency` extra (`pip install 'bynat[currency]'`).

        Notes:
            Currency codes and exchange rates are cached to reduce repeated
            lookups. For non-USD currencies, the yearly mean rate of the
            requested year is used, falling back to earlier years (down to the
            earliest year in the data) when a year has no data. Uncached years
            are downloaded once per currency across the whole range needed.
            Unknown countries and past years without data are cached as misses;
            network errors are not cached.

            A row whose country is already USD is divided by 1.0 without any
            lookup. A row whose currency is unknown, or whose year has no rate
            anywhere in the lookback range, gets `NaN` rather than its original
            value. Conversion divides the value by the rate, so the rate is the
            amount of local currency per one USD.

            With `inplace=False` (default), the wrapped DataFrame is not modified; with `inplace=True` it is mutated in place. Missing `country_col` or `year_col`,
            no valid target column, or an empty frame returns an unchanged copy
            (a warning is logged for the first two).

        Args:
            *target_cols: Numeric columns to convert. Names that do not exist in
                `df` are ignored.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            country_col (str): Column containing the country name used to infer
                the local currency.
            year_col (str): Column containing the reference year for historical
                exchange rates.
            new_cols (bool): If True, create new `<column>_usd` columns.
                Otherwise overwrite the original columns. Defaults to True.
            round_decimals (int | None): Optional number of decimal places to
                round the converted values to. Defaults to None.
            provider (RateSource | None): Exchange-rate provider. Defaults to
                Yahoo Finance through `yfinance`.

        Returns:
            With `inplace=False` (default), a new dataframe with converted values; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ImportError: If the optional `pycountry` or `Babel` dependency is not
                installed, or if the default provider's optional `yfinance`
                dependency is not installed and no `provider` is given.""",
    )
    extract_entities_nlp = _cached_frame_method(
        _nlp.extract_entities_nlp, inplace = True,
        doc = """Extract cached lexicon entities from text with spaCy lemmatization. Requires the `nlp` extra (`pip install 'bynat[nlp]'`) and a compatible spaCy model (default `en_core_web_sm`).

        Notes:
            Terms are loaded from a JSON file or dictionary, grouped by target
            output column, and matched across the combined source text. Results
            are cached per unique text snippet so repeat runs avoid reprocessing
            the same content. Cache buckets include the target column, model
            identifier, and normalized disabled components, so configurations do
            not reuse one another's results.

            The `disable` parameter controls which spaCy pipeline components are
            disabled during both lexicon and text processing. Its default is
            `("parser", "ner")`. The components available for disabling depend
            on the selected spaCy model.

            The following components cannot be disabled because they may be
            required to provide token annotations or representations used by
            lemmatization and entity matching:
                - `tok2vec`
                - `tagger`
                - `attribute_ruler`
                - `lemmatizer`
                - `morphologizer`

            spaCy pipeline components may depend on one another. For example,
            some lemmatizers require POS annotations provided by `tagger` and
            `attribute_ruler`, or by `morphologizer`, depending on the model.
            Disabling a component may also affect other pipeline outputs.

            Components not present in the selected model are not disabled.
            Requesting an unknown component logs a warning listing the unknown
            names and the components available in the loaded pipeline; processing
            continues.

        Args:
            *source_cols: Text columns whose combined content will be searched.
            inplace (bool): With False (default), leave the wrapped DataFrame untouched and return a new frame. With True, mutate the wrapped DataFrame in place and return None.
            lexicon_source (str | os.PathLike | dict): Path to a lexicon JSON
                file or a preloaded dictionary with equivalent structure.
            spacy_model (str): Installed spaCy model name or model path.
                Defaults to `"en_core_web_sm"`.
            exclude_pos (set | list | tuple | str | None): Optional POS tag or
                tags to ignore for single-token matches, for example
                `{"VERB", "ADV"}`. Defaults to None.
            disable (Iterable[str] | str | None): spaCy pipeline components to
                disable during both lexicon and text processing. Accepts None,
                one component name, or an iterable of component names.
                Defaults to `("parser", "ner")`. The components `tok2vec`,
                `tagger`, `attribute_ruler`, `lemmatizer`, and `morphologizer`
                cannot be disabled. Unknown component names generate a warning
                and are otherwise ignored.
            save_every (int): Cache checkpoint frequency during NLP processing.
                Defaults to 1000.
            noisy_terms (set | None): Terms that should be ignored even if they
                are matched. Terms are compared case-insensitively. Defaults
                to None.
            **target_cols_and_json_keys: Mapping where each key is an output
                column name and each value is a lexicon key or list of keys to
                collect terms from.

        Returns:
            With `inplace=False` (default), a new dataframe with extracted entity-list columns; the wrapped DataFrame is not modified.
            With `inplace=True`, the wrapped DataFrame is mutated in place and `None` is returned.

        Raises:
            ValueError: If `disable` contains a required spaCy component, a
                component name is empty, `save_every` is not a positive integer,
                no target column/JSON key keyword argument is supplied, or no
                valid terms are extracted from the requested lexicon keys. A
                non-string or blank `spacy_model` also raises `ValueError`.
            TypeError: If `disable` is not None, a string, or an iterable of
                strings, or if the misspelled `noisey_terms` keyword is used.
            ImportError: If the optional `spacy` dependency is not installed.
            OSError: If the spaCy model cannot be loaded.

        Example:
        ```
            search_dataframe.bynat.extract_entities_nlp(
                "title",
                "description",
                lexicon_source="skills_lexicon.json",
                basic_skills=["skills", "technologies"]
            )
        ```""",
    )

    save_to_json = _frame_method(
        _save_to_json,
        doc = """Save the dataframe to a JSON file only when content has changed.

        Notes:
            Before writing, the method compares the current dataframe payload to
            the existing file contents when possible. This avoids unnecessary
            rewrites and keeps the output directory stable across unchanged runs.
            Datetime columns are serialized as `%Y-%m-%d %H:%M:%S` strings to
            keep the JSON output human-readable and stable across environments.
            Paths without a directory component, such as `output.json`, are
            written to the current working directory.

            The wrapped DataFrame is never modified; datetime values are reformatted on
            an internal copy. An existing file that cannot be read for comparison
            is overwritten, except with `append=True`, where an unreadable file
            raises instead of being destroyed. Missing parent directories are
            created.

        Args:
            file_path (str | os.PathLike): Destination JSON file path.
            orient (str): JSON orientation passed to `pandas.DataFrame.to_json`.
                Defaults to `"records"`.
            append (bool): If True and the target file exists, appends current
                rows to the existing JSON data and removes duplicate rows before
                writing. Duplicate detection compares list and dictionary cell
                values by their JSON content. Defaults to False.
            force_ascii (bool): Whether to escape non-ASCII characters in the
                output. Defaults to False.
            indent (int): Indentation width used when writing to disk. Defaults
                to 4.

        Raises:
            ValueError: If `file_path` is empty, or if `append=True` and the
                existing file cannot be read with the given `orient`.""",
    )
    save_to_sql = _frame_method(
        _save_to_sql,
        doc = """Save the dataframe to a SQL database table using SQLAlchemy. Requires the `sql` extra (`pip install 'bynat[sql]'`) plus a driver for the database URL.

        Notes:
            The method supports standard SQLAlchemy URL styles and includes
            dedicated handling for SQL Server drivers and SQLite paths. For
            SQL Server, `database_driver` is required and is URL-encoded.
            For SQLite, only `database_name` is required.

            Credentials are URL-encoded before being placed in the connection
            URL. Timezone-aware datetime columns are converted to naive datetimes
            on an internal copy, so the input `df` is never modified. The engine
            is disposed of after the write, whether it succeeds or fails.

        Args:
            table_name (str): The name of the SQL table to write to.
            database_type (str): SQLAlchemy dialect/driver, for example
                `"postgresql+psycopg2"`, `"mysql+pymysql"`, `"mssql+pyodbc"`,
                or `"sqlite"`.
            database_user (str): Database username.
            database_password (str): Database password.
            database_host (str): Database host address.
            database_port (str): Database port.
            database_name (str): Database/schema name, or SQLite file path. The
                special value `":memory:"` targets an in-memory SQLite database.
            database_driver (str | None): ODBC driver name for SQL Server
                dialects. Defaults to None.
            columns_types (dict | None): Optional SQLAlchemy dtype mapping to
                control target SQL column types. Defaults to None.
            chunk_size (int | None): Optional number of rows per write chunk.
                Defaults to None (single batch).
            fast_executemany (bool): Enables `fast_executemany` for SQL Server
                pyodbc connections when supported. Defaults to False.
            if_exists (str): How to behave if the table already exists.
                Options: 'fail', 'replace', 'append'. Defaults to 'append'.
            index (bool): Whether to write the DataFrame index as a SQL column.
                Defaults to False.

        Raises:
            ValueError: If `table_name` or `database_type` is empty, if
                `if_exists` is not one of 'fail', 'replace', or 'append', or if
                the credentials required by the selected dialect are missing
                (`database_name` for SQLite, `database_driver` and all
                connection fields for SQL Server).
            ImportError: If the optional `SQLAlchemy` dependency is not
                installed.

        Example:
        ```
            df.bynat.save_to_sql(
                table_name="cleaned_search_data",
                database_type="postgresql+psycopg2",
                database_user="postgres",
                database_password="secret",
                database_host="localhost",
                database_port="5432",
                database_name="analytics_db",
                if_exists="replace",
                index=False
            )
        ```""",
    )
