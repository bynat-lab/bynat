"""Column renaming, dropping, reordering, moving, and reshaping helpers."""

import math
from collections.abc import Callable
from typing import Any, Literal, cast, get_args

import numpy as np
import pandas as pd

from bynat._internal.suggestions import suggest_closest

from ._internal import FrameT, like

__all__ = [
    "ColumnPosition",
    "align_lat_lng",
    "drop_CLASS_columns",
    "drop_by_substring",
    "melt_transform_pivot",
    "move_column",
    "rename_all_DOTS",
    "rename_by_substring",
    "reorder_columns",
    "split_list_objects",
]

ColumnPosition = Literal['before', 'after']
_COLUMN_POSITIONS: frozenset[str] = frozenset(get_args(ColumnPosition))


def drop_by_substring(df: FrameT, substring: str) -> FrameT:
    """Drop all columns that contain a specific substring within their names.

    Columns are matched with a plain ``substring in col`` test, so the value is
    literal text rather than a regular expression. A column whose name does not
    contain `substring` is kept unchanged. When no column matches, a copy of
    `df` is returned rather than `df` itself.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        substring (str): The text to search for; any column containing this
            string will be removed.

    Returns:
        A new dataframe without the matching columns; the input is not modified.

    Example:
    ```
        Column Removal:
            'user_id'         ->  (dropped)
            'user_metadata'   ->  (dropped)
            'created_at'      ->  'created_at' (kept)

        Usage:
            df.drop_by_substring("user")
    ```

    """
    columns_to_drop = [col for col in df.columns if substring in col]

    if not columns_to_drop:
        return df.copy()

    return df.drop(columns = columns_to_drop)


def drop_CLASS_columns(df: FrameT) -> FrameT:
    """Drop all columns that contain the substring "__CLASS__" from the data.

    Equivalent to `drop_by_substring(df, "__CLASS__")`; the marker is matched
    literally.

    Args:
        df: The source dataframe. The standalone function never modifies it.

    Returns:
        A new dataframe without the matching columns; the input is not modified.

    Example:
    ```
        Column Removal:
            'metadata.__CLASS__'  ->  (dropped)
            'object.__CLASS__id'  ->  (dropped)
            'user_name'           ->  'user_name' (kept)

        Usage:
            df.drop_CLASS_columns()
    ```

    """
    return drop_by_substring(df, "__CLASS__")


def rename_by_substring(df: FrameT, old_substring: str, new_substring: str) -> FrameT:
    """Rename columns by replacing a specific substring with a new one.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        old_substring (str): The text to search for within the column names.
            Matched literally and replaced everywhere it occurs.
        new_substring (str): The text to replace the old substring with.

    Returns:
        A new dataframe with renamed columns; the input is not modified. Columns
        without the substring are kept unchanged, and when no column name
        contains `old_substring` a copy of the input is returned.

    Example:
    ```
        Column Transformation:
            'user_display_name'  ->  'user_name'
            'post_display_name'  ->  'post_name'
            'created_at'         ->  'created_at' (unchanged)

        Usage:
            df.rename_by_substring("display_name", "name")
    ```

    """
    columns_to_rename = {
        col: col.replace(old_substring, new_substring)
        for col in df.columns
        if old_substring in col
    }

    if not columns_to_rename:
        return df.copy()

    return df.rename(columns = columns_to_rename)


def rename_all_DOTS(df: FrameT, unified_separator: str = "_") -> FrameT:
    """Replace dots in column names with a unified separator.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        unified_separator (str): The new string to replace dots with.
            Defaults to "_".

    Returns:
        A new dataframe with renamed columns; the input is not modified. Column
        names without a dot are kept unchanged.

    Example:
    ```
        Column Transformation:
            'location.display_name'  ->  'location_display_name'
            'user.id'                ->  'user_id'
            'status'                 ->  'status' (unchanged)

        Usage:
            df.rename_all_DOTS(unified_separator = "_")
    ```

    """
    return rename_by_substring(df, ".", unified_separator)


def reorder_columns(df: FrameT, *first_cols: Any) -> FrameT:
    """Reorder the dataframe by moving a specified list of columns to the front.

    Any columns not mentioned in `first_cols` will be appended to the end
    preserving their original relative order.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        first_cols (tuple): Column names that should appear first. Names that
            are not present in `df.columns` are ignored.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new dataframe with reordered columns; the input is not modified.
        Unlisted columns keep their relative order at the end, and when none of
        `first_cols` exist a copy of the input is returned.

    Example:
    ```
        Initial Columns: ['C', 'A', 'D', 'B']

        Operation: reorder_columns('A', 'B')
        Result:    ['A', 'B', 'C', 'D']

        Usage:
            df.reorder_columns("id", "timestamp")
    ```

    """
    column_set = set(df.columns)
    ordered = [col for col in first_cols if col in column_set]

    if not ordered:
        return df.copy()

    ordered_set = set(ordered)
    final_order = ordered + [col for col in df.columns if col not in ordered_set]

    return df[final_order]


def melt_transform_pivot(
    df: FrameT,
    id_vars: list | str,
    value_vars: list | str | None = None,
    transform_func: Callable | None = None,
    aggfunc: str | Callable = 'first',
    var_name: str = 'variable_name',
    value_name: str = 'variable_value',
    pivot_index: list | str | None = None,
    pivot_columns: list | str | None = None,
    **kwargs: Any
) -> FrameT:
    """Reshape, transform, and pivot selected columns back to wide form.

    Notes:
        Useful when applying the same transformation across several value
        columns through one temporary long-form series. Duplicate
        identifier/value-column pairs are resolved with
        `aggfunc`, so the output can have fewer rows than the input and has a
        fresh RangeIndex. By default, the method pivots back using `id_vars`
        as rows and the melted variable column (`var_name`) as output columns.
        Use `pivot_index` and `pivot_columns` only when you want a different
        pivot layout from the melted dataframe.

        The standalone function never modifies `df`.

    Args:
        df: The source dataframe. The standalone function never modifies it.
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
        **kwargs: Additional keyword arguments to pass to `transform_func`.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new, reshaped dataframe; the input is not modified.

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
        df.melt_transform_pivot(
            id_vars="user_id",
            value_vars=["col1", "col2", "col3"],
            transform_func=lambda s: s.str.upper()
        )
    ```

    """
    if isinstance(id_vars, str):
        id_vars = [id_vars]

    elif id_vars is None:
        id_vars = []

    else:
        try:
            id_vars = list(id_vars)

        except TypeError as e:
            raise TypeError("id_vars must be a column name or an iterable of column names") from e

    if isinstance(value_vars, str):
        value_vars = [value_vars]

    elif value_vars is not None:
        try:
            value_vars = list(value_vars)

        except TypeError as e:
            raise TypeError("value_vars must be a column name, an iterable of column names, or None") from e

    if not id_vars:
        raise ValueError("id_vars must contain at least one column name")

    if not isinstance(var_name, str) or not var_name.strip():
        raise ValueError("var_name must be a non-empty string")

    if not isinstance(value_name, str) or not value_name.strip():
        raise ValueError("value_name must be a non-empty string")

    if var_name == value_name:
        raise ValueError("var_name and value_name must be different")

    duplicate_id_vars = pd.Index(id_vars)
    if duplicate_id_vars.has_duplicates:
        duplicates = duplicate_id_vars[duplicate_id_vars.duplicated()].unique().tolist()

        raise ValueError(f"id_vars contains duplicate columns: {duplicates}")

    missing_id_vars = [col for col in id_vars if col not in df.columns]
    if missing_id_vars:
        raise ValueError(
            f"id_vars not found in dataframe: {missing_id_vars}"
            + suggest_closest(missing_id_vars[0], df.columns)
        )

    if value_vars is None:
        id_vars_set = set(id_vars)
        value_vars = [col for col in df.columns if col not in id_vars_set]

    duplicate_value_vars = pd.Index(value_vars)
    if duplicate_value_vars.has_duplicates:
        duplicates = duplicate_value_vars[duplicate_value_vars.duplicated()].unique().tolist()
        raise ValueError(f"value_vars contains duplicate columns: {duplicates}")

    missing_value_vars = [col for col in value_vars if col not in df.columns]
    if missing_value_vars:
        raise ValueError(
            f"value_vars not found in dataframe: {missing_value_vars}"
            + suggest_closest(missing_value_vars[0], df.columns)
        )

    if not value_vars:
        raise ValueError("value_vars must contain at least one column after excluding id_vars")

    id_vars_set = set(id_vars)
    overlapping_vars = [col for col in value_vars if col in id_vars_set]
    if overlapping_vars:
        raise ValueError(f"value_vars cannot include id_vars columns: {overlapping_vars}")

    reserved_name_conflicts = [name for name in [var_name, value_name] if name in id_vars_set]
    if reserved_name_conflicts:
        raise ValueError(f"var_name and value_name cannot conflict with id_vars: {reserved_name_conflicts}")

    if value_name in df.columns:
        raise ValueError("value_name cannot match an existing dataframe column name")

    if not isinstance(aggfunc, str) and not callable(aggfunc):
        raise TypeError("aggfunc must be a string or callable")

    if transform_func is not None and not callable(transform_func):
        raise TypeError("transform_func must be callable when provided")

    melted = pd.DataFrame(df).melt(
        id_vars = id_vars,
        value_vars = value_vars,
        var_name = var_name,
        value_name = value_name
    )

    if transform_func is not None:
        try:
            transformed_values = transform_func(melted[value_name], **kwargs)

        except Exception as e:
            raise RuntimeError(f"transform_func failed while processing '{value_name}': {e}") from e

        try:
            transformed_length = len(transformed_values)

        except TypeError:
            raise ValueError("transform_func must return a same-length array-like or Series")

        if transformed_length != len(melted):
            raise ValueError("transform_func must return the same number of values as the melted dataframe")

        try:
            transformed_values = pd.Series(transformed_values)

        except Exception as e:
            raise ValueError("transform_func must return a one-dimensional array-like or Series") from e

        if transformed_values.ndim != 1:
            raise ValueError("transform_func must return a one-dimensional array-like or Series")

        melted[value_name] = transformed_values.to_numpy()

    actual_pivot_columns: str | list
    if isinstance(pivot_columns, str):
        actual_pivot_columns = pivot_columns
        pivot_columns_list = [pivot_columns]

    elif pivot_columns is None:
        actual_pivot_columns = var_name
        pivot_columns_list = [var_name]

    else:
        try:
            pivot_columns_list = list(pivot_columns)

        except TypeError as e:
            raise TypeError("pivot_columns must be a column name, an iterable of column names, or None") from e

        actual_pivot_columns = pivot_columns_list

    if pivot_index is not None:
        if isinstance(pivot_index, str):
            actual_pivot_index = [pivot_index]

        else:
            try:
                actual_pivot_index = list(pivot_index)

            except TypeError as e:
                raise TypeError("pivot_index must be a column name, an iterable of column names, or None") from e
    else:
        if pivot_columns is not None:
            actual_pivot_index = [col for col in id_vars if col not in pivot_columns_list]

            if var_name not in pivot_columns_list:
                actual_pivot_index.append(var_name)

        else:
            actual_pivot_index = id_vars

    if not actual_pivot_index:
        raise ValueError("pivot_index must contain at least one column name")

    if not pivot_columns_list:
        raise ValueError("pivot_columns must contain at least one column name")

    duplicate_pivot_index = pd.Index(actual_pivot_index)
    if duplicate_pivot_index.has_duplicates:
        duplicates = duplicate_pivot_index[duplicate_pivot_index.duplicated()].unique().tolist()
        raise ValueError(f"pivot_index contains duplicate columns: {duplicates}")

    duplicate_pivot_columns = pd.Index(pivot_columns_list)
    if duplicate_pivot_columns.has_duplicates:
        duplicates = duplicate_pivot_columns[duplicate_pivot_columns.duplicated()].unique().tolist()
        raise ValueError(f"pivot_columns contains duplicate columns: {duplicates}")

    valid_pivot_columns = set(id_vars + [var_name])
    missing_pivot_index = [col for col in actual_pivot_index if col not in valid_pivot_columns]
    if missing_pivot_index:
        raise ValueError(
            f"pivot_index columns are not available after melting: {missing_pivot_index}"
            + suggest_closest(missing_pivot_index[0], valid_pivot_columns)
        )

    missing_pivot_columns = [col for col in pivot_columns_list if col not in valid_pivot_columns]
    if missing_pivot_columns:
        raise ValueError(
            f"pivot_columns are not available after melting: {missing_pivot_columns}"
            + suggest_closest(missing_pivot_columns[0], valid_pivot_columns)
        )

    pivot_index_set = set(actual_pivot_index)
    overlapping_pivot_columns = [col for col in pivot_columns_list if col in pivot_index_set]
    if overlapping_pivot_columns:
        raise ValueError(f"pivot_index and pivot_columns cannot contain the same columns: {overlapping_pivot_columns}")

    try:
        pivoted = melted.pivot_table(
            index = actual_pivot_index,
            columns = actual_pivot_columns,
            values = value_name,
            aggfunc = cast(Any, aggfunc)
        ).reset_index()

    except Exception as e:
        raise ValueError(f"Could not pivot melted dataframe with the provided arguments: {e}") from e

    pivoted.columns.name = None

    return like(df, pivoted)


def move_column(df: FrameT, col_to_move: str, col_target: str, position: ColumnPosition = "after") -> FrameT:
    """Move a specific column to a new position relative to a target column.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        col_to_move (str): The name of the column you want to relocate.
        col_target (str): The reference column where the move will happen.
        position (str): Whether to place the column "after" or "before" the
            target column. Defaults to "after".

    Returns:
        A new dataframe with the column moved; the input is not modified. If
        either column is absent, an unchanged copy is returned.

    Raises:
        ValueError: If the `position` argument is not 'after' or 'before'.
            The check runs after the missing-column check, so an unknown
            column returns a copy rather than raising.

    Example:
    ```
        Initial Columns: ['A', 'B', 'C', 'D']

        Operation: move_column(col_to_move='A', col_target='C', position='after')
        Result:    ['B', 'C', 'A', 'D']

        Usage:
            df.move_column("user_id", "user_name", position="before")
    ```

    """
    if col_to_move not in df.columns or col_target not in df.columns:
        return df.copy()

    if position not in _COLUMN_POSITIONS:
        raise ValueError("position parameter must be 'after' or 'before'")

    cols = df.columns.to_list()
    cols.remove(col_to_move)
    target_index = cols.index(col_target)

    insert_index = target_index + 1 if position == "after" else target_index

    cols.insert(insert_index, col_to_move)
    return df[cols]


def align_lat_lng(df: FrameT) -> FrameT:
    """Place the longitude column immediately after the latitude column.

    .. note::
    This method strictly expects the column names to be exactly **'latitude'**
    and **'longitude'** (case-sensitive). If the columns are named differently
    (e.g., 'lat' or 'LONG'), the alignment will not occur.

    Args:
        df: The source dataframe. The standalone function never modifies it.

    Returns:
        A new dataframe with aligned coordinate columns; the input is not
        modified, and when either column is absent an unchanged copy is
        returned.

    Example:
    ```
        Column Reordering:
            ['longitude', 'id', 'latitude']  ->  ['id', 'latitude', 'longitude']

        Usage:
            df.align_lat_lng()
    ```

    """
    return move_column(df, col_to_move = "longitude", col_target = "latitude", position = "after")


def _is_non_missing(value: Any) -> bool:
    """Return True when an extracted list element is not a scalar missing value.

    Container elements such as nested lists, tuples, dicts, sets, or NumPy
    arrays are treated as present values rather than scalar NAs.

    Args:
        value (Any): Extracted list element to inspect.

    Returns:
        bool: True when ``value`` is present and not a scalar missing value.
    """
    if value is None:
        return False
    if isinstance(value, (str, int, np.integer, bool, np.bool_)):
        return True
    if isinstance(value, (float, np.floating)):
        return not math.isnan(float(value))
    if value is pd.NA or value is pd.NaT:
        return False
    if isinstance(value, (list, tuple, dict, set, frozenset, np.ndarray)):
        return True
    if not pd.api.types.is_scalar(value):
        return True
    return bool(pd.notna(value))


def _extract_list_indices(
    source_values: list[Any],
    indices: list[int],
    *,
    explode_rows: bool,
) -> list[Any]:
    """Extract multiple indices from list-like cells in a single pass.

    Args:
        source_values (list[Any]): Raw column values to inspect.
        indices (list[int]): Positional indices to read from each sequence cell.
        explode_rows (bool): When True, return per-row lists of non-missing
            extracted values; otherwise join non-blank stringified values with
            ``', '``.

    Returns:
        list[Any]: Extracted per-row lists or joined strings aligned with
        ``source_values``.
    """
    output: list[Any] = []
    if explode_rows:
        for cell in source_values:
            if isinstance(cell, (list, tuple, str, bytes, np.ndarray)):
                cell_len = len(cell)
                extracted_row: list[Any] = []
                for idx in indices:
                    if -cell_len <= idx < cell_len:
                        item = cell[idx]
                        if _is_non_missing(item):
                            extracted_row.append(item)
                output.append(extracted_row)
            else:
                output.append([])
        return output

    for cell in source_values:
        if isinstance(cell, (list, tuple, str, bytes, np.ndarray)):
            cell_len = len(cell)
            parts: list[str] = []
            for idx in indices:
                if -cell_len <= idx < cell_len:
                    item = cell[idx]
                    if _is_non_missing(item) and (text := str(item)).strip() != '':
                        parts.append(text)
            output.append(', '.join(parts))
        else:
            output.append('')
    return output


def split_list_objects(
    df: FrameT,
    source_col: str,
    remove_source_col: bool = False,
    explode_rows: bool = False,
    cartesian_explode: bool = False,
    **target_cols_and_indices: Any
) -> FrameT:
    """Extract specific elements from lists stored within a column into new columns.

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
        - The standalone function never modifies `df`. A missing `source_col` returns an
          unchanged copy.

    Args:
        df: The source dataframe. The standalone function never modifies it.
        source_col (str): The name of the column containing list-like objects.
        remove_source_col (bool): If True, deletes the original source column after
            extraction. Defaults to False.
        explode_rows (bool): If True, and an index list is provided, expands the
            dataframe so each extracted element gets its own row. With no target
            columns it explodes `source_col` itself. Defaults to False.
        cartesian_explode (bool): If True and multiple target columns are exploded,
            performs a sequential explode resulting in a cartesian product. Defaults to False.
        **target_cols_and_indices: Keyword arguments where the key is the new
            column name and the value is the index (int), the sentinel `None` or
            `'all'`, or a list of indices (list) to extract from the source list.
        inplace (bool): `BaseData` methods and the `df.bynat` accessor only; the
            standalone function has no such parameter and always returns a new
            frame. When True, the receiver is mutated in place. Defaults to
            False.

    Returns:
        A new dataframe with the extracted columns; the input is not modified.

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
            df.split_list_objects("coordinates", remove_source_col=True, lat=[0], long=[1])

            # Extract and explode in parallel
            df.split_list_objects("skills", explode_rows=True, tech=[0, 1], soft=[2, 3])

            # Extract and explode generating all combinations (Cartesian Product)
            df.split_list_objects("attributes", explode_rows=True, cartesian_explode=True, colors=[0, 1], sizes=[2, 3])
    ```

    """
    if source_col not in df.columns:
        return df.copy()

    result = df.copy()

    if explode_rows and not target_cols_and_indices:
        result = result.explode(source_col, ignore_index = True)

    elif target_cols_and_indices:
        cols_to_explode = []
        source_values: list[Any] | None = None

        for col, index in target_cols_and_indices.items():
            if index is None or index == 'all':
                result[col] = result[source_col]

                if explode_rows:
                    cols_to_explode.append(col)

            elif isinstance(index, list):
                if source_values is None:
                    source_values = result[source_col].tolist()
                result[col] = _extract_list_indices(
                    source_values, index, explode_rows = explode_rows
                )
                if explode_rows:
                    cols_to_explode.append(col)

            else:
                result[col] = result[source_col].str[index]

        if explode_rows and cols_to_explode:
            if cartesian_explode:
                for col in cols_to_explode:
                    result = result.explode(col, ignore_index = True)

            else:
                result = result.explode(cols_to_explode, ignore_index = True)

    if remove_source_col:
        result = result.drop(columns = [source_col])

    return result
