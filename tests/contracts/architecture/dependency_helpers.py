import ast
import os
from pathlib import Path

REPO_ROOT = Path(
    os.environ.get("BYNAT_VERIFY_SOURCE_ROOT", str(Path(__file__).resolve().parents[3]))
).resolve()

PACKAGE_ROOT = REPO_ROOT / "bynat"

PERMITTED_CROSS_PACKAGE: dict[str, frozenset[str]] = {
    "bynat": frozenset({
        "bynat.cleaning",
        "bynat.caching",
        "bynat.analytics",
        "bynat.profiling",
        "bynat.validation",
        "bynat._accessors",
        "bynat.cleaning.io",
    }),
    "_accessors": frozenset({
        "bynat._internal",
        "bynat.analytics._insights",
        "bynat.caching._registry",
        "bynat.cleaning._columns",
        "bynat.cleaning._stats",
        "bynat.cleaning._text",
        "bynat.validation",
        "bynat.cleaning._writers",
        "bynat.cleaning.enrich._currency",
        "bynat.cleaning.enrich._geocode",
        "bynat.cleaning.enrich._nlp",
        "bynat.cleaning.enrich._translate",
        "bynat.profiling._builders",
        "bynat.validation._core",
        "bynat.validation._suggestions",
    }),
    "cleaning": frozenset({
        "bynat.caching",
        "bynat.profiling",
        "bynat.profiling.profile",
        "bynat.validation",
        "bynat.validation.validate",
        "bynat._internal",
        "bynat._internal.suggestions",
        "bynat.cleaning._internal",
        "bynat.cleaning._columns",
        "bynat.cleaning._readers",
        "bynat.cleaning._writers",
        "bynat.cleaning._stats",
        "bynat.cleaning._text",
        "bynat.cleaning.enrich._currency",
        "bynat.cleaning.enrich._geocode",
        "bynat.cleaning.enrich._nlp",
        "bynat.cleaning.enrich._translate",
        "bynat.cleaning.enrich._engine",
        "bynat.cleaning.enrich._internal",
        "bynat.cleaning.enrich.providers",
    }),
    "profiling": frozenset({
        "bynat._internal",
        "bynat._internal.suggestions",
        "bynat.profiling._builders",
        "bynat.profiling._internal",
        "bynat.profiling.report",
    }),
    "analytics": frozenset({"bynat._internal.suggestions"}),
    "caching": frozenset(),
    "validation": frozenset({
        "bynat._internal",
        "bynat._internal.column_stats",
        "bynat._internal.scalars",
    }),
    "_internal": frozenset(),
    "_mcp": frozenset({
        "bynat.analytics",
        "bynat.analytics.analyzer",
        "bynat.cleaning",
        "bynat.cleaning.base",
        "bynat.profiling",
        "bynat.profiling.profile",
        "bynat.validation",
        "bynat.validation.suggest",
        "bynat.validation.validate",
    }),
}

PRIVATE_IMPORT_EXCEPTIONS: dict[tuple[str, str], frozenset[str]] = {
    ("bynat._accessors._export_glue", "bynat.cleaning._writers"): frozenset({
        "IfExists",
        "JsonOrient",
        "write_json",
        "write_sql",
    }),
    ("bynat._accessors.dataframe", "bynat.analytics._insights"): frozenset({
        "build_bins",
        "build_categorical_distribution",
        "build_kpi_value",
        "build_numerical_aggregation",
        "build_time_series",
    }),
    ("bynat._accessors.dataframe", "bynat.caching._registry"): frozenset({
        "CacheManager",
        "resolve_cache_manager",
    }),
    ("bynat._accessors.dataframe", "bynat.cleaning._columns"): frozenset({"_columns"}),
    ("bynat._accessors.dataframe", "bynat.cleaning._stats"): frozenset({"_stats"}),
    ("bynat._accessors.dataframe", "bynat.cleaning._text"): frozenset({"_text"}),
    ("bynat._accessors.dataframe", "bynat.cleaning.enrich._currency"): frozenset({
        "_currency"
    }),
    ("bynat._accessors.dataframe", "bynat.cleaning.enrich._geocode"): frozenset({
        "_geocode"
    }),
    ("bynat._accessors.dataframe", "bynat.cleaning.enrich._nlp"): frozenset({"_nlp"}),
    ("bynat._accessors.dataframe", "bynat.cleaning.enrich._translate"): frozenset({
        "_translate"
    }),
    ("bynat._accessors.dataframe", "bynat.validation._core"): frozenset({"_core"}),
    ("bynat._accessors.dataframe", "bynat.validation._suggestions"): frozenset({
        "_suggestions"
    }),
    ("bynat.validation._suggestions", "bynat._internal"): frozenset({
        "compute_numeric_stats",
        "clean_scalar",
    }),
    ("bynat.validation._internal.inference", "bynat._internal"): frozenset({
        "clean_scalar"
    }),
    ("bynat._accessors._profile_dispatch", "bynat._internal"): frozenset({
        "is_named_type_from_module",
    }),
    ("bynat._accessors._profile_dispatch", "bynat.profiling._builders"): frozenset({
        "build_report",
    }),
    ("bynat.cleaning._internal.outputs", "bynat._internal"): frozenset({
        "is_named_type_from_module"
    }),
    ("bynat.cleaning._writers", "bynat._internal"): frozenset({"dedupe_key"}),
    ("bynat.cleaning.enrich._engine", "bynat._internal"): frozenset({
        "cache_value_key"
    }),
    ("bynat.cleaning.enrich._translate", "bynat._internal"): frozenset({
        "cache_has_value",
        "cache_lookup_value",
    }),
    ("bynat.profiling._builders", "bynat._internal"): frozenset({
        "compute_numeric_stats",
        "compute_categorical_summary",
        "compute_boolean_stats",
        "compute_datetime_stats",
        "compute_other_summary",
        "compute_distinct_count",
        "compute_duplicate_rows",
        "detect_column_kind",
    }),
    ("bynat.cleaning._internal.hierarchy", "bynat._internal"): frozenset({
        "native_grouped_iqr_outliers"
    }),
    ("bynat.cleaning._internal.matching", "bynat._internal"): frozenset({
        "native_first_literal_matches",
        "native_remove_literal_keywords",
    }),
    ("bynat.cleaning._stats", "bynat._internal"): frozenset({
        "native_hierarchical_modes"
    }),
    ("bynat.validation._evaluators", "bynat._internal"): frozenset({
        "native_numeric_range_scan"
    }),
    ("bynat.cleaning._columns", "bynat._internal.suggestions"): frozenset({
        "suggest_closest"
    }),
    ("bynat.cleaning._stats", "bynat._internal.suggestions"): frozenset({
        "suggest_closest"
    }),
    ("bynat.profiling._builders", "bynat._internal.suggestions"): frozenset({
        "suggest_closest"
    }),
    ("bynat.analytics._insights", "bynat._internal.suggestions"): frozenset({
        "suggest_closest"
    }),
}


def _dotted(path: Path) -> str:
    parts = list(path.resolve().relative_to(REPO_ROOT).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1:] == ["__init__"] else parts)


def _module_file(base: Path) -> Path | None:
    if base.suffix == ".py" and base.exists():
        return base
    init = base / "__init__.py"
    module = Path(f"{base}.py")
    return init if init.exists() else module if module.exists() else None


def _runtime_imports(tree: ast.Module) -> list[tuple[str | None, list[str], int]]:
    imports: list[tuple[str | None, list[str], int]] = []
    pending = list(ast.iter_child_nodes(tree))
    while pending:
        node = pending.pop()
        test = getattr(node, "test", None)
        type_checking = (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
            isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
        )
        if isinstance(node, ast.If) and type_checking:
            pending.extend(node.orelse)
            continue
        pending.extend(ast.iter_child_nodes(node))
        if isinstance(node, ast.Import):
            imports.extend((alias.name, [], 0) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append((
                node.module,
                [alias.name for alias in node.names],
                node.level,
            ))
    return imports


def _resolve(
    source: Path, module: str | None, names: list[str], level: int
) -> list[str]:
    if level:
        anchor = source.parent if level == 1 else source.parent.parents[level - 2]
        base = anchor.joinpath(*module.split(".")) if module else anchor
    else:
        assert module is not None
        base = REPO_ROOT.joinpath(*module.split("."))
    module_path = _module_file(base)
    if module_path is None:
        return []
    if not names:
        return [_dotted(module_path)]
    return [
        _dotted(candidate)
        if (candidate := _module_file(base / name)) is not None
        else _dotted(module_path)
        for name in names
    ]


def _owner(module: str) -> str:
    return "bynat" if module == "bynat" else module.split(".")[1]


def _module_trees() -> list[tuple[Path, str, ast.Module]]:
    return [
        (path, _dotted(path), ast.parse(path.read_text(encoding="utf-8")))
        for path in sorted(PACKAGE_ROOT.rglob("*.py"))
    ]


def _edges() -> set[tuple[str, str]]:
    edges: set[tuple[str, str]] = set()
    for path, source, tree in _module_trees():
        for module, names, level in _runtime_imports(tree):
            for target in _resolve(path, module, names, level):
                if target.startswith("bynat") and target != source:
                    edges.add((source, target))
    return edges


def _private_imports() -> set[tuple[str, str, str]]:
    private: set[tuple[str, str, str]] = set()
    for path, source, tree in _module_trees():
        for module, names, level in _runtime_imports(tree):
            parts = module.split(".") if module else []
            if not any(part.startswith("_") for part in parts + names):
                continue
            symbols = names or ([parts[-1]] if parts else [])
            for target, symbol in zip(_resolve(path, module, names, level), symbols):
                if _owner(target) != _owner(source):
                    private.add((source, target, symbol))
    return private


def _find_cycle(edges: set[tuple[str, str]]) -> list[str]:
    adjacency: dict[str, set[str]] = {}
    for source, target in edges:
        adjacency.setdefault(source, set()).add(target)
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for neighbor in sorted(adjacency.get(node, set())):
            if state.get(neighbor) == 1:
                return stack[stack.index(neighbor) :] + [neighbor]
            if state.get(neighbor, 0) == 0:
                cycle = visit(neighbor)
                if cycle is not None:
                    return cycle
        stack.pop()
        state[node] = 2
        return None

    for node in sorted(adjacency):
        if state.get(node, 0) == 0 and (cycle := visit(node)) is not None:
            return cycle
    return []


def _row_wise_offenders() -> list[str]:
    offenders: list[str] = []
    for path, _, tree in _module_trees():
        relative = path.relative_to(REPO_ROOT).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            if node.func.attr in {"iterrows", "itertuples"}:
                offenders.append(f"{relative}:{node.lineno}:{node.func.attr}()")
            elif node.func.attr == "apply":
                values = [
                    *node.args[1:2],
                    *(k.value for k in node.keywords if k.arg == "axis"),
                ]
                if any(
                    isinstance(v, ast.Constant)
                    and v.value == 1
                    and not isinstance(v.value, bool)
                    for v in values
                ):
                    offenders.append(f"{relative}:{node.lineno}:apply(axis=1)")
    return offenders
