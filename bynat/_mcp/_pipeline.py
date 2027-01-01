"""Batch pipeline dispatch and orchestration for local MCP operations."""

from __future__ import annotations

from typing import Any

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
from ._internal import rows_to_frame
from ._quality import profile_rows, suggest_rules_rows, validate_rows
from ._types import MAX_PIPELINE_STEPS, PipelineResult, PipelineStepResult

__all__ = ["PIPELINE_OPS", "pipeline_rows"]

PIPELINE_OPS: dict[str, Any] = {
    "rename_dots": rename_dots_rows,
    "rename_by_substring": rename_by_substring_rows,
    "drop_by_substring": drop_by_substring_rows,
    "reorder_columns": reorder_columns_rows,
    "move_column": move_column_rows,
    "fill_missing": fill_missing_rows,
    "fill_missing_from": fill_missing_from_rows,
    "find_outliers": find_outliers_rows,
    "extract_keywords": extract_keywords_rows,
    "truncate_text": truncate_text_rows,
    "categorize_by_reference": categorize_by_reference_rows,
    "hierarchical_stats": hierarchical_stats_rows,
    "distribution": categorical_distribution_rows,
    "aggregate": numerical_aggregation_rows,
    "kpi": kpi_value_rows,
    "bins": bins_rows,
    "time_series": time_series_rows,
    "profile": profile_rows,
    "suggest_rules": suggest_rules_rows,
    "validate": validate_rows,
}


def pipeline_rows(
    rows: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> PipelineResult:
    """Run a sequence of cleaning, analytics, and validation operations.

    Each step is a mapping ``{"op": "<name>", "args": {...}}``. Whenever a step
    returns ``"rows"``, those rows feed the next step and are omitted from the
    step summary to keep the response compact. Summary steps (such as
    ``profile``, ``validate``, ``hierarchical_stats``, ``distribution``,
    ``aggregate``, ``kpi``, ``bins``, ``time_series``, and ``suggest_rules``)
    record their output without modifying the current table rows so chaining can
    continue. If a step leaves zero rows and another step follows, a
    ``ValueError`` is raised.

    Args:
        rows: Input JSON record list.
        steps: Ordered list of 1 to 20 pipeline step mappings.

    Returns:
        Dictionary with final ``"rows"`` and compact per-step ``"steps"``
        summaries.

    Raises:
        ValueError: If ``rows``, ``steps``, any op name, or any step arguments
            are invalid, or if a step follows an empty intermediate table.
    """
    rows_to_frame(rows)
    if not isinstance(steps, list) or not steps:
        raise ValueError(f"Supply 1 to {MAX_PIPELINE_STEPS} pipeline steps.")
    if len(steps) > MAX_PIPELINE_STEPS:
        raise ValueError(
            f"Received {len(steps)} steps; maximum is {MAX_PIPELINE_STEPS}."
        )

    current_rows = [row.copy() for row in rows]
    step_results: list[PipelineStepResult] = []
    allowed_ops = sorted(PIPELINE_OPS)

    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(
                f"Step {idx} must be a JSON object with 'op' and optional 'args'."
            )
        op_name = step.get("op")
        if not isinstance(op_name, str) or op_name not in PIPELINE_OPS:
            raise ValueError(
                f"Step {idx} has unsupported op {op_name!r}. Choose one of: {allowed_ops}."
            )
        if not current_rows:
            raise ValueError(
                f"Step {idx} ({op_name}): previous step left 0 rows; cannot continue pipeline."
            )
        op_args = step.get("args", {})
        if not isinstance(op_args, dict):
            raise ValueError(f"Step {idx} ({op_name}): 'args' must be a JSON object.")
        if "rows" in op_args:
            raise ValueError(
                f"Step {idx} ({op_name}): do not pass 'rows' inside step args."
            )
        try:
            output = PIPELINE_OPS[op_name](current_rows, **op_args)
        except TypeError as exc:
            raise ValueError(f"Step {idx} ({op_name}): {exc}") from exc

        if isinstance(output, dict) and "rows" in output:
            current_rows = output["rows"]
            summary = {k: v for k, v in output.items() if k != "rows"}
        else:
            summary = dict(output)
        step_results.append({"step": idx, "op": op_name, "result": summary})

    return {"rows": current_rows, "steps": step_results}
