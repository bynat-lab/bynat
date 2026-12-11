import pytest

from tests.contracts.architecture.dependency_helpers import (
    PERMITTED_CROSS_PACKAGE,
    PRIVATE_IMPORT_EXCEPTIONS,
    _edges,
    _find_cycle,
    _owner,
    _private_imports,
    _row_wise_offenders,
)

pytestmark = pytest.mark.unit


def test_dependency_edges_stay_within_permitted_boundaries():
    edges = _edges()
    violations = [
        f"{source} -> {target}"
        for source, target in sorted(edges)
        if _owner(source) != _owner(target)
        and target not in PERMITTED_CROSS_PACKAGE[_owner(source)]
    ]
    assert violations == []
    assert PERMITTED_CROSS_PACKAGE["analytics"] == frozenset({
        "bynat._internal.suggestions"
    })
    assert PERMITTED_CROSS_PACKAGE["validation"] == frozenset({
        "bynat._internal",
        "bynat._internal.column_stats",
        "bynat._internal.scalars",
    })
    assert not any(
        _owner(source) == "validation"
        and _owner(target) != "validation"
        and target not in PERMITTED_CROSS_PACKAGE["validation"]
        for source, target in edges
    )
    assert ("bynat.validation._suggestions", "bynat._internal") in edges
    assert ("bynat.validation._internal.inference", "bynat._internal") in edges
    assert ("bynat._internal.column_stats", "bynat._internal.scalars") in edges
    assert ("bynat._internal.column_stats", "bynat._internal.keys") in edges
    assert ("bynat.profiling._internal", "bynat._internal") in edges
    assert all(
        ("bynat._accessors.dataframe", f"bynat.cleaning.enrich.{name}") in edges
        for name in ("_currency", "_geocode", "_nlp", "_translate")
    )
    assert ("bynat._accessors.dataframe", "bynat.validation._core") in edges
    assert ("bynat._accessors.dataframe", "bynat.validation.validate") not in edges
    assert ("bynat.cleaning.base", "bynat.validation") in edges
    assert ("bynat.cleaning.base", "bynat.validation.validate") in edges


def test_analytics_still_rejects_any_second_internal_import():
    source, target = "bynat.analytics.analyzer", "bynat._internal.keys"
    violations = [
        f"{source} -> {target}"
        for source, target in [(source, target)]
        if _owner(source) != _owner(target)
        and target not in PERMITTED_CROSS_PACKAGE[_owner(source)]
    ]
    assert violations == ["bynat.analytics.analyzer -> bynat._internal.keys"]
    assert (source, target, "dedupe_key") not in {
        (importing, imported, symbol)
        for (importing, imported), symbols in PRIVATE_IMPORT_EXCEPTIONS.items()
        for symbol in symbols
    }


def test_private_module_imports_match_documented_allowances_exactly():
    expected = {
        (s, t, sym)
        for (s, t), syms in PRIVATE_IMPORT_EXCEPTIONS.items()
        for sym in syms
    } | {("bynat", "bynat._accessors", "_accessors")}  # root __init__ self-registration
    assert _private_imports() == expected


def test_runtime_import_graph_is_acyclic():
    edges = _edges()
    assert _find_cycle(edges) == []


def test_production_paths_do_not_use_row_wise_iteration():
    assert _row_wise_offenders() == []
