import textwrap
import tomllib
from pathlib import Path

import pytest

import bynat
from tools import check_architecture

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_DIR = Path(bynat.__file__).resolve().parent


def _write_tree(base: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")
    return base / "bynat"


def test_architecture_checker_reports_zero_violations() -> None:
    assert PACKAGE_DIR.is_dir()
    assert (
        check_architecture.check_paths(
            [PACKAGE_DIR], config_path=REPO_ROOT / "pyproject.toml"
        )
        == []
    )


def test_architecture_checker_self_tests_pass() -> None:
    assert check_architecture.run_self_tests() == 0


def test_pyproject_has_no_module_specific_architecture_config() -> None:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    section = data["tool"]["bynat_architecture"]
    assert set(section.keys()) == {"package_root"}
    cfg = check_architecture.ArchitectureConfig()
    for removed in (
        "accessor_packages",
        "shared_internal_roots",
        "leaf_modules",
        "model_modules",
        "core_modules",
        "path_pinned_modules",
        "allowed_edges",
        "allowed_private_attrs",
    ):
        assert removed not in section
        assert not hasattr(cfg, removed)


def test_future_subpackage_governed_by_general_rules_without_module_config(
    tmp_path: Path,
) -> None:
    pyproject = """
        [tool.bynat_architecture]
        package_root = "bynat"
    """
    base_files = {
        "pyproject.toml": pyproject,
        "bynat/__init__.py": "__all__ = []\n",
        "bynat/_internal/__init__.py": "__all__ = []\n",
        "bynat/_accessors/__init__.py": "__all__ = []\n",
        "bynat/analytics/__init__.py": "__all__ = []\n",
        "bynat/metrics/__init__.py": "from .score import score\n__all__ = ['score']\n",
        "bynat/metrics/_types.py": "__all__ = ['MetricValue']\nMetricValue = float\n",
        "bynat/metrics/models.py": """
            from ._formatting import format_metric
            __all__ = ["MetricResult"]
            class MetricResult:
                def __init__(self, value: float) -> None:
                    self._raw = value
                def render(self) -> str:
                    return format_metric(self._raw)
                @classmethod
                def _from_trusted(cls, value: float) -> "MetricResult":
                    return cls(value)
                @classmethod
                def _secret(cls) -> None:
                    return None
        """,
        "bynat/metrics/_formatting.py": """
            from typing import TYPE_CHECKING
            from ._types import MetricValue
            if TYPE_CHECKING:
                from .models import MetricResult
            __all__ = ["format_metric"]
            def format_metric(value: MetricValue) -> str:
                return f"{value:.2f}"
        """,
        "bynat/metrics/_compute.py": """
            from ._types import MetricValue
            from .models import MetricResult
            __all__ = ["compute_score"]
            def compute_score(a: float) -> MetricValue:
                _ = MetricResult._from_trusted(a)
                return a
        """,
        "bynat/metrics/_eval.py": """
            from ._compute import compute_score
            __all__ = ["evaluate"]
            def evaluate(a: float) -> float:
                return compute_score(a)
        """,
        "bynat/metrics/score.py": """
            from ._eval import evaluate
            __all__ = ["score"]
            def score(a: float) -> float:
                return evaluate(a)
        """,
        "bynat/metrics/report.py": """
            from .score import score
            __all__ = ["render_score"]
            def render_score(a: float) -> float:
                return score(a)
        """,
    }

    clean_root = _write_tree(tmp_path / "clean", base_files)
    assert check_architecture.check_paths([clean_root]) == []

    # 1. Upward core -> public is rejected without any allowlist.
    upward_root = _write_tree(
        tmp_path / "upward_core",
        {
            **base_files,
            "bynat/metrics/_eval.py": """
                from .score import score
                __all__ = ["evaluate"]
                def evaluate(a: float) -> float:
                    return score(a)
            """,
        },
    )
    assert any(
        f.startswith("[R4-LATERAL]") for f in check_architecture.check_paths([upward_root])
    )

    # 2. Impure model (runtime dependency on impure core) becomes public,
    #    so core -> models is rejected as upward [R4-LATERAL].
    impure_model_root = _write_tree(
        tmp_path / "impure_model",
        {
            **base_files,
            "bynat/metrics/models.py": """
                from ._other_eval import assist
                __all__ = ["MetricResult"]
                class MetricResult:
                    def __init__(self, value: float) -> None:
                        self._raw = value
                    def render(self) -> float:
                        return assist(self._raw)
                    @classmethod
                    def _from_trusted(cls, value: float) -> "MetricResult":
                        return cls(value)
                    @classmethod
                    def _secret(cls) -> None:
                        return None
            """,
            "bynat/metrics/_other_eval.py": """
                from ._helper import step
                __all__ = ["assist"]
                def assist(a: float) -> float:
                    return step(a)
            """,
            "bynat/metrics/_helper.py": """
                __all__ = ["step"]
                def step(a: float) -> float:
                    return a + 1.0
            """,
        },
    )
    assert any(
        f.startswith("[R4-LATERAL]")
        for f in check_architecture.check_paths([impure_model_root])
    )

    # 3. Core <-> core cycle is still rejected.
    cycle_root = _write_tree(
        tmp_path / "cycle",
        {
            **base_files,
            "bynat/metrics/_compute.py": """
                from ._eval import evaluate
                __all__ = ["compute_score"]
                def compute_score(a: float) -> float:
                    return evaluate(a)
            """,
        },
    )
    assert any(
        f.startswith("[R4-CYCLE]") for f in check_architecture.check_paths([cycle_root])
    )

    # 4. Public caller using private classmethod factory is rejected.
    public_priv_root = _write_tree(
        tmp_path / "public_priv",
        {
            **base_files,
            "bynat/metrics/score.py": """
                from ._eval import evaluate
                from .models import MetricResult
                __all__ = ["score"]
                def score(a: float) -> float:
                    _ = MetricResult._from_trusted(a)
                    return evaluate(a)
            """,
        },
    )
    assert any(
        f.startswith("[R4-PRIVATE-ATTR]")
        for f in check_architecture.check_paths([public_priv_root])
    )

    # 5. Cross-package core caller using private classmethod factory is rejected.
    cross_pkg_root = _write_tree(
        tmp_path / "cross_pkg_priv",
        {
            **base_files,
            "bynat/analytics/_insights.py": """
                from bynat.metrics.models import MetricResult
                __all__ = ["inspect"]
                def inspect(a: float) -> object:
                    return MetricResult._from_trusted(a)
            """,
        },
    )
    assert any(
        f.startswith("[R4-PRIVATE-ATTR]")
        for f in check_architecture.check_paths([cross_pkg_root])
    )

    # 6. Private instance field access and non-constructor classmethod are rejected.
    instance_priv_root = _write_tree(
        tmp_path / "instance_priv",
        {
            **base_files,
            "bynat/metrics/_compute.py": """
                from .models import MetricResult
                __all__ = ["compute_score"]
                def compute_score(res: MetricResult) -> float:
                    MetricResult._secret()
                    return res._raw
            """,
        },
    )
    priv_findings = [
        f
        for f in check_architecture.check_paths([instance_priv_root])
        if f.startswith("[R4-PRIVATE-ATTR]")
    ]
    assert len(priv_findings) == 2

    # 7. Renaming a model module (models.py -> schemas.py) still passes with 0 config changes.
    renamed_model_files = {
        k: v for k, v in base_files.items() if k != "bynat/metrics/models.py"
    }
    renamed_model_files["bynat/metrics/schemas.py"] = base_files["bynat/metrics/models.py"]
    renamed_model_files["bynat/metrics/_formatting.py"] = base_files[
        "bynat/metrics/_formatting.py"
    ].replace("from .models import", "from .schemas import")
    renamed_model_files["bynat/metrics/_compute.py"] = base_files[
        "bynat/metrics/_compute.py"
    ].replace("from .models import", "from .schemas import")
    renamed_model_root = _write_tree(tmp_path / "renamed_model", renamed_model_files)
    assert check_architecture.check_paths([renamed_model_root]) == []

    # 8. Renaming/adding a private top-level adapter package enforces [R2] without config.
    renamed_adapter_root = _write_tree(
        tmp_path / "renamed_adapter",
        {
            **base_files,
            "bynat/_adapters/__init__.py": "__all__ = []\n",
            "bynat/_adapters/frame.py": """
                from bynat.metrics.score import score
                __all__ = ["run"]
                def run(a: float) -> float:
                    return score(a)
            """,
        },
    )
    assert any(
        f.startswith("[R2]")
        for f in check_architecture.check_paths([renamed_adapter_root])
    )

    # 9. Leaf types.py importing from its own package enforces [R4-LAYER] without config.
    leaf_types_root = _write_tree(
        tmp_path / "leaf_types",
        {
            **base_files,
            "bynat/metrics/types.py": """
                from ._compute import compute_score
                __all__ = ["MetricAlias"]
                MetricAlias = float
                _ = compute_score
            """,
        },
    )
    assert any(
        f.startswith("[R4-LAYER]")
        for f in check_architecture.check_paths([leaf_types_root])
    )


def test_mcp_external_consumer_boundary(tmp_path: Path) -> None:
    base_files = {
        "pyproject.toml": '[tool.bynat_architecture]\npackage_root = "bynat"\n',
        "bynat/__init__.py": "__all__ = []\n",
        "bynat/_internal/__init__.py": "def helper():\n    return 1\n__all__ = ['helper']\n",
        "bynat/_accessors/__init__.py": "class Acc:\n    pass\n__all__ = ['Acc']\n",
        "bynat/cleaning/__init__.py": "from .base import BaseData\n__all__ = ['BaseData']\n",
        "bynat/cleaning/base.py": "class BaseData:\n    pass\n__all__ = ['BaseData']\n",
        "bynat/cleaning/_stats.py": "def fill():\n    return 1\n__all__ = ['fill']\n",
        "bynat/_mcp/__init__.py": "from .server import main\n__all__ = ['main']\n",
        "bynat/_mcp/_types.py": "MAX_ROWS = 500\n__all__ = ['MAX_ROWS']\n",
        "bynat/_mcp/_cleaning.py": (
            "from bynat.cleaning import BaseData\n"
            "from ._types import MAX_ROWS\n"
            "__all__ = ['run']\n"
            "def run():\n    return BaseData, MAX_ROWS\n"
        ),
        "bynat/_mcp/server.py": (
            "from ._cleaning import run\n"
            "__all__ = ['main']\n"
            "def main():\n    return run()\n"
        ),
    }
    clean_root = _write_tree(tmp_path / "mcp_clean", base_files)
    assert check_architecture.check_paths([clean_root]) == []

    private_root = _write_tree(
        tmp_path / "mcp_private",
        {
            **base_files,
            "bynat/_mcp/_cleaning.py": (
                "from bynat.cleaning._stats import fill\n"
                "__all__ = ['run']\n"
                "def run():\n    return fill()\n"
            ),
        },
    )
    assert any(
        f.startswith("[R2-MCP]")
        for f in check_architecture.check_paths([private_root])
    )

    server_pd_root = _write_tree(
        tmp_path / "mcp_server_pd",
        {
            **base_files,
            "bynat/_mcp/server.py": (
                "import pandas as pd\n"
                "from ._cleaning import run\n"
                "__all__ = ['main']\n"
                "def main():\n    return pd, run()\n"
            ),
        },
    )
    assert any(
        f.startswith("[R2-MCP]")
        for f in check_architecture.check_paths([server_pd_root])
    )

    reverse_root = _write_tree(
        tmp_path / "mcp_reverse",
        {
            **base_files,
            "bynat/cleaning/base.py": (
                "from bynat._mcp import main\n"
                "class BaseData:\n    pass\n"
                "__all__ = ['BaseData']\n"
            ),
        },
    )
    assert any(
        f.startswith("[R2-MCP]")
        for f in check_architecture.check_paths([reverse_root])
    )
