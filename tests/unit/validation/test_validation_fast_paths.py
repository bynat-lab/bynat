from dataclasses import FrozenInstanceError
from typing import cast

import numpy as np
import pandas as pd
import pytest

from bynat.validation import (
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Unique,
    Violation,
    validate,
)
from bynat.validation._internal import ValidationFrameCache

pytestmark = pytest.mark.unit


def test_violation_from_position_array_validates_and_copies():
    arr = np.array([0, 3, 7], dtype=np.intp)
    violation = Violation._from_position_array("missing_value", ("a",), arr, "detail")
    assert violation.columns == ("a",)
    assert violation.row_positions == (0, 3, 7)
    arr[0] = 99
    assert violation.row_positions == (0, 3, 7)
    with pytest.raises(FrozenInstanceError):
        violation.detail = "other"

    empty = Violation._from_position_array(
        "custom_rule", ["a"], np.empty(0, dtype=np.int64), allow_custom_reason=True
    )
    assert empty.row_positions == ()
    assert empty.columns == ("a",)

    with pytest.raises(ValueError, match="unknown violation reason"):
        Violation._from_position_array("custom_rule", ("a",), np.array([0]))
    with pytest.raises(ValueError, match="non-negative"):
        Violation._from_position_array("missing_value", ("a",), np.array([0, -1]))
    with pytest.raises(TypeError, match="1-D integer"):
        Violation._from_position_array("missing_value", ("a",), np.array([True]))
    with pytest.raises(TypeError, match="1-D integer"):
        Violation._from_position_array("missing_value", ("a",), np.array([[0, 1]]))
    with pytest.raises(TypeError, match="detail must be"):
        Violation._from_position_array(
            "missing_value", ("a",), np.array([0]), cast(str, 42)
        )


def test_allowed_values_mixed_object_fast_path_handles_unhashable_and_scalars():
    class OddEq:
        def __eq__(self, other):
            return "not-a-bool"

    frame = pd.DataFrame(
        {"m": pd.Series(["ok", 1, "bad", [1, 2], OddEq(), None], dtype=object)}
    )
    report = validate(frame, [AllowedValues("m", ["ok", 1], missing_policy="fail")])
    reasons = {v.reason: v.row_positions for v in report.checks[0].violations}
    assert reasons == {
        "missing_value": (5,),
        "incompatible_value": (4,),
        "not_allowed": (2, 3),
    }


def test_custom_bool_fast_path_with_and_without_nulls():
    df_clean = pd.DataFrame({"x": [1, 2, -1, 4]})
    rep_clean = validate(df_clean, [Custom("x", lambda s: s > 0, reason="non_pos")])
    assert rep_clean.checks[0].violations[0].row_positions == (2,)

    df_null = pd.DataFrame({"x": [1.0, None, -2.0, 3.0]})
    rep_null = validate(
        df_null, [Custom("x", lambda s: s > 0, missing_policy="fail", reason="non_pos")]
    )
    reasons = {v.reason: v.row_positions for v in rep_null.checks[0].violations}
    assert reasons == {"missing_value": (1,), "non_pos": (2,)}

    df_nullable_bool = pd.DataFrame({"x": [1, 2, 3]})
    rep_na = validate(
        df_nullable_bool,
        [Custom("x", lambda s: pd.Series([True, pd.NA, False], dtype="boolean"))],
    )
    assert rep_na.checks[0].violations[0].reason == "custom_error"


def test_validation_frame_cache_reuses_column_metadata():
    frame = pd.DataFrame(
        {
            "id": [1, 2, 2],
            "code": pd.Series(["AB-1", "bad", None], dtype=object),
            "val": [10.0, 20.0, 30.0],
        }
    )
    cache = ValidationFrameCache(frame)
    assert cache.locate_single_column("code") == (1, None)
    assert cache.locate_single_column("missing") == (None, "missing_column")
    mask1 = cache.missing_mask(1)
    mask2 = cache.missing_mask(1)
    assert mask1 is mask2
    assert mask1.tolist() == [False, False, True]
    assert cache.inferred_dtype(1) == "string"

    report = validate(
        frame,
        [
            RequiredColumns(["id", "code", "val"]),
            DType("val", "numeric"),
            NotNull("code"),
            Unique("id"),
            NumericRange("val", minimum=0, maximum=25),
            Matches("code", r"[A-Z]{2}-\d"),
            AllowedValues("code", ["AB-1"]),
        ],
    )
    assert not report.passed
    assert len(report.checks) == 7
