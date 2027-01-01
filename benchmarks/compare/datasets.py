"""Deterministic benchmark dataset generators, hashing, and fixture I/O.

This module is the single source of truth for all comparative benchmark inputs.
It depends only on ``pandas``, ``numpy``, and the Python standard library.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import platform
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_SEED: int = 42
SUPPORTED_ROW_COUNTS: tuple[int, ...] = (10_000, 100_000, 500_000, 1_000_000)
FIXTURE_ROW_COUNTS: tuple[int, ...] = (10_000, 100_000)
DEFAULT_FIXTURES_DIR: Path = Path(__file__).resolve().parent / "fixtures"

HASH_FORMAT_VERSION: bytes = b"BYNAT_DF_HASH_V1\x00"
FIXTURE_FORMAT_VERSION: int = 1
FIXTURE_NA_REP: str = "__BYNAT_NA__"

KEYWORD_LIST: tuple[str, ...] = (
    "python",
    "java",
    "c++",
    ".net",
    "sql",
    "excel",
    "data analyst",
    "data",
    "machine learning",
    "aws",
    "docker",
    "kubernetes",
    "react",
    "node",
    "go",
)
KEYWORD_FILLER_WORDS: tuple[str, ...] = (
    "senior",
    "junior",
    "engineer",
    "developer",
    "remote",
    "team",
    "the",
    "and",
)
KEYWORD_DISTINCT_TEXTS: int = 5_000
KEYWORD_MIN_WORDS: int = 3
KEYWORD_MAX_WORDS: int = 8
KEYWORD_LONG_MIN_WORDS: int = 20
KEYWORD_LONG_MAX_WORDS: int = 40

_DATETIME_FORMAT: str = "%Y-%m-%dT%H:%M:%S"
_HASH_OBJECT_CHUNK_SIZE: int = 50_000
_PACK_U32 = struct.Struct("<I").pack
_PACK_U64 = struct.Struct("<Q").pack
_PACK_2U64 = struct.Struct("<QQ").pack
_PACK_3I64 = struct.Struct("<qqq").pack
_LN2: float = 0.6931471805599453
_INV_LN2: float = 1.4426950408889634
_LN2_HI: float = 0.6931471805599453
_LN2_LO: float = 2.3190468138462996e-17


@dataclass(frozen=True)
class ColumnSpec:
    """Schema metadata for a single benchmark dataset column."""

    name: str
    dtype: str
    null_rate: float
    description: str
    cardinality: int | None = None


@dataclass(frozen=True)
class WorkloadSpec:
    """Schema metadata for a benchmark workload dataset."""

    name: str
    description: str
    columns: tuple[ColumnSpec, ...]
    notes: str


WORKLOAD_SPECS: dict[str, WorkloadSpec] = {
    "grouped_outliers": WorkloadSpec(
        name="grouped_outliers",
        description="Grouped outlier detection across 30/200/2,000-cardinality keys.",
        columns=(
            ColumnSpec("country", "object", 0.0, "30 groups ('c0'..'c29')", 30),
            ColumnSpec("title", "object", 0.0, "200 groups ('t0'..'t199')", 200),
            ColumnSpec("company", "object", 0.0, "2,000 groups ('k0'..'k1999')", 2_000),
            ColumnSpec("salary", "float64", 0.05, "lognormal(mean=10.0, sigma=1.0)"),
            ColumnSpec("bonus", "float64", 0.0, "normal(loc=100.0, scale=30.0)"),
        ),
        notes="Non-categorical string columns are pinned to dtype='object'.",
    ),
    "grouped_mode_imputation": WorkloadSpec(
        name="grouped_mode_imputation",
        description="Grouped mode imputation with skewed string and categorical targets.",
        columns=(
            ColumnSpec("region", "object", 0.0, "10 groups ('r0'..'r9')", 10),
            ColumnSpec("department", "object", 0.0, "50 groups ('d0'..'d49')", 50),
            ColumnSpec("team", "object", 0.0, "500 groups ('tm0'..'tm499')", 500),
            ColumnSpec(
                "role_level",
                "object",
                0.10,
                "8 weighted levels ('L1'..'L8')",
                8,
            ),
            ColumnSpec(
                "work_mode",
                "category",
                0.05,
                "unordered category ('remote', 'hybrid', 'onsite')",
                3,
            ),
        ),
        notes="role_level uses descending weights; work_mode uses [0.50, 0.35, 0.15].",
    ),
    "keyword_extraction": WorkloadSpec(
        name="keyword_extraction",
        description="Keyword extraction over a fixed 5,000-text vocabulary pool.",
        columns=(
            ColumnSpec(
                "title",
                "object",
                0.0,
                "Sampled from 5,000 distinct 3-8 term texts",
                KEYWORD_DISTINCT_TEXTS,
            ),
            ColumnSpec(
                "body",
                "object",
                0.02,
                "Sampled from 5,000 distinct 3-8 term texts",
                KEYWORD_DISTINCT_TEXTS,
            ),
        ),
        notes=(
            "Text pool contains 5,000 strictly distinct strings built from "
            "KEYWORD_LIST (15 terms) + KEYWORD_FILLER_WORDS (8 terms)."
        ),
    ),
    "profiling": WorkloadSpec(
        name="profiling",
        description="Mixed-dtype tabular profiling across numeric, string, category, bool, and datetime.",
        columns=(
            ColumnSpec("id", "int64", 0.0, "Sequential integer ID (0..rows-1)"),
            ColumnSpec("amount", "float64", 0.05, "lognormal(mean=6.0, sigma=1.2)"),
            ColumnSpec("score", "float64", 0.02, "normal(loc=50.0, scale=15.0)"),
            ColumnSpec("country", "object", 0.03, "30 groups ('c0'..'c29')", 30),
            ColumnSpec(
                "tier",
                "category",
                0.02,
                "ordered category ('bronze' < 'silver' < 'gold' < 'platinum')",
                4,
            ),
            ColumnSpec("is_active", "bool", 0.0, "Bernoulli(p=0.70)", 2),
            ColumnSpec(
                "created_at",
                "datetime64[ns]",
                0.01,
                "Uniform daily dates in [2020-01-01, +5 years)",
            ),
        ),
        notes="created_at is explicitly cast to datetime64[ns] for pandas 2.x/3.x parity.",
    ),
    "six_rule_validation": WorkloadSpec(
        name="six_rule_validation",
        description="Six-rule data validation with injected duplicates, out-of-range values, and invalid codes.",
        columns=(
            ColumnSpec(
                "record_id",
                "int64",
                0.0,
                "Sequential IDs with ~1% deterministic duplicate injection",
            ),
            ColumnSpec(
                "age",
                "float64",
                0.03,
                "Integers in [18, 79] with ~2% out-of-range (-5.0 / 150.0)",
            ),
            ColumnSpec("salary", "float64", 0.02, "lognormal(mean=10.0, sigma=0.8)"),
            ColumnSpec(
                "status",
                "object",
                0.01,
                "Weighted statuses including 2% 'INVALID'",
                5,
            ),
            ColumnSpec(
                "code",
                "object",
                0.0,
                "Weighted codes including 5% 'bad-code'",
                5,
            ),
            ColumnSpec(
                "department",
                "object",
                0.0,
                "20 groups ('dept_0'..'dept_19')",
                20,
            ),
        ),
        notes="Exercises uniqueness, range, nullability, membership, and regex rules.",
    ),
    "missing_value_report": WorkloadSpec(
        name="missing_value_report",
        description="Missing value reporting across low, medium, and high missingness columns.",
        columns=(
            ColumnSpec("row_id", "int64", 0.0, "Sequential integer ID (0..rows-1)"),
            ColumnSpec("metric_low_na", "float64", 0.05, "normal(loc=0.0, scale=1.0)"),
            ColumnSpec(
                "metric_mid_na",
                "float64",
                0.25,
                "normal(loc=100.0, scale=25.0)",
            ),
            ColumnSpec(
                "metric_high_na",
                "float64",
                0.50,
                "lognormal(mean=4.0, sigma=1.0)",
            ),
            ColumnSpec(
                "label_sparse",
                "object",
                0.40,
                "50 categories ('cat_0'..'cat_49')",
                50,
            ),
            ColumnSpec(
                "event_date",
                "datetime64[ns]",
                0.15,
                "Uniform daily dates in [2022-01-01, +3 years)",
            ),
        ),
        notes="event_date is explicitly cast to datetime64[ns] for pandas 2.x/3.x parity.",
    ),
}


def _validate_rows(rows: int) -> None:
    if (
        isinstance(rows, bool)
        or not isinstance(rows, int)
        or rows not in SUPPORTED_ROW_COUNTS
    ):
        raise ValueError(
            f"Unsupported row count {rows!r}. "
            f"Supported row counts: {SUPPORTED_ROW_COUNTS}."
        )


def _sample_object_groups(
    rng: np.random.Generator,
    labels: Sequence[str],
    rows: int,
    *,
    weights: Sequence[float] | None = None,
    null_rate: float = 0.0,
) -> pd.Series:
    pool = np.array(labels, dtype=object)
    if weights is None:
        idx = rng.integers(0, len(labels), size=rows)
    else:
        idx = rng.choice(len(labels), size=rows, p=weights)
    arr = pool[idx]
    if null_rate > 0.0:
        arr[rng.random(rows) < null_rate] = None
    return pd.Series(arr, dtype="object")


def _sample_categorical(
    rng: np.random.Generator,
    categories: Sequence[str],
    rows: int,
    *,
    ordered: bool,
    weights: Sequence[float],
    null_rate: float = 0.0,
) -> pd.Series:
    codes = rng.choice(len(categories), size=rows, p=weights).astype(np.int16)
    if null_rate > 0.0:
        codes[rng.random(rows) < null_rate] = -1
    cat_dtype = pd.CategoricalDtype(categories=list(categories), ordered=ordered)
    return pd.Series(pd.Categorical.from_codes(codes, dtype=cat_dtype))


def _portable_log(x: np.ndarray) -> np.ndarray:
    m, e = np.frexp(x)
    t = (m - 1.0) / (m + 1.0)
    t2 = t * t
    poly: np.ndarray | float = 1.0 / 21.0
    for coeff in (
        1.0 / 19.0,
        1.0 / 17.0,
        1.0 / 15.0,
        1.0 / 13.0,
        1.0 / 11.0,
        1.0 / 9.0,
        1.0 / 7.0,
        1.0 / 5.0,
        1.0 / 3.0,
        1.0,
    ):
        poly = poly * t2 + coeff
    return 2.0 * t * poly + e.astype(np.float64) * _LN2


def _portable_exp(x: np.ndarray) -> np.ndarray:
    k = np.rint(x * _INV_LN2)
    r = (x - k * _LN2_HI) - k * _LN2_LO
    poly: np.ndarray | float = 1.0 / 3_628_800.0
    for coeff in (
        1.0 / 362_880.0,
        1.0 / 40_320.0,
        1.0 / 5_040.0,
        1.0 / 720.0,
        1.0 / 120.0,
        1.0 / 24.0,
        1.0 / 6.0,
        0.5,
        1.0,
        1.0,
    ):
        poly = poly * r + coeff
    return np.ldexp(poly, k.astype(np.int32))


def _portable_normal(
    rng: np.random.Generator,
    size: int,
    *,
    loc: float = 0.0,
    scale: float = 1.0,
) -> np.ndarray:
    out = np.empty(size, dtype=np.float64)
    filled = 0
    while filled < size:
        need = size - filled
        batch = max(int(need * 0.7) + 16, 32)
        u1 = 2.0 * rng.random(batch) - 1.0
        u2 = 2.0 * rng.random(batch) - 1.0
        s = u1 * u1 + u2 * u2
        valid = (s > 0.0) & (s < 1.0)
        if not np.any(valid):
            continue
        u1v, u2v, sv = u1[valid], u2[valid], s[valid]
        fac = np.sqrt(-2.0 * _portable_log(sv) / sv)
        z = np.empty(2 * len(sv), dtype=np.float64)
        z[0::2] = u1v * fac
        z[1::2] = u2v * fac
        take = min(need, len(z))
        out[filled : filled + take] = z[:take]
        filled += take
    return loc + scale * out


def _portable_lognormal(
    rng: np.random.Generator,
    size: int,
    *,
    mean: float = 0.0,
    sigma: float = 1.0,
) -> np.ndarray:
    return _portable_exp(_portable_normal(rng, size, loc=mean, scale=sigma))


def _update_bytes(hasher: Any, data: bytes) -> None:
    hasher.update(_PACK_U32(len(data)))
    hasher.update(data)


def _update_typed_value(hasher: Any, value: Any) -> None:
    if isinstance(value, str):
        type_tag = b"str"
        payload = value.encode("utf-8")
    elif isinstance(value, bool):
        type_tag = b"bool"
        payload = b"1" if value else b"0"
    elif isinstance(value, int):
        type_tag = b"int"
        payload = str(value).encode("utf-8")
    else:
        type_tag = type(value).__name__.encode("utf-8")
        payload = str(value).encode("utf-8")
    _update_bytes(hasher, type_tag)
    _update_bytes(hasher, payload)


def _update_optional_name(hasher: Any, name: Any) -> None:
    if name is None:
        hasher.update(b"\x00")
    else:
        hasher.update(b"\x01")
        _update_typed_value(hasher, name)


def _update_series_values(hasher: Any, series: pd.Series) -> None:
    dtype = series.dtype
    if isinstance(dtype, pd.CategoricalDtype):
        _update_bytes(hasher, b"category")
        hasher.update(b"\x01" if dtype.ordered else b"\x00")
        categories = dtype.categories
        hasher.update(_PACK_U64(len(categories)))
        for cat in categories:
            _update_typed_value(hasher, cat)
        codes = series.cat.codes.to_numpy(dtype="<i4", copy=False)
        hasher.update(codes.tobytes())
        return

    if pd.api.types.is_bool_dtype(dtype):
        _update_bytes(hasher, b"bool")
        arr = series.to_numpy(dtype=np.uint8, copy=False)
        hasher.update(arr.tobytes())
        return

    if pd.api.types.is_float_dtype(dtype):
        np_dtype = (
            dtype if isinstance(dtype, np.dtype) else np.dtype(dtype.name.lower())
        )
        _update_bytes(hasher, f"float{np_dtype.itemsize * 8}".encode())
        arr = series.to_numpy(dtype=f"<f{np_dtype.itemsize}", copy=True)
        arr[arr == 0.0] = 0.0
        arr[np.isnan(arr)] = np.nan
        hasher.update(arr.tobytes())
        return

    if pd.api.types.is_integer_dtype(dtype):
        np_dtype = (
            dtype if isinstance(dtype, np.dtype) else np.dtype(dtype.name.lower())
        )
        _update_bytes(hasher, dtype.name.encode("utf-8"))
        arr = series.to_numpy(dtype=f"<{np_dtype.kind}{np_dtype.itemsize}", copy=False)
        hasher.update(arr.tobytes())
        return

    if pd.api.types.is_datetime64_any_dtype(dtype):
        _update_bytes(hasher, b"datetime64[ns]")
        tz = getattr(dtype, "tz", None)
        if tz is None:
            hasher.update(b"\x00")
            ns_series = series.astype("datetime64[ns]")
        else:
            hasher.update(b"\x01")
            _update_bytes(hasher, str(tz).encode("utf-8"))
            ns_series = (
                series.dt.tz_convert("UTC").dt.tz_localize(None).astype("datetime64[ns]")
            )
        arr = ns_series.to_numpy(dtype="datetime64[ns]").view("<i8")
        hasher.update(arr.tobytes())
        return

    _update_bytes(hasher, str(dtype).encode("utf-8"))
    values = series.to_numpy(dtype=object, copy=False)
    pack_u32 = _PACK_U32
    for start in range(0, len(values), _HASH_OBJECT_CHUNK_SIZE):
        chunk = values[start : start + _HASH_OBJECT_CHUNK_SIZE]
        parts: list[bytes] = []
        for val in chunk:
            if val is None or (isinstance(val, float) and math.isnan(val)):
                parts.append(b"\x00")
            elif isinstance(val, str):
                encoded = val.encode("utf-8")
                parts.append(b"\x01" + pack_u32(len(encoded)) + encoded)
            else:
                na_check = pd.isna(val)
                if isinstance(na_check, (bool, np.bool_)) and bool(na_check):
                    parts.append(b"\x00")
                else:
                    encoded = str(val).encode("utf-8")
                    parts.append(b"\x01" + pack_u32(len(encoded)) + encoded)
        hasher.update(b"".join(parts))


def hash_dataframe(df: pd.DataFrame) -> str:
    """Compute a stable, cross-process SHA-256 digest of a DataFrame.

    Encodes format version, shape, index, column names/order, dtypes, and values
    without relying on Python's salted ``hash()`` or platform-dependent metadata.
    """
    hasher = hashlib.sha256()
    hasher.update(HASH_FORMAT_VERSION)
    hasher.update(_PACK_2U64(len(df), len(df.columns)))

    idx = df.index
    if isinstance(idx, pd.RangeIndex):
        hasher.update(b"IDX:RANGE\x00")
        hasher.update(_PACK_3I64(idx.start, idx.stop, idx.step))
        _update_optional_name(hasher, idx.name)
    elif isinstance(idx, pd.MultiIndex):
        hasher.update(b"IDX:MULTI\x00")
        hasher.update(_PACK_U64(idx.nlevels))
        for level in range(idx.nlevels):
            _update_optional_name(hasher, idx.names[level])
            level_series = pd.Series(idx.get_level_values(level))
            _update_series_values(hasher, level_series)
    else:
        hasher.update(b"IDX:GENERIC\x00")
        _update_optional_name(hasher, idx.name)
        _update_series_values(hasher, pd.Series(idx))

    for col in df.columns:
        _update_typed_value(hasher, col)
        _update_series_values(hasher, df[col])

    return hasher.hexdigest()


def generate_grouped_outliers(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
    *,
    company_cardinality: int = 2_000,
) -> tuple[pd.DataFrame, str]:
    """Generate the ``grouped_outliers`` benchmark dataset and its SHA-256 hash."""
    _validate_rows(rows)
    if (
        isinstance(company_cardinality, bool)
        or not isinstance(company_cardinality, int)
        or company_cardinality < 1
    ):
        raise ValueError(
            f"company_cardinality must be a positive int, got {company_cardinality!r}."
        )
    rng = np.random.default_rng(seed)

    country = _sample_object_groups(rng, [f"c{i}" for i in range(30)], rows)
    title = _sample_object_groups(rng, [f"t{i}" for i in range(200)], rows)
    company = _sample_object_groups(
        rng, [f"k{i}" for i in range(company_cardinality)], rows
    )

    salary = _portable_lognormal(rng, rows, mean=10.0, sigma=1.0)
    salary[rng.random(rows) < 0.05] = np.nan
    bonus = _portable_normal(rng, rows, loc=100.0, scale=30.0)

    df = pd.DataFrame(
        {
            "country": country,
            "title": title,
            "company": company,
            "salary": pd.Series(salary, dtype="float64"),
            "bonus": pd.Series(bonus, dtype="float64"),
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


def generate_grouped_mode_imputation(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate the ``grouped_mode_imputation`` benchmark dataset and SHA-256 hash."""
    _validate_rows(rows)
    rng = np.random.default_rng(seed)

    region = _sample_object_groups(rng, [f"r{i}" for i in range(10)], rows)
    department = _sample_object_groups(rng, [f"d{i}" for i in range(50)], rows)
    team = _sample_object_groups(rng, [f"tm{i}" for i in range(500)], rows)
    role_level = _sample_object_groups(
        rng,
        [f"L{i}" for i in range(1, 9)],
        rows,
        weights=[0.30, 0.22, 0.16, 0.12, 0.08, 0.06, 0.04, 0.02],
        null_rate=0.10,
    )
    work_mode = _sample_categorical(
        rng,
        ["remote", "hybrid", "onsite"],
        rows,
        ordered=False,
        weights=[0.50, 0.35, 0.15],
        null_rate=0.05,
    )

    df = pd.DataFrame(
        {
            "region": region,
            "department": department,
            "team": team,
            "role_level": role_level,
            "work_mode": work_mode,
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


def generate_keyword_extraction(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate the ``keyword_extraction`` benchmark dataset and its SHA-256 hash."""
    _validate_rows(rows)
    rng = np.random.default_rng(seed)

    vocab = KEYWORD_LIST + KEYWORD_FILLER_WORDS
    vocab_size = len(vocab)
    seen: set[str] = set()
    pool_list: list[str] = []
    while len(pool_list) < KEYWORD_DISTINCT_TEXTS:
        n_words = int(rng.integers(KEYWORD_MIN_WORDS, KEYWORD_MAX_WORDS + 1))
        word_idx = rng.integers(0, vocab_size, size=n_words)
        text = " ".join(vocab[int(i)] for i in word_idx)
        if text not in seen:
            seen.add(text)
            pool_list.append(text)

    pool = np.array(pool_list, dtype=object)
    title_arr = pool[rng.integers(0, len(pool), size=rows)]
    body_arr = pool[rng.integers(0, len(pool), size=rows)]
    body_arr[rng.random(rows) < 0.02] = None

    df = pd.DataFrame(
        {
            "title": pd.Series(title_arr, dtype="object"),
            "body": pd.Series(body_arr, dtype="object"),
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


def generate_keyword_extraction_long(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate the exploratory long-corpus ``keyword_extraction_long`` dataset."""
    _validate_rows(rows)
    rng = np.random.default_rng(seed)

    vocab = KEYWORD_LIST + KEYWORD_FILLER_WORDS
    vocab_size = len(vocab)
    seen: set[str] = set()
    pool_list: list[str] = []
    while len(pool_list) < KEYWORD_DISTINCT_TEXTS:
        n_words = int(rng.integers(KEYWORD_LONG_MIN_WORDS, KEYWORD_LONG_MAX_WORDS + 1))
        word_idx = rng.integers(0, vocab_size, size=n_words)
        text = " ".join(vocab[int(i)] for i in word_idx)
        if text not in seen:
            seen.add(text)
            pool_list.append(text)

    pool = np.array(pool_list, dtype=object)
    title_arr = pool[rng.integers(0, len(pool), size=rows)]
    body_arr = pool[rng.integers(0, len(pool), size=rows)]
    body_arr[rng.random(rows) < 0.02] = None

    df = pd.DataFrame(
        {
            "title": pd.Series(title_arr, dtype="object"),
            "body": pd.Series(body_arr, dtype="object"),
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


def generate_profiling(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate the ``profiling`` benchmark dataset and its SHA-256 hash."""
    _validate_rows(rows)
    rng = np.random.default_rng(seed)

    row_id = np.arange(rows, dtype=np.int64)
    amount = _portable_lognormal(rng, rows, mean=6.0, sigma=1.2)
    amount[rng.random(rows) < 0.05] = np.nan
    score = _portable_normal(rng, rows, loc=50.0, scale=15.0)
    score[rng.random(rows) < 0.02] = np.nan
    country = _sample_object_groups(
        rng,
        [f"c{i}" for i in range(30)],
        rows,
        null_rate=0.03,
    )
    tier = _sample_categorical(
        rng,
        ["bronze", "silver", "gold", "platinum"],
        rows,
        ordered=True,
        weights=[0.45, 0.30, 0.18, 0.07],
        null_rate=0.02,
    )
    is_active = rng.random(rows) < 0.70

    created_at_index = pd.Timestamp("2020-01-01") + pd.to_timedelta(
        rng.integers(0, 365 * 5, size=rows),
        unit="D",
    )
    created_at_arr = created_at_index.to_numpy(dtype="datetime64[ns]").copy()
    created_at_arr[rng.random(rows) < 0.01] = np.datetime64("NaT", "ns")
    created_at = pd.Series(created_at_arr, dtype="datetime64[ns]")

    df = pd.DataFrame(
        {
            "id": pd.Series(row_id, dtype="int64"),
            "amount": pd.Series(amount, dtype="float64"),
            "score": pd.Series(score, dtype="float64"),
            "country": country,
            "tier": tier,
            "is_active": pd.Series(is_active, dtype="bool"),
            "created_at": created_at,
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


def generate_six_rule_validation(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate the ``six_rule_validation`` benchmark dataset and its SHA-256 hash."""
    _validate_rows(rows)
    rng = np.random.default_rng(seed)

    record_id = np.arange(rows, dtype=np.int64)
    dup_mask = rng.random(rows) < 0.01
    dup_count = int(dup_mask.sum())
    if dup_count > 0:
        record_id[dup_mask] = rng.integers(0, rows, size=dup_count, dtype=np.int64)

    age = rng.integers(18, 80, size=rows).astype(np.float64)
    oor_idx = np.flatnonzero(rng.random(rows) < 0.02)
    half = len(oor_idx) // 2
    if half > 0:
        age[oor_idx[:half]] = -5.0
    if len(oor_idx) > half:
        age[oor_idx[half:]] = 150.0
    age[rng.random(rows) < 0.03] = np.nan

    salary = _portable_lognormal(rng, rows, mean=10.0, sigma=0.8)
    salary[rng.random(rows) < 0.02] = np.nan

    status = _sample_object_groups(
        rng,
        ("active", "pending", "closed", "suspended", "INVALID"),
        rows,
        weights=[0.50, 0.25, 0.15, 0.08, 0.02],
        null_rate=0.01,
    )
    code = _sample_object_groups(
        rng,
        ("AB-100", "CD-200", "EF-300", "ZZ-999", "bad-code"),
        rows,
        weights=[0.30, 0.25, 0.25, 0.15, 0.05],
        null_rate=0.0,
    )
    department = _sample_object_groups(rng, [f"dept_{i}" for i in range(20)], rows)

    df = pd.DataFrame(
        {
            "record_id": pd.Series(record_id, dtype="int64"),
            "age": pd.Series(age, dtype="float64"),
            "salary": pd.Series(salary, dtype="float64"),
            "status": status,
            "code": code,
            "department": department,
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


def generate_missing_value_report(
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate the ``missing_value_report`` benchmark dataset and its SHA-256 hash."""
    _validate_rows(rows)
    rng = np.random.default_rng(seed)

    row_id = np.arange(rows, dtype=np.int64)
    metric_low_na = _portable_normal(rng, rows, loc=0.0, scale=1.0)
    metric_low_na[rng.random(rows) < 0.05] = np.nan
    metric_mid_na = _portable_normal(rng, rows, loc=100.0, scale=25.0)
    metric_mid_na[rng.random(rows) < 0.25] = np.nan
    metric_high_na = _portable_lognormal(rng, rows, mean=4.0, sigma=1.0)
    metric_high_na[rng.random(rows) < 0.50] = np.nan
    label_sparse = _sample_object_groups(
        rng,
        [f"cat_{i}" for i in range(50)],
        rows,
        null_rate=0.40,
    )
    event_date_index = pd.Timestamp("2022-01-01") + pd.to_timedelta(
        rng.integers(0, 365 * 3, size=rows),
        unit="D",
    )
    event_date_arr = event_date_index.to_numpy(dtype="datetime64[ns]").copy()
    event_date_arr[rng.random(rows) < 0.15] = np.datetime64("NaT", "ns")
    event_date = pd.Series(event_date_arr, dtype="datetime64[ns]")

    df = pd.DataFrame(
        {
            "row_id": pd.Series(row_id, dtype="int64"),
            "metric_low_na": pd.Series(metric_low_na, dtype="float64"),
            "metric_mid_na": pd.Series(metric_mid_na, dtype="float64"),
            "metric_high_na": pd.Series(metric_high_na, dtype="float64"),
            "label_sparse": label_sparse,
            "event_date": event_date,
        },
        index=pd.RangeIndex(rows),
    )
    return df, hash_dataframe(df)


WORKLOAD_GENERATORS: dict[str, Callable[[int, int], tuple[pd.DataFrame, str]]] = {
    "grouped_outliers": generate_grouped_outliers,
    "grouped_mode_imputation": generate_grouped_mode_imputation,
    "keyword_extraction": generate_keyword_extraction,
    "profiling": generate_profiling,
    "six_rule_validation": generate_six_rule_validation,
    "missing_value_report": generate_missing_value_report,
}


def generate_dataset(
    workload: str,
    rows: int = 100_000,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, str]:
    """Generate a pinned benchmark dataset and its deterministic SHA-256 digest."""
    if workload not in WORKLOAD_GENERATORS:
        valid = ", ".join(WORKLOAD_GENERATORS)
        raise ValueError(f"Unknown workload {workload!r}. Valid workloads: {valid}.")
    return WORKLOAD_GENERATORS[workload](rows, seed)


def _column_schema_metadata(col: str, series: pd.Series) -> dict[str, Any]:
    dtype = series.dtype
    if isinstance(dtype, pd.CategoricalDtype):
        return {
            "name": col,
            "dtype": "category",
            "categories": list(dtype.categories),
            "ordered": bool(dtype.ordered),
        }
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return {"name": col, "dtype": "datetime64[ns]"}
    return {"name": col, "dtype": str(dtype)}


def write_fixture(
    workload: str,
    rows: int,
    *,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> dict[str, Any]:
    """Write a deterministic ``.csv.gz`` + ``.schema.json`` fixture pair."""
    df, sha256 = generate_dataset(workload, rows=rows, seed=seed)
    fixtures_dir = Path(fixtures_dir)
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    data_file = f"{workload}_{rows}.csv.gz"
    schema_file = f"{workload}_{rows}.schema.json"
    data_path = fixtures_dir / data_file
    schema_path = fixtures_dir / schema_file

    export_df = df.copy()
    for col in export_df.columns:
        if pd.api.types.is_datetime64_any_dtype(export_df[col].dtype):
            export_df[col] = export_df[col].dt.strftime(_DATETIME_FORMAT)

    csv_text = export_df.to_csv(
        index=False,
        na_rep=FIXTURE_NA_REP,
        lineterminator="\n",
        float_format=None,
    )
    with data_path.open("wb") as raw_f:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            fileobj=raw_f,
            mtime=0,
            compresslevel=6,
        ) as gz_f:
            gz_f.write(csv_text.encode("utf-8"))

    if not isinstance(df.index, pd.RangeIndex):
        raise ValueError("Benchmark fixtures require a pd.RangeIndex.")

    schema_doc: dict[str, Any] = {
        "format_version": FIXTURE_FORMAT_VERSION,
        "workload": workload,
        "rows": rows,
        "seed": seed,
        "sha256": sha256,
        "na_rep": FIXTURE_NA_REP,
        "data_file": data_file,
        "index": {
            "kind": "range",
            "start": int(df.index.start),
            "stop": int(df.index.stop),
            "step": int(df.index.step),
            "name": df.index.name,
        },
        "columns": [_column_schema_metadata(col, df[col]) for col in df.columns],
    }
    schema_path.write_text(
        json.dumps(schema_doc, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    return {
        "workload": workload,
        "rows": rows,
        "seed": seed,
        "sha256": sha256,
        "data_file": data_file,
        "schema_file": schema_file,
    }


def write_all_fixtures(
    *,
    workloads: Sequence[str] | None = None,
    row_counts: Sequence[int] = FIXTURE_ROW_COUNTS,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> Path:
    """Write all requested fixture pairs and a deterministic ``manifest.json``."""
    selected_workloads = (
        list(WORKLOAD_GENERATORS.keys()) if workloads is None else list(workloads)
    )
    fixtures_dir = Path(fixtures_dir)
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    entries: list[dict[str, Any]] = []
    for workload in selected_workloads:
        for rows in row_counts:
            entries.append(
                write_fixture(
                    workload,
                    rows,
                    seed=seed,
                    fixtures_dir=fixtures_dir,
                )
            )

    manifest_doc: dict[str, Any] = {
        "format_version": FIXTURE_FORMAT_VERSION,
        "seed": seed,
        "fixtures": entries,
    }
    manifest_path = fixtures_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest_path


def _reconstruct_column(raw: pd.Series, col_meta: dict[str, Any]) -> pd.Series:
    dtype_name = col_meta["dtype"]
    if dtype_name == "int64":
        return pd.Series(raw.astype(np.int64), dtype="int64")
    if dtype_name == "float64":
        return pd.Series(raw.astype("float64"), dtype="float64")
    if dtype_name == "bool":
        mapped = raw.map({"True": True, "False": False})
        if mapped.isna().any():
            raise ValueError(
                f"Column {col_meta['name']!r} contains invalid boolean tokens."
            )
        return mapped.astype("bool")
    if dtype_name == "object":
        return raw.astype("object").where(raw.notna(), None)
    if dtype_name == "category":
        values = raw.to_numpy(dtype=object, na_value=np.nan)
        cat = pd.Categorical(
            values,
            categories=col_meta["categories"],
            ordered=bool(col_meta["ordered"]),
        )
        return pd.Series(cat)
    if dtype_name == "datetime64[ns]":
        return pd.to_datetime(
            raw,
            format=_DATETIME_FORMAT,
            errors="raise",
        ).astype("datetime64[ns]")
    raise ValueError(f"Unsupported fixture column dtype {dtype_name!r}.")


def load_fixture(
    workload: str,
    rows: int,
    *,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    verify_hash: bool = True,
) -> tuple[pd.DataFrame, str]:
    """Load a fixture pair, restore exact dtypes, and optionally verify SHA-256."""
    fixtures_dir = Path(fixtures_dir)
    schema_path = fixtures_dir / f"{workload}_{rows}.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    na_rep = schema["na_rep"]
    data_path = fixtures_dir / schema["data_file"]
    raw_df = pd.read_csv(
        data_path,
        compression="gzip",
        keep_default_na=False,
        na_values=[na_rep],
        dtype=str,
    )

    reconstructed: dict[str, pd.Series] = {}
    for col_meta in schema["columns"]:
        col_name = col_meta["name"]
        reconstructed[col_name] = _reconstruct_column(raw_df[col_name], col_meta)

    index_meta = schema["index"]
    if index_meta["kind"] != "range":
        raise ValueError(f"Unsupported fixture index kind {index_meta['kind']!r}.")
    index = pd.RangeIndex(
        start=int(index_meta["start"]),
        stop=int(index_meta["stop"]),
        step=int(index_meta["step"]),
        name=index_meta["name"],
    )
    df = pd.DataFrame(reconstructed, index=index)

    actual_hash = hash_dataframe(df)
    expected_hash = schema["sha256"]
    if verify_hash and actual_hash != expected_hash:
        raise ValueError(
            f"Fixture hash mismatch for {workload} ({rows} rows): "
            f"expected {expected_hash}, got {actual_hash}."
        )
    return df, actual_hash


def build_reproducibility_fingerprint(
    *,
    workloads: Sequence[str] | None = None,
    row_counts: Sequence[int] = FIXTURE_ROW_COUNTS,
    seed: int = DEFAULT_SEED,
    fixtures_dir: Path | None = DEFAULT_FIXTURES_DIR,
) -> dict[str, Any]:
    """Build a JSON-serializable reproducibility fingerprint for selected datasets."""
    selected_workloads = (
        list(WORKLOAD_GENERATORS.keys()) if workloads is None else list(workloads)
    )
    resolved_fixtures = Path(fixtures_dir) if fixtures_dir is not None else None
    datasets: list[dict[str, Any]] = []

    for workload in selected_workloads:
        for rows in row_counts:
            df, generated_hash = generate_dataset(workload, rows=rows, seed=seed)
            fixture_hash: str | None = None
            if resolved_fixtures is not None:
                schema_path = resolved_fixtures / f"{workload}_{rows}.schema.json"
                if schema_path.exists():
                    _, loaded_hash = load_fixture(
                        workload,
                        rows,
                        fixtures_dir=resolved_fixtures,
                        verify_hash=True,
                    )
                    if loaded_hash != generated_hash:
                        raise ValueError(
                            f"Fixture hash mismatch for {workload} ({rows} rows): "
                            f"generated={generated_hash}, fixture={loaded_hash}."
                        )
                    fixture_hash = loaded_hash
            datasets.append(
                {
                    "workload": workload,
                    "rows": rows,
                    "seed": seed,
                    "schema": [_column_schema_metadata(c, df[c]) for c in df.columns],
                    "sha256": generated_hash,
                    "fixture_sha256": fixture_hash,
                }
            )

    return {
        "format_version": FIXTURE_FORMAT_VERSION,
        "environment": {
            "python_version": platform.python_version(),
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "platform_system": platform.system(),
            "platform_machine": platform.machine(),
        },
        "seed": seed,
        "datasets": datasets,
    }


def compare_fingerprints(fingerprints: Sequence[dict[str, Any]]) -> list[str]:
    """Compare two or more reproducibility fingerprints and return mismatch messages."""
    if len(fingerprints) < 2:
        raise ValueError("compare_fingerprints requires at least 2 fingerprints.")

    baseline = fingerprints[0]
    base_entries = baseline["datasets"]
    base_keys = [(entry["workload"], entry["rows"]) for entry in base_entries]
    mismatches: list[str] = []

    for idx, candidate in enumerate(fingerprints[1:], start=1):
        if candidate.get("format_version") != baseline.get("format_version"):
            mismatches.append(
                f"Fingerprint[{idx}] format_version "
                f"{candidate.get('format_version')!r} "
                f"!= baseline {baseline.get('format_version')!r}."
            )
        cand_entries = candidate["datasets"]
        cand_keys = [(entry["workload"], entry["rows"]) for entry in cand_entries]
        if cand_keys != base_keys:
            mismatches.append(
                f"Fingerprint[{idx}] dataset keys/order {cand_keys!r} "
                f"!= baseline {base_keys!r}."
            )
            continue

        for base_entry, cand_entry in zip(base_entries, cand_entries, strict=True):
            label = f"{base_entry['workload']} ({base_entry['rows']} rows)"
            for field in ("workload", "rows", "seed", "schema", "sha256"):
                if base_entry[field] != cand_entry[field]:
                    mismatches.append(
                        f"Fingerprint[{idx}] mismatch for {label} field {field!r}: "
                        f"baseline={base_entry[field]!r}, "
                        f"candidate={cand_entry[field]!r}."
                    )
            base_fix = base_entry.get("fixture_sha256")
            cand_fix = cand_entry.get("fixture_sha256")
            if base_fix != cand_fix:
                mismatches.append(
                    f"Fingerprint[{idx}] mismatch for {label} field 'fixture_sha256': "
                    f"baseline={base_fix!r}, candidate={cand_fix!r}."
                )

    return mismatches


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate, inspect, or verify pinned bynat benchmark datasets.",
    )
    parser.add_argument(
        "--write-fixtures",
        action="store_true",
        help="Write compressed CSV fixtures, schema files, and manifest.json.",
    )
    parser.add_argument(
        "--verify-fixtures",
        action="store_true",
        help="Load fixtures and verify SHA-256 hashes against schemas and manifest.",
    )
    parser.add_argument(
        "--export-fingerprint",
        type=Path,
        default=None,
        help="Export a JSON reproducibility fingerprint for cross-machine checks.",
    )
    parser.add_argument(
        "--compare-fingerprints",
        nargs="+",
        type=Path,
        default=None,
        help="Compare two or more exported JSON fingerprint files.",
    )
    parser.add_argument(
        "--fixtures-dir",
        type=Path,
        default=DEFAULT_FIXTURES_DIR,
        help="Directory for fixture files (default: benchmarks/compare/fixtures).",
    )
    parser.add_argument(
        "--workloads",
        nargs="+",
        choices=list(WORKLOAD_GENERATORS.keys()),
        default=None,
        help="Subset of workloads to process (default: all 6).",
    )
    parser.add_argument(
        "--rows",
        nargs="+",
        type=int,
        default=None,
        help="Row counts to generate or verify (default: 10000 100000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"RNG seed (default: {DEFAULT_SEED}).",
    )
    return parser


def _verify_fixtures_cli(
    fixtures_dir: Path,
    workloads: Sequence[str] | None,
    row_counts: Sequence[int] | None,
) -> int:
    manifest_path = fixtures_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["fixtures"]

    selected_workloads = set(workloads) if workloads is not None else None
    selected_rows = set(row_counts) if row_counts is not None else None

    verified = 0
    for entry in entries:
        w = entry["workload"]
        r = int(entry["rows"])
        if selected_workloads is not None and w not in selected_workloads:
            continue
        if selected_rows is not None and r not in selected_rows:
            continue
        _, actual_hash = load_fixture(w, r, fixtures_dir=fixtures_dir, verify_hash=True)
        if actual_hash != entry["sha256"]:
            raise ValueError(
                f"Manifest hash mismatch for {w} ({r} rows): "
                f"manifest={entry['sha256']}, actual={actual_hash}."
            )
        print(f"VERIFIED | {w:<24} | {r:>9} | {actual_hash}")
        verified += 1

    if verified == 0:
        raise ValueError("No fixtures matched the requested verification filter.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for dataset generation and fixture management."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    active_modes = sum(
        bool(flag)
        for flag in (
            args.write_fixtures,
            args.verify_fixtures,
            args.export_fingerprint is not None,
            args.compare_fingerprints is not None,
        )
    )
    if active_modes > 1:
        parser.error(
            "--write-fixtures, --verify-fixtures, --export-fingerprint, and "
            "--compare-fingerprints are mutually exclusive."
        )

    selected_workloads = (
        list(WORKLOAD_GENERATORS.keys())
        if args.workloads is None
        else list(args.workloads)
    )
    selected_rows = (
        list(FIXTURE_ROW_COUNTS) if args.rows is None else list(args.rows)
    )

    if args.write_fixtures:
        manifest_path = write_all_fixtures(
            workloads=selected_workloads,
            row_counts=selected_rows,
            seed=args.seed,
            fixtures_dir=args.fixtures_dir,
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest["fixtures"]:
            print(
                f"WRITTEN  | {entry['workload']:<24} | {entry['rows']:>9} "
                f"| seed={entry['seed']} | {entry['sha256']}"
            )
        return 0

    if args.verify_fixtures:
        return _verify_fixtures_cli(
            args.fixtures_dir,
            args.workloads,
            args.rows,
        )

    if args.export_fingerprint is not None:
        fingerprint = build_reproducibility_fingerprint(
            workloads=selected_workloads,
            row_counts=selected_rows,
            seed=args.seed,
            fixtures_dir=args.fixtures_dir,
        )
        out_path = Path(args.export_fingerprint)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(fingerprint, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        env = fingerprint["environment"]
        print(
            f"EXPORTED | {len(fingerprint['datasets'])} datasets "
            f"| python={env['python_version']} pandas={env['pandas_version']} "
            f"numpy={env['numpy_version']} os={env['platform_system']} -> {out_path}"
        )
        return 0

    if args.compare_fingerprints is not None:
        loaded_fps = [
            json.loads(Path(path).read_text(encoding="utf-8"))
            for path in args.compare_fingerprints
        ]
        if len(loaded_fps) < 2:
            parser.error("--compare-fingerprints requires at least 2 paths.")
        mismatches = compare_fingerprints(loaded_fps)
        env_labels = [
            f"{fp['environment']['platform_system']}"
            f"(py={fp['environment']['python_version']},"
            f"pd={fp['environment']['pandas_version']})"
            for fp in loaded_fps
        ]
        count = len(loaded_fps[0]["datasets"])
        if mismatches:
            print(f"MISMATCH | {len(mismatches)} issue(s) across {env_labels}")
            for msg in mismatches:
                print(f"  - {msg}")
            return 1
        print(
            f"MATCH    | {count} datasets identical across {len(loaded_fps)} "
            f"environments: {', '.join(env_labels)}"
        )
        return 0

    print(f"{'workload':<24} | {'rows':>9} | {'seed':>4} | sha256")
    print("-" * 112)
    for workload in selected_workloads:
        for rows in selected_rows:
            _, digest = generate_dataset(workload, rows=rows, seed=args.seed)
            print(f"{workload:<24} | {rows:>9} | {args.seed:>4} | {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
