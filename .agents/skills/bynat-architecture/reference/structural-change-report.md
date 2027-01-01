# Structural Change & Architecture Audit Report Template

Use this template when reporting an architectural refactor, module split/promotion, or compliance audit.

## 1. Summary & Scope
- **Trigger / Problem**: Why the structural change or audit was needed.
- **Affected packages / layers**: Exact packages (`bynat.<pkg>`) and layers (`public`, `model`, `core`, `_internal`, `_types`, `_accessors`) touched.
- **Rollback**: How to revert without changing public APIs or `__all__`.

## 2. Inventory of Structural Changes
| Action | Source Path / Symbol | Destination Path / Symbol | Layer Change | Rule Satisfied |
|---|---|---|---|---|
| e.g. Promote / Extract / Rename | `...` | `...` | `... -> ...` | e.g. R3 / R4-LATERAL / NAMING |

## 3. Public Surface & Contract Preservation
- `bynat.__all__` and subpackage `__all__` unchanged during internal refactors (or deliberate product-approved export change documented across `__all__`, `docs/ARCHITECTURE_CONSTITUTION.md`, `README.md`, and contract tests).
- Pinned paths & `__module__` verified (`path_pinned_modules` in `[tool.bynat_architecture]`, e.g. `read_csv.__module__ == "bynat.cleaning.io"`).
- `BaseData` / `df.bynat` signature and `inplace` parity preserved.
- `[tool.bynat_architecture]` and tool scopes in `pyproject.toml`, `tools/check_architecture.py` (`--self-test` if checker changed), CI, and `docs/ARCHITECTURE_CONSTITUTION.md` updated in sync.

## 4. Verification Evidence
Record the exact commands executed and observed results (`VERIFIED`, `FAILED`, `NOT RUN`):

1. `.venv-check\Scripts\python.exe tools/check_architecture.py --self-test` — `<status + summary>`
2. `.venv-check\Scripts\python.exe tools/check_architecture.py` — `<status + violation count / list>`
3. `.venv-check\Scripts\python.exe tools/check_name_collisions.py bynat` — `<status>`
4. `.venv-check\Scripts\python.exe -m pytest` — `<status + count>`
5. `.venv-check\Scripts\ruff.exe check bynat tests tools` — `<status>`
6. `.venv-check\Scripts\ruff.exe format --check bynat tests tools` — `<status>`
7. `.venv-check\Scripts\mypy.exe` — `<status>`
8. `.venv-check\Scripts\interrogate.exe bynat` — `<status>`
9. `.venv-check\Scripts\python.exe tools/gen_accessor_stub.py --check` — `<status>`
10. `.venv-check\Scripts\python.exe tools/verify_installed_wheel.py` — `<status>`

## 5. Remaining Limitations / Follow-ups
- List any pre-existing or deferred violations not in scope for this change with exact `[RULE]` and `file:line`.
