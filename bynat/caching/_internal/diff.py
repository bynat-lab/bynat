"""Diff computation between a live function cache and its baseline snapshot."""

import copy
import json
from datetime import UTC, datetime

__all__ = ["apply_cache_diff_to_baseline", "compute_cache_diff"]

_IMMUTABLE_JSON_SCALARS = (str, int, float, bool, type(None))


def compute_cache_diff(
    func_name: str,
    live_cache: dict,
    baseline: dict,
) -> tuple[list[tuple[str, str, str, str, str]], list[tuple[str, str, str]]]:
    """Diff a live function cache against its baseline snapshot.

    Entries that were newly added, or whose value differs from the baseline,
    become prepared rows with the value serialized by `json.dumps`. Every
    baseline `(bucket, key)` identity no longer present in the live cache,
    including the keys of an entirely removed bucket, becomes a removal
    identity. Non-dict buckets are skipped on both sides. All prepared rows
    share one `created_at` ISO timestamp (UTC).

    Args:
        func_name (str): Function identifier the rows belong to.
        live_cache (dict): Current in-memory `{bucket: {key: value}}` cache.
        baseline (dict): Snapshot of the cache as last loaded or saved.

    Returns:
        tuple: `(prepared_entries, removal_identities)` where
        `prepared_entries` is a list of
        `(func_name, bucket, key, value_json, created_at)` rows and
        `removal_identities` is a list of `(func_name, bucket, key)`.

    Raises:
        TypeError: If a changed value cannot be serialized to JSON.
        ValueError: If a changed value cannot be serialized to JSON (for
            example a circular reference).
    """
    prepared_entries: list[tuple[str, str, str, str, str]] = []
    removal_identities: list[tuple[str, str, str]] = []
    created_at = datetime.now(UTC).isoformat()

    for bucket, entries in live_cache.items():
        if not isinstance(entries, dict):
            continue

        baseline_bucket = baseline.get(bucket)

        if not isinstance(baseline_bucket, dict):
            baseline_bucket = {}

        for key, value in entries.items():
            if key in baseline_bucket and (
                baseline_bucket[key] is value or baseline_bucket[key] == value
            ):
                continue

            prepared_entries.append(
                (
                    func_name,
                    bucket,
                    key,
                    json.dumps(value, ensure_ascii = False),
                    created_at,
                )
            )

    for bucket, baseline_entries in baseline.items():
        if not isinstance(baseline_entries, dict):
            continue

        live_bucket = live_cache.get(bucket)

        if isinstance(live_bucket, dict):
            removed_keys = [key for key in baseline_entries if key not in live_bucket]
        else:
            removed_keys = list(baseline_entries)

        for key in removed_keys:
            removal_identities.append((func_name, bucket, key))

    return prepared_entries, removal_identities


def apply_cache_diff_to_baseline(
    baseline: dict,
    live_cache: dict,
    prepared_entries: list[tuple[str, str, str, str, str]],
    removal_identities: list[tuple[str, str, str]],
) -> dict:
    """Apply committed diff entries to a baseline snapshot in O(delta).

    Updates ``baseline`` in place for only the added, modified, or removed
    entries so callers avoid deep-copying the entire cache after every
    checkpoint.

    Args:
        baseline (dict): Previous baseline snapshot (mutated in place).
        live_cache (dict): Current live cache after a successful commit.
        prepared_entries (list[tuple[str, str, str, str, str]]): Added or
            updated rows returned by :func:`compute_cache_diff`.
        removal_identities (list[tuple[str, str, str]]): Removed entry
            identities returned by :func:`compute_cache_diff`.

    Returns:
        dict: The updated ``baseline`` mapping.
    """
    for _, bucket, key, _, _ in prepared_entries:
        value = live_cache[bucket][key]
        copied = value if type(value) in _IMMUTABLE_JSON_SCALARS else copy.deepcopy(value)
        baseline_bucket = baseline.get(bucket)
        if not isinstance(baseline_bucket, dict):
            baseline_bucket = {}
            baseline[bucket] = baseline_bucket
        baseline_bucket[key] = copied

    for _, bucket, key in removal_identities:
        baseline_bucket = baseline.get(bucket)
        if isinstance(baseline_bucket, dict):
            baseline_bucket.pop(key, None)
            if not isinstance(live_cache.get(bucket), dict):
                baseline.pop(bucket, None)

    return baseline
