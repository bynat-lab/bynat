"""Internal detail-building helpers shared by the validation evaluators."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .._types import DEFAULT_MAX_EXAMPLES, ColumnLabel, ColumnLabelInput
from .arguments import normalize_column_label

__all__ = [
    "ExampleOptions",
    "append_examples",
    "collapse_whitespace",
    "describe_ambiguous_column",
    "describe_custom_error",
    "describe_custom_failed",
    "describe_duplicates",
    "describe_incompatible",
    "describe_missing",
    "describe_missing_column",
    "describe_wrong_dtype",
    "sample_cell_values",
]


_EXAMPLE_CHARS = 40


@dataclass(frozen=True, slots=True)
class ExampleOptions:
    """Bundled options controlling how many examples a violation shows."""

    unique_examples: bool = True
    max_examples: int = DEFAULT_MAX_EXAMPLES


def _truncate_example(text: str) -> str:
    """Truncate one repr'd example to the configured character limit.

    Args:
        text: The repr'd example to truncate.

    Returns:
        The input when it fits, otherwise its first 40 characters.
    """
    return text if len(text) <= _EXAMPLE_CHARS else text[:_EXAMPLE_CHARS]


def _clean_example_value(value: object) -> object:
    """Convert NumPy scalars (including inside tuples) to Python scalars.

    Args:
        value: A raw cell value or tuple of cell values.

    Returns:
        The value with any ``np.generic`` scalars converted via ``.item()``.
    """
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, tuple):
        return tuple(_clean_example_value(item) for item in value)
    return value


def _example_parts(value: object) -> tuple[str, str]:
    """Return the deduplication key and display text for one value.

    Args:
        value: The raw cell value.

    Returns:
        A tuple of the original representation (used for distinctness before
        truncation) and the truncated representation used in output.
    """
    text = repr(_clean_example_value(value))
    return text, _truncate_example(text)


def _example(value: object) -> str:
    """Return a repr'd, truncated example value.

    Args:
        value: The raw cell value.

    Returns:
        The repr of a NumPy-scalar-cleaned value, truncated to 40 characters.
    """
    return _example_parts(value)[1]


def _sample_value(
    df: pd.DataFrame,
    column_positions: tuple[int, ...] | list[int],
    row_position: int,
) -> object:
    """Return one cell value or tuple of cell values at a row position.

    Args:
        df: The frame being validated; it is never modified.
        column_positions: Zero-based positions of the columns to sample.
        row_position: Zero-based row position to sample.

    Returns:
        A scalar for a single-column target, otherwise a tuple of cell values.
    """
    if len(column_positions) == 1:
        return df.iloc[row_position, column_positions[0]]
    return tuple(
        df.iloc[row_position, column_position] for column_position in column_positions
    )


def _columns_label(columns: tuple[ColumnLabel, ...] | list[ColumnLabel]) -> str:
    """Return a stable column label for detail text."""
    if len(columns) == 1:
        return repr(columns[0])
    return repr(list(columns))


def collapse_whitespace(text: str) -> str:
    """Collapse whitespace so a detail stays a single line.

    Args:
        text: The text to normalize.

    Returns:
        The text with whitespace collapsed to single spaces.
    """
    return " ".join(text.split())


def sample_cell_values(
    df: pd.DataFrame,
    column_positions: tuple[int, ...] | list[int],
    row_positions: tuple[int, ...] | list[int] | np.ndarray,
    limit: int = DEFAULT_MAX_EXAMPLES,
    *,
    unique_examples: bool = True,
) -> list[str]:
    """Return up to ``limit`` example values in row order.

    Args:
        df: The frame being validated; it is never modified.
        column_positions: Zero-based positions of the columns to sample.
        row_positions: Zero-based row positions to sample.
        limit: Maximum number of examples.
        unique_examples: When True, select distinct values by their original
            repr in first-appearance order and stop at ``limit`` distinct
            values. When False, include duplicates and take the first
            ``limit`` row positions.

    Returns:
        Repr'd, truncated values. Single-column targets yield scalar
        representations; multi-column targets yield tuple representations.
    """
    n_rows = len(row_positions)
    if limit <= 0 or n_rows == 0:
        return []
    if not unique_examples:
        head_positions = (
            row_positions[:limit].tolist()
            if isinstance(row_positions, np.ndarray)
            else row_positions[:limit]
        )
        return [
            _example(_sample_value(df, column_positions, row_position))
            for row_position in head_positions
        ]

    seen: set[str] = set()
    examples: list[str] = []
    head_slice = (
        row_positions[:64].tolist()
        if isinstance(row_positions, np.ndarray)
        else row_positions[:64]
    )
    for row_position in head_slice:
        value = _sample_value(df, column_positions, row_position)
        key, text = _example_parts(value)
        if key in seen:
            continue
        seen.add(key)
        examples.append(text)
        if len(examples) == limit:
            return examples

    if n_rows > 64:
        if len(column_positions) == 1:
            series = df.iloc[:, column_positions[0]]
            if series.dtype != object and not pd.api.types.is_float_dtype(series.dtype):
                tail = series.iloc[np.asarray(row_positions[64:], dtype=np.intp)]
                candidates: list[object] | None
                try:
                    candidates = tail.drop_duplicates().tolist()
                except TypeError:
                    candidates = None
                if candidates is not None:
                    for value in candidates:
                        key, text = _example_parts(value)
                        if key in seen:
                            continue
                        seen.add(key)
                        examples.append(text)
                        if len(examples) == limit:
                            break
                    return examples
        tail_iter = (
            row_positions[64:].tolist()
            if isinstance(row_positions, np.ndarray)
            else row_positions[64:]
        )
        for row_position in tail_iter:
            value = _sample_value(df, column_positions, row_position)
            key, text = _example_parts(value)
            if key in seen:
                continue
            seen.add(key)
            examples.append(text)
            if len(examples) == limit:
                break
    return examples


def append_examples(message: str, examples: list[str]) -> str:
    """Append an ``(e.g. ...)`` clause when examples exist.

    Args:
        message: The base detail message.
        examples: Repr'd example values.

    Returns:
        The message with an examples clause, or the message unchanged.
    """
    if not examples:
        return message
    return f"{message} (e.g. {', '.join(examples)})"


def describe_missing(
    columns: tuple[ColumnLabel, ...] | list[ColumnLabel],
    row_positions: tuple[int, ...] | list[int] | np.ndarray,
) -> str:
    """Describe a missing-value violation in one line.

    Args:
        columns: Target column label or labels.
        row_positions: Zero-based row positions with missing values.

    Returns:
        A single-line count and column description.
    """
    count = len(row_positions)
    if len(columns) == 1:
        noun = "value" if count == 1 else "values"
        return collapse_whitespace(f"{count} missing {noun} in {repr(columns[0])}")
    noun = "row" if count == 1 else "rows"
    return collapse_whitespace(
        f"{count} {noun} with missing values in {repr(list(columns))}"
    )


def describe_duplicates(
    columns: tuple[ColumnLabel, ...] | list[ColumnLabel],
    row_positions: tuple[int, ...] | list[int] | np.ndarray,
    df: pd.DataFrame,
    positions_by_column: dict[ColumnLabel, int],
    *,
    unique_examples: bool = True,
    max_examples: int = DEFAULT_MAX_EXAMPLES,
) -> str:
    """Describe a duplicate-value violation with example key values.

    Args:
        columns: Target column label or labels.
        row_positions: Zero-based row positions of later duplicate occurrences.
        df: The frame being validated; it is never modified.
        positions_by_column: Zero-based column positions keyed by column label.
        unique_examples: Whether to select distinct key values by repr before
            applying ``max_examples``.
        max_examples: Maximum number of example keys.

    Returns:
        A single-line count, column description, and up to ``max_examples``
        example keys.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    key_positions = tuple(positions_by_column[column] for column in columns)
    message = f"{count} duplicate {noun} in {_columns_label(columns)}"
    return collapse_whitespace(
        append_examples(
            message,
            sample_cell_values(
                df,
                key_positions,
                row_positions,
                limit=max_examples,
                unique_examples=unique_examples,
            ),
        )
    )


def describe_incompatible(
    column: ColumnLabelInput | tuple[ColumnLabelInput, ...] | list[ColumnLabelInput],
    row_positions: tuple[int, ...] | list[int] | np.ndarray,
    *,
    expected: str,
) -> str:
    """Describe values that could not be evaluated, without raw values.

    Args:
        column: Column label or label list for the affected values.
        row_positions: Zero-based row positions of the incompatible values.
        expected: Plain-English description of why the values are incompatible.

    Returns:
        A single-line message with the count; no raw cell values are included.
    """
    count = len(row_positions)
    noun = "value" if count == 1 else "values"
    if isinstance(column, (tuple, list)):
        label = _columns_label(tuple(normalize_column_label(item) for item in column))
    else:
        label = repr(normalize_column_label(column))
    return collapse_whitespace(f"{count} {noun} in {label} {expected}")


def describe_wrong_dtype(column: ColumnLabel, actual_dtype: str, expected: str) -> str:
    """Describe a dtype mismatch and name the actual dtype.

    Args:
        column: The target column label.
        actual_dtype: The column's actual dtype string.
        expected: Plain-English description of the expected dtype.

    Returns:
        A single-line message naming both dtypes.
    """
    return collapse_whitespace(
        f"column {column!r} has dtype {actual_dtype}, expected {expected}"
    )


def describe_missing_column(column: ColumnLabel) -> str:
    """Describe an absent target column.

    Args:
        column: The column label that was not found.

    Returns:
        The one-line detail ``column 'name' not found``.
    """
    return collapse_whitespace(f"column {column!r} not found")


def describe_ambiguous_column(column: ColumnLabel) -> str:
    """Describe a target column that occurs more than once.

    Args:
        column: The duplicated column label.

    Returns:
        The one-line detail naming the duplicated column.
    """
    return collapse_whitespace(f"column {column!r} appears more than once")


def describe_custom_failed(
    reason: str, row_positions: tuple[int, ...] | list[int] | np.ndarray
) -> str:
    """Describe rows rejected by a custom predicate.

    Args:
        reason: The machine-readable custom rule reason.
        row_positions: Zero-based row positions of the rejected rows.

    Returns:
        A single-line message with the rejected-row count.
    """
    count = len(row_positions)
    noun = "row" if count == 1 else "rows"
    return collapse_whitespace(f"{count} {noun} did not satisfy custom rule {reason!r}")


def describe_custom_error(message: object) -> str:
    """Describe a custom-predicate failure without emitting a traceback.

    Args:
        message: The exception type and message, or a shape problem.

    Returns:
        The one-line detail prefixed with ``Custom check error:``.
    """
    return collapse_whitespace(f"Custom check error: {message}")
