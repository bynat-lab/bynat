"""Contract tests for overload documentation and merge hygiene in the stub."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

import bynat._accessors.dataframe as dataframe_module

pytestmark = pytest.mark.integration


def _stub_class() -> ast.ClassDef:
    path = Path(dataframe_module.__file__).with_suffix('.pyi')
    tree = ast.parse(path.read_text(encoding='utf-8').replace('\r\n', '\n'))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == 'BynatAccessor':
            return node
    raise AssertionError('BynatAccessor class not found in stub')


def _is_overload(node: ast.AST) -> bool:
    decorators = getattr(node, 'decorator_list', [])
    return any(
        (isinstance(d, ast.Name) and d.id == 'overload')
        or (isinstance(d, ast.Attribute) and d.attr == 'overload')
        for d in decorators
    )


def _shape(node: ast.FunctionDef) -> tuple:
    positional = node.args.posonlyargs + node.args.args
    defaults = [None] * (len(positional) - len(node.args.defaults)) + list(node.args.defaults)
    parts = []
    for argument, default in zip(positional, defaults):
        parts.append((
            argument.arg,
            ast.unparse(argument.annotation) if argument.annotation else None,
            ast.unparse(default) if default else None,
        ))
    if node.args.vararg is not None:
        parts.append((
            node.args.vararg.arg,
            ast.unparse(node.args.vararg.annotation) if node.args.vararg.annotation else None,
            None,
        ))
    for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
        parts.append((
            argument.arg,
            ast.unparse(argument.annotation) if argument.annotation else None,
            ast.unparse(default) if default else None,
        ))
    if node.args.kwarg is not None:
        parts.append((
            node.args.kwarg.arg,
            ast.unparse(node.args.kwarg.annotation) if node.args.kwarg.annotation else None,
            None,
        ))
    return tuple(parts)


def _overload_groups() -> dict[str, list[ast.FunctionDef]]:
    groups: dict[str, list[ast.FunctionDef]] = {}
    for node in _stub_class().body:
        if isinstance(node, ast.FunctionDef):
            groups.setdefault(node.name, []).append(node)

    root = Path(dataframe_module.__file__).resolve().parents[2]
    sources = (
        root / 'bynat/profiling/profile.py',
        root / 'bynat/cleaning/_stats.py',
        root / 'bynat/cleaning/base.py',
        root / 'bynat/profiling/report.py',
    )
    for path in sources:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for source_node in ast.walk(tree):
            if isinstance(source_node, ast.FunctionDef) and _is_overload(source_node):
                groups.setdefault(f'{path.stem}.{source_node.name}', []).append(source_node)
    return groups


def test_every_overloaded_accessor_method_has_one_documented_overload() -> None:
    groups: dict[str, list[ast.FunctionDef]] = {}
    for node in _stub_class().body:
        if isinstance(node, ast.FunctionDef):
            groups.setdefault(node.name, []).append(node)
    overloaded = {
        name: nodes for name, nodes in groups.items()
        if any(_is_overload(node) for node in nodes)
    }
    assert overloaded, 'no overloaded accessor methods found in the stub'
    for name, nodes in overloaded.items():
        overloads = [node for node in nodes if _is_overload(node)]
        implementations = [node for node in nodes if not _is_overload(node)]
        assert not implementations, f'{name}: stub cannot carry an implementation'
        doc = ast.get_docstring(overloads[0])
        assert doc and doc.strip(), f'{name}: first overload has no docstring'
        for node in overloads[1:]:
            assert ast.get_docstring(node) is None, (
                f'{name}: only the first overload may carry a docstring'
            )


def test_every_overloaded_accessor_method_passes_pilot_checks() -> None:
    failures = []
    groups: dict[str, list[ast.FunctionDef]] = {}
    for node in _stub_class().body:
        if isinstance(node, ast.FunctionDef):
            groups.setdefault(node.name, []).append(node)
    for name, nodes in groups.items():
        overloads = [node for node in nodes if _is_overload(node)]
        if not overloads:
            continue
        if any(not _is_overload(node) for node in nodes):
            failures.append(f'{name}: implementation signature present in stub')
        first_doc = ast.get_docstring(overloads[0])
        if not first_doc or not first_doc.strip():
            failures.append(f'{name}: first overload has no docstring')
        for node in overloads[1:]:
            if ast.get_docstring(node):
                failures.append(f'{name}: non-first overload at line {node.lineno} has a docstring')
        seen: dict[tuple, int] = {}
        for node in overloads:
            key = (ast.unparse(node.returns) if node.returns else 'None', _shape(node))
            if key in seen:
                failures.append(f'{name}: mergeable overloads at lines {seen[key]} and {node.lineno}')
            seen[key] = node.lineno
    assert not failures, '; '.join(failures)


def test_non_overloaded_accessor_methods_keep_docstrings() -> None:
    missing = []
    for node in _stub_class().body:
        if not isinstance(node, ast.FunctionDef) or _is_overload(node):
            continue
        if not (ast.get_docstring(node) or '').strip():
            missing.append(f'{node.name}:{node.lineno}')
    assert not missing, f'stub methods without docstrings: {missing}'


def test_no_overload_pair_shares_return_type_and_parameter_shape() -> None:
    offenders = []
    for name, nodes in _overload_groups().items():
        seen: dict[tuple, int] = {}
        for node in nodes:
            if not _is_overload(node):
                continue
            returns = ast.unparse(node.returns) if node.returns else 'None'
            key = (returns, _shape(node))
            if key in seen:
                offenders.append(f'{name}: lines {seen[key]} and {node.lineno}')
            seen[key] = node.lineno
    assert not offenders, 'mergeable duplicate overloads: ' + '; '.join(offenders)
