"""AST-based static architecture and boundary checker for bynat.

Usage:
    python tools/check_architecture.py [path ...]
    python tools/check_architecture.py --config pyproject.toml [path ...]
    python tools/check_architecture.py --self-test
"""

from __future__ import annotations

import argparse
import ast
import tempfile
import textwrap
import tomllib
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

try:
    from tools import check_name_collisions
except ImportError:  # pragma: no cover - direct script execution from tools/
    import check_name_collisions

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = REPO_ROOT / "bynat"

LAYER_RANK: dict[str, int] = {
    "leaf": 0,
    "internal": 1,
    "model": 2,
    "core": 3,
    "public": 4,
}

PROHIBITED_HELPER_STEMS: frozenset[str] = frozenset({
    "utils",
    "helpers",
    "common",
    "misc",
    "shared",
    "_shared",
})

LOG_LEVEL_METHODS: frozenset[str] = frozenset({
    "debug",
    "info",
    "warning",
    "warn",
    "error",
    "critical",
    "exception",
    "log",
})


@dataclass(frozen=True)
class ArchitectureConfig:
    package_root: str = "bynat"


@dataclass(frozen=True)
class ImportRecord:
    lineno: int
    target: str
    names: tuple[tuple[str, str | None], ...]
    is_import_stmt: bool
    raw_aliases: tuple[tuple[str, str | None], ...]
    in_type_checking: bool
    in_function: bool


@dataclass
class ModuleRecord:
    path: Path
    rel_path: str
    module: str
    is_package: bool
    tree: ast.Module
    imports: list[ImportRecord]
    all_names: list[str] | None
    defined_names: set[str]


def load_config(config_path: Path) -> ArchitectureConfig:
    """Load `[tool.bynat_architecture]` configuration from a pyproject.toml file."""
    data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    section = data.get("tool", {}).get("bynat_architecture")
    if not isinstance(section, dict):
        raise ValueError(f"Missing [tool.bynat_architecture] section in {config_path}")

    return ArchitectureConfig(
        package_root=str(section.get("package_root", "bynat")),
    )


def _discover_config_path(targets: list[Path]) -> Path:
    for target in targets:
        resolved = target.resolve()
        cur = resolved if resolved.is_dir() else resolved.parent
        for candidate in (cur, *cur.parents):
            toml_path = candidate / "pyproject.toml"
            if toml_path.is_file():
                try:
                    data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
                except tomllib.TOMLDecodeError:
                    continue
                if isinstance(data.get("tool", {}).get("bynat_architecture"), dict):
                    return toml_path
    return REPO_ROOT / "pyproject.toml"


def _find_package_parent(paths: list[Path], package_root: str = "bynat") -> Path:
    for p in paths:
        resolved = p.resolve()
        cur = resolved if resolved.is_dir() else resolved.parent
        for candidate in (cur, *cur.parents):
            if candidate.name == package_root and (candidate / "__init__.py").is_file():
                return candidate.parent
    return REPO_ROOT


def _collect_py_files(targets: list[Path]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for target in targets:
        resolved = target.resolve()
        if resolved.is_dir():
            candidates = sorted(
                c for c in resolved.rglob("*.py") if "__pycache__" not in c.parts
            )
        elif resolved.is_file() and resolved.suffix == ".py":
            candidates = [resolved]
        else:
            candidates = []
        for c in candidates:
            if c not in seen:
                seen.add(c)
                files.append(c)
    return files


def _module_name_for(path: Path, package_parent: Path) -> tuple[str, bool]:
    is_pkg = path.name == "__init__.py"
    rel = path.relative_to(package_parent).with_suffix("")
    dotted = rel.as_posix().replace("/", ".")
    if is_pkg and dotted.endswith(".__init__"):
        dotted = dotted[: -len(".__init__")]
    return dotted, is_pkg


def _is_type_checking_test(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id == "TYPE_CHECKING"
    if isinstance(node, ast.Attribute):
        return node.attr == "TYPE_CHECKING"
    return False


def _resolve_import_from(
    module: str, is_package: bool, level: int, mod: str | None
) -> str:
    if level == 0:
        return mod or ""
    base = module.split(".") if is_package else module.split(".")[:-1]
    if level > 1:
        trim = min(len(base), level - 1)
        base = base[: len(base) - trim]
    parts = [*base, *([mod] if mod else [])]
    return ".".join(parts)


def _extract_imports(
    tree: ast.Module, module: str, is_package: bool
) -> list[ImportRecord]:
    records: list[ImportRecord] = []

    def walk(node: ast.AST, in_tc: bool, in_fn: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.If):
                tc = in_tc or _is_type_checking_test(child.test)
                for stmt in child.body:
                    _visit_stmt(stmt, tc, in_fn)
                for stmt in child.orelse:
                    _visit_stmt(stmt, in_tc, in_fn)
                continue
            _visit_stmt(child, in_tc, in_fn)

    def _visit_stmt(stmt: ast.AST, in_tc: bool, in_fn: bool) -> None:
        if isinstance(stmt, ast.If):
            tc = in_tc or _is_type_checking_test(stmt.test)
            for s in stmt.body:
                _visit_stmt(s, tc, in_fn)
            for s in stmt.orelse:
                _visit_stmt(s, in_tc, in_fn)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            walk(stmt, in_tc, True)
        elif isinstance(stmt, ast.ClassDef):
            walk(stmt, in_tc, in_fn)
        elif isinstance(stmt, ast.Import):
            for a in stmt.names:
                records.append(
                    ImportRecord(
                        lineno=stmt.lineno,
                        target=a.name,
                        names=(),
                        is_import_stmt=True,
                        raw_aliases=((a.name, a.asname),),
                        in_type_checking=in_tc,
                        in_function=in_fn,
                    )
                )
        elif isinstance(stmt, ast.ImportFrom):
            target = _resolve_import_from(module, is_package, stmt.level, stmt.module)
            names = tuple((a.name, a.asname) for a in stmt.names)
            records.append(
                ImportRecord(
                    lineno=stmt.lineno,
                    target=target,
                    names=names,
                    is_import_stmt=False,
                    raw_aliases=(),
                    in_type_checking=in_tc,
                    in_function=in_fn,
                )
            )
        else:
            walk(stmt, in_tc, in_fn)

    walk(tree, False, False)
    return records


def _assigned_names(target: ast.AST) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for elt in target.elts:
            names.update(_assigned_names(elt))
        return names
    if isinstance(target, ast.Starred):
        return _assigned_names(target.value)
    return set()


def _extract_str_sequence(node: ast.AST | None) -> list[str] | None:
    if isinstance(node, (ast.List, ast.Tuple)):
        items: list[str] = []
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                items.append(elt.value)
            else:
                return None
        return items
    return None


def _extract_all(tree: ast.Module) -> list[str] | None:
    result: list[str] | None = None
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    extracted = _extract_str_sequence(stmt.value)
                    if extracted is not None:
                        result = extracted
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "__all__"
            and stmt.value is not None
        ):
            extracted = _extract_str_sequence(stmt.value)
            if extracted is not None:
                result = extracted
        elif (
            isinstance(stmt, ast.AugAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "__all__"
            and isinstance(stmt.op, ast.Add)
            and result is not None
        ):
            extra = _extract_str_sequence(stmt.value)
            if extra is not None:
                result.extend(extra)
    return result


def _module_defined_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()

    def scan_block(stmts: list[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(stmt.name)
            elif isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    names.update(_assigned_names(t))
            elif isinstance(stmt, ast.AnnAssign):
                names.update(_assigned_names(stmt.target))
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    names.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(stmt, ast.ImportFrom):
                for alias in stmt.names:
                    if alias.name != "*":
                        names.add(alias.asname or alias.name)
            elif isinstance(stmt, ast.If):
                scan_block(stmt.body)
                scan_block(stmt.orelse)
            elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                scan_block(stmt.body)
                for handler in stmt.handlers:
                    if handler.name:
                        names.add(handler.name)
                    scan_block(handler.body)
                scan_block(stmt.orelse)
                scan_block(stmt.finalbody)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    if item.optional_vars is not None:
                        names.update(_assigned_names(item.optional_vars))
                scan_block(stmt.body)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                names.update(_assigned_names(stmt.target))
                scan_block(stmt.body)
                scan_block(stmt.orelse)

    scan_block(tree.body)
    return names


def _scan_top_level_blocks(stmts: list[ast.stmt], on_stmt: object) -> None:
    """Walk top-level statements, descending into compound control-flow blocks."""
    for stmt in stmts:
        on_stmt(stmt)  # type: ignore[operator]
        if isinstance(stmt, ast.If):
            _scan_top_level_blocks(stmt.body, on_stmt)
            _scan_top_level_blocks(stmt.orelse, on_stmt)
        elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            _scan_top_level_blocks(stmt.body, on_stmt)
            for handler in stmt.handlers:
                _scan_top_level_blocks(handler.body, on_stmt)
            _scan_top_level_blocks(stmt.orelse, on_stmt)
            _scan_top_level_blocks(stmt.finalbody, on_stmt)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            _scan_top_level_blocks(stmt.body, on_stmt)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            _scan_top_level_blocks(stmt.body, on_stmt)
            _scan_top_level_blocks(stmt.orelse, on_stmt)


def _local_defined_names(tree: ast.Module) -> set[str]:
    """Return names locally defined or bound at module level (excluding imports)."""
    names: set[str] = set()

    def on_stmt(stmt: ast.stmt) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                names.update(_assigned_names(t))
        elif isinstance(stmt, ast.AnnAssign):
            names.update(_assigned_names(stmt.target))
        elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            for handler in stmt.handlers:
                if handler.name:
                    names.add(handler.name)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                if item.optional_vars is not None:
                    names.update(_assigned_names(item.optional_vars))
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            names.update(_assigned_names(stmt.target))

    _scan_top_level_blocks(tree.body, on_stmt)
    return names


def _bynat_imported_names(tree: ast.Module, pkg_root: str) -> set[str]:
    """Return names imported from ``pkg_root`` or via relative imports at module level."""
    names: set[str] = set()
    pkg_prefix = f"{pkg_root}."

    def on_stmt(stmt: ast.stmt) -> None:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.name == pkg_root or alias.name.startswith(pkg_prefix):
                    names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            is_pkg_import = stmt.level > 0 or (
                stmt.module is not None
                and (stmt.module == pkg_root or stmt.module.startswith(pkg_prefix))
            )
            if is_pkg_import:
                for alias in stmt.names:
                    if alias.name != "*":
                        names.add(alias.asname or alias.name)

    _scan_top_level_blocks(tree.body, on_stmt)
    return names


def _is_known_module(
    mod_name: str, known_modules: set[str], package_parent: Path
) -> bool:
    if not mod_name:
        return False
    if mod_name in known_modules:
        return True
    parts = mod_name.split(".")
    base = package_parent.joinpath(*parts)
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def _is_known_package(
    mod_name: str, records_by_mod: dict[str, ModuleRecord], package_parent: Path
) -> bool:
    rec = records_by_mod.get(mod_name)
    if rec is not None:
        return rec.is_package
    parts = mod_name.split(".")
    return (package_parent.joinpath(*parts) / "__init__.py").is_file()


def _discover_layout(
    package_parent: Path,
    config: ArchitectureConfig,
) -> tuple[frozenset[str], dict[str, str], frozenset[str]]:
    """Discover domain subpackages, nested owners, and private adapter packages."""
    pkg_root = config.package_root
    pkg_dir = package_parent / pkg_root
    subpackages: set[str] = set()
    nested_owners: dict[str, str] = {}
    adapter_packages: set[str] = set()
    if not pkg_dir.is_dir():
        return frozenset(), nested_owners, frozenset()

    for child in sorted(pkg_dir.iterdir()):
        if not child.is_dir() or child.name == "__pycache__":
            continue
        if not (child / "__init__.py").is_file():
            continue
        if child.name == "_internal":
            continue
        if child.name == "_mcp":
            continue
        if child.name.startswith("_"):
            adapter_packages.add(f"{pkg_root}.{child.name}")
            continue
        subpackages.add(child.name)

    for subpkg in sorted(subpackages):
        sub_dir = pkg_dir / subpkg
        for init_path in sorted(sub_dir.rglob("__init__.py")):
            if init_path.parent == sub_dir:
                continue
            rel_parts = init_path.relative_to(sub_dir).parts
            if "__pycache__" in rel_parts or "_internal" in rel_parts:
                continue
            nested_mod, _ = _module_name_for(init_path, package_parent)
            nested_owners[nested_mod] = nested_mod.rsplit(".", 1)[0]

    return frozenset(subpackages), nested_owners, frozenset(adapter_packages)


def _discover_consumer_packages(
    package_parent: Path,
    config: ArchitectureConfig,
) -> frozenset[str]:
    """Discover private external-consumer packages (currently ``bynat._mcp``)."""
    pkg_root = config.package_root
    mcp_dir = package_parent / pkg_root / "_mcp"
    if (mcp_dir / "__init__.py").is_file():
        return frozenset({f"{pkg_root}._mcp"})
    return frozenset()


def _is_in_roots(module: str, roots: frozenset[str]) -> bool:
    return any(module == root or module.startswith(root + ".") for root in roots)


def _shared_internal_root(config: ArchitectureConfig) -> str:
    return f"{config.package_root}._internal"


def _top_subpackage(
    module: str, package_root: str, subpackages: frozenset[str]
) -> str | None:
    parts = module.split(".")
    if len(parts) >= 2 and parts[0] == package_root and parts[1] in subpackages:
        return parts[1]
    return None


def _subpackage_scope(
    module: str,
    config: ArchitectureConfig,
    subpackages: frozenset[str],
    nested_owners: dict[str, str],
    adapter_packages: frozenset[str],
) -> str:
    for nested in sorted(nested_owners, key=len, reverse=True):
        if module == nested or module.startswith(nested + "."):
            return nested
    for root in sorted(adapter_packages, key=len, reverse=True):
        if module == root or module.startswith(root + "."):
            return root
    shared_root = _shared_internal_root(config)
    if module == shared_root or module.startswith(shared_root + "."):
        return shared_root
    top = _top_subpackage(module, config.package_root, subpackages)
    if top is not None:
        return f"{config.package_root}.{top}"
    return config.package_root


def _base_layer(module: str, is_package: bool) -> str:
    if is_package:
        if module.endswith("._internal"):
            return "internal"
        return "package_init"
    stem = module.rsplit(".", 1)[-1]
    if stem in {"_types", "types"}:
        return "leaf"
    if "._internal." in module or module.endswith("._internal"):
        return "internal"
    if stem.startswith("_"):
        return "core"
    return "public"


def _is_structural_model(
    module: str,
    records_by_mod: dict[str, ModuleRecord],
    known_modules: set[str],
    package_parent: Path,
    config: ArchitectureConfig,
    subpackages: frozenset[str],
    nested_owners: dict[str, str],
    adapter_packages: frozenset[str],
    visiting: frozenset[str] = frozenset(),
) -> bool:
    if module in visiting:
        return False
    resolved = _resolve_module_source(module, records_by_mod, package_parent)
    if resolved is None:
        return False
    tree, imports = resolved
    has_public_class = False
    for stmt in tree.body:
        if isinstance(stmt, ast.ClassDef) and not stmt.name.startswith("_"):
            has_public_class = True
        elif isinstance(
            stmt, (ast.FunctionDef, ast.AsyncFunctionDef)
        ) and not stmt.name.startswith("_"):
            return False
    if not has_public_class:
        return False

    pkg_root = config.package_root
    pkg_prefix = f"{pkg_root}."
    mod_scope = _subpackage_scope(
        module, config, subpackages, nested_owners, adapter_packages
    )
    next_visiting = visiting | {module}
    for imp in imports:
        if imp.in_type_checking:
            continue
        for dep in _resolve_import_targets(
            imp, known_modules, package_parent
        ):
            if not (dep == pkg_root or dep.startswith(pkg_prefix)):
                continue
            dep_base = _base_layer(
                dep, _is_known_package(dep, records_by_mod, package_parent)
            )
            if dep_base in {"leaf", "internal"}:
                continue
            dep_scope = _subpackage_scope(
                dep, config, subpackages, nested_owners, adapter_packages
            )
            if dep_scope != mod_scope or mod_scope == pkg_root:
                return False
            if dep_base == "core" and _is_pure_delegation_core(
                dep, records_by_mod, known_modules, package_parent, config
            ):
                continue
            if dep_base == "public" and _is_structural_model(
                dep,
                records_by_mod,
                known_modules,
                package_parent,
                config,
                subpackages,
                nested_owners,
                adapter_packages,
                next_visiting,
            ):
                continue
            return False
    return True


def _layer(
    module: str,
    is_package: bool,
    config: ArchitectureConfig,
    records_by_mod: dict[str, ModuleRecord],
    known_modules: set[str],
    package_parent: Path,
    subpackages: frozenset[str],
    nested_owners: dict[str, str],
    adapter_packages: frozenset[str],
) -> str:
    base = _base_layer(module, is_package)
    if base == "public" and _is_structural_model(
        module,
        records_by_mod,
        known_modules,
        package_parent,
        config,
        subpackages,
        nested_owners,
        adapter_packages,
    ):
        return "model"
    return base


def _internal_owner(path: str) -> str | None:
    parts = path.split(".")
    if "_internal" not in parts:
        return None
    idx = parts.index("_internal")
    if idx == 0:
        return None
    return ".".join(parts[:idx])


def _is_internal_module(module: str, config: ArchitectureConfig) -> bool:
    shared_root = _shared_internal_root(config)
    return (
        "._internal." in module
        or module.endswith("._internal")
        or module == shared_root
        or module.startswith(shared_root + ".")
    )


def _check_logging(rec: ModuleRecord, config: ArchitectureConfig) -> list[str]:
    if rec.module == config.package_root:
        return []

    findings: list[str] = []
    tree = rec.tree

    # Check all logging.getLogger(...) calls for non-__name__ arguments.
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logging"
                and node.func.attr == "getLogger"
            ):
                valid_arg = (
                    len(node.args) == 1
                    and not node.keywords
                    and isinstance(node.args[0], ast.Name)
                    and node.args[0].id == "__name__"
                )
                if not valid_arg:
                    findings.append(
                        f"[LOGGING] {rec.rel_path}:{node.lineno}: "
                        f"logging.getLogger(...) must be called with __name__. "
                        f"Fix: replace the argument with __name__, or remove the logger if logging is unused."
                    )

    # Identify module-level logger definition.
    module_logger_lineno: int | None = None
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "logger" for t in stmt.targets):
                module_logger_lineno = stmt.lineno
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "logger"
        ):
            module_logger_lineno = stmt.lineno

    # Collect function scopes where `logger` is locally bound.
    def _has_local_logger(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        args = fn.args
        arg_names = {
            a.arg
            for a in (
                args.posonlyargs
                + args.args
                + args.kwonlyargs
                + ([args.vararg] if args.vararg else [])
                + ([args.kwarg] if args.kwarg else [])
            )
        }
        if "logger" in arg_names:
            return True
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Assign) and any(
                "logger" in _assigned_names(t) for t in sub.targets
            ):
                return True
            if isinstance(sub, ast.AnnAssign) and "logger" in _assigned_names(
                sub.target
            ):
                return True
        return False

    logger_loads = 0

    def _walk_logging(node: ast.AST, local_logger: bool) -> None:
        nonlocal logger_loads
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _walk_logging(child, local_logger or _has_local_logger(child))
                continue
            if isinstance(child, ast.Name) and child.id == "logger":
                if isinstance(child.ctx, ast.Load) and not local_logger:
                    logger_loads += 1
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and isinstance(child.func.value, ast.Name)
                and child.func.value.id == "logger"
                and child.func.attr in LOG_LEVEL_METHODS
                and not local_logger
                and module_logger_lineno is None
            ):
                findings.append(
                    f"[LOGGING] {rec.rel_path}:{child.lineno}: "
                    f"logger.{child.func.attr}(...) called without module-level logger. "
                    f"Fix: define `logger = logging.getLogger(__name__)` at module level, or pass a `logger` argument explicitly."
                )
            _walk_logging(child, local_logger)

    _walk_logging(tree, False)

    if module_logger_lineno is not None and logger_loads == 0:
        findings.append(
            f"[LOGGING] {rec.rel_path}:{module_logger_lineno}: "
            f"unused module-level logger. "
            f"Fix: remove the unused `logger` definition (and `import logging`), or log events with it."
        )

    return findings


def _resolve_module_source(
    mod_name: str,
    records_by_mod: dict[str, ModuleRecord],
    package_parent: Path,
) -> tuple[ast.Module, list[ImportRecord]] | None:
    rec = records_by_mod.get(mod_name)
    if rec is not None:
        return rec.tree, rec.imports
    base = package_parent.joinpath(*mod_name.split("."))
    py_path = base.with_suffix(".py")
    init_path = base / "__init__.py"
    if py_path.is_file():
        path, is_pkg = py_path, False
    elif init_path.is_file():
        path, is_pkg = init_path, True
    else:
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    return tree, _extract_imports(tree, mod_name, is_pkg)


def _resolve_import_targets(
    imp: ImportRecord,
    known_modules: set[str],
    package_parent: Path,
) -> list[str]:
    if imp.is_import_stmt or not imp.names:
        return [imp.target]
    resolved_targets: list[str] = []
    for orig_name, _ in imp.names:
        if orig_name != "*":
            sub_mod = f"{imp.target}.{orig_name}"
            if _is_known_module(sub_mod, known_modules, package_parent):
                resolved_targets.append(sub_mod)
                continue
        if imp.target not in resolved_targets:
            resolved_targets.append(imp.target)
    return resolved_targets


def _is_pure_delegation_core(
    target_mod: str,
    records_by_mod: dict[str, ModuleRecord],
    known_modules: set[str],
    package_parent: Path,
    config: ArchitectureConfig,
) -> bool:
    resolved = _resolve_module_source(target_mod, records_by_mod, package_parent)
    if resolved is None:
        return False
    _, imports = resolved
    pkg_root = config.package_root
    pkg_prefix = f"{pkg_root}."
    for imp in imports:
        if imp.in_type_checking:
            continue
        for dep in _resolve_import_targets(imp, known_modules, package_parent):
            if not (dep == pkg_root or dep.startswith(pkg_prefix)):
                continue
            dep_layer = _base_layer(
                dep, _is_known_package(dep, records_by_mod, package_parent)
            )
            if dep_layer not in {"leaf", "internal"}:
                return False
    return True


def _returns_owning_class(returns: ast.expr | None, cls_name: str) -> bool:
    if returns is None:
        return False
    if isinstance(returns, ast.Name):
        return returns.id in {cls_name, "Self"}
    if isinstance(returns, ast.Constant) and isinstance(returns.value, str):
        return returns.value in {cls_name, "Self"}
    if isinstance(returns, ast.Attribute):
        return returns.attr == "Self"
    return False


def _is_same_scope_internal_classmethod_factory(
    rec: ModuleRecord,
    sym_target: str,
    attr: str,
    config: ArchitectureConfig,
    records_by_mod: dict[str, ModuleRecord],
    known_modules: set[str],
    subpackages: frozenset[str],
    nested_owners: dict[str, str],
    adapter_packages: frozenset[str],
    package_parent: Path,
) -> bool:
    caller_layer = _layer(
        rec.module,
        rec.is_package,
        config,
        records_by_mod,
        known_modules,
        package_parent,
        subpackages,
        nested_owners,
        adapter_packages,
    )
    if caller_layer not in {"core", "internal"}:
        return False
    if "." not in sym_target:
        return False
    owner_mod, cls_name = sym_target.rsplit(".", 1)
    caller_scope = _subpackage_scope(
        rec.module, config, subpackages, nested_owners, adapter_packages
    )
    owner_scope = _subpackage_scope(
        owner_mod, config, subpackages, nested_owners, adapter_packages
    )
    if caller_scope != owner_scope or caller_scope == config.package_root:
        return False
    resolved = _resolve_module_source(owner_mod, records_by_mod, package_parent)
    if resolved is None:
        return False
    owner_tree, _ = resolved
    for node in owner_tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for stmt in node.body:
                if isinstance(stmt, ast.FunctionDef) and stmt.name == attr:
                    is_classmethod = any(
                        isinstance(d, ast.Name) and d.id == "classmethod"
                        for d in stmt.decorator_list
                    )
                    return is_classmethod and _returns_owning_class(
                        stmt.returns, cls_name
                    )
    return False


def _check_private_attrs(
    rec: ModuleRecord,
    config: ArchitectureConfig,
    known_modules: set[str],
    package_parent: Path,
    records_by_mod: dict[str, ModuleRecord],
    subpackages: frozenset[str],
    nested_owners: dict[str, str],
    adapter_packages: frozenset[str],
) -> list[str]:
    pkg_root = config.package_root
    pkg_prefix = f"{pkg_root}."
    mod_aliases: dict[str, str] = {}
    sym_imports: dict[str, str] = {}

    for imp in rec.imports:
        if not (imp.target == pkg_root or imp.target.startswith(pkg_prefix)):
            continue
        if imp.is_import_stmt:
            if imp.target == rec.module:
                continue
            for raw_name, asname in imp.raw_aliases:
                if asname is not None:
                    mod_aliases[asname] = raw_name
                else:
                    top_name = raw_name.split(".")[0]
                    if top_name != rec.module:
                        mod_aliases[top_name] = top_name
        else:
            for orig_name, asname in imp.names:
                if orig_name == "*":
                    continue
                cand = f"{imp.target}.{orig_name}"
                if _is_known_module(cand, known_modules, package_parent):
                    if cand != rec.module:
                        mod_aliases[asname or orig_name] = cand
                elif imp.target != rec.module:
                    sym_imports[asname or orig_name] = cand

    if not mod_aliases and not sym_imports:
        return []

    findings: list[str] = []
    called_attr_ids = {
        id(n.func)
        for n in ast.walk(rec.tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    }

    def _annotation_sym_source(annotation: ast.AST | None) -> str | None:
        if annotation is None:
            return None
        for sub in ast.walk(annotation):
            if isinstance(sub, ast.Name) and sub.id in sym_imports:
                return sym_imports[sub.id]
        return None

    def _visit(node: ast.AST, param_sources: dict[str, str]) -> None:
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "__new__"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in sym_imports
        ):
            findings.append(
                f"[R4-RAW-ALLOC] {rec.rel_path}:{node.lineno}: "
                f"consumer calls raw allocator {node.func.value.id}.__new__(...) "
                f"(owned by {sym_imports[node.func.value.id]}). "
                f"Fix: delegate allocation to a class-owned constructor on {node.func.value.id}."
            )

        if isinstance(node, ast.Attribute):
            attr = node.attr
            if (
                attr.startswith("_")
                and not (attr.startswith("__") and attr.endswith("__"))
                and isinstance(node.value, ast.Name)
            ):
                name = node.value.id
                if name not in {"self", "cls"}:
                    if name in mod_aliases:
                        target_mod = mod_aliases[name]
                        if not _is_known_module(
                            f"{target_mod}.{attr}", known_modules, package_parent
                        ):
                            findings.append(
                                f"[R4-PRIVATE-ATTR] {rec.rel_path}:{node.lineno}: "
                                f"cross-module private attribute access {name}.{attr} (target {target_mod}). "
                                f"Fix: expose a non-underscored symbol or handle the behavior inside the owning module."
                            )
                    elif name in sym_imports:
                        if not (
                            id(node) in called_attr_ids
                            and _is_same_scope_internal_classmethod_factory(
                                rec,
                                sym_imports[name],
                                attr,
                                config,
                                records_by_mod,
                                known_modules,
                                subpackages,
                                nested_owners,
                                adapter_packages,
                                package_parent,
                            )
                        ):
                            findings.append(
                                f"[R4-PRIVATE-ATTR] {rec.rel_path}:{node.lineno}: "
                                f"cross-module private attribute access {name}.{attr} (on imported {sym_imports[name]}). "
                                f"Fix: remove the private classmember dependency and construct/handle it via public APIs or inside the caller."
                            )
                    elif name in param_sources:
                        findings.append(
                            f"[R4-PRIVATE-ATTR] {rec.rel_path}:{node.lineno}: "
                            f"cross-module private attribute access {name}.{attr} (on annotated {param_sources[name]}). "
                            f"Fix: use public attributes of the model or recompute from its public fields."
                        )

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                _visit(dec, param_sources)
            for default in node.args.defaults:
                _visit(default, param_sources)
            for kw_default in node.args.kw_defaults:
                if kw_default is not None:
                    _visit(kw_default, param_sources)
            if node.returns is not None:
                _visit(node.returns, param_sources)

            next_params = dict(param_sources)
            all_args = [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                *([node.args.vararg] if node.args.vararg is not None else []),
                *([node.args.kwarg] if node.args.kwarg is not None else []),
            ]
            for param in all_args:
                if param.annotation is not None:
                    _visit(param.annotation, param_sources)
                src = _annotation_sym_source(param.annotation)
                if src is not None:
                    next_params[param.arg] = src
                else:
                    next_params.pop(param.arg, None)

            for stmt in node.body:
                _visit(stmt, next_params)
            return

        for child in ast.iter_child_nodes(node):
            _visit(child, param_sources)

    _visit(rec.tree, {})
    return findings


def _find_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Find deterministic elementary cycles in a directed module graph."""
    cycles: dict[tuple[str, ...], list[str]] = {}
    nodes = sorted(graph)
    index_of = {node: idx for idx, node in enumerate(nodes)}

    for start in nodes:
        start_idx = index_of[start]
        path = [start]
        visited = {start}

        def dfs(curr: str) -> None:
            for nxt in sorted(graph.get(curr, ())):
                nxt_idx = index_of.get(nxt)
                if nxt_idx is None or nxt_idx < start_idx:
                    continue
                if nxt == start:
                    key = tuple(path)
                    if key not in cycles:
                        cycles[key] = [*path, start]
                elif nxt not in visited:
                    visited.add(nxt)
                    path.append(nxt)
                    dfs(nxt)
                    path.pop()
                    visited.remove(nxt)

        dfs(start)

    return [cycles[k] for k in sorted(cycles)]


def check_paths(
    targets: list[Path],
    *,
    config_path: Path | None = None,
    config: ArchitectureConfig | None = None,
) -> list[str]:
    """Run all architecture checks over the given files or directories."""
    py_files = _collect_py_files(targets)
    if not py_files:
        return []

    if config is None:
        resolved_cfg_path = (
            config_path if config_path is not None else _discover_config_path(targets)
        )
        config = load_config(resolved_cfg_path)

    pkg_root = config.package_root
    pkg_prefix = f"{pkg_root}."
    package_parent = _find_package_parent(py_files, pkg_root)
    subpackages, nested_owners, adapter_packages = _discover_layout(
        package_parent, config
    )
    consumer_packages = _discover_consumer_packages(package_parent, config)
    shared_root = _shared_internal_root(config)
    shared_roots = frozenset({shared_root})

    records: list[ModuleRecord] = []
    records_by_mod: dict[str, ModuleRecord] = {}

    for path in py_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        module, is_pkg = _module_name_for(path, package_parent)
        rel_path = path.relative_to(package_parent).as_posix()
        imports = _extract_imports(tree, module, is_pkg)
        all_names = _extract_all(tree)
        defined_names = _module_defined_names(tree)
        rec = ModuleRecord(
            path=path,
            rel_path=rel_path,
            module=module,
            is_package=is_pkg,
            tree=tree,
            imports=imports,
            all_names=all_names,
            defined_names=defined_names,
        )
        records.append(rec)
        records_by_mod[module] = rec

    known_modules = set(records_by_mod)
    findings: list[str] = []
    runtime_graph: dict[str, set[str]] = defaultdict(set)
    cached_exports: dict[str, frozenset[str] | None] = {}

    def public_exports(sibling_pkg: str) -> frozenset[str] | None:
        if sibling_pkg in cached_exports:
            return cached_exports[sibling_pkg]
        rec = records_by_mod.get(sibling_pkg)
        if rec is not None:
            res = frozenset(rec.all_names) if rec.all_names is not None else None
            cached_exports[sibling_pkg] = res
            return res
        init_path = package_parent.joinpath(*sibling_pkg.split(".")) / "__init__.py"
        if init_path.is_file():
            tree = ast.parse(
                init_path.read_text(encoding="utf-8"), filename=str(init_path)
            )
            extracted = _extract_all(tree)
            res = frozenset(extracted) if extracted is not None else None
            cached_exports[sibling_pkg] = res
            return res
        cached_exports[sibling_pkg] = None
        return None

    for rec in records:
        module = rec.module
        owner_top = _top_subpackage(module, pkg_root, subpackages)
        imp_layer = _layer(
            module,
            rec.is_package,
            config,
            records_by_mod,
            known_modules,
            package_parent,
            subpackages,
            nested_owners,
            adapter_packages,
        )
        imp_scope = _subpackage_scope(
            module, config, subpackages, nested_owners, adapter_packages
        )
        if _is_in_roots(module, consumer_packages):
            for root in sorted(consumer_packages, key=len, reverse=True):
                if module == root or module.startswith(root + "."):
                    imp_scope = root
                    break

        # [NAMING] 1: name collisions from check_name_collisions.
        for item in check_name_collisions.check_file(rec.path):
            findings.append(
                f"[NAMING] {item}. "
                f"Fix: rename the colliding private/local identifier or import alias so names differ beyond a leading underscore."
            )

        # [NAMING] 2: prohibited generic helper filename.
        if rec.path.stem in PROHIBITED_HELPER_STEMS:
            findings.append(
                f"[NAMING] {rec.rel_path}: prohibited generic helper module name {rec.path.name!r}. "
                f"Fix: rename to a domain-specific module name, or split responsibilities into focused modules."
            )

        # [LOGGING]
        findings.extend(_check_logging(rec, config))

        # [R4-PRIVATE-ATTR]
        findings.extend(
            _check_private_attrs(
                rec,
                config,
                known_modules,
                package_parent,
                records_by_mod,
                subpackages,
                nested_owners,
                adapter_packages,
            )
        )

        # [R3-PASSTHROUGH]: subpackage _internal __init__.py re-exporting shared helper roots.
        if (
            rec.is_package
            and module.endswith("._internal")
            and not _is_in_roots(module, shared_roots)
        ):
            for imp in rec.imports:
                if imp.in_type_checking:
                    continue
                matched_shared: str | None = None
                if _is_in_roots(imp.target, shared_roots):
                    matched_shared = imp.target
                elif not imp.is_import_stmt:
                    for orig_name, _ in imp.names:
                        if orig_name == "*":
                            continue
                        cand = f"{imp.target}.{orig_name}" if imp.target else orig_name
                        if _is_in_roots(cand, shared_roots):
                            matched_shared = cand
                            break
                if matched_shared is not None:
                    findings.append(
                        f"[R3-PASSTHROUGH] {rec.rel_path}:{imp.lineno}: "
                        f"{module} re-exports from shared helper package {matched_shared}. "
                        f"Fix: import directly from {matched_shared} in consumers and keep {module} focused on its own subpackage helpers."
                    )

        # [ALL] 1 & 2: module __all__ presence and validity.
        if _is_internal_module(module, config) and rec.all_names is None:
            findings.append(
                f"[ALL] {rec.rel_path}: _internal module is missing __all__. "
                f"Fix: declare `__all__ = [...]` listing exported helpers, or move the module out of _internal if it is not a helper package."
            )
        if rec.all_names is not None:
            local_names = (
                _local_defined_names(rec.tree) if not rec.is_package else set()
            )
            imported_bynat_names = (
                _bynat_imported_names(rec.tree, pkg_root)
                if not rec.is_package
                else set()
            )
            for exported in rec.all_names:
                if exported.startswith("_"):
                    findings.append(
                        f"[ALL] {rec.rel_path}: __all__ must not contain underscore name {exported!r}. "
                        f"Fix: remove {exported!r} from __all__, or rename it to a public symbol if intended for export."
                    )
                if exported not in rec.defined_names:
                    findings.append(
                        f"[ALL] {rec.rel_path}: __all__ entry {exported!r} is undefined at module level. "
                        f"Fix: define or import {exported!r} at module level, or remove it from __all__."
                    )
                if (
                    not rec.is_package
                    and exported in imported_bynat_names
                    and exported not in local_names
                ):
                    findings.append(
                        f"[ALL-REEXPORT] {rec.rel_path}: non-__init__ module re-exports imported symbol {exported!r} in __all__. "
                        f"Fix: remove {exported!r} from __all__ and have consumers import it from its owning module (only __init__.py files re-export)."
                    )

        # Import-based rules.
        for imp in rec.imports:
            # [R4-LAZY]: function-level package import outside TYPE_CHECKING.
            if imp.in_function and not imp.in_type_checking:
                lazy_targets = (
                    [a for a, _ in imp.raw_aliases]
                    if imp.is_import_stmt
                    else [imp.target]
                )
                for lt in lazy_targets:
                    if lt == pkg_root or lt.startswith(pkg_prefix):
                        findings.append(
                            f"[R4-LAZY] {rec.rel_path}:{imp.lineno}: "
                            f"function-level import of {lt}. "
                            f"Fix: move the import to module top level (or under `if TYPE_CHECKING:` for typing-only references), or extract shared code to a lower layer to break cycles."
                        )

            # [ALL] 3: cross-module intra-package `from mod import sym` (outside TYPE_CHECKING)
            # requires __all__ on target module and sym in __all__.
            if (
                not imp.is_import_stmt
                and not imp.in_type_checking
                and (imp.target == pkg_root or imp.target.startswith(pkg_prefix))
                and imp.target != module
            ):
                tgt_rec = records_by_mod.get(imp.target)
                if tgt_rec is not None:
                    for orig_name, _ in imp.names:
                        if orig_name == "*":
                            continue
                        sub_mod = f"{imp.target}.{orig_name}"
                        if _is_known_module(sub_mod, known_modules, package_parent):
                            continue
                        if tgt_rec.all_names is None:
                            findings.append(
                                f"[ALL] {rec.rel_path}:{imp.lineno}: "
                                f"imported module {imp.target} has no __all__. "
                                f"Fix: declare `__all__` in {imp.target} including {orig_name!r}, or import it from its canonical owning module."
                            )
                        elif orig_name not in tgt_rec.all_names:
                            findings.append(
                                f"[ALL] {rec.rel_path}:{imp.lineno}: "
                                f"{orig_name!r} imported from {imp.target} is missing from {imp.target}.__all__. "
                                f"Fix: add {orig_name!r} to {imp.target}.__all__ (if part of its module contract), or import it from its canonical owning module."
                            )

            if imp.in_type_checking:
                continue

            # Collect runtime graph edges for [R4-CYCLE].
            if imp.target == pkg_root or imp.target.startswith(pkg_prefix):
                if imp.is_import_stmt:
                    if imp.target in known_modules and imp.target != module:
                        runtime_graph[module].add(imp.target)
                else:
                    add_target_pkg = False
                    for orig_name, _ in imp.names:
                        if orig_name == "*":
                            add_target_pkg = True
                        else:
                            candidate = f"{imp.target}.{orig_name}"
                            if candidate in known_modules:
                                if candidate != module:
                                    runtime_graph[module].add(candidate)
                            else:
                                add_target_pkg = True
                    if (
                        add_target_pkg
                        and imp.target in known_modules
                        and imp.target != module
                    ):
                        runtime_graph[module].add(imp.target)

            # [R2-MCP]: external-consumer boundary for bynat._mcp.
            in_consumer = _is_in_roots(module, consumer_packages)
            if in_consumer:
                # 1. Server module must not import pandas; operation modules must not import mcp/pydantic.
                mcp_root = f"{pkg_root}._mcp"
                is_server = module == f"{mcp_root}.server"
                if is_server and (
                    imp.target == "pandas" or imp.target.startswith("pandas.")
                ):
                    findings.append(
                        f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                        f"{module} must not import pandas ({imp.target}). "
                        f"Fix: move DataFrame logic into an operation module or _internal helper."
                    )
                if not is_server and not rec.is_package and (
                    imp.target == "mcp"
                    or imp.target.startswith("mcp.")
                    or imp.target == "pydantic"
                    or imp.target.startswith("pydantic.")
                ):
                    findings.append(
                        f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                        f"{module} must not import {imp.target}. "
                        f"Fix: keep MCP SDK and Pydantic imports confined to {mcp_root}.server."
                    )
            elif _is_in_roots(imp.target, consumer_packages):
                # 2. Domain packages, _internal, and adapters must never import bynat._mcp.
                if (
                    _top_subpackage(module, pkg_root, subpackages) is not None
                    or _is_in_roots(module, shared_roots)
                    or _is_in_roots(module, adapter_packages)
                ):
                    findings.append(
                        f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                        f"{module} must not import external-consumer package {imp.target}. "
                        f"Fix: keep {pkg_root}._mcp strictly downstream of public package exports."
                    )

            # Only package-internal imports govern Rules 1-4 below.
            if not (imp.target == pkg_root or imp.target.startswith(pkg_prefix)):
                continue

            orig_names = [orig for orig, _ in imp.names]

            if in_consumer:
                # 3. Consumer packages must not import shared _internal or adapter packages.
                if _is_in_roots(imp.target, shared_roots) or _is_in_roots(
                    imp.target, adapter_packages
                ):
                    findings.append(
                        f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                        f"{module} must not import {imp.target}. "
                        f"Fix: consume public package exports from domain __init__.py __all__ instead."
                    )
                # 4. Consumer packages may import domain subpackages ONLY via __init__.py __all__.
                tgt_top = _top_subpackage(imp.target, pkg_root, subpackages)
                if tgt_top is not None:
                    domain_pkg = f"{pkg_root}.{tgt_top}"
                    if imp.target == domain_pkg:
                        exports = public_exports(domain_pkg)
                        if exports is None:
                            findings.append(
                                f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                                f"{module} imports from {domain_pkg}, which has no __all__ in __init__.py. "
                                f"Fix: declare __all__ in {domain_pkg}.__init__."
                            )
                        elif (
                            imp.is_import_stmt
                            or not orig_names
                            or "*" in orig_names
                            or not set(orig_names) <= exports
                        ):
                            findings.append(
                                f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                                f"{module} imports non-exported or bare {imp.target} ({orig_names}). "
                                f"Fix: import only __all__-exported symbols from {domain_pkg}."
                            )
                    else:
                        findings.append(
                            f"[R2-MCP] {rec.rel_path}:{imp.lineno}: "
                            f"{module} bypasses {domain_pkg}.__init__ via {imp.target}. "
                            f"Fix: import the public symbol from {domain_pkg} (__init__.py)."
                        )

            # [R1]: Sibling subpackages import only via sibling __init__.py __all__.
            if owner_top is not None:
                tgt_top = _top_subpackage(imp.target, pkg_root, subpackages)
                if tgt_top is not None and tgt_top != owner_top:
                    sibling_pkg = f"{pkg_root}.{tgt_top}"
                    if imp.target == sibling_pkg:
                        exports = public_exports(sibling_pkg)
                        if exports is None:
                            findings.append(
                                f"[R1] {rec.rel_path}:{imp.lineno}: "
                                f"{module} imports from sibling {sibling_pkg}, which has no __all__ in __init__.py. "
                                f"Fix: declare __all__ in {sibling_pkg}.__init__, or relocate shared logic to {pkg_root}._internal."
                            )
                        elif (
                            imp.is_import_stmt
                            or not orig_names
                            or "*" in orig_names
                            or not set(orig_names) <= exports
                        ):
                            findings.append(
                                f"[R1] {rec.rel_path}:{imp.lineno}: "
                                f"{module} imports non-exported or bare sibling {imp.target} ({orig_names}). "
                                f"Fix: import an __all__-exported symbol from {sibling_pkg}, or relocate shared logic to {pkg_root}._internal."
                            )
                    else:
                        findings.append(
                            f"[R1] {rec.rel_path}:{imp.lineno}: "
                            f"{module} bypasses {sibling_pkg}.__init__ via {imp.target}. "
                            f"Fix: import the public symbol from {sibling_pkg} (__init__.py), or relocate shared helpers to {pkg_root}._internal."
                        )

            # [R2]: adapter packages must not import public subpackage APIs outside TYPE_CHECKING.
            if (
                _is_in_roots(module, adapter_packages)
                and _top_subpackage(imp.target, pkg_root, subpackages) is not None
            ):
                parts = imp.target.split(".")
                has_underscore_subpath = any(p.startswith("_") for p in parts[2:])
                if imp.is_import_stmt:
                    if not has_underscore_subpath:
                        findings.append(
                            f"[R2] {rec.rel_path}:{imp.lineno}: "
                            f"{module} imports public subpackage module {imp.target}. "
                            f"Fix: import the private core/internal implementation (or guard typing-only imports under `if TYPE_CHECKING:`)."
                        )
                elif not has_underscore_subpath:
                    for name in orig_names:
                        sub_mod = f"{imp.target}.{name}"
                        if not (
                            name.startswith("_")
                            and _is_known_module(sub_mod, known_modules, package_parent)
                        ):
                            findings.append(
                                f"[R2] {rec.rel_path}:{imp.lineno}: "
                                f"{module} imports public subpackage API {imp.target}.{name}. "
                                f"Fix: delegate to a private core/internal module (or guard typing-only imports under `if TYPE_CHECKING:`)."
                            )

            # [R3]: _internal ownership and shared root isolation.
            if _is_in_roots(module, shared_roots):
                if _top_subpackage(
                    imp.target, pkg_root, subpackages
                ) is not None or _is_in_roots(imp.target, adapter_packages):
                    findings.append(
                        f"[R3] {rec.rel_path}:{imp.lineno}: "
                        f"shared internal module {module} must not import {imp.target}. "
                        f"Fix: invert the dependency by passing values/callbacks from the caller, or move the module into the owning subpackage."
                    )

            candidate_paths = [imp.target]
            if not imp.is_import_stmt:
                candidate_paths.extend(
                    f"{imp.target}.{name}" for name in orig_names if name != "*"
                )
            for cand in candidate_paths:
                int_owner = _internal_owner(cand)
                if int_owner is not None and int_owner != pkg_root:
                    if not (module == int_owner or module.startswith(int_owner + ".")):
                        findings.append(
                            f"[R3] {rec.rel_path}:{imp.lineno}: "
                            f"{module} imports {cand} owned by {int_owner}. "
                            f"Fix: promote the shared helper to {pkg_root}._internal, or import through {int_owner}'s public __init__ API."
                        )

            # [R4-PRIVATE-SYM]: importing _-prefixed symbol or aliasing imported symbol to _*.
            if imp.is_import_stmt:
                for raw_name, asname in imp.raw_aliases:
                    if asname is not None and asname.startswith("_"):
                        is_under_mod = raw_name.rsplit(".", 1)[-1].startswith(
                            "_"
                        ) and _is_known_module(raw_name, known_modules, package_parent)
                        if not is_under_mod:
                            findings.append(
                                f"[R4-PRIVATE-SYM] {rec.rel_path}:{imp.lineno}: "
                                f"aliasing {raw_name} as {asname!r}. "
                                f"Fix: drop the leading-underscore alias, or import the module under its public name."
                            )
            else:
                for orig_name, asname in imp.names:
                    if orig_name == "*":
                        continue
                    sub_mod = f"{imp.target}.{orig_name}"
                    is_under_mod = orig_name.startswith("_") and _is_known_module(
                        sub_mod, known_modules, package_parent
                    )
                    if orig_name.startswith("_") and not is_under_mod:
                        findings.append(
                            f"[R4-PRIVATE-SYM] {rec.rel_path}:{imp.lineno}: "
                            f"importing private symbol {orig_name!r} from {imp.target}. "
                            f"Fix: promote {orig_name!r} to a public symbol in {imp.target}.__all__, or use an existing exported alternative."
                        )
                    elif (
                        asname is not None
                        and asname.startswith("_")
                        and not is_under_mod
                    ):
                        findings.append(
                            f"[R4-PRIVATE-SYM] {rec.rel_path}:{imp.lineno}: "
                            f"aliasing imported symbol {orig_name!r} from {imp.target} as {asname!r}. "
                            f"Fix: keep the exported symbol name (or a non-underscore alias), or define a local wrapper."
                        )

            # [R4-LAYER] & [R4-LATERAL]: intra-package and leaf rules (skip __init__.py).
            if not rec.is_package:
                resolved_targets: list[str] = []
                if imp.is_import_stmt or not orig_names:
                    resolved_targets.append(imp.target)
                else:
                    for orig_name in orig_names:
                        if orig_name != "*":
                            sub_mod = f"{imp.target}.{orig_name}"
                            if _is_known_module(sub_mod, known_modules, package_parent):
                                resolved_targets.append(sub_mod)
                                continue
                        if imp.target not in resolved_targets:
                            resolved_targets.append(imp.target)

                for tgt in resolved_targets:
                    is_tgt_pkg = _is_known_package(tgt, records_by_mod, package_parent)
                    tgt_layer = _layer(
                        tgt,
                        is_tgt_pkg,
                        config,
                        records_by_mod,
                        known_modules,
                        package_parent,
                        subpackages,
                        nested_owners,
                        adapter_packages,
                    )

                    if imp_layer == "leaf":
                        pkg_prefix_local = module.rsplit(".", 1)[0]
                        if tgt == pkg_prefix_local or tgt.startswith(
                            pkg_prefix_local + "."
                        ):
                            findings.append(
                                f"[R4-LAYER] {rec.rel_path}:{imp.lineno}: "
                                f"leaf module {module} must not import from own package ({tgt}). "
                                f"Fix: guard typing-only references under `if TYPE_CHECKING:` or relocate shared code to a higher layer."
                            )
                        continue

                    if imp_layer == "internal" and tgt_layer in {
                        "model",
                        "core",
                        "public",
                    }:
                        findings.append(
                            f"[R4-LAYER] {rec.rel_path}:{imp.lineno}: "
                            f"_internal module {module} must not import {tgt_layer} module {tgt}. "
                            f"Fix: relocate code to the appropriate layer (leaf/_internal), or move the module out of _internal."
                        )
                        continue

                    tgt_scope = _subpackage_scope(
                        tgt, config, subpackages, nested_owners, adapter_packages
                    )
                    if _is_in_roots(tgt, consumer_packages):
                        for root in sorted(consumer_packages, key=len, reverse=True):
                            if tgt == root or tgt.startswith(root + "."):
                                tgt_scope = root
                                break
                    if imp_scope == tgt_scope and imp_scope != pkg_root:
                        if tgt_layer != "package_init":
                            if imp_layer == "internal" and tgt_layer == "internal":
                                continue
                            imp_rank = LAYER_RANK[imp_layer]
                            tgt_rank = LAYER_RANK[tgt_layer]
                            if imp_rank < tgt_rank:
                                if (
                                    imp_layer == "model"
                                    and tgt_layer == "core"
                                    and _is_pure_delegation_core(
                                        tgt,
                                        records_by_mod,
                                        known_modules,
                                        package_parent,
                                        config,
                                    )
                                ):
                                    continue
                                findings.append(
                                    f"[R4-LATERAL] {rec.rel_path}:{imp.lineno}: "
                                    f"lateral/upward import {module} ({imp_layer}) -> {tgt} ({tgt_layer}). "
                                    f"Fix: relocate code to the appropriate layer (e.g., _internal or public facade)."
                                )
                    elif nested_owners.get(imp_scope) == tgt_scope:
                        if tgt_layer not in {"internal", "leaf", "package_init"}:
                            findings.append(
                                f"[R4-LATERAL] {rec.rel_path}:{imp.lineno}: "
                                f"nested module {module} must not import parent {tgt_layer} module {tgt}. "
                                f"Fix: relocate shared logic to a lower layer (_internal/leaf)."
                            )

    # [NAMING] 3: _<name>.py mirroring <name>.py in the same directory.
    dirs = sorted({rec.path.parent for rec in records})
    for directory in dirs:
        public_stems = {
            p.stem
            for p in directory.glob("*.py")
            if not p.stem.startswith("_") and p.stem != "__init__"
        }
        for p in sorted(directory.glob("_*.py")):
            if p.stem != "__init__" and p.stem[1:] in public_stems:
                rel = p.relative_to(package_parent).as_posix()
                findings.append(
                    f"[NAMING] {rel}: private module mirrors {p.stem[1:]}.py. "
                    f"Fix: rename {p.name} to a distinct non-mirroring name, or move private helpers into _internal/."
                )

    # [NAMING] 4: duplicate helper filenames across distinct _internal/ packages.
    internal_files: dict[str, list[str]] = defaultdict(list)
    for rec in records:
        if rec.path.parent.name == "_internal" and rec.path.name != "__init__.py":
            internal_files[rec.path.name].append(rec.rel_path)
    for fname, locs in sorted(internal_files.items()):
        if len(locs) > 1:
            findings.append(
                f"[NAMING] duplicate _internal helper filename {fname!r} across: {', '.join(sorted(locs))}. "
                f"Fix: give each _internal helper a domain-specific filename, or consolidate shared code into {pkg_root}._internal."
            )

    # [R3-MISPLACED]: subpackage _internal helper used solely inside a single nested subpackage.
    internal_reexports: dict[tuple[str, str], str] = {}
    reexports_by_pkg: dict[str, set[str]] = defaultdict(set)
    for rec in records:
        if rec.is_package and rec.module.endswith("._internal"):
            for imp in rec.imports:
                if imp.is_import_stmt:
                    continue
                if imp.target == rec.module:
                    for orig_name, asname in imp.names:
                        if orig_name == "*":
                            continue
                        sub_mod = f"{rec.module}.{orig_name}"
                        if _is_known_module(sub_mod, known_modules, package_parent):
                            internal_reexports[(rec.module, asname or orig_name)] = (
                                sub_mod
                            )
                            reexports_by_pkg[rec.module].add(sub_mod)
                elif imp.target.startswith(rec.module + "."):
                    for orig_name, asname in imp.names:
                        if orig_name == "*":
                            continue
                        sub_mod = f"{imp.target}.{orig_name}"
                        defining_mod = (
                            sub_mod
                            if _is_known_module(sub_mod, known_modules, package_parent)
                            else imp.target
                        )
                        internal_reexports[(rec.module, asname or orig_name)] = (
                            defining_mod
                        )
                        reexports_by_pkg[rec.module].add(defining_mod)

    helper_consumers: dict[str, set[str]] = defaultdict(set)
    for rec in records:
        for imp in rec.imports:
            if not (imp.target == pkg_root or imp.target.startswith(pkg_prefix)):
                continue
            if imp.is_import_stmt:
                for raw_name, _ in imp.raw_aliases:
                    if _internal_owner(raw_name) is not None:
                        helper_consumers[raw_name].add(rec.module)
            else:
                if _internal_owner(imp.target) is not None:
                    tgt_rec = records_by_mod.get(imp.target)
                    if tgt_rec is not None and not tgt_rec.is_package:
                        helper_consumers[imp.target].add(rec.module)
                for orig_name, _ in imp.names:
                    if orig_name == "*":
                        for sub_mod in reexports_by_pkg.get(imp.target, ()):
                            helper_consumers[sub_mod].add(rec.module)
                        continue
                    cand = f"{imp.target}.{orig_name}"
                    if _internal_owner(cand) is not None and _is_known_module(
                        cand, known_modules, package_parent
                    ):
                        helper_consumers[cand].add(rec.module)
                    mapped = internal_reexports.get((imp.target, orig_name))
                    if mapped is not None:
                        helper_consumers[mapped].add(rec.module)

    for helper_rec in records:
        if helper_rec.is_package:
            continue
        helper_owner = _internal_owner(helper_rec.module)
        if helper_owner is None:
            continue
        if helper_owner == pkg_root:
            shared_root = f"{pkg_root}._internal"
            visited: set[str] = {helper_rec.module}
            queue: deque[str] = deque([helper_rec.module])
            external_consumers: set[str] = set()
            while queue:
                curr = queue.popleft()
                for c in helper_consumers.get(curr, ()):
                    if (
                        _internal_owner(c) == pkg_root
                        or c == shared_root
                        or c.startswith(shared_root + ".")
                        or _is_in_roots(c, shared_roots)
                    ):
                        if c not in visited:
                            visited.add(c)
                            queue.append(c)
                    else:
                        external_consumers.add(c)
            if external_consumers:
                top_level_scopes: set[str] = set()
                for c in external_consumers:
                    acc_match = next(
                        (
                            acc
                            for acc in sorted(
                                adapter_packages, key=len, reverse=True
                            )
                            if c == acc or c.startswith(acc + ".")
                        ),
                        None,
                    )
                    if acc_match is not None:
                        top_level_scopes.add(acc_match)
                    else:
                        scope = _subpackage_scope(
                            c, config, subpackages, nested_owners, adapter_packages
                        )
                        while scope in nested_owners:
                            scope = nested_owners[scope]
                        top_level_scopes.add(scope)
                if len(top_level_scopes) == 1:
                    only_scope = next(iter(top_level_scopes))
                    if only_scope != pkg_root:
                        findings.append(
                            f"[R3-MISPLACED] {helper_rec.rel_path}:1: "
                            f"helper {helper_rec.module} is at shared root {pkg_root}._internal "
                            f"but only used inside {only_scope}. "
                            f"Fix: move this helper to {only_scope}._internal and update its imports."
                        )
            continue
        internal_pkg = f"{helper_owner}._internal"
        consumers = {
            c
            for c in helper_consumers.get(helper_rec.module, set())
            if c != internal_pkg and not c.startswith(internal_pkg + ".")
        }
        if not consumers:
            continue
        owner_nested = {
            nested
            for nested, owner in nested_owners.items()
            if owner == helper_owner or owner.startswith(helper_owner + ".")
        }
        if not owner_nested:
            continue
        consumer_scopes = {
            _subpackage_scope(c, config, subpackages, nested_owners, adapter_packages)
            for c in consumers
        }
        if len(consumer_scopes) == 1:
            target_nested = next(iter(consumer_scopes))
            if target_nested in owner_nested:
                findings.append(
                    f"[R3-MISPLACED] {helper_rec.rel_path}:1: "
                    f"helper {helper_rec.module} is owned by {helper_owner} "
                    f"but only used inside nested subpackage {target_nested}. "
                    f"Fix: move this helper to {target_nested}._internal and update its imports."
                )

    # [R4-CYCLE]: runtime import cycles.
    for cycle in _find_cycles(runtime_graph):
        findings.append(
            f"[R4-CYCLE] runtime import cycle: {' -> '.join(cycle)}. "
            f"Fix: break the cycle by extracting shared code to a lower layer (_types/_internal), or guard typing-only imports under `if TYPE_CHECKING:`."
        )

    return sorted(set(findings))


_DEFAULT_TEST_PYPROJECT = textwrap.dedent("""\
    [tool.bynat_architecture]
    package_root = "bynat"
""")


def _write_tree(
    base: Path,
    files: dict[str, str],
    pyproject_toml: str | None = _DEFAULT_TEST_PYPROJECT,
) -> Path:
    if pyproject_toml is not None and "pyproject.toml" not in files:
        toml_dest = base / "pyproject.toml"
        toml_dest.parent.mkdir(parents=True, exist_ok=True)
        toml_dest.write_text(pyproject_toml, encoding="utf-8")
    for rel, content in files.items():
        dest = base / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")
    return base / "bynat"


def _base_clean_tree() -> dict[str, str]:
    return {
        "bynat/__init__.py": """
            import logging
            from . import _accessors as _accessor_registration
            from . import analytics, caching
            __all__ = ["analytics", "caching"]
            logging.getLogger("bynat").addHandler(logging.NullHandler())
        """,
        "bynat/_internal/__init__.py": """
            from .keys import make_key
            __all__ = ["make_key"]
        """,
        "bynat/_internal/keys.py": """
            __all__ = ["make_key"]
            def make_key(x):
                return str(x)
        """,
        "bynat/_internal/types.py": """
            __all__ = ["KeyT"]
            KeyT = str
        """,
        "bynat/_accessors/__init__.py": """
            from .dataframe import BynatAccessor
            __all__ = ["BynatAccessor"]
        """,
        "bynat/_accessors/dataframe.py": """
            from typing import TYPE_CHECKING
            from bynat.analytics._insights import compute_metric
            from ._binding import wrap_fn
            if TYPE_CHECKING:
                from bynat.analytics import Analyzer
            __all__ = ["BynatAccessor"]
            class BynatAccessor:
                pass
        """,
        "bynat/_accessors/_binding.py": """
            __all__ = ["wrap_fn"]
            def wrap_fn(fn):
                return fn
        """,
        "bynat/analytics/__init__.py": """
            from .analyzer import Analyzer
            __all__ = ["Analyzer"]
        """,
        "bynat/analytics/analyzer.py": """
            from ._insights import compute_metric
            __all__ = ["Analyzer"]
            class Analyzer:
                pass
        """,
        "bynat/analytics/_insights.py": """
            import logging
            from ._internal import helper_op
            __all__ = ["compute_metric"]
            logger = logging.getLogger(__name__)
            def compute_metric(x):
                logger.info("computing")
                return helper_op(x)
        """,
        "bynat/analytics/_internal/__init__.py": """
            from .ops import helper_op
            __all__ = ["helper_op"]
        """,
        "bynat/analytics/_internal/ops.py": """
            __all__ = ["helper_op"]
            def helper_op(x):
                return x
        """,
        "bynat/caching/__init__.py": """
            from .manager import CacheManager
            __all__ = ["CacheManager"]
        """,
        "bynat/caching/manager.py": """
            from . import _registry as _cache_registry
            __all__ = ["CacheManager"]
            class CacheManager:
                pass
        """,
        "bynat/caching/_registry.py": """
            __all__ = ["resolve"]
            def resolve():
                return None
        """,
        "bynat/caching/_internal/__init__.py": """
            from .sqlite_guard import sqlite3
            __all__ = ["sqlite3"]
        """,
        "bynat/caching/_internal/sqlite_guard.py": """
            __all__ = ["sqlite3"]
            try:
                import sqlite3
            except ImportError as exc:
                raise ImportError("missing sqlite3") from exc
        """,
        "bynat/validation/__init__.py": """
            from ._types import Schema
            from .validate import validate
            __all__ = ["Schema", "validate"]
        """,
        "bynat/validation/_types.py": """
            from typing import TYPE_CHECKING
            __all__ = ["Schema"]
            if TYPE_CHECKING:
                Schema = dict[str, str]
            else:
                Schema = dict
        """,
        "bynat/validation/validate.py": """
            from ._core import run_check
            __all__ = ["validate"]
            def validate(df):
                return run_check(df)
        """,
        "bynat/validation/_core.py": """
            from ._types import Schema
            __all__ = ["run_check"]
            def run_check(df):
                return True
        """,
        "bynat/validation/_internal/__init__.py": """
            from .details import fmt
            __all__ = ["fmt"]
        """,
        "bynat/validation/_internal/arguments.py": """
            __all__ = ["norm"]
            def norm(x):
                return x
        """,
        "bynat/validation/_internal/details.py": """
            from .arguments import norm
            __all__ = ["fmt"]
            def fmt(x):
                return norm(x)
        """,
    }


def _metrics_subpackage_files() -> dict[str, str]:
    return {
        "bynat/metrics/__init__.py": """
            from .score import score
            __all__ = ["score"]
        """,
        "bynat/metrics/score.py": """
            from ._compute import compute_score
            __all__ = ["score"]
            def score(a, b):
                return compute_score(a, b)
        """,
        "bynat/metrics/_compute.py": """
            from ._internal import formula_ratio
            from ._types import MetricValue
            __all__ = ["compute_score"]
            def compute_score(a: float, b: float) -> MetricValue:
                return formula_ratio(a, b)
        """,
        "bynat/metrics/_types.py": """
            __all__ = ["MetricValue"]
            MetricValue = float
        """,
        "bynat/metrics/_internal/__init__.py": """
            from .formulas import formula_ratio
            __all__ = ["formula_ratio"]
        """,
        "bynat/metrics/_internal/formulas.py": """
            __all__ = ["formula_ratio"]
            def formula_ratio(a: float, b: float) -> float:
                return a / b if b else 0.0
        """,
    }


def run_self_tests() -> int:
    """Run isolated temp fixture tests verifying every rule and config extensibility."""
    clean_tree = _base_clean_tree()

    # 1. Clean baseline passes (0 findings).
    with tempfile.TemporaryDirectory() as tmp:
        root = _write_tree(Path(tmp) / "clean", clean_tree)
        clean_findings = check_paths([root])
        if clean_findings:
            print("SELF-TEST FAILED: clean fixture produced findings:")
            for f in clean_findings:
                print(f"  {f}")
            return 1
    print("SELF-TEST PASS: clean baseline -> 0 finding(s)")

    # 2. All violation rules trigger cleanly with actionable remediation text.
    cases: list[tuple[str, dict[str, str], str]] = [
        (
            "R1 sibling deep import",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/analytics/__init__.py": "__all__ = ['Analyzer']\n",
                "bynat/analytics/analyzer.py": "from bynat.caching._registry import resolve\n__all__ = ['Analyzer']\nclass Analyzer:\n    pass\n",
                "bynat/caching/__init__.py": "__all__ = ['CacheManager']\n",
                "bynat/caching/_registry.py": "__all__ = ['resolve']\ndef resolve():\n    pass\n",
            },
            "[R1]",
        ),
        (
            "R2 accessor imports public API",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/_accessors/__init__.py": "__all__ = []\n",
                "bynat/_accessors/dataframe.py": "from bynat.profiling import profile\n__all__ = []\n",
                "bynat/profiling/__init__.py": "from .profile import profile\n__all__ = ['profile']\n",
                "bynat/profiling/profile.py": "__all__ = ['profile']\ndef profile():\n    pass\n",
            },
            "[R2]",
        ),
        (
            "R3 _internal cross-package & bynat._internal->subpackage",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/_internal/__init__.py": "__all__ = []\n",
                "bynat/_internal/keys.py": "from bynat.analytics import Analyzer\n__all__ = []\n",
                "bynat/analytics/__init__.py": "__all__ = ['Analyzer']\n",
                "bynat/analytics/analyzer.py": "from bynat.caching._internal import paths\n__all__ = ['Analyzer']\nclass Analyzer:\n    pass\n",
                "bynat/caching/__init__.py": "__all__ = []\n",
                "bynat/caching/_internal/__init__.py": "__all__ = []\n",
                "bynat/caching/_internal/paths.py": "__all__ = []\n",
            },
            "[R3]",
        ),
        (
            "R4-LATERAL upward core->public & model->impure core",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/validation/__init__.py": "__all__ = []\n",
                "bynat/validation/validate.py": "__all__ = ['run']\ndef run(x):\n    return x\n",
                "bynat/validation/_evaluators.py": "from .validate import run\n__all__ = ['eval_rule']\ndef eval_rule(x):\n    return run(x)\n",
            },
            "[R4-LATERAL]",
        ),
        (
            "R4-PRIVATE-SYM private symbol & underscore alias",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/_internal/__init__.py": "from .keys import make_key\n__all__ = ['make_key']\n",
                "bynat/_internal/keys.py": "__all__ = ['make_key']\ndef make_key():\n    pass\ndef _priv():\n    pass\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_writers.py": "from bynat._internal import make_key as _mk\nfrom bynat._internal.keys import _priv\n__all__ = []\n",
            },
            "[R4-PRIVATE-SYM]",
        ),
        (
            "R4-LAYER _internal->core and leaf->own pkg",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/validation/__init__.py": "__all__ = []\n",
                "bynat/validation/_types.py": "from .rules import Rule\n__all__ = []\n",
                "bynat/validation/rules.py": "__all__ = ['Rule']\nclass Rule:\n    pass\n",
                "bynat/validation/_core.py": "__all__ = ['run']\ndef run():\n    pass\n",
                "bynat/validation/_internal/__init__.py": "__all__ = []\n",
                "bynat/validation/_internal/bad.py": "from .._core import run\n__all__ = []\n",
            },
            "[R4-LAYER]",
        ),
        (
            "R4-LAZY function-level bynat import",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_columns.py": "__all__ = ['f']\ndef f():\n    from bynat._internal import keys\n    return keys\n",
                "bynat/_internal/__init__.py": "__all__ = []\n",
                "bynat/_internal/keys.py": "__all__ = []\n",
            },
            "[R4-LAZY]",
        ),
        (
            "R4-CYCLE runtime import cycle",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_columns.py": "from ._stats import g\n__all__ = ['f']\ndef f():\n    return g()\n",
                "bynat/cleaning/_stats.py": "from ._columns import f\n__all__ = ['g']\ndef g():\n    return f()\n",
            },
            "[R4-CYCLE]",
        ),
        (
            "NAMING collision & duplicate _internal filename",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/_internal/__init__.py": "__all__ = []\n",
                "bynat/_internal/keys.py": "__all__ = ['x']\nx = 1\n_x = 2\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_internal/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_internal/keys.py": "__all__ = []\n",
            },
            "[NAMING]",
        ),
        (
            "LOGGING unused, missing, hardcoded logger",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_a.py": "import logging\nlogger = logging.getLogger(__name__)\n__all__ = []\n",
                "bynat/cleaning/_b.py": "__all__ = ['f']\ndef f():\n    logger.warning('hi')\n",
                "bynat/cleaning/_c.py": "import logging\nlogger = logging.getLogger('hardcoded')\n__all__ = ['f']\ndef f():\n    logger.info('x')\n",
            },
            "[LOGGING]",
        ),
        (
            "ALL missing, undefined, underscore, omitted",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/_internal/__init__.py": "__all__ = []\n",
                "bynat/_internal/keys.py": "def helper():\n    pass\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_a.py": "from bynat._internal.keys import helper\n__all__ = ['missing', '_priv']\ndef _priv():\n    pass\n",
            },
            "[ALL]",
        ),
        (
            "R4-PRIVATE-ATTR cross-module private attribute/field",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/validation/__init__.py": "__all__ = []\n",
                "bynat/validation/rules.py": "__all__ = ['Matches']\nclass Matches:\n    def __init__(self):\n        self._compiled = None\n    @classmethod\n    def _secret(cls):\n        return None\n",
                "bynat/validation/_evaluators.py": "from .rules import Matches\n__all__ = ['eval_rule']\ndef eval_rule(rule: Matches | None):\n    if rule is None:\n        return Matches._secret()\n    return rule._compiled\n",
            },
            "[R4-PRIVATE-ATTR]",
        ),
        (
            "ALL non-internal cross-module import missing from __all__",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_core.py": "__all__ = ['Exported']\nclass Exported:\n    pass\nclass NonExported:\n    pass\n",
                "bynat/cleaning/api.py": "from ._core import NonExported\n__all__ = ['use']\ndef use():\n    return NonExported()\n",
            },
            "[ALL]",
        ),
        (
            "R3-PASSTHROUGH _internal __init__ re-exporting shared root",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/_internal/__init__.py": "from .keys import make_key\n__all__ = ['make_key']\n",
                "bynat/_internal/keys.py": "__all__ = ['make_key']\ndef make_key(x):\n    return str(x)\n",
                "bynat/analytics/__init__.py": "__all__ = []\n",
                "bynat/analytics/_internal/__init__.py": "from bynat._internal import make_key\n__all__ = ['make_key']\n",
            },
            "[R3-PASSTHROUGH]",
        ),
        (
            "R3-MISPLACED helper used only by nested subpackage",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_internal/__init__.py": "from .nested_only import clean_step\n__all__ = ['clean_step']\n",
                "bynat/cleaning/_internal/nested_only.py": "__all__ = ['clean_step']\ndef clean_step(x):\n    return x\n",
                "bynat/cleaning/enrich/__init__.py": "__all__ = []\n",
                "bynat/cleaning/enrich/_op.py": "from .._internal import clean_step\n__all__ = ['run_op']\ndef run_op(x):\n    return clean_step(x)\n",
            },
            "[R3-MISPLACED]",
        ),
        (
            "R4-RAW-ALLOC consumer calling ImportedClass.__new__",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/validation/__init__.py": "__all__ = []\n",
                "bynat/validation/results.py": "__all__ = ['Violation']\nclass Violation:\n    pass\n",
                "bynat/validation/_evaluators.py": "from .results import Violation\n__all__ = ['build']\ndef build():\n    return Violation.__new__(Violation)\n",
            },
            "[R4-RAW-ALLOC]",
        ),
        (
            "ALL-REEXPORT non-init module re-exports imported bynat symbol",
            {
                "bynat/__init__.py": "__all__ = []\n",
                "bynat/cleaning/__init__.py": "__all__ = []\n",
                "bynat/cleaning/_writers.py": "__all__ = ['write_json']\ndef write_json():\n    pass\n",
                "bynat/cleaning/io.py": "from ._writers import write_json\n__all__ = ['write_json']\n",
            },
            "[ALL-REEXPORT]",
        ),
    ]

    for label, tree, expected_tag in cases:
        with tempfile.TemporaryDirectory() as tmp:
            root = _write_tree(Path(tmp) / "case", tree)
            findings = check_paths([root])
            matching = [f for f in findings if f.startswith(expected_tag)]
            if not matching:
                print(
                    f"SELF-TEST FAILED for {label!r}: expected {expected_tag}, got {findings}"
                )
                return 1
            if not all("Fix:" in f for f in findings):
                print(
                    f"SELF-TEST FAILED for {label!r}: missing actionable 'Fix:' text in {findings}"
                )
                return 1
            print(
                f"SELF-TEST PASS: {label} -> {len(matching)} {expected_tag} finding(s)"
            )

    # 3. Extensible new subpackage (zero edits to check_architecture.py or pyproject.toml).
    with tempfile.TemporaryDirectory() as tmp:
        ext_tree = {**clean_tree, **_metrics_subpackage_files()}
        root = _write_tree(Path(tmp) / "ext_subpkg", ext_tree)
        ext_findings = check_paths([root])
        if ext_findings:
            print("SELF-TEST FAILED: extensible subpackage produced findings:")
            for f in ext_findings:
                print(f"  {f}")
            return 1
    print("SELF-TEST PASS: extensible new subpackage bynat/metrics/ -> 0 finding(s)")

    # 4. General forward-looking intra-package layering & structural discovery.
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp) / "layering"
        valid_layer_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/metrics/models.py": """
                from ._formatting import format_metric
                __all__ = ["MetricSummary"]
                class MetricSummary:
                    def render(self, value: float) -> str:
                        return format_metric(value)
            """,
            "bynat/metrics/_formatting.py": """
                from typing import TYPE_CHECKING
                from ._types import MetricValue
                if TYPE_CHECKING:
                    from .models import MetricSummary
                __all__ = ["format_metric"]
                def format_metric(value: MetricValue) -> str:
                    return f"{value:.2f}"
            """,
            "bynat/metrics/_eval.py": """
                from ._compute import compute_score
                __all__ = ["evaluate"]
                def evaluate(a: float, b: float) -> float:
                    return compute_score(a, b)
            """,
            "bynat/metrics/report.py": """
                from .score import score
                __all__ = ["render_score"]
                def render_score(a: float, b: float) -> float:
                    return score(a, b)
            """,
        }
        root = _write_tree(base_dir / "valid", valid_layer_tree)
        valid_findings = check_paths([root])
        if valid_findings:
            print(
                f"SELF-TEST FAILED: valid general layering expected 0 findings, got {valid_findings}"
            )
            return 1

        upward_core_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/metrics/_eval.py": """
                from .score import score
                __all__ = ["evaluate"]
                def evaluate(a: float, b: float) -> float:
                    return score(a, b)
            """,
        }
        root_upward = _write_tree(base_dir / "upward_core", upward_core_tree)
        upward_findings = check_paths([root_upward])
        if not any(f.startswith("[R4-LATERAL]") for f in upward_findings):
            print(
                f"SELF-TEST FAILED: core->public expected [R4-LATERAL], got {upward_findings}"
            )
            return 1

        impure_model_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/metrics/models.py": """
                from ._eval import evaluate
                __all__ = ["MetricSummary"]
                class MetricSummary:
                    pass
            """,
            "bynat/metrics/_eval.py": """
                from ._helper import assist
                __all__ = ["evaluate"]
                def evaluate(a: float, b: float) -> float:
                    return assist(a, b)
            """,
            "bynat/metrics/_helper.py": """
                __all__ = ["assist"]
                def assist(a: float, b: float) -> float:
                    return a + b
            """,
            "bynat/metrics/_compute.py": """
                from .models import MetricSummary
                __all__ = ["compute_score"]
                def compute_score(a: float, b: float) -> float:
                    _ = MetricSummary()
                    return a + b
            """,
        }
        root_impure = _write_tree(base_dir / "impure_model", impure_model_tree)
        impure_findings = check_paths([root_impure])
        if not any(f.startswith("[R4-LATERAL]") for f in impure_findings):
            print(
                f"SELF-TEST FAILED: impure model->core expected [R4-LATERAL], got {impure_findings}"
            )
            return 1

        renamed_adapter_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/_adapters/__init__.py": "__all__ = []\n",
            "bynat/_adapters/frame.py": """
                from bynat.metrics.score import score
                __all__ = ["run_score"]
                def run_score(a: float, b: float) -> float:
                    return score(a, b)
            """,
        }
        root_adapter = _write_tree(base_dir / "renamed_adapter", renamed_adapter_tree)
        adapter_findings = check_paths([root_adapter])
        if not any(f.startswith("[R2]") for f in adapter_findings):
            print(
                f"SELF-TEST FAILED: renamed adapter package expected [R2], got {adapter_findings}"
            )
            return 1

        leaf_types_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/metrics/types.py": """
                from ._compute import compute_score
                __all__ = ["MetricAlias"]
                MetricAlias = float
                _ = compute_score
            """,
        }
        root_leaf = _write_tree(base_dir / "leaf_types", leaf_types_tree)
        leaf_findings = check_paths([root_leaf])
        if not any(f.startswith("[R4-LAYER]") for f in leaf_findings):
            print(
                f"SELF-TEST FAILED: types.py leaf importing own package expected [R4-LAYER], got {leaf_findings}"
            )
            return 1
    print("SELF-TEST PASS: general forward-looking layering enforces [R4-LATERAL] without allowlists")

    # 5. New shared top-level helper imported by two subpackages (zero config edits).
    with tempfile.TemporaryDirectory() as tmp:
        shared_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/_internal/formatting.py": """
                __all__ = ["format_metric"]
                def format_metric(val: float) -> str:
                    return f"{val:.2f}"
            """,
            "bynat/analytics/_insights.py": """
                import logging
                from bynat._internal.formatting import format_metric
                from ._internal import helper_op
                __all__ = ["compute_metric"]
                logger = logging.getLogger(__name__)
                def compute_metric(x):
                    logger.info("computing %s", format_metric(float(x)))
                    return helper_op(x)
            """,
            "bynat/metrics/_compute.py": """
                from bynat._internal.formatting import format_metric
                from ._internal import formula_ratio
                from ._types import MetricValue
                __all__ = ["compute_score"]
                def compute_score(a: float, b: float) -> MetricValue:
                    _ = format_metric(a)
                    return formula_ratio(a, b)
            """,
        }
        root = _write_tree(Path(tmp) / "shared_helper", shared_tree)
        shared_findings = check_paths([root])
        if shared_findings:
            print("SELF-TEST FAILED: new shared helper produced findings:")
            for f in shared_findings:
                print(f"  {f}")
            return 1
    print("SELF-TEST PASS: new shared top-level helper -> 0 finding(s)")

    # 6. General private-attribute visibility & ownership rules (no allowed_private_attrs).
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp) / "priv_attr_rules"
        base_priv_tree = {
            **clean_tree,
            **_metrics_subpackage_files(),
            "bynat/metrics/models.py": """
                __all__ = ["MetricResult"]
                class MetricResult:
                    _TABLE = {"ok": 1}
                    def __init__(self, value: float) -> None:
                        self._raw = value
                    @classmethod
                    def _from_trusted(cls, value: float) -> "MetricResult":
                        return cls(value)
                    @classmethod
                    def _secret(cls) -> None:
                        return None
            """,
        }
        valid_priv_tree = {
            **base_priv_tree,
            "bynat/metrics/_compute.py": """
                from ._internal import formula_ratio
                from ._types import MetricValue
                from .models import MetricResult
                __all__ = ["compute_score"]
                def compute_score(a: float, b: float) -> MetricValue:
                    _ = MetricResult._from_trusted(a)
                    return formula_ratio(a, b)
            """,
        }
        root_valid = _write_tree(base_dir / "valid", valid_priv_tree)
        if check_paths([root_valid]):
            print("SELF-TEST FAILED: same-package core classmethod factory produced findings")
            return 1

        invalid_cases = [
            (
                "public caller",
                {
                    **base_priv_tree,
                    "bynat/metrics/score.py": """
                        from ._compute import compute_score
                        from .models import MetricResult
                        __all__ = ["score"]
                        def score(a, b):
                            _ = compute_score(a, b)
                            return MetricResult._from_trusted(a)
                    """,
                },
            ),
            (
                "cross-package core caller",
                {
                    **base_priv_tree,
                    "bynat/analytics/_insights.py": """
                        from bynat.metrics.models import MetricResult
                        from ._internal import helper_op
                        __all__ = ["compute_metric"]
                        def compute_metric(x):
                            _ = MetricResult._from_trusted(float(x))
                            return helper_op(x)
                    """,
                },
            ),
            (
                "non-constructor classmethod",
                {
                    **base_priv_tree,
                    "bynat/metrics/_compute.py": """
                        from ._internal import formula_ratio
                        from .models import MetricResult
                        __all__ = ["compute_score"]
                        def compute_score(a: float, b: float) -> float:
                            MetricResult._secret()
                            return formula_ratio(a, b)
                    """,
                },
            ),
            (
                "private class attribute",
                {
                    **base_priv_tree,
                    "bynat/metrics/_compute.py": """
                        from ._internal import formula_ratio
                        from .models import MetricResult
                        __all__ = ["compute_score"]
                        def compute_score(a: float, b: float) -> float:
                            _ = MetricResult._TABLE
                            return formula_ratio(a, b)
                    """,
                },
            ),
            (
                "private instance attribute",
                {
                    **base_priv_tree,
                    "bynat/metrics/_compute.py": """
                        from ._internal import formula_ratio
                        from .models import MetricResult
                        __all__ = ["compute_score"]
                        def compute_score(res: MetricResult) -> float:
                            return formula_ratio(res._raw, 1.0)
                    """,
                },
            ),
        ]
        for label, tree in invalid_cases:
            root_bad = _write_tree(base_dir / label.replace(" ", "_"), tree)
            bad_findings = check_paths([root_bad])
            if not any(f.startswith("[R4-PRIVATE-ATTR]") for f in bad_findings):
                print(
                    f"SELF-TEST FAILED: {label} expected [R4-PRIVATE-ATTR], got {bad_findings}"
                )
                return 1
    print(
        "SELF-TEST PASS: general private-attribute visibility & ownership rules enforce [R4-PRIVATE-ATTR]"
    )

    # 7. Parent _internal helper shared across parent core and nested subpackage -> 0 finding(s).
    with tempfile.TemporaryDirectory() as tmp:
        nested_shared_tree = {
            **clean_tree,
            "bynat/cleaning/__init__.py": "__all__ = []\n",
            "bynat/cleaning/_internal/__init__.py": """
                from .frames import copy_frame
                __all__ = ["copy_frame"]
            """,
            "bynat/cleaning/_internal/frames.py": """
                __all__ = ["copy_frame"]
                def copy_frame(df):
                    return df
            """,
            "bynat/cleaning/_columns.py": """
                from ._internal.frames import copy_frame
                __all__ = ["clean_cols"]
                def clean_cols(df):
                    return copy_frame(df)
            """,
            "bynat/cleaning/enrich/__init__.py": "__all__ = []\n",
            "bynat/cleaning/enrich/_currency.py": """
                from .._internal.frames import copy_frame
                __all__ = ["enrich_currency"]
                def enrich_currency(df):
                    return copy_frame(df)
            """,
        }
        root = _write_tree(Path(tmp) / "nested_shared", nested_shared_tree)
        nested_findings = check_paths([root])
        if nested_findings:
            print(
                "SELF-TEST FAILED: parent _internal helper shared across parent core and nested subpackage produced findings:"
            )
            for f in nested_findings:
                print(f"  {f}")
            return 1
    print(
        "SELF-TEST PASS: parent _internal helper shared across parent core and nested subpackage -> 0 finding(s)"
    )

    # 8. Shared-root helper used by only 1 subpackage -> [R3-MISPLACED]; expansion to 2nd subpackage -> 0 findings.
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp) / "shared_root_single"
        shared_single_tree = {
            **clean_tree,
            "bynat/_internal/tokens.py": """
                __all__ = ["make_token"]
                def make_token(x):
                    return str(x)
            """,
            "bynat/analytics/_insights.py": """
                import logging
                from bynat._internal.tokens import make_token
                from ._internal import helper_op
                __all__ = ["compute_metric"]
                logger = logging.getLogger(__name__)
                def compute_metric(x):
                    logger.info("computing")
                    return helper_op(make_token(x))
            """,
        }
        root = _write_tree(base_dir, shared_single_tree)
        single_findings = check_paths([root])
        if not (
            len(single_findings) == 1
            and single_findings[0].startswith("[R3-MISPLACED]")
        ):
            print(
                f"SELF-TEST FAILED: shared-root helper with 1 subpackage expected 1 [R3-MISPLACED], got {single_findings}"
            )
            return 1

        (base_dir / "bynat" / "caching" / "_registry.py").write_text(
            textwrap.dedent("""\
                from bynat._internal.tokens import make_token
                __all__ = ["resolve"]
                def resolve():
                    return make_token("ok")
            """),
            encoding="utf-8",
        )
        expanded_findings = check_paths([root])
        if expanded_findings:
            print(
                f"SELF-TEST FAILED: shared-root helper expanded to 2 subpackages expected 0 findings, got {expanded_findings}"
            )
            return 1
    print(
        "SELF-TEST PASS: shared-root helper 1 subpackage -> [R3-MISPLACED], expansion to 2 -> 0 finding(s)"
    )

    # 9. Transitive shared-root propagation: leaf_h -> mid_h -> 2 subpackages (0 findings) vs 1 subpackage ([R3-MISPLACED]).
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp) / "shared_root_transitive"
        transitive_tree = {
            **clean_tree,
            "bynat/_internal/leaf_h.py": """
                __all__ = ["leaf_fn"]
                def leaf_fn(x):
                    return x
            """,
            "bynat/_internal/mid_h.py": """
                from .leaf_h import leaf_fn
                __all__ = ["mid_fn"]
                def mid_fn(x):
                    return leaf_fn(x)
            """,
            "bynat/analytics/_insights.py": """
                import logging
                from bynat._internal.mid_h import mid_fn
                from ._internal import helper_op
                __all__ = ["compute_metric"]
                logger = logging.getLogger(__name__)
                def compute_metric(x):
                    logger.info("computing")
                    return helper_op(mid_fn(x))
            """,
            "bynat/caching/_registry.py": """
                from bynat._internal.mid_h import mid_fn
                __all__ = ["resolve"]
                def resolve():
                    return mid_fn(None)
            """,
        }
        root = _write_tree(base_dir, transitive_tree)
        two_sub_findings = check_paths([root])
        if two_sub_findings:
            print(
                f"SELF-TEST FAILED: transitive shared-root with 2 subpackages expected 0 findings, got {two_sub_findings}"
            )
            return 1

        (base_dir / "bynat" / "caching" / "_registry.py").write_text(
            textwrap.dedent("""\
                __all__ = ["resolve"]
                def resolve():
                    return None
            """),
            encoding="utf-8",
        )
        one_sub_findings = check_paths([root])
        if not (
            any(f.startswith("[R3-MISPLACED]") and "leaf_h" in f for f in one_sub_findings)
            and any(
                f.startswith("[R3-MISPLACED]") and "mid_h" in f
                for f in one_sub_findings
            )
        ):
            print(
                f"SELF-TEST FAILED: transitive shared-root with 1 subpackage expected [R3-MISPLACED] for leaf_h and mid_h, got {one_sub_findings}"
            )
            return 1
    print(
        "SELF-TEST PASS: transitive shared-root propagation (2 subpackages -> 0, 1 subpackage -> [R3-MISPLACED])"
    )

    # 10. Nested sibling subpackages sharing parent _internal -> 0 finding(s).
    with tempfile.TemporaryDirectory() as tmp:
        nested_siblings_tree = {
            **clean_tree,
            "bynat/cleaning/__init__.py": "__all__ = []\n",
            "bynat/cleaning/_internal/__init__.py": """
                from .frames import copy_frame
                __all__ = ["copy_frame"]
            """,
            "bynat/cleaning/_internal/frames.py": """
                __all__ = ["copy_frame"]
                def copy_frame(df):
                    return df
            """,
            "bynat/cleaning/enrich/__init__.py": "__all__ = []\n",
            "bynat/cleaning/enrich/_core.py": """
                from .._internal.frames import copy_frame
                __all__ = ["run_enrich"]
                def run_enrich(df):
                    return copy_frame(df)
            """,
            "bynat/cleaning/repair/__init__.py": "__all__ = []\n",
            "bynat/cleaning/repair/_core.py": """
                from .._internal.frames import copy_frame
                __all__ = ["run_repair"]
                def run_repair(df):
                    return copy_frame(df)
            """,
        }
        root = _write_tree(Path(tmp) / "nested_siblings", nested_siblings_tree)
        sibling_findings = check_paths([root])
        if sibling_findings:
            print(
                f"SELF-TEST FAILED: nested sibling subpackages sharing parent _internal expected 0 findings, got {sibling_findings}"
            )
            return 1
    print(
        "SELF-TEST PASS: nested sibling subpackages sharing parent _internal -> 0 finding(s)"
    )

    # 11. Consumer contraction: parent core + nested subpackage -> 0 findings; nested only -> [R3-MISPLACED].
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp) / "consumer_contraction"
        contraction_tree = {
            **clean_tree,
            "bynat/cleaning/__init__.py": "__all__ = []\n",
            "bynat/cleaning/_internal/__init__.py": """
                from .frames import copy_frame
                __all__ = ["copy_frame"]
            """,
            "bynat/cleaning/_internal/frames.py": """
                __all__ = ["copy_frame"]
                def copy_frame(df):
                    return df
            """,
            "bynat/cleaning/_core.py": """
                from ._internal.frames import copy_frame
                __all__ = ["clean_cols"]
                def clean_cols(df):
                    return copy_frame(df)
            """,
            "bynat/cleaning/enrich/__init__.py": "__all__ = []\n",
            "bynat/cleaning/enrich/_core.py": """
                from .._internal.frames import copy_frame
                __all__ = ["run_enrich"]
                def run_enrich(df):
                    return copy_frame(df)
            """,
        }
        root = _write_tree(base_dir, contraction_tree)
        both_findings = check_paths([root])
        if both_findings:
            print(
                f"SELF-TEST FAILED: consumer contraction baseline expected 0 findings, got {both_findings}"
            )
            return 1

        (base_dir / "bynat" / "cleaning" / "_core.py").write_text(
            textwrap.dedent("""\
                __all__ = ["clean_cols"]
                def clean_cols(df):
                    return df
            """),
            encoding="utf-8",
        )
        contracted_findings = check_paths([root])
        if not (
            len(contracted_findings) == 1
            and contracted_findings[0].startswith("[R3-MISPLACED]")
        ):
            print(
                f"SELF-TEST FAILED: consumer contraction to nested subpackage expected 1 [R3-MISPLACED], got {contracted_findings}"
            )
            return 1
    print(
        "SELF-TEST PASS: consumer contraction (parent+nested -> 0, nested only -> [R3-MISPLACED])"
    )

    # [R2-MCP] positive and negative self-tests.
    with tempfile.TemporaryDirectory() as tmp:
        base_dir = Path(tmp)
        mcp_base = {
            "pyproject.toml": '[tool.bynat_architecture]\npackage_root = "bynat"\n',
            "bynat/__init__.py": "__all__ = []\n",
            "bynat/_internal/__init__.py": "def helper():\n    return 1\n__all__ = ['helper']\n",
            "bynat/_accessors/__init__.py": "class Acc:\n    pass\n__all__ = ['Acc']\n",
            "bynat/cleaning/__init__.py": "from .base import BaseData\n__all__ = ['BaseData']\n",
            "bynat/cleaning/base.py": "class BaseData:\n    pass\n__all__ = ['BaseData']\n",
            "bynat/cleaning/_stats.py": "def fill():\n    return 1\n__all__ = ['fill']\n",
            "bynat/_mcp/__init__.py": "from .server import main\n__all__ = ['main']\n",
            "bynat/_mcp/_types.py": "MAX_ROWS = 500\n__all__ = ['MAX_ROWS']\n",
            "bynat/_mcp/_cleaning.py": (
                "from bynat.cleaning import BaseData\n"
                "from ._types import MAX_ROWS\n"
                "__all__ = ['run']\n"
                "def run():\n"
                "    return BaseData, MAX_ROWS\n"
            ),
            "bynat/_mcp/server.py": (
                "from ._cleaning import run\n"
                "__all__ = ['main']\n"
                "def main():\n"
                "    return run()\n"
            ),
        }
        root = _write_tree(base_dir / "clean", mcp_base)
        clean_mcp = check_paths([root])
        if clean_mcp:
            print(f"SELF-TEST FAILED: R2-MCP clean baseline expected 0, got {clean_mcp}")
            return 1

        bad_cases = [
            (
                "private domain import",
                {
                    **mcp_base,
                    "bynat/_mcp/_cleaning.py": (
                        "from bynat.cleaning._stats import fill\n"
                        "__all__ = ['run']\n"
                        "def run():\n    return fill()\n"
                    ),
                },
            ),
            (
                "relative private domain import",
                {
                    **mcp_base,
                    "bynat/_mcp/_cleaning.py": (
                        "from ..cleaning._stats import fill\n"
                        "__all__ = ['run']\n"
                        "def run():\n    return fill()\n"
                    ),
                },
            ),
            (
                "function-level private domain import",
                {
                    **mcp_base,
                    "bynat/_mcp/_cleaning.py": (
                        "__all__ = ['run']\n"
                        "def run():\n"
                        "    from bynat.cleaning._stats import fill\n"
                        "    return fill()\n"
                    ),
                },
            ),
            (
                "internal helper import",
                {
                    **mcp_base,
                    "bynat/_mcp/_cleaning.py": (
                        "from bynat._internal import helper\n"
                        "__all__ = ['run']\n"
                        "def run():\n    return helper()\n"
                    ),
                },
            ),
            (
                "accessor import",
                {
                    **mcp_base,
                    "bynat/_mcp/_cleaning.py": (
                        "from bynat._accessors import Acc\n"
                        "__all__ = ['run']\n"
                        "def run():\n    return Acc\n"
                    ),
                },
            ),
            (
                "server imports pandas",
                {
                    **mcp_base,
                    "bynat/_mcp/server.py": (
                        "import pandas as pd\n"
                        "from ._cleaning import run\n"
                        "__all__ = ['main']\n"
                        "def main():\n    return pd, run()\n"
                    ),
                },
            ),
            (
                "operation imports mcp/pydantic",
                {
                    **mcp_base,
                    "bynat/_mcp/_cleaning.py": (
                        "from pydantic import Field\n"
                        "from bynat.cleaning import BaseData\n"
                        "__all__ = ['run']\n"
                        "def run():\n    return Field, BaseData\n"
                    ),
                },
            ),
            (
                "domain imports _mcp",
                {
                    **mcp_base,
                    "bynat/cleaning/base.py": (
                        "from bynat._mcp import main\n"
                        "class BaseData:\n    pass\n"
                        "__all__ = ['BaseData']\n"
                    ),
                },
            ),
        ]
        for label, files in bad_cases:
            bad_root = _write_tree(base_dir / label.replace(" ", "_").replace("/", "_"), files)
            bad_findings = check_paths([bad_root])
            if not any(f.startswith("[R2-MCP]") for f in bad_findings):
                print(f"SELF-TEST FAILED: R2-MCP ({label}) expected [R2-MCP], got {bad_findings}")
                return 1
    print("SELF-TEST PASS: R2-MCP external-consumer boundary (clean + 8 negative cases)")

    print("All architecture self-tests passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check bynat module imports, layers, naming, logging, and __all__ contracts."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Files or directories to check (defaults to bynat/).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to pyproject.toml containing [tool.bynat_architecture].",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run isolated temp fixture tests verifying every rule triggers cleanly.",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_tests()

    targets = [Path(p) for p in args.paths] if args.paths else [DEFAULT_TARGET]
    findings = check_paths(targets, config_path=args.config)
    if findings:
        print("\n".join(findings))
        print(f"\n{len(findings)} finding(s)")
        return 1
    print("No architecture violations found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
