# Naming & AST Collision Cheatsheet

> **Illustrative examples:** All filenames, module paths, and symbol names below are illustrative examples from the current tree, not an exhaustive or closed list.

## Module and Package Naming

| Rule | Bad | Good (Illustrative Examples) |
|---|---|---|
| Responsibility-based helper filenames | `utils.py`, `helpers.py`, `common.py`, `misc.py`, `core.py` | `positions.py`, `dtypes.py`, `keys.py`, `details.py`, `inference.py` |
| Generic helper container name | `shared/`, `_shared/`, `utils/` | `_internal/` (or `_internal.py` for a single helper file) |
| Distinct `_internal/` filenames | `cleaning/_internal/keys.py` + `bynat/_internal/keys.py` | Unique responsibility name per `_internal/` package |
| No underscore-mirrored files | `validation/rules.py` + `validation/_rules.py` | Distinct role name (`rules.py` + `_schema.py`) |

## Symbol Naming and `__all__`

- **Canonical names**: Public or cross-module helper functions in `_internal` use non-underscored canonical names (e.g., `normalize_column_label`, `build_engine_url`, `dedupe_key`) and appear in `__all__`.
- **Module-private functions**: Any function starting with `_` (`_parse_row`) stays private to its defining file and is never imported elsewhere.
- **No underscore aliasing on symbol imports**:
  - Bad: `from bynat._internal import dedupe_key as _dedupe_key`
  - Good: `from bynat._internal import dedupe_key`
  - Allowed exception: aliasing an imported underscore **submodule/subpackage** (`from . import _accessors as _accessor_registration`, `from . import _registry as _cache_registry`).
- **`__all__` rules**:
  - Every `_internal/*.py` module must define `__all__` with non-underscore names defined at module level.
  - Leaf/binding modules without exports use `__all__: list[str] = []` (or `__all__ = [...]` listing intentional public type aliases).
  - Never put `_`-prefixed names inside `__all__`.
- **Literals & defaults**:
  - Define finite `Literal` aliases once (`DTypeKind`, `MissingPolicy`, `FillStrategy`) and extract runtime sets via `typing.get_args(DTypeKind)`.
  - Define shared default constants (`DEFAULT_MAX_EXAMPLES`) in leaf `_types.py` and keep public signatures matched to them.

## AST Name Collision Rules (`tools/check_name_collisions.py`)

`check_architecture.py` runs `check_name_collisions.check_file(path)` on every module and fails if:

1. **(a) Leading-underscore pairs**: Two module-level names (definitions or imports) differ only by a leading `_` (e.g., `validate` and `_validate` in the same module).
2. **(b) Shadowing an import**: Any imported symbol name matches:
   - a function parameter, local assignment, `for`/`async for` target, `with`/`async with` `as` target, `except ... as` name, comprehension target, or walrus `:=` target inside any function or lambda; OR
   - a module-level assignment target.
3. **(c) Function/import collision**: A module-level `def`/`async def` has the same name as an imported symbol in the same module.
