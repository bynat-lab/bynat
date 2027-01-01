# Boundary Matrix & Allowed Core Edges

> **Illustrative current snapshot & template:** This matrix documents the current checkout as living data, not a closed or frozen set. New domain subpackages (top-level non-underscore directories with `__init__.py` under `bynat/`), shared helpers under `bynat/_internal/`, and accessor bindings under `bynat/_accessors/` are **discovered automatically** by `tools/check_architecture.py` when they follow naming and directory conventions. Deliberate lateral edges, layer classifications (`leaf_modules`, `model_modules`, `core_modules`), and `path_pinned_modules` live in `[tool.bynat_architecture]` in `pyproject.toml`.

## 1. Cross-Package Dependency Matrix (Current Snapshot)

| From \ To | `bynat._internal` | `cleaning` | `caching` | `analytics` | `profiling` | `validation` | `bynat._accessors` |
|---|---|---|---|---|---|---|---|
| `bynat` (root) | No | Public API + `cleaning.io` | Public API | Public API | Public API | Public API | Registration import |
| `bynat._accessors` | Yes | Private cores (`_columns`, `_stats`, `_text`, `_writers`, `enrich._*`) | `_registry` (`TYPE_CHECKING`: `CacheManager`) | `_insights` | `_builders` (`TYPE_CHECKING`: `ProfileReportDict`) | `_core`, `_suggestions` | Self |
| `bynat.cleaning` | Yes | Self | Public `__init__.py` only | No | Public `__init__.py` only | Public `__init__.py` only | No |
| `bynat.caching` | No | No | Self | No | No | No | No |
| `bynat.analytics` | `suggestions` only | No | No | Self | No | No | No |
| `bynat.profiling` | Yes | No | No | No | Self | No | No |
| `bynat.validation` | `column_stats`, `scalars` (`_suggestions` / `_internal` only) | No | No | No | No | Self | No |
| `bynat._internal` | Self | No | No | No | No | No | No |

### Adding a New Subpackage Row
When adding a new top-level domain subpackage `bynat.<domain>`:
1. Decide its allowed outbound sibling imports (always `__init__.py` `__all__` exports only) and whether it consumes `bynat._internal` or is bound in `bynat._accessors`.
2. Add a row and column for `bynat.<domain>` to the snapshot table above and mirror the boundary in `docs/ARCHITECTURE_CONSTITUTION.md`.

## 2. Intra-Package Layer Flow

Every subpackage enforces the strict upward dependency direction:

```text
_types (leaf)  <-  _internal  <-  models (results/rules/report/providers)  <-  core  <-  public facade
```

- `_types` (leaf) imports nothing from its package (`[R4-LAYER]`).
- `_internal` modules may import their package's leaf `_types` and sibling `_internal` modules in the same owner acyclically (`[R4-CYCLE]`), and never import `models`, `core`, or `public` (`[R4-LAYER]`).
- `models` never import `core` or `public` (`[R4-LATERAL]`), except along an explicit `[[tool.bynat_architecture.allowed_edges]]` delegation entry where the core imports models only under `if TYPE_CHECKING:`.
- `core` imports `models`, `_internal`, `_types`, and only the explicitly declared `[[tool.bynat_architecture.allowed_edges]]` entries below.

## 3. Documented `[[tool.bynat_architecture.allowed_edges]]` (Current Snapshot)

Source of truth: `[[tool.bynat_architecture.allowed_edges]]` in `pyproject.toml`.

| Package | Importer | Target | Rationale |
|---|---|---|---|
| `_accessors` | `_accessors.dataframe` | `_accessors._binding` | Wrapper factories & signature adaptation |
| `_accessors` | `_accessors.dataframe` | `_accessors._export_glue` | Export delegation helpers |
| `_accessors` | `_accessors.dataframe` | `_accessors._profile_dispatch` | Profile output-type adaptation |
| `validation` | `validation._core` | `validation._evaluators` | Core rule orchestration -> individual rule evaluators |
| `validation` | `validation._core` | `validation._schema` | Core validation -> schema compilation |
| `validation` | `validation.results` | `validation._reporting` | Public result models delegate formatting & `failed_rows` to `_reporting` (`TYPE_CHECKING` back-reference only) |
| `caching` | `caching._persistence` | `caching._migration` | Load orchestration -> one-time legacy JSON migration |
| `caching` | `caching._persistence` | `caching._storage` | Load/save orchestration -> SQLite storage backend |
| `caching` | `caching._migration` | `caching._storage` | Legacy migration -> SQLite insert/marker backend |
| `cleaning` | `cleaning.base` | `cleaning._columns` | `BaseData` facade -> column transformations |
| `cleaning` | `cleaning.base` | `cleaning._stats` | `BaseData` facade -> stats/outlier/imputation core |
| `cleaning` | `cleaning.base` | `cleaning._text` | `BaseData` facade -> text extraction/categorization |
| `cleaning` | `cleaning.base` | `cleaning._writers` | `BaseData` facade -> JSON/SQL export writers |
| `cleaning` | `cleaning.base` | `cleaning.io` | `BaseData` / `CsvFile` / `JsonFile` -> loaders & exporters |
| `cleaning.enrich` | `cleaning.enrich._currency` | `cleaning.enrich._engine` | Currency enrichment -> shared cached map engine |
| `cleaning.enrich` | `cleaning.enrich._geocode` | `cleaning.enrich._engine` | Geocoding enrichment -> shared cached map engine |
| `cleaning.enrich` | `cleaning.enrich._nlp` | `cleaning.enrich._engine` | NLP enrichment -> shared cached map engine |
| `cleaning.enrich` | `cleaning.enrich._translate` | `cleaning.enrich._engine` | Translation enrichment -> shared cached map engine |

### Adding a New `allowed_edges` Entry
Add an entry to `pyproject.toml` and mirror it in the table above:

```toml
[[tool.bynat_architecture.allowed_edges]]
from = "bynat.<domain>.<importer>"
to = "bynat.<domain>.<target>"
reason = "Why this directional edge is required and remains acyclic."
```
