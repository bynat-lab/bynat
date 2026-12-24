"""AST checker for leading-underscore name collisions in bynat.

Usage:
    python tools/check_name_collisions.py [path ...]

Fails when, in any module:
  (a) two module-level names differ only by a leading underscore;
  (b) an imported name equals a local variable, parameter, comprehension
      variable, or loop variable inside any function (or a module-level
      assignment target);
  (c) a module-level function name equals a name imported into the same module.

Not committed unless asked.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS = [REPO_ROOT / "bynat" / "validation", REPO_ROOT / "bynat" / "_internal"]


def _targets(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(
            candidate
            for candidate in path.rglob("*.py")
            if "__pycache__" not in candidate.parts
        )
    return [path]


def _import_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    continue
                names.add(alias.asname or alias.name)
    return names


def _module_level_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(_import_names(ast.Module(body=[node], type_ignores=[])))
    return names


def _arg_names(args: ast.arguments) -> set[str]:
    names: set[str] = set()
    for argument in (
        args.posonlyargs
        + args.args
        + args.kwonlyargs
        + ([args.vararg] if args.vararg else [])
        + ([args.kwarg] if args.kwarg else [])
    ):
        names.add(argument.arg)
    return names


def _assigned_names(target: ast.AST) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for element in target.elts:
            names.update(_assigned_names(element))
        return names
    if isinstance(target, ast.Starred):
        return _assigned_names(target.value)
    return set()


def _function_local_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        names.update(_arg_names(node.args))
        for statement in ast.walk(node):
            if isinstance(statement, ast.Assign):
                for target in statement.targets:
                    names.update(_assigned_names(target))
            elif isinstance(statement, ast.AnnAssign):
                names.update(_assigned_names(statement.target))
            elif isinstance(statement, ast.For):
                names.update(_assigned_names(statement.target))
            elif isinstance(statement, ast.AsyncFor):
                names.update(_assigned_names(statement.target))
            elif isinstance(statement, ast.With):
                for item in statement.items:
                    if item.optional_vars is not None:
                        names.update(_assigned_names(item.optional_vars))
            elif isinstance(statement, ast.AsyncWith):
                for item in statement.items:
                    if item.optional_vars is not None:
                        names.update(_assigned_names(item.optional_vars))
            elif isinstance(statement, ast.ExceptHandler) and statement.name:
                names.add(statement.name)
            elif isinstance(statement, ast.comprehension):
                names.update(_assigned_names(statement.target))
            elif isinstance(
                statement,
                (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp),
            ):
                for generator in statement.generators:
                    names.update(_assigned_names(generator.target))
            elif isinstance(statement, ast.NamedExpr):
                names.update(_assigned_names(statement.target))
    elif isinstance(node, ast.Lambda):
        names.update(_arg_names(node.args))
    return names


def check_file(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    findings: list[str] = []
    imports = _import_names(tree)

    # (a) module-level names differing only by a leading underscore.
    bases: dict[str, list[str]] = {}
    for name in sorted(_module_level_names(tree)):
        base = name[1:] if name.startswith("_") else name
        bases.setdefault(base, []).append(name)
    for base, names in sorted(bases.items()):
        if len(names) > 1:
            findings.append(
                f"{path}: (a) module-level names differ only by a leading "
                f"underscore: {', '.join(names)}"
            )

    # (b) imported names shadowed by locals in any function or module assignment.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            locals_ = _function_local_names(node)
            for imported in sorted(imports):
                if imported in locals_:
                    findings.append(
                        f"{path}:{node.lineno}: (b) imported name {imported!r} "
                        f"equals a local variable/parameter in this scope"
                    )

    # Module-level assignment targets count as locals of module scope too.
    module_locals: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                module_locals.update(_assigned_names(target))
        elif isinstance(node, ast.AnnAssign):
            module_locals.update(_assigned_names(node.target))
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            module_locals.update(_assigned_names(node.target))
    for imported in sorted(imports):
        if imported in module_locals:
            findings.append(f"{path}: (b) imported name {imported!r} equals a module-level assignment")

    # (c) module-level function names colliding with imports.
    functions = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for imported in sorted(imports & functions):
        findings.append(f"{path}: (c) function {imported!r} is also imported into this module")

    return findings


def main(argv: list[str]) -> int:
    targets = [Path(arg) for arg in argv[1:]] or DEFAULT_TARGETS
    findings: list[str] = []
    for target in targets:
        for path in _targets(target):
            findings.extend(check_file(path))
    if findings:
        print("\n".join(findings))
        print(f"\n{len(findings)} finding(s)")
        return 1
    print("No name collisions found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
