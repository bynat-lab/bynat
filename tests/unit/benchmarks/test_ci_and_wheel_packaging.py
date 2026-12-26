"""Regression tests for CI branch policies and wheel verification packaging."""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
REPO_ROOT = Path(
    os.environ.get("BYNAT_VERIFY_REPO_ROOT") or Path(__file__).resolve().parents[3]
)


def _extract_block(text: str, pattern: str, indent_stop: str) -> str | None:
    lines = text.splitlines()
    start = next(
        (i + 1 for i, ln in enumerate(lines) if re.match(pattern, ln)),
        None,
    )
    if start is None:
        return None
    out: list[str] = []
    for ln in lines[start:]:
        if ln.strip() and not ln.startswith(indent_stop) and not ln.startswith("#"):
            break
        out.append(ln)
    return "\n".join(out)


def test_push_triggered_workflows_restrict_branches_to_main_and_dev() -> None:
    workflows_dir = REPO_ROOT / ".github" / "workflows"
    workflow_files = sorted(workflows_dir.glob("*.yml"))
    names = {path.name for path in workflow_files}
    assert {"test.yml", "benchmark-reproducibility.yml"} <= names

    for wf_path in workflow_files:
        text = wf_path.read_text(encoding="utf-8")
        on_block = _extract_block(text, r"^on:\s*$", " ")
        assert on_block is not None, f"{wf_path.name} missing top-level on: block"
        push_block = _extract_block(on_block, r"^\s{2}push:\s*$", "    ")
        if push_block is None:
            continue
        assert re.search(r"^\s{4}branches:\s*\[main,\s*dev\]\s*$", push_block, re.M), (
            f"{wf_path.name} push trigger must restrict branches to [main, dev]"
        )

    bench_wf = (workflows_dir / "benchmark-reproducibility.yml").read_text("utf-8")
    concurrency = _extract_block(bench_wf, r"^concurrency:\s*$", " ")
    assert concurrency is not None
    assert re.search(r"^\s{2}cancel-in-progress:\s*true\s*$", concurrency, re.M)


def test_verify_installed_wheel_testroot_includes_benchmark_compare(
    tmp_path: Path,
) -> None:
    script_path = REPO_ROOT / "tools" / "verify_installed_wheel.py"
    spec = importlib.util.spec_from_file_location("verify_installed_wheel", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    source_root = tmp_path / "src"
    (source_root / "tests").mkdir(parents=True)
    (source_root / "tests" / "test_dummy.py").write_text("", encoding="utf-8")
    (source_root / "pyproject.toml").write_text("", encoding="utf-8")
    for relative in mod.TEST_TOOLING:
        tooling_path = source_root / relative
        tooling_path.parent.mkdir(parents=True, exist_ok=True)
        tooling_path.write_text("", encoding="utf-8")
    compare_dir = source_root / "benchmarks" / "compare"
    (compare_dir / "fixtures").mkdir(parents=True)
    for rel, body in (
        ("__init__.py", ""),
        ("datasets.py", ""),
        ("fixtures/manifest.json", "{}"),
    ):
        (compare_dir / rel).write_text(body, encoding="utf-8")

    scratch = tmp_path / "scratch"
    scratch.mkdir()
    testroot = mod._prepare_test_root(scratch, source_root)
    assert (testroot / "benchmarks" / "compare" / "datasets.py").is_file()
    assert (testroot / "benchmarks" / "compare" / "fixtures" / "manifest.json").is_file()
