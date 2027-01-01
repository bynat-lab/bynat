"""Deliberate-break tests verifying the equivalence checker catches mismatches."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from benchmarks.compare import check_equivalence
from benchmarks.compare.adapters import (
    ADAPTERS,
    AdapterResult,
    BenchmarkAdapter,
    get_adapter,
)
from benchmarks.compare.check_equivalence import (
    compare_dataframes,
    compare_profile_summaries,
    compare_validation_summaries,
    main,
)
from benchmarks.compare.workloads import load_workload_input

pytestmark = pytest.mark.unit


def test_deliberate_break_dataframe_value_mismatch() -> None:
    df, _ = load_workload_input("grouped_outliers", rows=10_000)
    ref = get_adapter("bynat").run("grouped_outliers", df).output
    cand = ref.copy()
    valid_idx = int(np.flatnonzero(cand["salary"].notna().to_numpy())[0])
    cand.iloc[valid_idx, cand.columns.get_loc("salary")] = float(cand.iloc[valid_idx]["salary"]) + 1.0

    errors = compare_dataframes(ref, cand, workload="grouped_outliers", candidate_library="pandas")
    assert errors
    msg = " ".join(errors)
    assert all(tok in msg for tok in ("grouped_outliers", "pandas", "salary", f"first_row={valid_idx}"))


def test_deliberate_break_string_value_mismatch() -> None:
    df, _ = load_workload_input("keyword_extraction", rows=10_000)
    ref = get_adapter("bynat").run("keyword_extraction", df).output
    cand = ref.copy()
    valid_idx = int(np.flatnonzero(cand["skill"].notna().to_numpy())[0])
    cand.iloc[valid_idx, cand.columns.get_loc("skill")] = "WRONG_SKILL"

    errors = compare_dataframes(ref, cand, workload="keyword_extraction", candidate_library="pandas")
    assert errors
    msg = " ".join(errors)
    assert all(tok in msg for tok in ("keyword_extraction", "pandas", "skill", f"first_row={valid_idx}"))


def test_deliberate_break_schema_and_column_order() -> None:
    ref = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
    cand_swapped = ref[["b", "a"]]
    errors = compare_dataframes(
        ref, cand_swapped, workload="profiling", candidate_library="pandas"
    )
    assert errors and "column names/order mismatch" in errors[0]

    cand_renamed = ref.rename(columns={"b": "b_renamed"})
    errors_ren = compare_dataframes(
        ref, cand_renamed, workload="profiling", candidate_library="pandas"
    )
    assert errors_ren and "column names/order mismatch" in errors_ren[0]


def test_deliberate_break_dtype_and_categorical_metadata() -> None:
    ref_num = pd.DataFrame({"x": pd.Series([1, 2, 3], dtype="int64")})
    cand_num = pd.DataFrame({"x": pd.Series([1.0, 2.0, 3.0], dtype="float64")})
    err_num = compare_dataframes(
        ref_num, cand_num, workload="profiling", candidate_library="pandas"
    )
    assert err_num and "dtype mismatch" in err_num[0]

    ref_cat = pd.DataFrame(
        {"tier": pd.Categorical(["a", "b"], categories=["a", "b"], ordered=True)}
    )
    cand_cat = pd.DataFrame(
        {"tier": pd.Categorical(["a", "b"], categories=["a", "b"], ordered=False)}
    )
    err_cat = compare_dataframes(
        ref_cat, cand_cat, workload="profiling", candidate_library="pandas"
    )
    assert err_cat and "categorical metadata mismatch" in err_cat[0]


def test_deliberate_break_row_order_and_index() -> None:
    ref = pd.DataFrame({"v": [10, 20, 30]})
    cand_rev = pd.DataFrame({"v": [20, 10, 30]})
    err_rev = compare_dataframes(
        ref, cand_rev, workload="profiling", candidate_library="pandas"
    )
    assert err_rev and "value mismatch" in err_rev[0]

    cand_idx = ref.copy()
    cand_idx.index = pd.RangeIndex(1, 4)
    err_idx = compare_dataframes(
        ref, cand_idx, workload="profiling", candidate_library="pandas"
    )
    assert err_idx and "index mismatch" in err_idx[0]


def test_deliberate_break_missing_value_mask() -> None:
    ref = pd.DataFrame({"salary": [10.0, 20.0, 30.0]})
    cand = pd.DataFrame({"salary": [10.0, np.nan, 30.0]})
    errors = compare_dataframes(
        ref, cand, workload="grouped_outliers", candidate_library="pandas"
    )
    assert errors
    assert "missing-value mask mismatch" in errors[0]
    assert "first_row=1" in errors[0]


def test_deliberate_break_validation_and_profile_summaries() -> None:
    df_val, _ = load_workload_input("six_rule_validation", rows=10_000)
    ref_val = get_adapter("bynat").run("six_rule_validation", df_val).output
    cand_val = copy.deepcopy(ref_val)
    dropped = cand_val["rules"]["unique:record_id"]["failed_positions"].pop(0)
    val_errors = compare_validation_summaries(
        ref_val, cand_val, workload="six_rule_validation", candidate_library="pandas"
    )
    assert val_errors
    val_msg = " ".join(val_errors)
    assert "unique:record_id" in val_msg
    assert str(dropped) in val_msg

    df_prof, _ = load_workload_input("profiling", rows=10_000)
    ref_prof = get_adapter("bynat").run("profiling", df_prof).output
    cand_prof = copy.deepcopy(ref_prof)
    cand_prof["columns"]["amount"]["numeric_stats"]["mean"] += 1.0
    prof_errors = compare_profile_summaries(
        ref_prof, cand_prof, workload="profiling", candidate_library="pandas"
    )
    assert prof_errors
    prof_msg = " ".join(prof_errors)
    assert "amount" in prof_msg
    assert "numeric_stats.mean" in prof_msg


def test_deliberate_break_cli_exits_nonzero_and_reports_target(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    real_pandas = get_adapter("pandas")

    class _BrokenPandasAdapter(BenchmarkAdapter):
        name = "pandas"
        package_name = "pandas"

        def run(self, workload: str, df: pd.DataFrame) -> AdapterResult:
            res = real_pandas.run(workload, df)
            if workload == "grouped_outliers" and res.status == "ok":
                out: Any = res.output.copy()
                idx = int(np.flatnonzero(out["salary"].notna().to_numpy())[0])
                out.iloc[idx, out.columns.get_loc("salary")] = float(out.iloc[idx]["salary"]) + 42.0
                return AdapterResult(library="pandas", workload=workload, status="ok", output=out)
            return res

    patched = dict(ADAPTERS)
    patched["pandas"] = _BrokenPandasAdapter()
    monkeypatch.setattr(check_equivalence, "ADAPTERS", patched)

    out_json = tmp_path / "broken_eq.json"
    exit_code = main(
        ["--workloads", "grouped_outliers", "--libraries", "pandas", "--rows", "10000", "--json-out", str(out_json)]
    )
    captured = capsys.readouterr().out
    report = json.loads(out_json.read_text(encoding="utf-8"))

    assert exit_code == 1
    assert report["passed"] is False
    assert report["counts"]["failed"] == 1
    for text in (captured, json.dumps(report)):
        assert "grouped_outliers" in text
        assert "pandas" in text
        assert "salary" in text
