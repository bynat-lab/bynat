# Releasing bynat

`<version>` means the version being released. Replace it with the actual release version in every command before running it.

## 1. Before you dispatch

Publishing is manual only. Nothing is automatically published when a Git tag is created or a GitHub Release is created. The release must be explicitly dispatched through GitHub Actions.

Complete every precondition before dispatching:

- [ ] The dry run on the release branch completed successfully.
- [ ] Its verifier printed exactly: `Verified 1 sdist and 32 native wheels`.
- [ ] `version` in `pyproject.toml` contains the new release version and is bumped in one place only.
- [ ] `CHANGELOG.md` contains an entry under that version.
- [ ] The platform table in `README.md` matches the actual matrix in `.github/workflows/publish.yml`.

A successful build alone is not sufficient.

## 2. Publish

The actual publishing procedure is intentionally manual:

1. Merge the release branch into `main`.
2. Confirm that `pyproject.toml` on `main` contains the intended release version.
3. Open GitHub Actions.
4. Select the `Publish to PyPI` workflow.
5. Click `Run workflow`.
6. Select branch `main`.
7. Leave `dry_run` unchecked to authorize the actual publication.

The `verify_artifacts` job must pass before the `publish` job runs. The verifier must confirm one sdist and 32 native wheels. A green workflow or build without the expected verifier output is NOT a successful release. Do not treat a successful build job as proof that publication is safe.

## 3. Verify the release from outside

Perform these checks after every release.

### A. Confirm the PyPI file count

- [ ] **Purpose:** Confirm that PyPI hosts the full release artifact set (1 sdist and 32 native wheels).

```bash
curl -s https://pypi.org/pypi/bynat/json | python -c "import json,sys; d=json.load(sys.stdin); print(len(d['releases']['<version>']))"
```

- **Expected result:** `33` (one sdist and 32 native wheels).

### B. Confirm prebuilt wheel resolution

- [ ] **Purpose:** Confirm that pip resolves prebuilt binary wheels for Linux, macOS (arm64), and Windows without falling back to a source build. Passing `--only-binary=:all:` ensures pip cannot silently fall back to building from source.

```bash
pip download --only-binary=:all: --no-deps --platform manylinux_2_28_x86_64 --python-version 3.11 --implementation cp bynat==<version>
```

```bash
pip download --only-binary=:all: --no-deps --platform macosx_11_0_arm64 --python-version 3.11 --implementation cp bynat==<version>
```

```bash
pip download --only-binary=:all: --no-deps --platform win_amd64 --python-version 3.11 --implementation cp bynat==<version>
```

- **Expected result:** For each command, a `.whl` file is downloaded and no `.tar.gz` source archive is selected.

### C. Confirm native extension loading from a clean installation

- [ ] **Purpose:** Confirm that a clean installation loads `bynat` from the environment's `site-packages` and that its native extension loaded successfully.

Unix/macOS:

```bash
python3 -m venv .venv-release-check
source .venv-release-check/bin/activate
```

Windows (PowerShell):

```powershell
python -m venv .venv-release-check
.venv-release-check\Scripts\Activate.ps1
```

Install and verify:

```bash
pip install bynat==<version>
```

```bash
python -c "import bynat; from bynat._internal import native_kernels as nk; assert 'site-packages' in bynat.__file__; assert nk.NATIVE_AVAILABLE is True; assert nk.NATIVE_LOAD_STATUS == 'loaded'; assert nk.NATIVE_LOAD_ERROR is None"
```

- **Expected result:** Exits `0` with no assertion error.

### D. Confirm Alpine musllinux wheel selection

- [ ] **Purpose:** Confirm that pip selects a compatible musllinux wheel rather than attempting a native source build. Alpine has no compiler by default.

```bash
docker run --rm python:3.11-alpine sh -c "pip install bynat==<version> && python -c 'import bynat; from bynat._internal import native_kernels as nk; print(nk.NATIVE_LOAD_STATUS)'"
```

- **Expected result:** `loaded`.

### E. Confirm the source-build path

- [ ] **Purpose:** Confirm that installing from the source distribution compiles and loads the native kernels when a C++20 compiler and CMake are available. A bare `python:3.11-slim` image lacks a C++20 compiler and CMake, so running only `pip install --no-binary bynat bynat==<version>` in bare `python:3.11-slim` would fall back to pure Python instead of compiling native kernels.

```bash
docker run --rm python:3.11-slim sh -c "apt-get update && apt-get install -y --no-install-recommends build-essential cmake && BYNAT_REQUIRE_NATIVE=1 pip install --no-cache-dir --no-binary bynat bynat==<version> && python -c 'import bynat; from bynat._internal import native_kernels as nk; assert nk.NATIVE_AVAILABLE is True; assert nk.NATIVE_LOAD_STATUS == \"loaded\"; assert nk.NATIVE_LOAD_ERROR is None; print(nk.NATIVE_LOAD_STATUS)'"
```

- **Expected result:** Installation succeeds, the native extension is compiled, and the command prints `loaded`.

### F. Confirm the pure-Python fallback path

- [ ] **Purpose:** Confirm that installing from the source distribution without a C++ compiler falls back cleanly to pure Python and imports successfully.

```bash
docker run --rm python:3.11-slim sh -c "(! command -v g++ && ! command -v clang++) && BYNAT_REQUIRE_NATIVE=0 pip install --no-cache-dir --no-binary bynat bynat==<version> && python -c 'import bynat; from bynat._internal import native_kernels as nk; assert nk.NATIVE_AVAILABLE is False; assert nk.NATIVE_LOAD_STATUS == \"unavailable\"; assert nk.NATIVE_LOAD_ERROR is None; print(nk.NATIVE_AVAILABLE, nk.NATIVE_LOAD_STATUS)'"
```

- **Expected result:** Installation succeeds, `bynat` imports successfully, `NATIVE_AVAILABLE` is `False`, and the command prints `False unavailable`.

## 4. If something is wrong

A published PyPI version cannot be unpublished or deleted as if it had never existed. Never reuse a version number.

The only remedies are:

1. Yank the affected release.
2. Fix the problem.
3. Publish a new patch version.

To yank the affected release:

```bash
twine yank bynat <version> -r pypi
```

Yanking does not remove already downloaded files or completely erase the release. Fix and verify the wheel set before publishing the patch release.
