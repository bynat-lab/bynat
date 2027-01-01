---
name: bynat-architecture
description: Activate on any task adding, moving, renaming, or splitting modules, functions, or classes; adding imports across files or packages; touching `_internal`, `bynat/_accessors`, logging, or `__all__`; or auditing or reviewing code for architecture compliance.
version: 0.1.0
author: bynat
license: MIT
platforms: [linux, macos, windows]
---

# bynat Architecture Rules and Structural Guide

Use this skill alongside `docs/ARCHITECTURE_CONSTITUTION.md` whenever you modify module structure, imports, exports, helpers, logging, or accessor bindings in `bynat`. Keep repository contracts intact and enforce boundaries statically before merging or moving code.

---

## These Are Living Rules

- **Stable architectural contract**: The core **principles** — the three layers, import Rules 1–4, the leaf rule, naming rules, and logging/exception rules — are the stable contract.
- **Living data**: Tables, `[tool.bynat_architecture]` config lists (`leaf_modules`, `model_modules`, `allowed_edges`, `path_pinned_modules`), filenames, and worked examples in this skill and its `reference/` files are **living data** derived from the current tree and will evolve as `bynat` grows.
- **Never a reason to refuse legitimate growth**: The current package tree and boundary matrix never justify refusing a legitimate new subpackage, helper, core layer, accessor method/module, or public export.
- **When a rule blocks a sound design**: Do **not** work around it silently (e.g., via lazy imports or private aliases) and do **not** edit rules/config silently. Stop and report it under **"needs a decision"** with the concrete case and exact proposed rule, `[tool.bynat_architecture]`, and doc change; once approved, update the skill, `[tool.bynat_architecture]` in `pyproject.toml`, `docs/ARCHITECTURE_CONSTITUTION.md`, and tests together.

---

## 1. The Three Layers & Placement Decision Procedure

Every top-level domain subpackage (any non-underscore directory with `__init__.py` directly under `bynat/`, currently e.g. `cleaning`, `caching`, `analytics`, `profiling`, `validation`) is organized into three layers, supported by top-level shared helpers (`bynat._internal`) and the pandas accessor (`bynat._accessors`):

| Layer | Location | Role & Responsibilities | Allowed Outbound Dependencies |
|---|---|---|---|
| **Public API (Facade)** | `bynat/<pkg>/<public>.py`, `<pkg>/__init__.py` | Supported public signatures, full user-facing docstrings, `__all__` curation, thin delegation to private core | Core modules, public models, `_internal`, `_types`, and documented sibling `__init__.py` public exports |
| **Public Models / Contracts** | `bynat/<pkg>/results.py`, `rules.py`, `report.py`, `providers.py` (illustrative) | Public dataclasses, rule/report schemas, and provider protocols | `_internal`, `_types`, and declared `[[tool.bynat_architecture.allowed_edges]]` delegation targets (never core or public facades otherwise) |
| **Private Core Logic** | `bynat/<pkg>/_<domain>.py` | Substantive domain algorithms, shared input validation, execution pipelines | Models, local `_internal`, shared `bynat._internal`, `_types`, and declared acyclic edges in `[[tool.bynat_architecture.allowed_edges]]` |
| **Subpackage Helpers** | `bynat/<pkg>/_internal/<topic>.py` | Cohesive, single-responsibility private helpers scoped to one subpackage (or parent + nested child) | Leaf `_types`, sibling `_internal` modules in the same owner (acyclic), and shared `bynat._internal` (never core, models, or public facades) |
| **Shared Library Helpers** | `bynat/_internal/<topic>.py` | Domain-independent normalization, keys, scalar coercion, column stats, similarity suggestions | Stdlib, NumPy/pandas where established, and `bynat._internal` siblings/leaf `types` acyclically (never any subpackage or `_accessors`) |
| **Accessor Layer** | `bynat/_accessors/` | Pandas `df.bynat` registration, signature adaptation, `inplace` and `output_type` dispatch, accessor docstrings | Private core modules and `bynat._internal` (`TYPE_CHECKING` allowed for public type annotations only) |
| **MCP External-Consumer Adapter** | `bynat/_mcp/` | Optional local MCP server (`bynat-mcp`): JSON validation, tool/resource/prompt registration, batch pipeline dispatch | Public domain `__init__.py` `__all__` exports only; no private cores, `_internal`, or `_accessors`. `server.py` avoids `pandas`; operation modules avoid `mcp`/`pydantic`. Enforced by `[R2-MCP]`. |

### Placement Decision Procedure

1. **Public vs. private**: Expose a symbol or module publicly only when it is an intentional user-facing contract. Everything else starts private (`_` module or inside `_internal/`).
2. **Facade vs. core**: Keep public facades thin when the same domain logic is also bound by `bynat._accessors`. Shared argument validation belongs in the private core so `BaseData` / standalone functions and `df.bynat` never diverge.
3. **Core vs. `_internal/`**:
   - Flow goes **`public / core -> _internal`**, never `_internal -> core/public`.
   - Group cohesive operations by responsibility into whole files rather than fragmenting single-use private functions into separate files or dumping unrelated helpers together.
   - A helper used by only one module stays private inside that module unless separating helper mechanics from core orchestration is required.
4. **Where a shared helper lives** (narrowest common scope):
   - Used in two or more modules of one subpackage -> `<subpkg>/_internal/<topic>.py`.
   - Used by a nested subpackage (such as `cleaning/enrich`) and its parent (`cleaning`) -> parent `<parent>/_internal/<topic>.py`.
   - Used by two or more top-level subpackages (counting `bynat._accessors` as a consumer) with a domain-independent contract -> `bynat/_internal/<topic>.py`.
5. **Models stay below core**: Public data/result/rule classes must not call up into core execution or reporting modules; core transforms or formats models instead.

See [reference/layout-template.md](reference/layout-template.md) for standard subpackage and nested capability layouts.

---

## 2. Import-Boundary Rules

All runtime import rules ignore `if TYPE_CHECKING:` blocks (type annotations only), except that function-level lazy imports, naming collisions, logging, and `__all__` checks still apply across the module.

### Rule 1 — Sibling Subpackages
- A top-level domain subpackage (any non-underscore package under `bynat/`, e.g., `cleaning`, `caching`, `analytics`, `profiling`, `validation`) may import a sibling subpackage **only** through the sibling's package `__init__.py` public exports (`__all__`).
- Never import a sibling's underscore core module (`bynat.caching._storage`), non-exported submodule, or `_internal` package.

### Rule 2 — Accessor Inverse Rule
- `bynat._accessors` must **not** import public subpackage APIs (neither `bynat.<pkg>` public symbols nor public facade modules like `validate.py`, `profile.py`, `analyzer.py`, `base.py`, `io.py`) at runtime.
- `bynat._accessors` imports private core modules directly (e.g., `bynat.cleaning._columns`, `bynat.validation._core`, `bynat.profiling._builders`, `bynat.analytics._insights`, `bynat.caching._registry`) and owns its own public signatures, docstrings, `inplace` wrapping, and `output_type` dispatch.
- `if TYPE_CHECKING:` imports of public types (such as `CacheManager` or `ProfileReportDict`) are permitted for static annotations.

### Rule 3 — Promote Shared Helpers Upward
- Never import a `<owner>/_internal` helper from outside `owner`.
  - Nested subpackages (e.g. `bynat.cleaning.enrich`) may import their parent's `_internal` (`bynat.cleaning._internal`), because the parent scope owns both.
  - A parent package (`bynat.cleaning`) must **not** import its nested subpackage's `_internal` (`bynat.cleaning.enrich._internal`).
- If a helper is needed outside its owner `X`, promote it upward:
  - Cross-subpackage consumers (2+ subpackages, where `bynat._accessors` counts as a consumer) -> `bynat/_internal/`.
  - Parent + nested child consumers -> parent `_internal/`.
  - Only one external consumer -> move into that sole consumer's `_internal/` (`[R3-MISPLACED]` rejects helpers sitting in a broader scope such as `cleaning._internal` when imported solely by `cleaning.enrich`).
- Never leave pass-through `_internal/__init__.py` modules that merely re-export `bynat._internal` symbols (`[R3-PASSTHROUGH]`); consumers import shared helpers directly from `bynat._internal`.
- `bynat/_internal/` must **never** import any subpackage or `bynat._accessors`.

### Rule 4 — Layer Direction, Allowed Edges & No Spaghetti
- **Same-owner `_internal/* -> _internal/*` is allowed (when acyclic)**: Per the leaf rule, `_internal/*` modules may import their package's leaf `_types` and sibling `_internal` modules within the same owner (as long as the import graph remains acyclic, `[R4-CYCLE]`). Still, never create cycles or bypass layers (`_internal -> core / models / public` remains forbidden, `[R4-LAYER]`).
- **No lateral `model` / `core` / `public` calls**: Modules at `model`, `core`, or `public` layers must not call sideways into neighbour files at the same or higher layer (`[R4-LATERAL]`), except along explicitly declared edges in `[[tool.bynat_architecture.allowed_edges]]`.
- **Documented model-to-core delegation (Rule 1.5)**: Public models may delegate heavy formatting or selection logic to a private core module (such as `validation.results -> validation._reporting`, where `_reporting` imports `results` only under `if TYPE_CHECKING:`) when declared with a `reason` in `[[tool.bynat_architecture.allowed_edges]]` in `pyproject.toml`.
- **No private symbol imports (`[R4-PRIVATE-SYM]`) or private attribute accesses (`[R4-PRIVATE-ATTR]`)**: Underscore-prefixed functions/classes/constants (`_helper`) are private to their defining module and must never be imported from another module or accessed cross-module via attribute lookup (`mod._helper`), unless an internal class-owned member is explicitly authorized in `[[tool.bynat_architecture.allowed_private_attrs]]` in `pyproject.toml`. Do not alias an imported public symbol to start with `_` (except when importing an underscore submodule/subpackage as a module object, such as `from . import _accessors as _accessor_registration` in `bynat/__init__.py` or `from . import _registry as _cache_registry` in `bynat/caching/manager.py`).
- **No raw cross-module allocation (`[R4-RAW-ALLOC]`)**: Never call `ImportedClass.__new__(...)` from another module; delegate allocation to a class-owned constructor on the owning class (declared in `[[tool.bynat_architecture.allowed_private_attrs]]` if internal).
- **Core-to-core & delegation edges**: Only permitted along explicit, reasoned, acyclic entries declared in `[[tool.bynat_architecture.allowed_edges]]` in `pyproject.toml` (and mirrored in [reference/boundary-matrix.md](reference/boundary-matrix.md)).
- **No cycles, no lazy imports (`[R4-CYCLE]`, `[R4-LAZY]`)**: Resolve any circular import by pushing shared types/helpers down a layer, never by hiding a `bynat.*` import inside a `def` or `async def`.

### Leaf Modules & Hard Dependency Direction
- **Leaf rule**: `_types.py`-style leaf modules declared in `leaf_modules` in `[tool.bynat_architecture]` (e.g., `bynat.validation._types`, `bynat._internal.types`) must import **nothing** from their own package (only stdlib / typing / NumPy). `_internal/*` may import that leaf and other same-owner `_internal` modules acyclically, and nothing else from the package.
- **Hard dependency direction** (arrows mean "is imported by"):

```text
_types (leaf)  <-  _internal  <-  models / public data classes  <-  core  <-  public facade
                                                                          \<- _accessors (beside public facade)
```

---

## 3. Naming Rules

1. **Responsibility-based filenames**: Never name a helper module or package `utils`, `helpers`, `misc`, `common`, or `core`. Inside `_internal/`, name files for their single responsibility (`positions.py`, `dtypes.py`, `keys.py`, `details.py`, `inference.py`).
2. **No underscore-mirroring**: Never derive a module or symbol name by adding or removing a leading underscore (`foo.py` alongside `_foo.py`, or `_foo` alongside `foo` in one module).
3. **No shadowing or name collisions**:
   - Never have two module-level names (definitions or imports) differing only by a leading underscore (`_x` and `x`).
   - An imported name must never equal a function parameter, local variable, comprehension variable, loop target, `with`/`except` target, or module-level assignment target.
   - A module-level function name must never match an imported name in the same module.
4. **Explicit `__all__`**:
   - Every `_internal/*.py` module (including `_internal/__init__.py`) and every importable core/helper module must declare `__all__`.
   - Every symbol imported cross-module from any `bynat` module (not only `_internal`) must be listed in that source module's `__all__` (`[ALL]`).
   - Leaf or pure binding modules not intended for re-export declare `__all__: list[str] = []` or list only their intentional non-underscore exports.
   - `__all__` must never contain underscore-prefixed names, and every entry in `__all__` must be defined at module level (including inside top-level `if`/`try` blocks).
5. **Distinct `_internal/` filenames**: Never reuse the same helper filename across different `_internal/` packages (e.g. do not create `cleaning/_internal/keys.py` when `bynat/_internal/keys.py` exists).
6. **Single source of truth for literals & defaults**:
   - Define each finite `Literal` set once in its owning `_types.py` or private core module and derive runtime option tuples/sets via `typing.get_args(...)` rather than duplicating string lists.
   - Put shared default constants (like `DEFAULT_MAX_EXAMPLES`) in leaf `_types.py` and keep public parameter defaults tested for equality against them.

See [reference/naming-cheatsheet.md](reference/naming-cheatsheet.md) for quick examples and AST rules.

---

## 4. Logging, Exceptions, and Errors

- **Logger declaration**: Define `logger = logging.getLogger(__name__)` **if and only if** the module actually calls `logger.<level>(...)`.
  - No unused loggers.
  - No hardcoded string logger names (e.g. `logging.getLogger("my_class")`).
  - Only `bynat/__init__.py` configures `logging.getLogger("bynat").addHandler(logging.NullHandler())`.
- **Raise vs. log**:
  - **Caller mistake** (bad argument type/value, missing required config) -> raise (`TypeError`, `ValueError`, `ImportError`, etc.).
  - **Optional / side failure** where main work continues (e.g. missing non-required column, single external lookup failure, skipped item) -> log warning/info and continue cleanly.
  - **Never log and raise** the same error at the same boundary.
  - **Violation-reporting packages** (e.g. `bynat.validation`) return structured violations in reports rather than logging.

---

## 5. Public / Private Details

- **Docstrings**: Full Google-style docstrings (summary, `Notes:`, `Args:`, `Returns:`, `Raises:`, `Examples:`) live on public facades and shared canonical feature functions; internal cores and `_internal` helpers carry concise docstrings describing contract, invariants, and parameters.
- **No private leaks**: Never re-export underscore-prefixed or `_internal` symbols through a public package `__all__`.
- **Pinned paths & `__module__`**: Preserve modules listed in `path_pinned_modules` under `[tool.bynat_architecture]` in `pyproject.toml` (e.g., `read_csv.__module__ == "bynat.cleaning.io"`, `read_json.__module__ == "bynat.cleaning.io"`) and existing public package attributes.
- **Deliberate `__all__` changes**: Changing public exports (`__all__`) is a deliberate product decision. When made, update `__all__`, `docs/ARCHITECTURE_CONSTITUTION.md`, `README.md` (if user-facing), and contract tests together. (Freezing `__all__` applies only during internal structural refactors.)

---

## 6. Extending the Architecture

Use the procedures below when growing `bynat`. New subpackages, `_internal` files, cores, and accessor bindings are discovered automatically when they follow naming and directory conventions; `[tool.bynat_architecture]` in `pyproject.toml` is the single declarative config for explicit classifications and allowed edges.

### 6.1 Add a new subpackage (`bynat/<domain>/`)
1. **Code**: Create `bynat/<domain>/__init__.py` (with explicit public `__all__`), public facade module(s), optional leaf `_types.py`, optional models (`results.py`/`rules.py`), private `_<core>.py`, and `_internal/` (each defining `__all__`). Re-export in `bynat/__init__.py` only if adding a root export (see 6.7).
2. **Config (`pyproject.toml`)**: Register any leaf modules in `leaf_modules` and public data/rule modules in `model_modules` under `[tool.bynat_architecture]`; add package/files to `[tool.mypy] files`, and confirm `[tool.setuptools.packages.find]` (`bynat*`) and `[tool.coverage.run]` (`source = ["bynat"]`) cover it.
3. **Docs & Tests**: Add a snapshot row to [reference/boundary-matrix.md](reference/boundary-matrix.md), document in `docs/ARCHITECTURE_CONSTITUTION.md` (`README.md` / `CHANGELOG.md` if user-facing), and add unit + `tests/contracts/architecture/` tests.
4. **Checks**: `check_architecture.py`, `check_name_collisions.py`, `pytest`, `ruff`, `mypy`, `interrogate`, `verify_installed_wheel.py`.

### 6.2 Add a new `_internal` helper file (`bynat/<domain>/_internal/<topic>.py`)
1. **Code**: Pick a distinct responsibility name (not `utils`/`helpers`/`common`/`misc`/`shared` and not duplicated in another `_internal/`), declare explicit `__all__` with non-underscore names, and export through `bynat/<domain>/_internal/__init__.py` if needed.
2. **Config (`pyproject.toml`)**: Add the file or package to `[tool.mypy] files`; no `[tool.bynat_architecture]` edit needed (auto-discovered).
3. **Docs & Tests**: Update `docs/ARCHITECTURE_CONSTITUTION.md` if summarizing package internals, and add unit tests under `tests/unit/`.
4. **Checks**: `check_architecture.py`, `check_name_collisions.py`, `ruff`, `mypy`, `interrogate`, `pytest`.

### 6.3 Add a new private core module (`bynat/<domain>/_<role>.py`)
1. **Code**: Create `bynat/<domain>/_<role>.py` (do not mirror an existing `<role>.py` name in the same directory), declare `__all__`, and declare `logger = logging.getLogger(__name__)` only if used.
2. **Config (`pyproject.toml`)**: If another core or model imports it, add an entry to `[[tool.bynat_architecture.allowed_edges]]` (see 6.6); add the file to `[tool.mypy] files` (and `core_modules` in `[tool.bynat_architecture]` only if auto-classification needs an override).
3. **Docs & Tests**: Mirror any new allowed edge in [reference/boundary-matrix.md](reference/boundary-matrix.md) and `docs/ARCHITECTURE_CONSTITUTION.md`; add unit/contract tests.
4. **Checks**: `check_architecture.py`, `check_name_collisions.py`, `ruff`, `mypy`, `interrogate`, `pytest`.

### 6.4 Add a new shared helper at `bynat/_internal/<topic>.py`
1. **Code**: Verify domain independence and zero imports from any `bynat` subpackage or `bynat._accessors`; pick a unique `<topic>.py` filename, declare `__all__`, and re-export in `bynat/_internal/__init__.py` if cross-imported via `bynat._internal`.
2. **Config (`pyproject.toml`)**: Add the file to `[tool.mypy] files`; `bynat._internal` is already in `shared_internal_roots`.
3. **Docs & Tests**: Record in `docs/ARCHITECTURE_CONSTITUTION.md` (and `tests/contracts/architecture/` if allowlisted by contract tests); add unit tests.
4. **Checks**: `check_architecture.py`, `check_name_collisions.py`, `pytest tests/contracts/architecture`, `ruff`, `mypy`, `interrogate`.

### 6.5 Add a new accessor method or accessor module (`bynat/_accessors/`)
1. **Code**: Bind via `bind_frame_method` / `bind_cached_method` / `bind_analytics_method` (or a new `_<topic>.py` adapter in `bynat/_accessors/`) importing only private core modules or `bynat._internal` (`if TYPE_CHECKING:` only for public types); run `python tools/gen_accessor_stub.py` to regenerate `bynat/_accessors/dataframe.pyi`.
2. **Config (`pyproject.toml`)**: If adding a new module inside `bynat/_accessors/`, add any `dataframe -> _<module>` edge to `[[tool.bynat_architecture.allowed_edges]]` and add the module to `[tool.mypy] files`; confirm `[tool.setuptools.package-data]` retains `"bynat._accessors" = ["*.pyi"]`.
3. **Docs & Tests**: Update `docs/ARCHITECTURE_CONSTITUTION.md` / `README.md` if user-facing, plus accessor parity and typing tests.
4. **Checks**: `check_architecture.py`, `gen_accessor_stub.py --check`, `pyright tests/contracts/api/typing_samples/`, `mypy`, `ruff`, `interrogate`, `pytest`.

### 6.6 Add an allowed lateral core/delegation edge (`[[tool.bynat_architecture.allowed_edges]]`)
1. **Code**: Ensure the edge is strictly acyclic (`[R4-CYCLE]`) and, for model-to-core delegation (Rule 1.5), ensure the core module imports the model only under `if TYPE_CHECKING:`.
2. **Config (`pyproject.toml`)**: Append a `[[tool.bynat_architecture.allowed_edges]]` table with `from`, `to`, and a concise `reason`.
3. **Docs & Tests**: Mirror the edge and rationale in [reference/boundary-matrix.md](reference/boundary-matrix.md) and `docs/ARCHITECTURE_CONSTITUTION.md`; verify `tests/contracts/architecture/`.
4. **Checks**: `check_architecture.py --self-test`, `check_architecture.py`, `pytest tests/contracts/architecture`.

### 6.7 Add or remove a public export (`__all__`)
1. **Code**: Confirm deliberate product approval; update `__all__` in the owning `bynat/<domain>/__init__.py` (and `bynat/__init__.py` if root-exported), ensuring no `_`-prefixed or `_internal` symbols leak.
2. **Config (`pyproject.toml`)**: Update `[tool.bynat_architecture] path_pinned_modules` if a module path becomes documented/pinned, and keep `[tool.mypy] files` current.
3. **Docs & Tests**: Update `docs/ARCHITECTURE_CONSTITUTION.md`, `README.md` (if user-facing), `CHANGELOG.md`, and `tests/contracts/api/` (e.g. docstring/export/wheel contracts).
4. **Checks**: `check_architecture.py`, `pytest tests/contracts/api tests/contracts/architecture`, `verify_installed_wheel.py`, `ruff`, `mypy`, `interrogate`.

### 6.8 Add a new nested package inside a subpackage (`bynat/<parent>/<capability>/`)
1. **Code**: Create `bynat/<parent>/<capability>/__init__.py`, public contracts if needed, private `_<feature>.py` cores, and `<capability>/_internal/` (parent `<parent>` must not import `<capability>._internal`; `<capability>` may import `<parent>._internal`).
2. **Config (`pyproject.toml`)**: Add any leaf/model modules to `[tool.bynat_architecture]` (`leaf_modules`, `model_modules`), declare any shared internal core edges in `[[tool.bynat_architecture.allowed_edges]]`, and add the subpackage to `[tool.mypy] files`.
3. **Docs & Tests**: Document ownership and edges in [reference/boundary-matrix.md](reference/boundary-matrix.md) and `docs/ARCHITECTURE_CONSTITUTION.md`; add unit + architecture contract tests.
4. **Checks**: `check_architecture.py`, `check_name_collisions.py`, `pytest`, `ruff`, `mypy`, `interrogate`, `verify_installed_wheel.py`.

---

## 7. Docs, Tools, and Config Sync Checklist

When adding, moving, renaming, or splitting modules, update all coupled repository artifacts in the same change:

- [ ] `pyproject.toml` — `[tool.bynat_architecture]` (`leaf_modules`, `model_modules`, `core_modules`, `path_pinned_modules`, `accessor_packages`, `shared_internal_roots`, `[[tool.bynat_architecture.allowed_edges]]`, `[[tool.bynat_architecture.allowed_private_attrs]]`), `[tool.mypy] files`, `[tool.mypy.overrides]`, `[tool.ruff.lint.per-file-ignores]`, `[tool.setuptools.packages.find]`, `[tool.setuptools.package-data]`, `[tool.coverage.run]`.
- [ ] `docs/ARCHITECTURE_CONSTITUTION.md` & [reference/boundary-matrix.md](reference/boundary-matrix.md) — package tree, dependency matrix, documented edges/exceptions, responsibility inventory.
- [ ] `tools/` — `tools/check_architecture.py` (run `--self-test` whenever checker logic changes), `tools/check_name_collisions.py`, `tools/gen_accessor_stub.py`, `tools/verify_installed_wheel.py`.
- [ ] CI workflows (`.github/workflows/`) — path filters, tool invocations, wheel verification.
- [ ] `README.md` & `CHANGELOG.md` — public usage examples (README) or `### Internal` / user-visible notes (`CHANGELOG.md`) when applicable.
- [ ] Tests & mock targets — `tests/contracts/architecture/`, `tests/contracts/api/`, monkeypatch targets whose import path moved, golden tests.
- [ ] Generated accessor stub — run `python tools/gen_accessor_stub.py` and verify drift check passes.
- [ ] Built wheel check — run `tools/verify_installed_wheel.py` so packaged files and exports match the repo tree.

---

## Pre-Flight Checklist (Before Writing Any Import)

1. **Owner check**: Does this import cross into a sibling subpackage? If yes, am I importing ONLY from `bynat.<sibling>`'s `__all__`?
2. **Accessor check**: If I am editing `bynat/_accessors/`, am I importing ONLY private cores or `bynat._internal` (or guarding public types under `if TYPE_CHECKING:`)?
3. **Direction check**: Does my module sit strictly *above* the target in `_types <- _internal <- models <- core <- public` (or is it an acyclic same-owner `_internal -> _internal` import, or declared in `[[tool.bynat_architecture.allowed_edges]]` in `pyproject.toml`)?
4. **Private symbol check**: Is every imported symbol non-underscored (or an underscore submodule/subpackage itself), and listed in the target's `__all__` if coming from `_internal`?
5. **Collision & logger check**: Does any imported name collide with a local/parameter/module target, and does `logger` exist if and only if `logger.<level>(...)` is called?

---

## "When You Are Tempted To..." Table

> **Note:** Examples in this table are illustrations derived from the current tree, not an exhaustive list.

| When you are tempted to... | Do this instead |
|---|---|
| Import a core or model module (e.g., `_evaluators` or `results`) from inside `_internal/` | Keep shared primitives in `_internal/` or leaf `_types`, and invoke both from the core layer (flow is always `core -> _internal`, never `_internal -> core/models/public`) |
| Put a `bynat.*` import inside a function (`def`) to break an `ImportError` cycle | Push the shared type or helper down one layer (`core -> _internal` or `_internal -> _types`) so runtime imports stay top-level and acyclic |
| Import `bynat.caching._internal` from `bynat.cleaning` to reuse cache-key logic | Promote the domain-independent helper to `bynat._internal` (or expose a supported public/core contract through the owning package) |
| Import `bynat.validation.validate` or `bynat.profiling.profile` inside `bynat/_accessors/dataframe.py` | Import the private core (`_core`, `_builders`) and keep signature, docstring, `inplace`, and `output_type` dispatch in `_accessors` |
| Alias an imported helper with a leading underscore (`from bynat._internal import dedupe_key as _dedupe_key`) or export `_helper` from another module | Import the canonical non-underscored name from `_internal`; reserve leading underscores for module-private functions and submodule aliases |

---

## Generalized Worked Examples (Illustrations Derived from the Current Tree)

> **Note:** Every worked example below is an **illustration derived from the current tree, not an exhaustive list or fixed rule**. As `bynat` grows, new subpackages, helpers, cores, and edges follow the same principles rather than being constrained to these specific files.

1. **Three-layer domain split & model delegation (`validation`, illustrative)**:
   - `_types.py` (leaf, listed in `leaf_modules`) defines `ColumnLabel`, `RuleKey`, `Schema`, `DEFAULT_MAX_EXAMPLES` with zero `bynat.validation` imports.
   - `_internal/` (`arguments.py`, `positions.py`, `dtypes.py`, `details.py`, `inference.py`, `unique_groups.py`, `allowed.py`) holds single-responsibility helpers, each declaring `__all__` (acyclic same-owner `_internal -> _internal` imports such as `unique_groups.py -> positions.py` are allowed).
   - `results.py` and `rules.py` define public data models depending on `_types` and `_internal`, plus the declared Rule 1.5 delegation edge `validation.results -> validation._reporting` in `[[tool.bynat_architecture.allowed_edges]]` (where `_reporting` imports `results` only under `if TYPE_CHECKING:`).
   - `_core.py`, `_evaluators.py`, `_schema.py`, `_reporting.py`, `_suggestions.py` run evaluation along declared edges (`_core -> _evaluators`, `_core -> _schema`).
   - `validate.py` and `suggest.py` stay thin public facades, while `bynat/_accessors/dataframe.py` binds `_core` and `_suggestions` directly.

2. **Nested capability subpackage (`cleaning` and `cleaning/enrich`, illustrative)**:
   - `cleaning/enrich` owns `_currency.py`, `_geocode.py`, `_nlp.py`, `_translate.py`, shared `_engine.py`, public `providers.py`, and `enrich/_internal/` (`lexicon.py`, `mapping.py`, `nlp_options.py`, `rates.py`, `validation.py`).
   - `enrich` cores may import parent `cleaning._internal` (`FrameT`, `import_optional`), because `cleaning` owns `cleaning.enrich`, while `enrich`-only helpers such as `require_positive_int` live in `enrich/_internal`.
   - Parent `cleaning/base.py` calls `enrich` cores (`_currency`, `_geocode`, `_nlp`, `_translate`) and `providers`, never `enrich._internal`.
   - Any helper needed by both `cleaning.enrich` and `caching` (like cache-key hashing) belongs in library-level `bynat._internal`, not `caching._internal` (Rule 3).

3. **Accessor delegation & dispatch (`_accessors`, `profiling`, `analytics`, `caching`, illustrative)**:
   - `profiling/profile.py` (public facade) delegates to `profiling/_builders.py` (`build_report`) and `profiling/report.py` (`ProfileReport`), while `bynat/_accessors/_profile_dispatch.py` calls `build_report` directly and handles `is_named_type_from_module` for `BaseData` output types.
   - `analytics/analyzer.py` delegates to `analytics/_insights.py`, which calls `bynat._internal.suggestions.suggest_closest` and `analytics/_internal/`.
   - `caching/manager.py` delegates to `_persistence.py`, `_migration.py`, `_storage.py`, `_registry.py`, and `caching/_internal/` (`sqlite_guard.py` handles `sqlite3` at module top level).

---

## Verification Routine

Run checks from the repository root using `.venv-check\Scripts\python.exe` (or `.venv-check/bin/python` on POSIX):

```powershell
# 1. Static architecture & boundary check (and self-test suite)
.venv-check\Scripts\python.exe tools/check_architecture.py --self-test
.venv-check\Scripts\python.exe tools/check_architecture.py

# 2. Name-collision AST check
.venv-check\Scripts\python.exe tools/check_name_collisions.py bynat

# 3. Golden output & unit/contract tests
.venv-check\Scripts\python.exe tools/golden_validation.py
.venv-check\Scripts\python.exe -m pytest

# 4. Lint, formatting, type checking, docstring coverage
.venv-check\Scripts\ruff.exe check bynat tests tools
.venv-check\Scripts\ruff.exe format --check bynat tests tools
.venv-check\Scripts\mypy.exe
.venv-check\Scripts\interrogate.exe bynat

# 5. Accessor stub freshness & installed wheel check
.venv-check\Scripts\python.exe tools/gen_accessor_stub.py --check
.venv-check\Scripts\python.exe tools/verify_installed_wheel.py
```
