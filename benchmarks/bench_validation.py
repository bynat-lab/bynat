"""Benchmark vectorized validation evaluators against pandas baselines."""

import argparse

import numpy as np
import pandas as pd
from _common import best_of

from bynat.validation import AllowedValues, Matches, NumericRange, Unique, validate


def _print_validation_table(
    rows: list[tuple[str, float, float]],
) -> None:
    """Print rows of `(label, pandas_seconds, bynat_seconds)`."""
    print(f"{'case':<34}{'pandas (s)':>12}{'bynat (s)':>12}{'ratio':>10}")
    for label, pandas_s, bynat_s in rows:
        ratio = bynat_s / pandas_s if pandas_s > 0 else float("inf")
        print(f"{label:<34}{pandas_s:12.4f}{bynat_s:12.4f}{ratio:9.2f}x")


def _make_frames(size: int, seed: int = 0) -> dict[str, pd.DataFrame]:
    """Build synthetic DataFrames for each validation benchmark case."""
    rng = np.random.default_rng(seed)
    numeric_vals = np.arange(size, dtype=np.int64)
    str_choices = np.array(["AB-100", "CD-200", "EF-300", "bad", "ZZ-999"], dtype=object)
    str_vals = pd.Series(rng.choice(str_choices, size=size), dtype=object)
    allowed_choices = np.array(["a", "b", "c", "d", "e"], dtype=object)
    allowed_vals = pd.Series(rng.choice(allowed_choices, size=size), dtype=object)
    unique_vals = rng.integers(0, max(1, size // 2), size=size, dtype=np.int64)

    return {
        "NumericRange": pd.DataFrame({"x": numeric_vals}),
        "Matches": pd.DataFrame({"s": str_vals}),
        "AllowedValues": pd.DataFrame({"a": allowed_vals}),
        "Unique": pd.DataFrame({"id": unique_vals}),
    }


def main() -> None:
    """Run validation benchmarks across configured row counts."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sizes",
        type=int,
        nargs="+",
        default=[10_000, 100_000, 1_000_000],
    )
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()

    rows: list[tuple[str, float, float]] = []
    pattern = r"[A-Z]{2}-\d{3}"
    allowed = ("a", "b", "c", "d")

    for size in args.sizes:
        frames = _make_frames(size)

        num_df = frames["NumericRange"]
        num_s = num_df["x"]
        num_rule = [NumericRange("x", minimum=size + 1)]
        _, pd_num = best_of(
            lambda: (num_s < size + 1).to_numpy().nonzero(),
            repeat=args.repeat,
        )
        _, bn_num = best_of(
            lambda: validate(num_df, num_rule),
            repeat=args.repeat,
        )
        rows.append((f"{size:>9,} NumericRange", pd_num, bn_num))

        match_df = frames["Matches"]
        match_s = match_df["s"]
        match_rule = [Matches("s", pattern)]
        _, pd_match = best_of(
            lambda: match_s.str.fullmatch(pattern, na=False),
            repeat=args.repeat,
        )
        _, bn_match = best_of(
            lambda: validate(match_df, match_rule),
            repeat=args.repeat,
        )
        rows.append((f"{size:>9,} Matches", pd_match, bn_match))

        allowed_df = frames["AllowedValues"]
        allowed_s = allowed_df["a"]
        allowed_rule = [AllowedValues("a", allowed)]
        _, pd_allowed = best_of(
            lambda: allowed_s.isin(allowed),
            repeat=args.repeat,
        )
        _, bn_allowed = best_of(
            lambda: validate(allowed_df, allowed_rule),
            repeat=args.repeat,
        )
        rows.append((f"{size:>9,} AllowedValues", pd_allowed, bn_allowed))

        uniq_df = frames["Unique"]
        uniq_s = uniq_df["id"]
        uniq_rule = [Unique("id")]
        _, pd_uniq = best_of(
            lambda: uniq_s.duplicated(keep="first"),
            repeat=args.repeat,
        )
        _, bn_uniq = best_of(
            lambda: validate(uniq_df, uniq_rule),
            repeat=args.repeat,
        )
        rows.append((f"{size:>9,} Unique", pd_uniq, bn_uniq))

    _print_validation_table(rows)


if __name__ == "__main__":
    main()
