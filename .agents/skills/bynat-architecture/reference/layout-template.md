# Subpackage Layout Templates

> **Living template:** These layouts are reusable templates and illustrative conventions, not frozen file lists. New domain subpackages, nested capabilities, and helper modules are discovered automatically from their directory structure and naming (`tools/check_architecture.py`), with deliberate exceptions/classifications recorded in `[tool.bynat_architecture]` in `pyproject.toml`.

## 1. Standard Domain Subpackage

```text
bynat/<domain>/
├── __init__.py          # Curates intentional public __all__ exports
├── <facade>.py          # Thin public entry point(s); full docstrings; delegates to _core
├── results.py           # Optional public result/report dataclasses (depends only on _internal/_types, or declared delegation edges)
├── rules.py             # Optional public config/rule models (depends only on _internal/_types)
├── _types.py            # Leaf module: TypeAliases, Literals, DEFAULT_* constants (no package imports; list in leaf_modules)
├── _core.py             # Private core orchestration (shared by facade and bynat._accessors)
├── _<subcore>.py        # Optional documented lower-layer core (declare directional edge in [[tool.bynat_architecture.allowed_edges]])
└── _internal/
    ├── __init__.py      # Re-exports canonical non-underscore helper names in __all__
    ├── <topic_a>.py     # Single-responsibility helpers with explicit __all__
    └── <topic_b>.py     # Distinct filename not duplicated in any other _internal/; acyclic sibling _internal imports allowed
```

**Single-helper-module variant**: When a subpackage needs only one private helper file, use `_internal.py` instead of an `_internal/` directory with one file.

## 2. Nested Capability Subpackage

Use a nested subpackage only when a coherent capability cluster has multiple modules with distinct dependencies/change reasons (for example `bynat/cleaning/enrich/`):

```text
bynat/<parent>/
├── __init__.py
├── <parent_facade>.py
├── _<parent_core>.py
├── _internal/
│   ├── __init__.py
│   └── <parent_helper>.py      # May be imported by <parent> and <parent>.<capability>
└── <capability>/
    ├── __init__.py             # Public provider/contract exports for this capability
    ├── contracts.py / providers.py
    ├── _engine.py              # Shared capability core (declare edge _<feature> -> _engine in [[tool.bynat_architecture.allowed_edges]])
    ├── _<feature>.py           # Feature core imported by <parent_facade> and _accessors
    └── _internal/
        ├── __init__.py
        └── <cap_helper>.py     # Owned strictly by <parent>.<capability>; parent must NOT import it
```

## 3. Declaring an Allowed Core/Delegation Edge (`pyproject.toml`)

When a core module delegates to a lower core module (or a model delegates to a private reporting core with `TYPE_CHECKING`-only back-references), declare the directional edge with a rationale in `pyproject.toml`:

```toml
[[tool.bynat_architecture.allowed_edges]]
from = "bynat.<domain>.<importer>"
to = "bynat.<domain>.<target>"
reason = "Concise architectural rationale for this acyclic directional edge."
```

### Key Placement Invariants
- Never place a generic `utils.py`, `helpers.py`, `common.py`, `misc.py`, or `shared.py` at any level.
- Never place a `_<name>.py` file beside a `<name>.py` file in the same directory.
- Never import `<capability>._internal` from `<parent>` or from sibling subpackages.
- Always declare `__all__` in every `_internal/*.py` and `__init__.py`.
