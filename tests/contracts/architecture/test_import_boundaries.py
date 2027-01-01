import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


PACKAGE_ROOT = Path(__file__).resolve().parents[3] / "bynat"


SIBLINGS = frozenset({"profiling", "analytics", "caching", "cleaning", "validation"})


ACCESSOR = "_accessors"


PUBLIC_NAMES = {
    "bynat.analytics": frozenset({"Analyzer"}),
    "bynat.caching": frozenset({
        "CacheManager",
        "CACHE_DIR_ENV_VAR",
        "DEFAULT_CACHE_DIR",
        "shared_cache_manager",
    }),
    "bynat.cleaning": frozenset({"BaseData", "CsvFile", "JsonFile"}),
    "bynat.profiling": frozenset({
        "profile",
        "ProfileReport",
        "DatasetProfile",
        "ColumnProfile",
    }),
    "bynat.validation": frozenset({
        "validate",
        "suggest_rules",
        "Schema",
        "SuggestionSchema",
        "RequiredColumns",
        "NotNull",
        "Unique",
        "NumericRange",
        "AllowedValues",
        "Matches",
        "DType",
        "Custom",
        "Violation",
        "CheckResult",
        "ValidationReport",
        "ValidationError",
        "Rule",
    }),
}


ACCESSOR_FORBIDDEN = frozenset({
    "bynat.analytics",
    "bynat.analytics.analyzer",
    "bynat.caching",
    "bynat.caching.manager",
    "bynat.cleaning",
    "bynat.cleaning.base",
    "bynat.cleaning.io",
    "bynat.cleaning.enrich",
    "bynat.cleaning.enrich.providers",
    "bynat.profiling",
    "bynat.profiling.profile",
    "bynat.profiling.report",
    "bynat.validation",
    "bynat.validation._internal",
    "bynat.validation.results",
    "bynat.validation.rules",
})

# Exact allowlist for the accessor's validation imports: the private core
# and suggestion implementation it binds. Every other sibling import remains
# rejected by the broad prohibition below.
ALLOWED_ACCESSOR_PUBLIC_IMPORTS: dict[tuple[str, str], frozenset[str]] = {
    ("bynat._accessors.dataframe", "bynat.validation"): frozenset({
        "_core",
        "_suggestions",
    }),
}

# No validation deep-sibling imports: suggestions use the library-level
# bynat._internal helpers, not another subpackage's private modules.
ALLOWED_DEEP_SIBLING_IMPORTS: frozenset[str] = frozenset()


INTERNAL_OWNERS = {
    "bynat._internal": "*",
    "bynat.analytics._internal": "analytics",
    "bynat.caching._internal": "caching",
    "bynat.cleaning._internal": "cleaning",
    "bynat.cleaning.enrich._internal": "cleaning",
    "bynat.profiling._internal": "profiling",
    "bynat.validation._internal": "validation",
}

# Validation never imports another subpackage's private modules; its
# suggestion core uses the library-level bynat._internal helpers (owner "*").
ALLOWED_INTERNAL_CROSS_PACKAGE_IMPORTS: frozenset[str] = frozenset()


def _owner(module: str) -> str:
    parts = module.split(".")
    return parts[1] if len(parts) > 1 and module.startswith("bynat.") else "bynat"


def _imports(source: str, module: str, is_package: bool) -> list[tuple[str, list[str]]]:
    """All runtime imports, including those nested in functions and classes."""
    found: list[tuple[str, list[str]]] = []

    def walk(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.If):
                test = child.test
                if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
                    continue
                if isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
                    continue
            if isinstance(child, ast.Import):
                found.extend((alias.name, []) for alias in child.names)
            elif isinstance(child, ast.ImportFrom):
                if child.level:
                    base = module.split(".") if is_package else module.split(".")[:-1]
                    if child.level > 1:
                        base = base[: len(base) - (child.level - 1)]
                    target = ".".join([
                        *base,
                        *([child.module] if child.module else []),
                    ])
                else:
                    target = child.module or ""
                found.append((target, [alias.name for alias in child.names]))
            walk(child)

    walk(ast.parse(source))
    return found


def _internal_owner(path: str) -> str | None:
    matches = [
        key for key in INTERNAL_OWNERS if path == key or path.startswith(key + ".")
    ]
    return INTERNAL_OWNERS[max(matches, key=len)] if matches else None


def check_rules(source: str, module: str, is_package: bool = False) -> list[str]:
    """Return every boundary violation in one module's source."""
    owner = _owner(module)
    problems: list[str] = []

    for target, names in _imports(source, module, is_package):
        if not target.startswith("bynat."):
            continue
        parts = target.split(".")

        # Rule 2: the accessor uses private cores only; never a public interface.
        if owner == ACCESSOR and len(parts) > 1 and parts[1] in SIBLINGS:
            allowed_names = ALLOWED_ACCESSOR_PUBLIC_IMPORTS.get((module, target))
            if allowed_names is None:
                public_module = any(
                    forbidden == target or forbidden.startswith(target + ".")
                    for forbidden in ACCESSOR_FORBIDDEN
                )
                private = any(part.startswith("_") for part in parts[2:]) or (
                    bool(names) and all(name.startswith("_") for name in names)
                )
                if public_module and not private:
                    problems.append(f"R2: {module} imports public {target}")
                elif not private:
                    problems.append(
                        f"R2: {module} imports non-private {target} names={names}"
                    )
            elif not names or not set(names) <= allowed_names:
                problems.append(f"R2: {module} imports public {target} names={names}")

        # Rule 1: a subpackage reaches a sibling only through its public API,
        # except for the documented profiling-statistics edge in suggest.py.
        if (
            (module, target) not in ALLOWED_DEEP_SIBLING_IMPORTS
            and owner in SIBLINGS
            and len(parts) > 1
            and parts[1] in SIBLINGS
            and parts[1] != owner
        ):
            sibling = f"bynat.{parts[1]}"
            if target == sibling:
                if not names or not set(names) <= PUBLIC_NAMES[sibling]:
                    problems.append(f"R1: {module} imports {target} names={names}")
            else:
                problems.append(f"R1: {module} imports deep {target}")

        # Rule 3: an _internal helper stays inside its owning package.
        for path in (target, *(f"{target}.{name}" for name in names)):
            internal_owner = _internal_owner(path)
            if (
                internal_owner is not None
                and internal_owner != "*"
                and owner != internal_owner
                and (module, target) not in ALLOWED_INTERNAL_CROSS_PACKAGE_IMPORTS
            ):
                problems.append(
                    f"R3: {module} imports {path} owned by {internal_owner}"
                )

    return sorted(set(problems))


def check_naming(root: Path) -> list[str]:
    """Rule: no private _<name>.py may mirror a public <name>.py in one directory."""
    problems = []
    for directory in sorted({root, *root.rglob("*")}):
        if not directory.is_dir():
            continue
        public = {
            p.stem
            for p in directory.glob("*.py")
            if not p.stem.startswith("_") and p.stem != "__init__"
        }
        for path in directory.glob("_*.py"):
            if path.stem != "__init__" and path.stem[1:] in public:
                problems.append(
                    f"{path.relative_to(root).as_posix()} mirrors {path.stem[1:]}.py"
                )
    return problems


def test_all_production_modules_respect_the_boundaries():
    offenders = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        module = (
            path
            .relative_to(PACKAGE_ROOT.parent)
            .with_suffix("")
            .as_posix()
            .replace("/", ".")
        )
        if module.endswith(".__init__"):
            module = module[: -len(".__init__")]
        offenders.extend(
            check_rules(
                path.read_text(encoding="utf-8"),
                module,
                is_package=path.name == "__init__.py",
            )
        )
    assert offenders == []


def test_no_private_module_mirrors_a_public_module_name():
    assert check_naming(PACKAGE_ROOT) == []


def test_rule_1_fixture_is_rejected():
    bad = "from bynat.caching._internal import compute_cache_diff\n"
    assert any(
        problem.startswith("R1:")
        for problem in check_rules(bad, "bynat.analytics.probe")
    )


def test_rule_2_fixture_is_rejected():
    bad = "import bynat.analytics\nfrom bynat.caching import CacheManager\n"
    problems = check_rules(bad, "bynat._accessors.dataframe")
    assert sum(problem.startswith("R2:") for problem in problems) == 2


def test_rule_2_validation_allowlist_is_exact():
    allowed = "from bynat.validation import _core, _suggestions\n"
    assert check_rules(allowed, "bynat._accessors.dataframe") == []

    rejected = (
        "from bynat.validation import validate\n",
        "from bynat.validation import ValidationReport\n",
        "from bynat.validation import RequiredColumns\n",
        "import bynat.validation\n",
        "from bynat.validation.rules import RequiredColumns\n",
    )
    for source in rejected:
        problems = check_rules(source, "bynat._accessors.dataframe")
        assert sum(problem.startswith("R2:") for problem in problems) == 1, source


def test_rule_3_fixture_is_rejected():
    bad = "from bynat.caching._internal.keys import cache_value_key\n"
    assert any(
        problem.startswith("R3:")
        for problem in check_rules(bad, "bynat.analytics.probe")
    )


def test_naming_fixture_is_rejected(tmp_path):
    (tmp_path / "thing.py").write_text("")
    (tmp_path / "_thing.py").write_text("")
    assert check_naming(tmp_path) == ["_thing.py mirrors thing.py"]
