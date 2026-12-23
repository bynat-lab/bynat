import ast
import importlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import bynat._internal as internal

pytestmark = pytest.mark.unit


INTERNAL_DIR = Path(internal.__file__).resolve().parent

ALLOWED_ABSOLUTE_IMPORTS = {"json", "typing", "numpy", "difflib", "pandas", "datetime", "math", "importlib", "types", "logging", "pathlib", "warnings"}


PACKAGE_ROOT = INTERNAL_DIR.parent


def _function_definitions(path: Path, names: set[str]) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
    ]


def _absolute_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.append(node.module or "")
    return modules


def _relative_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.module or ""
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level > 0
    ]


def test_internal_dedupe_key_normalizes_representative_unhashable_values():
    assert internal.dedupe_key([1, 2]) == "[1, 2]"
    assert internal.dedupe_key((1, 2)) == "[1, 2]"
    assert internal.dedupe_key({"b": 2, "a": 1}) == '{"a": 1, "b": 2}'
    assert internal.dedupe_key({2, 1}) == "[1, 2]"
    assert internal.dedupe_key(np.array([1, 2])) == "[1, 2]"
    assert internal.dedupe_key(5) == 5
    assert internal.dedupe_key("text") == "text"
    assert internal.dedupe_key({"a": 1, "b": 2}) == internal.dedupe_key({"b": 2, "a": 1})


def test_internal_dedupe_key_returns_hashable_keys_for_unhashable_values():
    keys = {
        internal.dedupe_key(value)
        for value in ([1, 2], {"a": 1}, {"b": 2}, {1, 2}, np.array([1, 2]))
    }

    assert keys == {"[1, 2]", '{"a": 1}', '{"b": 2}'}


def test_internal_dedupe_key_is_canonical_and_bound_by_consumers():
    keys_module = importlib.import_module("bynat._internal.keys")
    cleaning_writers = importlib.import_module("bynat.cleaning._writers")
    profiling_computations = importlib.import_module("bynat._internal.column_stats")

    assert internal.dedupe_key is keys_module.dedupe_key
    assert cleaning_writers.dedupe_key is internal.dedupe_key
    assert profiling_computations.dedupe_key is internal.dedupe_key
    assert internal.dedupe_key.__module__ == "bynat._internal.keys"


def test_equality_key_preserves_python_equality():
    keys_module = importlib.import_module("bynat._internal.keys")

    assert keys_module.equality_key([1]) == keys_module.equality_key([1.0])
    assert keys_module.equality_key([1.0]) == keys_module.equality_key([True])
    assert keys_module.equality_key([1]) != keys_module.equality_key((1,))
    assert keys_module.equality_key([1]) != keys_module.equality_key(np.array([1]))
    assert keys_module.equality_key({"a": 1, "b": [2]}) == keys_module.equality_key(
        {"b": [2.0], "a": 1.0}
    )
    assert internal.dedupe_key([1, 1.0]) == "[1, 1.0]"


def test_equality_key_matches_all_missing_kinds():
    keys_module = importlib.import_module("bynat._internal.keys")

    first_nan = float("nan")
    second_nan = float("nan")
    assert keys_module.equality_key(first_nan) == keys_module.equality_key(second_nan)
    assert keys_module.equality_key([first_nan]) == keys_module.equality_key([first_nan])
    assert keys_module.equality_key([first_nan]) == keys_module.equality_key([second_nan])
    assert keys_module.equality_key(pd.NaT) == keys_module.equality_key(
        np.datetime64("NaT", "ns")
    )
    assert keys_module.equality_key(pd.NA) == keys_module.equality_key(pd.NaT)
    assert keys_module.equality_key([np.nan]) == keys_module.equality_key([None])


def test_internal_dedupe_key_has_no_duplicate_definitions():
    definitions: list[str] = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        for name in _function_definitions(path, {"dedupe_key", "_dedupe_key"}):
            definitions.append(f"{path.relative_to(PACKAGE_ROOT).as_posix()}::{name}")

    assert definitions == ["_internal/keys.py::dedupe_key"]


def test_internal_cache_key_helpers_are_canonical_and_bound_by_consumers():
    engine = importlib.import_module("bynat.cleaning.enrich._engine")
    translate = importlib.import_module("bynat.cleaning.enrich._translate")

    assert internal.cache_value_key(1) != internal.cache_value_key(1.0)
    assert internal.cache_value_key(1.0) != internal.cache_value_key("1")
    assert internal.cache_value_key(1) != internal.cache_value_key("1")
    assert internal.cache_has_value({internal.cache_value_key(1): "x"}, 1) is True
    assert internal.cache_lookup_value({internal.cache_value_key(1): "x"}, 1) == "x"
    assert engine.cache_value_key is internal.cache_value_key
    assert translate.cache_has_value is internal.cache_has_value
    assert translate.cache_lookup_value is internal.cache_lookup_value


def test_cache_value_key_distinguishes_scalars_and_matches_numpy_equivalents():
    keys_one = {
        internal.cache_value_key(1),
        internal.cache_value_key(1.0),
        internal.cache_value_key("1"),
        internal.cache_value_key(True),
    }
    assert len(keys_one) == 4

    assert internal.cache_value_key(np.int64(1)) == internal.cache_value_key(1)
    assert internal.cache_value_key(np.float64(1.0)) == internal.cache_value_key(1.0)
    assert internal.cache_value_key(np.bool_(True)) == internal.cache_value_key(True)

    keys_zero = {
        internal.cache_value_key(0),
        internal.cache_value_key(0.0),
        internal.cache_value_key("0"),
        internal.cache_value_key(False),
        internal.cache_value_key(""),
    }
    assert len(keys_zero) == 5
    assert internal.cache_value_key(-0.0) == internal.cache_value_key(0.0)


def test_cache_value_key_distinguishes_null_sentinels_and_special_floats():
    null_keys = {
        internal.cache_value_key(None),
        internal.cache_value_key(float("nan")),
        internal.cache_value_key(pd.NA),
        internal.cache_value_key(pd.NaT),
        internal.cache_value_key("None"),
        internal.cache_value_key("nan"),
        internal.cache_value_key("<NA>"),
        internal.cache_value_key("NaT"),
    }
    assert len(null_keys) == 8
    assert internal.cache_value_key(np.nan) == internal.cache_value_key(float("nan"))
    assert internal.cache_value_key(float("inf")) != internal.cache_value_key(float("-inf"))


def test_cache_value_key_distinguishes_composites_and_is_order_deterministic():
    composite_values = [
        [1, 2],
        (1, 2),
        {1, 2},
        frozenset({1, 2}),
        np.array([1, 2]),
        "[1, 2]",
        "(1, 2)",
        "{1, 2}",
    ]
    assert len({internal.cache_value_key(v) for v in composite_values}) == len(composite_values)

    nested_keys = {
        internal.cache_value_key([1]),
        internal.cache_value_key([1.0]),
        internal.cache_value_key(["1"]),
    }
    assert len(nested_keys) == 3

    assert internal.cache_value_key({"a": 1, "b": 2}) == internal.cache_value_key({"b": 2, "a": 1})
    assert internal.cache_value_key({"a": 1}) != internal.cache_value_key("{'a': 1}")


def test_cache_value_key_escapes_tag_prefix_and_roundtrips_through_json():
    assert internal.cache_value_key("\x1fint:1") != internal.cache_value_key(1)
    assert internal.cache_value_key("plain") == "plain"

    samples = [
        "plain",
        "\x1fint:1",
        None,
        pd.NA,
        pd.NaT,
        True,
        1,
        1.0,
        float("nan"),
        b"\x00\xff",
        [1, 1.0, "1"],
        (1, 2),
        {1, 2},
        frozenset({1, 2}),
        {"b": 2, "a": 1},
        np.array([1, 2]),
    ]
    cache = {internal.cache_value_key(v): f"val_{i}" for i, v in enumerate(samples)}
    reloaded = json.loads(json.dumps(cache))
    for i, v in enumerate(samples):
        assert internal.cache_has_value(reloaded, v) is True
        assert internal.cache_lookup_value(reloaded, v) == f"val_{i}"


def test_cache_raw_key_fallback_avoids_numeric_bool_cross_matching():
    int_cache = {1: "int_val"}
    assert internal.cache_has_value(int_cache, 1) is True
    assert internal.cache_lookup_value(int_cache, 1) == "int_val"
    assert internal.cache_has_value(int_cache, np.int64(1)) is True
    assert internal.cache_lookup_value(int_cache, np.int64(1)) == "int_val"
    assert internal.cache_has_value(int_cache, 1.0) is False
    assert internal.cache_lookup_value(int_cache, 1.0) == 1.0
    assert internal.cache_has_value(int_cache, True) is False
    assert internal.cache_lookup_value(int_cache, True) is True

    bool_cache = {True: "bool_val"}
    assert internal.cache_has_value(bool_cache, True) is True
    assert internal.cache_has_value(bool_cache, 1) is False

    assert internal.cache_has_value(int_cache, [1, 2]) is False
    assert internal.cache_lookup_value(int_cache, [1, 2]) == [1, 2]


def test_cache_raw_key_lookup_is_linear_time_on_large_caches():
    large_cache = {i: f"v{i}" for i in range(20_000)}

    start = time.perf_counter()
    for i in range(20_000):
        assert internal.cache_has_value(large_cache, i) is True
        assert internal.cache_lookup_value(large_cache, i) == f"v{i}"
    elapsed = time.perf_counter() - start

    assert elapsed < 5.0


def test_cache_legacy_str_fallback_is_readonly_and_avoids_cross_type_collisions():
    legacy_cache = {"42": "cached", "3.5": "f"}
    assert internal.cache_has_value(legacy_cache, 42) is True
    assert internal.cache_lookup_value(legacy_cache, 42) == "cached"
    assert internal.cache_has_value(legacy_cache, 3.5) is True
    assert internal.cache_lookup_value(legacy_cache, 3.5) == "f"

    bulk_legacy = {str(i): f"v{i}" for i in range(2_000)}
    for i in range(2_000):
        assert internal.cache_has_value(bulk_legacy, i) is True
        assert internal.cache_lookup_value(bulk_legacy, i) == f"v{i}"

    # Legacy keys are read-only: new writes always use the tagged format.
    assert internal.cache_value_key(42) == "\x1fint:42"

    # String lookups do not match numeric tagged keys.
    tagged_int_cache = {internal.cache_value_key(1): "x"}
    assert internal.cache_has_value(tagged_int_cache, "1") is False
    assert internal.cache_lookup_value(tagged_int_cache, "1") == "1"
    assert internal.cache_has_value(tagged_int_cache, "\x1fint:1") is False
    assert internal.cache_lookup_value(tagged_int_cache, "\x1fint:1") == "\x1fint:1"

    # 1.0 and True do not match legacy {"1": "x"} because str(1.0) == "1.0" and str(True) == "True".
    legacy_one_cache = {"1": "x"}
    assert internal.cache_has_value(legacy_one_cache, 1.0) is False
    assert internal.cache_lookup_value(legacy_one_cache, 1.0) == 1.0
    assert internal.cache_has_value(legacy_one_cache, True) is False
    assert internal.cache_lookup_value(legacy_one_cache, True) is True


def test_cache_integrated_precedence_and_symmetric_numeric_rejection():
    from decimal import Decimal
    from fractions import Fraction

    # Precedence: tagged key > raw same-family key > legacy str(value) key.
    all_three = {
        internal.cache_value_key(1): "tagged",
        1: "raw",
        "1": "legacy",
    }
    assert internal.cache_lookup_value(all_three, 1) == "tagged"
    assert internal.cache_lookup_value(all_three, "1") == "legacy"

    raw_and_legacy = {1: "raw", "1": "legacy"}
    assert internal.cache_lookup_value(raw_and_legacy, 1) == "raw"
    assert internal.cache_lookup_value(raw_and_legacy, "1") == "legacy"
    assert internal.cache_has_value(raw_and_legacy, 1.0) is False
    assert internal.cache_has_value(raw_and_legacy, True) is False

    # Symmetric rejection across Decimal, Fraction, complex, and int in raw dicts.
    int_only = {1: "int_one"}
    for non_int in (Decimal("1"), Fraction(1, 1), complex(1, 0)):
        assert internal.cache_has_value(int_only, non_int) is False
        assert internal.cache_lookup_value(int_only, non_int) == non_int

    dec_only = {Decimal("1"): "dec_one"}
    assert internal.cache_has_value(dec_only, Decimal("1")) is True
    assert internal.cache_lookup_value(dec_only, Decimal("1")) == "dec_one"
    for other in (1, 1.0, True, Fraction(1, 1)):
        assert internal.cache_has_value(dec_only, other) is False

    # Same NaN object identity in a raw dict resolves cleanly without crashing.
    nan_obj = float("nan")
    nan_cache = {nan_obj: "nan_val"}
    assert internal.cache_has_value(nan_cache, nan_obj) is True
    assert internal.cache_lookup_value(nan_cache, nan_obj) == "nan_val"


def test_internal_dedupe_key_is_not_reexported_by_cleaning_internal():
    common = importlib.import_module("bynat.cleaning._internal")

    assert not hasattr(common, "dedupe_key")
    assert not hasattr(common, "_dedupe_key")
    assert "dedupe_key" not in common.__all__


def test_internal_modules_declare_explicit_all():
    assert internal.__all__
    assert len(internal.__all__) == len(set(internal.__all__))
    assert all(not name.startswith("_") and hasattr(internal, name) for name in internal.__all__)

    for path in sorted(INTERNAL_DIR.glob("*.py")):
        if path.name == "__init__.py":
            continue
        module = importlib.import_module(f"bynat._internal.{path.stem}")
        module_all = getattr(module, "__all__", None)
        assert isinstance(module_all, (list, tuple)) and module_all, path.name
        assert len(module_all) == len(set(module_all)), path.name
        assert all(
            isinstance(name, str) and not name.startswith("_") and hasattr(module, name)
            for name in module_all
        ), path.name


def test_internal_package_dependency_direction_is_stdlib_and_numpy_only():
    for path in sorted(INTERNAL_DIR.glob("*.py")):
        if path.name != "__init__.py":
            assert path.stem not in {"utils", "common", "helpers", "misc"}, path.name
            assert path.stat().st_size > 0, path.name
        for module_name in _absolute_imports(path):
            assert module_name.split(".")[0] in ALLOWED_ABSOLUTE_IMPORTS, (
                path.name,
                module_name,
            )
        for module_name in _relative_imports(path):
            if module_name:
                assert (INTERNAL_DIR / f"{module_name}.py").is_file(), (path.name, module_name)


def test_internal_package_rejects_any_other_absolute_import(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text("import os\n", encoding="utf-8")
    imported = _absolute_imports(probe)

    assert imported == ["os"]
    assert all(name.split(".")[0] not in ALLOWED_ABSOLUTE_IMPORTS for name in imported)
