# Releasing bynat

Throughout this document, `<version>` means the version being released.

## 1. Before you dispatch

Publishing `bynat` to PyPI is manual only:

- Nothing publishes automatically when a Git tag is created.
- Nothing publishes automatically when a GitHub Release is created.
- Publishing requires manually dispatching the `Publish to PyPI` workflow (`.github/workflows/publish.yml`).

Complete this checklist before dispatching a release:

- [ ] The dry run on the release branch finished successfully, and its verifier printed exactly `Verified 1 sdist and 32 native wheels`.
- [ ] The `version` field in `pyproject.toml` has been updated to `<version>` and is defined in one place only.
- [ ] `CHANGELOG.md` contains a release entry under `## [<version>]`.
- [ ] The prebuilt-wheel platform table in `README.md` matches the actual build matrix in `.github/workflows/publish.yml`.
- [ ] All changes required for the release have been reviewed and the release branch is ready to merge.

What each prerequisite protects against:

- **Dry run with exact verifier output:** confirms all 1 sdist and 32 native wheels build, pass `twine check --strict dist/*`, carry the expected metadata and native binary constraints, and do not leak `_native/` sources before anything is published.
- **Single `version` in `pyproject.toml`:** prevents mismatched version strings across packaging metadata and build outputs.
- **`CHANGELOG.md` entry under `## [<version>]`:** ensures the published version has documented release notes.
- **Platform table vs. build matrix:** prevents `README.md` from promising a wheel platform that `.github/workflows/publish.yml` does not build (or omitting one that it does).
- **Review and merge readiness:** avoids publishing incomplete or unreviewed changes to an immutable PyPI version.

Run these checks on `<release-branch>` before merging:

1. Check the current branch and working tree:

   ```bash
   git branch --show-current
   git status --short
   ```

   Expected result: `<release-branch>` and empty output (no uncommitted or untracked changes).

2. Read the version from `pyproject.toml` and confirm `version` is defined in one place only:

   ```bash
   python - <<'PY'
   import re
   import tomllib
   from pathlib import Path

   text = Path("pyproject.toml").read_text(encoding="utf-8")
   data = tomllib.loads(text)
   matches = re.findall(r"(?m)^version\s*=", text)
   assert len(matches) == 1, f"expected 1 version definition, found {len(matches)}"
   print(f"[project].version = {data['project']['version']}")
   PY
   ```

   Expected result: `[project].version = <version>` with no assertion error.

3. Inspect the `## [<version>]` section in `CHANGELOG.md`:

   ```bash
   python - <<'PY'
   import re
   from pathlib import Path

   version = "<version>"
   text = Path("CHANGELOG.md").read_text(encoding="utf-8")
   pattern = rf"(?ms)^## \[{re.escape(version)}\][^\n]*\n.*?(?=^## \[|\Z)"
   match = re.search(pattern, text)
   assert match, f"missing ## [{version}] section in CHANGELOG.md"
   print(match.group(0).strip())
   PY
   ```

   Expected result: prints the complete `## [<version>]` changelog section with no assertion error.

4. Compare the `### Prebuilt wheels` table in `README.md` with the `build_wheels` matrix in `.github/workflows/publish.yml`:

   ```bash
   python - <<'PY'
   import re
   from pathlib import Path

   readme = Path("README.md").read_text(encoding="utf-8")
   table_block = re.search(r"### Prebuilt wheels.*?(?=^### |\Z)", readme, re.S | re.M)
   assert table_block, "missing ### Prebuilt wheels section in README.md"
   readme_rows = [
       line.split("|")[1].strip()
       for line in table_block.group(0).splitlines()
       if line.startswith("|") and not line.startswith("| Platform") and not line.startswith("| ---")
   ]

   workflow = Path(".github/workflows/publish.yml").read_text(encoding="utf-8")
   matrix_block = re.search(r"^\s+matrix:\s*\n\s+include:\s*\n(.*?)(?=^\s+steps:)", workflow, re.S | re.M)
   assert matrix_block, "missing build_wheels matrix block in .github/workflows/publish.yml"
   matrix_names = re.findall(r"(?m)^\s+- name:\s+(.+)$", matrix_block.group(1))

   print(f"README rows ({len(readme_rows)}):")
   for row in readme_rows:
       print(f"  - {row}")
   print(f"Workflow matrix ({len(matrix_names)}):")
   for name in matrix_names:
       print(f"  - {name}")
   assert len(readme_rows) == 8 and len(matrix_names) == 8
   PY
   ```

   Expected result: both lists print 8 matching entries (Linux x86_64 manylinux, Linux aarch64/ARM64 manylinux, Linux x86_64 musllinux/Alpine, Linux aarch64/ARM64 musllinux/Alpine, macOS Apple silicon/ARM64, macOS Intel/x86_64, Windows x86_64, Windows ARM64) with no assertion error.

## 2. Publish

Follow this exact sequence to publish `<version>`:

1. Merge `<release-branch>` into `main`.
2. Switch to `main` and confirm that the version in `pyproject.toml` is exactly `<version>`.
3. Open GitHub Actions.
4. Select the workflow named `Publish to PyPI`.
5. Select `Run workflow`.
6. Select branch `main`.
7. Leave `dry_run` unchecked.
8. Dispatch the workflow.

Commands for steps 1 and 2:

```bash
git checkout main
git pull
git merge --no-ff <release-branch>
git push origin main

python - <<'PY'
import tomllib
from pathlib import Path

version = "<version>"
actual = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
assert actual == version, f"expected {version}, found {actual}"
print(f"Confirmed main version: {actual}")
PY
```

Expected result: `main` contains the merged release branch, is pushed to `origin`, and prints `Confirmed main version: <version>`.

What the `Publish to PyPI` workflow runs:

- `build_sdist` builds the source distribution, verifies its required files, forbidden prefixes, and metadata, and uploads the `release-sdist` artifact.
- `build_wheels` runs an 8-platform matrix (`linux-manylinux-x86_64`, `linux-manylinux-aarch64`, `linux-musllinux-x86_64`, `linux-musllinux-aarch64`, `macos-arm64`, `macos-x86_64`, `windows-amd64`, `windows-arm64`) producing 32 native wheels across CPython 3.11 through 3.14.
- `verify_artifacts` downloads all artifacts, runs `twine check --strict dist/*`, verifies the 1 sdist and 32 native wheels (including PEP 600 multi-tag manylinux and musllinux wheels, single native binary per wheel, no leaked `_native/` sources, `Requires-Dist: numpy>=1.26`, `Requires-Dist: pandas>=2.2`, and the `OS Independent` classifier), and prints `Verified 1 sdist and 32 native wheels.`.
- `publish` runs only when `github.event_name == 'workflow_dispatch' && inputs.dry_run == false` and after `verify_artifacts` succeeds. It runs in the `pypi` environment with `permissions: id-token: write`, executes `Download verified release artifacts`, then `Verify the distribution set before publishing` (pre-publish distribution guard and `twine check --strict dist/*`), and finally `Publish to PyPI` (`pypa/gh-action-pypi-publish@release/v1`).

Total distribution set uploaded to PyPI: 1 sdist + 32 native wheels = **33 distribution files**.

A green build without the verifier output "Verified 1 sdist and 32 native wheels" is NOT a successful release.

> **Warning:** Publishing to PyPI is irreversible in practice. Published versions and filenames cannot be overwritten or re-uploaded. Before dispatching, double-check the branch (`main`), the version (`<version>`), and that `dry_run` is unchecked.

## 3. Verify the release from outside

### A. Verify the PyPI release and uploaded files

Query the PyPI JSON API and assert that `<version>` has exactly 1 sdist and 32 wheels (33 files total):

```bash
python - <<'PY'
import json
import urllib.request

version = "<version>"
url = f"https://pypi.org/pypi/bynat/{version}/json"
with urllib.request.urlopen(url) as response:
    data = json.load(response)

assert data["info"]["version"] == version, f"expected {version}, got {data['info']['version']}"
urls = data["urls"]
sdists = [item["filename"] for item in urls if item["packagetype"] == "sdist"]
wheels = [item["filename"] for item in urls if item["packagetype"] == "bdist_wheel"]

for item in urls:
    print(item["filename"])

assert len(urls) == 33, f"expected 33 files, found {len(urls)}"
assert len(sdists) == 1, f"expected 1 sdist, found {len(sdists)}"
assert len(wheels) == 32, f"expected 32 wheels, found {len(wheels)}"
print(f"Verified PyPI release {version}: 1 sdist and 32 wheels (33 files total).")
PY
```

Expected result: prints all 33 filenames and finishes with `Verified PyPI release <version>: 1 sdist and 32 wheels (33 files total).` with no assertion error.

### B. Verify representative prebuilt wheel resolution

Run three separate downloads into separate output directories to confirm PyPI serves native wheels for Linux, Windows, and macOS:

1. Linux x86_64:

   ```bash
   python -m pip download --only-binary=:all: --no-deps --dest verify-linux \
     --platform manylinux_2_28_x86_64 --python-version 3.11 --implementation cp --abi cp311 \
     "bynat==<version>"
   ```

   Expected result: `pip` downloads a compatible `.whl` file into `verify-linux`, not the source distribution.

2. Windows x86_64:

   ```bash
   python -m pip download --only-binary=:all: --no-deps --dest verify-windows \
     --platform win_amd64 --python-version 3.11 --implementation cp --abi cp311 \
     "bynat==<version>"
   ```

   Expected result: `pip` downloads a compatible `.whl` file into `verify-windows`, not the source distribution.

3. macOS Apple silicon:

   ```bash
   python -m pip download --only-binary=:all: --no-deps --dest verify-macos \
     --platform macosx_11_0_arm64 --python-version 3.11 --implementation cp --abi cp311 \
     "bynat==<version>"
   ```

   Expected result: `pip` downloads a compatible `.whl` file into `verify-macos`, not the source distribution.

### C. Verify the source-build fallback on Alpine

Verify that installing from the source distribution works in a `python:3.12-alpine` container without a C++20 compiler, and that the pure-Python fallback produces the expected result:

```bash
docker run --rm python:3.12-alpine sh -c '
  python -m pip install --no-cache-dir --no-binary bynat "bynat==<version>" &&
  python -c "
import pandas as pd
import bynat
from bynat._internal import NATIVE_AVAILABLE, NATIVE_LOAD_ERROR, NATIVE_LOAD_STATUS

df = pd.DataFrame({\"a.b\": [1, 2], \"keep\": [\"x\", \"y\"]})
cleaned = df.bynat.rename_all_DOTS().bynat.drop_by_substring(\"a_\")
assert list(cleaned.columns) == [\"keep\"]
assert NATIVE_AVAILABLE is False, NATIVE_AVAILABLE
assert NATIVE_LOAD_STATUS == \"unavailable\", NATIVE_LOAD_STATUS
assert NATIVE_LOAD_ERROR is None, NATIVE_LOAD_ERROR
print(\"Verified Alpine sdist fallback:\", NATIVE_AVAILABLE, NATIVE_LOAD_STATUS, NATIVE_LOAD_ERROR)
"
'
```

Note: `bynat._internal.NATIVE_AVAILABLE`, `bynat._internal.NATIVE_LOAD_STATUS`, and `bynat._internal.NATIVE_LOAD_ERROR` are **internal diagnostics**, not public API.

Expected result: the source distribution builds and installs cleanly without a C++20 compiler, `import bynat` and the pure-Python DataFrame operation succeed, `NATIVE_AVAILABLE` is `False`, `NATIVE_LOAD_STATUS` is `'unavailable'`, `NATIVE_LOAD_ERROR` is `None`, and pure-Python behavior matches native results.

## 4. Release completion and failure handling

A release is complete only when all five criteria are true:

- The `Publish to PyPI` workflow succeeded on `main` with `dry_run` unchecked.
- `verify_artifacts` printed `Verified 1 sdist and 32 native wheels`.
- PyPI reports `<version>` with all 33 distribution files (1 sdist and 32 native wheels).
- Representative Linux, Windows, and macOS wheel downloads succeed with `.whl` files.
- The Alpine source-build fallback installs and imports cleanly with the expected internal diagnostic state.

Reusable release completion checklist:

- [ ] `Publish to PyPI` workflow succeeded on `main` (`dry_run` unchecked).
- [ ] `verify_artifacts` printed `Verified 1 sdist and 32 native wheels`.
- [ ] PyPI JSON check confirmed `<version>` with 1 sdist and 32 wheels (33 files).
- [ ] Representative wheel downloads succeeded for Linux (`verify-linux`), Windows (`verify-windows`), and macOS (`verify-macos`).
- [ ] Alpine source-build fallback installed, imported, ran cleanly, and reported `NATIVE_AVAILABLE=False`, `NATIVE_LOAD_STATUS='unavailable'`, `NATIVE_LOAD_ERROR=None`.

If any step fails:

- **Do not declare the release complete.**
- **Preserve evidence:** save the GitHub Actions run logs and the exact failing command and output.
- **Classify the failure:**
  - *Publishing failure:* build, `verify_artifacts`, pre-publish guard, or `pypa/gh-action-pypi-publish` failed before or during upload.
  - *Artifact availability failure:* PyPI is missing `<version>` or does not report all 33 files (1 sdist and 32 wheels).
  - *Wheel compatibility failure:* one or more representative `pip download --only-binary=:all:` checks fail to resolve a `.whl` file.
  - *Source-build fallback failure:* the Alpine `--no-binary bynat` install, import, DataFrame operation, or diagnostic check fails.
- **Respect PyPI immutability:** do **not** blindly rerun publishing or attempt to overwrite an already published version.
- **Fix forward:** prepare a corrected release with a new version number following project versioning policy, run the dry run and verification again, and publish the new version.
