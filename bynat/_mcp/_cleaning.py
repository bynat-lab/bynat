"""Cleaning, text, column, imputation, outlier, and stats operations for MCP."""

from __future__ import annotations

from typing import Any, Literal, cast

import pandas as pd

from bynat.cleaning import BaseData

from ._internal import (
    normalize_group_cols,
    normalize_target_cols,
    require_columns,
    require_numeric_target,
    require_positive_int,
    rows_to_frame,
    to_json_scalar,
    validate_move_position,
    validate_outlier_action,
    validate_strategy,
    validate_tie_breaker,
)
from ._types import (
    CategorizeResult,
    DropColumnsResult,
    ExtractKeywordsResult,
    FillMissingResult,
    OutliersResult,
    RenameResult,
    RowsResult,
)

__all__ = [
    "categorize_by_reference_rows",
    "drop_by_substring_rows",
    "extract_keywords_rows",
    "fill_missing_from_rows",
    "fill_missing_rows",
    "find_outliers_rows",
    "hierarchical_stats_rows",
    "move_column_rows",
    "rename_by_substring_rows",
    "rename_dots_rows",
    "reorder_columns_rows",
    "truncate_text_rows",
]


def rename_dots_rows(
    rows: list[dict[str, Any]],
    separator: str = "_",
) -> RenameResult:
    """Replace dots in column names with a separator, rejecting collisions.

    Args:
        rows: Input JSON record list.
        separator: Replacement string for dots. Defaults to ``"_"``.

    Returns:
        Dictionary with ``"rows"`` and ``"renamed"`` mapping of changed names.

    Raises:
        ValueError: If ``separator`` is empty or dot replacement creates
            duplicate or blank column names.
    """
    if not isinstance(separator, str) or not separator:
        raise ValueError("separator must be a non-empty string.")
    frame = rows_to_frame(rows)
    names = BaseData(frame).rename_all_DOTS(unified_separator=separator).columns
    if any(not str(name).strip() for name in names):
        raise ValueError("Replacement separator produced a blank column name.")
    if not names.is_unique:
        raise ValueError("Rename conflicting columns before replacing dots.")
    mapping = dict(zip(frame.columns, names, strict=True))
    renamed = {old: new for old, new in mapping.items() if old != new}
    return {
        "rows": [{mapping[k]: v for k, v in row.items()} for row in rows],
        "renamed": renamed,
    }


def fill_missing_rows(
    rows: list[dict[str, Any]],
    target: str | list[str],
    group: str | list[str],
    strategy: str = "median",
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: str = "sorted",
) -> FillMissingResult:
    """Fill missing values using hierarchical group statistics.

    Args:
        rows: Input JSON record list.
        target: One column name or a list of column names whose missing values
            should be filled.
        group: One grouping column name or an ordered hierarchy of column names.
        strategy: Imputation strategy (``"median"``, ``"mean"``, or ``"mode"``).
        min_samples: Minimum observed rows required in a group.
        fallback_global: Whether to fall back to the global statistic when no
            group meets ``min_samples``.
        tie_breaker: Mode tie-breaking rule (``"sorted"`` or ``"first"``).

    Returns:
        Dictionary with ``"rows"``, ``"filled_count"``, and ``"remaining_nulls"``.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    validated_strategy = validate_strategy(strategy)
    validated_tie_breaker = validate_tie_breaker(tie_breaker)
    require_positive_int(min_samples, "min_samples")

    target_cols = normalize_target_cols(target)
    frame = rows_to_frame(rows)
    require_columns(frame, target_cols, "target")
    group_cols = normalize_group_cols(
        frame, group, target if isinstance(target, str) else target_cols
    )
    for col in target_cols:
        if validated_strategy in {"median", "mean"}:
            require_numeric_target(frame, col)
        elif frame[col].isna().all():
            raise ValueError(
                f"Target column {col!r} has no non-null values to compute mode."
            )

    filled = BaseData(frame).fill_missing(
        *target_cols,
        strategy=cast(Literal["median", "mean", "mode"], validated_strategy),
        hierarchy_cols=group_cols,
        min_samples=min_samples,
        fallback_global=fallback_global,
        tie_breaker=cast(Literal["sorted", "first"], validated_tie_breaker),
    )
    output = [row.copy() for row in rows]
    filled_count = 0
    remaining_nulls = 0
    for col in target_cols:
        changed = frame[col].isna() & filled[col].notna()
        for i in frame.index[changed]:
            output[int(i)][col] = to_json_scalar(filled.at[i, col])
        filled_count += int(changed.sum())
        remaining_nulls += int(filled[col].isna().sum())
    return {
        "rows": output,
        "filled_count": filled_count,
        "remaining_nulls": remaining_nulls,
    }


def find_outliers_rows(
    rows: list[dict[str, Any]],
    target: str | list[str],
    group: str | list[str],
    min_samples: int = 5,
    fallback_global: bool = False,
    action: str = "flag",
) -> OutliersResult:
    """Detect IQR outliers per group and optionally mask or drop them.

    Args:
        rows: Input JSON record list.
        target: One numeric column name or a list of numeric column names to
            inspect for outliers.
        group: One grouping column name or an ordered hierarchy of column names.
        min_samples: Minimum observed rows required in a group.
        fallback_global: Whether to fall back to global IQR when no group meets
            ``min_samples``.
        action: One of ``"flag"`` (positions only), ``"mask"`` (replace flagged
            cells with ``None``), or ``"drop"`` (remove flagged rows).

    Returns:
        Dictionary containing zero-based outlier ``"positions"``, plus
        ``"rows"`` when ``action`` is ``"mask"`` or ``"drop"``.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    validated_action = validate_outlier_action(action)
    require_positive_int(min_samples, "min_samples")

    target_cols = normalize_target_cols(target)
    frame = rows_to_frame(rows)
    for col in target_cols:
        require_numeric_target(frame, col)
    group_cols = normalize_group_cols(
        frame, group, target if isinstance(target, str) else target_cols
    )

    masked = BaseData(frame).handle_outliers(
        *target_cols,
        hierarchy_cols=group_cols,
        min_samples=min_samples,
        fallback_global=fallback_global,
    )
    flagged_by_col: dict[str, list[int]] = {}
    position_set: set[int] = set()
    for col in target_cols:
        flagged = frame[col].notna() & masked[col].isna()
        col_positions = [int(i) for i in frame.index[flagged].tolist()]
        flagged_by_col[col] = col_positions
        position_set.update(col_positions)
    positions = sorted(position_set)
    result: OutliersResult = {"positions": positions}
    if validated_action == "mask":
        output = [row.copy() for row in rows]
        for col, col_positions in flagged_by_col.items():
            for idx in col_positions:
                output[idx][col] = None
        result["rows"] = output
    elif validated_action == "drop":
        result["rows"] = [
            row.copy() for idx, row in enumerate(rows) if idx not in position_set
        ]
    return result


def rename_by_substring_rows(
    rows: list[dict[str, Any]],
    old_substring: str,
    new_substring: str,
) -> RenameResult:
    """Rename columns by replacing a literal substring.

    Args:
        rows: Input JSON record list.
        old_substring: Non-empty literal substring to match.
        new_substring: Replacement text.

    Returns:
        Dictionary with ``"rows"`` and ``"renamed"`` mapping of changed names.

    Raises:
        ValueError: If ``old_substring`` is empty or renaming produces blank or
            duplicate column names.
    """
    if not isinstance(old_substring, str) or not old_substring:
        raise ValueError("old_substring must be a non-empty string.")
    if not isinstance(new_substring, str):
        raise ValueError("new_substring must be a string.")
    frame = rows_to_frame(rows)
    names = BaseData(frame).rename_by_substring(old_substring, new_substring).columns
    if any(not str(name).strip() for name in names):
        raise ValueError("Renaming produced a blank column name.")
    if not names.is_unique:
        raise ValueError("Renaming produced duplicate column names.")
    mapping = dict(zip(frame.columns, names, strict=True))
    renamed = {old: new for old, new in mapping.items() if old != new}
    return {
        "rows": [{mapping[k]: v for k, v in row.items()} for row in rows],
        "renamed": renamed,
    }


def drop_by_substring_rows(
    rows: list[dict[str, Any]],
    substring: str,
) -> DropColumnsResult:
    """Drop all columns whose names contain a literal substring.

    Args:
        rows: Input JSON record list.
        substring: Non-empty literal substring identifying columns to drop.

    Returns:
        Dictionary with ``"rows"`` and ``"dropped"`` column names.

    Raises:
        ValueError: If ``substring`` is empty or would drop every column.
    """
    if not isinstance(substring, str) or not substring:
        raise ValueError("substring must be a non-empty string.")
    frame = rows_to_frame(rows)
    dropped = [col for col in frame.columns if substring in col]
    if len(dropped) == len(frame.columns):
        raise ValueError(
            f"Substring {substring!r} would drop all columns {list(frame.columns)}."
        )
    result = BaseData(frame).drop_by_substring(substring)
    kept = set(result.columns)
    return {
        "rows": [{k: v for k, v in row.items() if k in kept} for row in rows],
        "dropped": dropped,
    }


def extract_keywords_rows(
    rows: list[dict[str, Any]],
    source_cols: list[str],
    keywords_by_column: dict[str, list[str]],
    remove_extracted: bool = False,
    use_regex: bool = False,
) -> ExtractKeywordsResult:
    """Extract case-insensitive keyword or regex matches into new columns.

    Args:
        rows: Input JSON record list.
        source_cols: Existing columns to search within.
        keywords_by_column: Mapping of output column names to ordered keyword
            or regex lists.
        remove_extracted: Whether to remove matched keywords from source columns.
        use_regex: Whether to interpret keyword entries as regular expressions.

    Returns:
        Dictionary with ``"rows"`` and ``"added_columns"``.

    Raises:
        ValueError: If ``source_cols`` or ``keywords_by_column`` is empty or
            invalid.
    """
    frame = rows_to_frame(rows)
    if not isinstance(source_cols, list) or not source_cols:
        raise ValueError("source_cols must be a non-empty list of column names.")
    require_columns(frame, source_cols, "source")
    if not isinstance(keywords_by_column, dict) or not keywords_by_column:
        raise ValueError(
            "keywords_by_column must be a non-empty object mapping target columns to keyword lists."
        )
    for target_col, kw_list in keywords_by_column.items():
        if not isinstance(target_col, str) or not target_col.strip():
            raise ValueError(
                f"Target column names must be nonblank strings; got {target_col!r}."
            )
        if (
            not isinstance(kw_list, list)
            or not kw_list
            or not all(isinstance(item, str) and item for item in kw_list)
        ):
            raise ValueError(
                f"Keywords for column {target_col!r} must be a non-empty list of non-empty strings."
            )

    before_cols = set(frame.columns)
    result = cast(Any, BaseData(frame)).extract_keywords(
        *source_cols,
        remove_extracted=remove_extracted,
        use_regex=use_regex,
        **keywords_by_column,
    )
    added = [col for col in result.columns if col not in before_cols]
    return {
        "rows": to_json_scalar(result.to_dict(orient="records")),
        "added_columns": added,
    }


def truncate_text_rows(
    rows: list[dict[str, Any]],
    delimiters_by_column: dict[str, str],
    regex: bool = True,
) -> RowsResult:
    """Truncate text values after a delimiter or regular expression per column.

    Args:
        rows: Input JSON record list.
        delimiters_by_column: Mapping of existing column names to delimiter
            strings or regex patterns.
        regex: Whether to interpret delimiters as regular expressions.

    Returns:
        Dictionary with ``"rows"`` containing the truncated records.

    Raises:
        ValueError: If ``delimiters_by_column`` is empty or references unknown
            columns.
    """
    frame = rows_to_frame(rows)
    if not isinstance(delimiters_by_column, dict) or not delimiters_by_column:
        raise ValueError(
            "delimiters_by_column must be a non-empty object mapping columns to delimiters."
        )
    require_columns(frame, list(delimiters_by_column.keys()), "target")
    result = cast(Any, BaseData(frame)).truncate_after_substring(
        regex=regex,
        **delimiters_by_column,
    )
    return {"rows": to_json_scalar(result.to_dict(orient="records"))}


def categorize_by_reference_rows(
    rows: list[dict[str, Any]],
    source_cols: list[str],
    target_col: str,
    reference: dict[str, list[str]],
    default_category: str = "Other",
) -> CategorizeResult:
    """Categorize text rows using a reference keyword lexicon.

    Requires the optional ``categorization`` extra (``pyahocorasick``).

    Args:
        rows: Input JSON record list.
        source_cols: Non-empty list of existing text column names to search.
        target_col: Output column name where matched categories are written.
        reference: Non-empty mapping of category names to non-empty keyword
            lists.
        default_category: Fallback category when no keyword matches.

    Returns:
        Dictionary with ``"rows"``, ``"target_col"``, ``"categorized_count"``,
        and ``"default_count"``.

    Raises:
        ValueError: If arguments or ``reference`` structure are invalid.
        ImportError: If the optional ``pyahocorasick`` extra is not installed.
    """
    frame = rows_to_frame(rows)
    if not isinstance(source_cols, list) or not source_cols:
        raise ValueError("source_cols must be a non-empty list of column names.")
    if not all(isinstance(col, str) and col.strip() for col in source_cols):
        raise ValueError("source_cols must contain nonblank column name strings.")
    require_columns(frame, source_cols, "source")
    if not isinstance(target_col, str) or not target_col.strip():
        raise ValueError("target_col must be a nonblank string.")
    if not isinstance(default_category, str):
        raise ValueError("default_category must be a string.")
    if not isinstance(reference, dict) or not reference:
        raise ValueError(
            "reference must be a non-empty object mapping categories to keyword lists."
        )
    for category, keywords in reference.items():
        if not isinstance(category, str) or not category.strip():
            raise ValueError(
                f"Reference category names must be nonblank strings; got {category!r}."
            )
        if (
            not isinstance(keywords, list)
            or not keywords
            or not all(isinstance(item, str) and item.strip() for item in keywords)
        ):
            raise ValueError(
                f"Keywords for category {category!r} must be a non-empty list of "
                "nonblank strings."
            )

    result = BaseData(frame).categorize_by_reference(
        *source_cols,
        target_col=target_col,
        reference=reference,
        default_category=default_category,
    )
    default_count = int((result[target_col] == default_category).sum())
    categorized_count = int(len(result) - default_count)
    return {
        "rows": to_json_scalar(result.to_dict(orient="records")),
        "target_col": target_col,
        "categorized_count": categorized_count,
        "default_count": default_count,
    }


def reorder_columns_rows(
    rows: list[dict[str, Any]],
    first_cols: list[str],
) -> RowsResult:
    """Move specified columns to the front while preserving row scalar types.

    Args:
        rows: Input JSON record list.
        first_cols: Non-empty list of distinct existing column names.

    Returns:
        Dictionary with reordered ``"rows"``.

    Raises:
        ValueError: If ``first_cols`` is empty, duplicated, or references
            unknown columns.
    """
    frame = rows_to_frame(rows)
    if not isinstance(first_cols, list) or not first_cols:
        raise ValueError("first_cols must be a non-empty list of column names.")
    if not all(isinstance(col, str) and col.strip() for col in first_cols):
        raise ValueError("first_cols must contain nonblank column name strings.")
    if len(set(first_cols)) != len(first_cols):
        raise ValueError(f"first_cols must be distinct; got {first_cols}.")
    require_columns(frame, first_cols, "reorder")
    ordered_cols = list(BaseData(frame).reorder_columns(*first_cols).columns)
    return {"rows": [{col: row[col] for col in ordered_cols} for row in rows]}


def move_column_rows(
    rows: list[dict[str, Any]],
    col_to_move: str,
    col_target: str,
    position: str = "after",
) -> RowsResult:
    """Move a single column immediately before or after a target column.

    Args:
        rows: Input JSON record list.
        col_to_move: Column name to reposition.
        col_target: Anchor column name.
        position: ``"before"`` or ``"after"``. Defaults to ``"after"``.

    Returns:
        Dictionary with reordered ``"rows"``.

    Raises:
        ValueError: If ``position`` is invalid, columns are identical, or
            either column is missing.
    """
    validated_position = validate_move_position(position)
    frame = rows_to_frame(rows)
    require_columns(frame, [col_to_move, col_target], "move")
    if col_to_move == col_target:
        raise ValueError("col_to_move and col_target must be distinct columns.")
    ordered_cols = list(
        BaseData(frame)
        .move_column(
            col_to_move,
            col_target,
            position=cast(Literal["before", "after"], validated_position),
        )
        .columns
    )
    return {"rows": [{col: row[col] for col in ordered_cols} for row in rows]}


def hierarchical_stats_rows(
    rows: list[dict[str, Any]],
    target: str,
    group: str | list[str],
    strategy: str = "median",
    tie_breaker: str = "sorted",
) -> dict[str, Any]:
    """Compute hierarchical group summary statistics for a target column.

    Args:
        rows: Input JSON record list.
        target: Target column to summarize.
        group: One grouping column name or an ordered hierarchy of column names.
        strategy: Statistic to compute (``"median"``, ``"mean"``, or ``"mode"``).
        tie_breaker: Mode tie-breaking rule (``"sorted"`` or ``"first"``).

    Returns:
        Dictionary with ``"stats"`` containing JSON-safe summary entries.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    validated_strategy = validate_strategy(strategy)
    validated_tie_breaker = validate_tie_breaker(tie_breaker)
    frame = rows_to_frame(rows)
    require_columns(frame, [target], "target")
    group_cols = normalize_group_cols(frame, group, target)
    if validated_strategy in {"median", "mean"}:
        require_numeric_target(frame, target)
    elif frame[target].isna().all():
        raise ValueError(
            f"Target column {target!r} has no non-null values to compute mode."
        )
    raw_stats = cast(Any, BaseData(frame)).get_hierarchical_stats(
        target,
        strategy=validated_strategy,
        hierarchy_cols=group_cols,
        tie_breaker=validated_tie_breaker,
        output_type=dict,
    )
    if isinstance(raw_stats, pd.DataFrame):
        payload = raw_stats.to_dict(orient="records")
    else:
        payload = raw_stats
    return {"stats": to_json_scalar(payload)}


def fill_missing_from_rows(
    rows: list[dict[str, Any]],
    reference_rows: list[dict[str, Any]],
    target: str,
    group: str | list[str] | None = None,
    match_cols: list[str] | None = None,
    strategy: str = "median",
    min_samples: int = 1,
    fallback_global: bool = False,
    tie_breaker: str = "sorted",
) -> FillMissingResult:
    """Fill missing values in ``rows`` using statistics from ``reference_rows``.

    Args:
        rows: Target JSON record list containing missing values.
        reference_rows: Reference JSON record list supplying observed statistics.
        target: Column to impute.
        group: Optional hierarchy grouping column name or ordered list.
        match_cols: Optional exact-match key columns shared by both tables.
        strategy: Imputation statistic (``"median"``, ``"mean"``, or ``"mode"``).
        min_samples: Minimum observed rows required in a reference group.
        fallback_global: Whether to fall back to the reference global statistic.
        tie_breaker: Mode tie-breaking rule (``"sorted"`` or ``"first"``).

    Returns:
        Dictionary with ``"rows"``, ``"filled_count"``, and ``"remaining_nulls"``.

    Raises:
        ValueError: If parameters, column names, or column dtypes are invalid.
    """
    validated_strategy = validate_strategy(strategy)
    validated_tie_breaker = validate_tie_breaker(tie_breaker)
    require_positive_int(min_samples, "min_samples")

    frame = rows_to_frame(rows)
    ref_frame = rows_to_frame(reference_rows)
    require_columns(frame, [target], "target")
    require_columns(ref_frame, [target], "reference target")

    if validated_strategy in {"median", "mean"}:
        if not frame[target].isna().all():
            require_numeric_target(frame, target)
        require_numeric_target(ref_frame, target)
    elif ref_frame[target].isna().all():
        raise ValueError(
            f"Reference column {target!r} has no non-null values to compute mode."
        )

    group_cols: list[str] | None = None
    if group is not None:
        group_cols = normalize_group_cols(frame, group, target)
        normalize_group_cols(ref_frame, group, target)

    validated_match_cols: list[str] | None = None
    if match_cols is not None:
        if not isinstance(match_cols, list) or not match_cols:
            raise ValueError("match_cols must be a non-empty list of column names.")
        if not all(isinstance(col, str) and col.strip() for col in match_cols):
            raise ValueError("match_cols must contain nonblank column name strings.")
        require_columns(frame, match_cols, "match")
        require_columns(ref_frame, match_cols, "reference match")
        if target in match_cols:
            raise ValueError(
                f"Target column {target!r} cannot also be used in match_cols."
            )
        validated_match_cols = list(match_cols)

    if not group_cols and not validated_match_cols and not fallback_global:
        raise ValueError(
            "Supply group, match_cols, or fallback_global=True for fill_missing_from."
        )

    filled = cast(Any, BaseData(frame)).fill_missing_from(
        ref_frame,
        target,
        match_cols=validated_match_cols,
        strategy=validated_strategy,
        hierarchy_cols=group_cols,
        min_samples=min_samples,
        fallback_global=fallback_global,
        tie_breaker=validated_tie_breaker,
    )
    output = [row.copy() for row in rows]
    changed = frame[target].isna() & filled[target].notna()
    for i in frame.index[changed]:
        output[int(i)][target] = to_json_scalar(filled.at[i, target])
    return {
        "rows": output,
        "filled_count": int(changed.sum()),
        "remaining_nulls": int(filled[target].isna().sum()),
    }
