"""Check that agents see the public checkout API without private imports."""

import inspect
import json
import os
import re
from pathlib import Path

import pandas as pd
import pytest

import bynat
from bynat.cleaning import enrich, io

ROOT = Path(
    os.environ.get("BYNAT_VERIFY_SOURCE_ROOT", Path(__file__).resolve().parents[3])
)
pytestmark = pytest.mark.integration


def test_agent_api_matches_public_interface():
    api = json.loads((ROOT / "docs/agent-api.json").read_text(encoding="utf-8"))
    assert api["source"] == "checkout"
    accessor = pd.DataFrame().bynat
    names = {name for name in dir(accessor) if not name.startswith("_")}
    assert set(api["accessor"]) == names
    assert api["accessor"]["cache_manager"]["kind"] == "property"
    for name, entry in api["accessor"].items():
        if entry["kind"] == "method":
            signature = inspect.signature(getattr(accessor, name))
            assert [p["name"] for p in entry["parameters"]] == list(
                signature.parameters
            )

    for module in (
        bynat,
        bynat.cleaning,
        bynat.analytics,
        bynat.validation,
        bynat.profiling,
        bynat.caching,
        io,
        enrich,
    ):
        assert api["exports"][module.__name__] == sorted(module.__all__)
        for name in module.__all__:
            if inspect.isfunction(getattr(module, name)):
                assert f"{module.__name__}.{name}" in api["functions"]


def test_agent_api_describes_calling_conventions():
    api = json.loads((ROOT / "docs/agent-api.json").read_text(encoding="utf-8"))
    params = {p["name"]: p for p in api["accessor"]["fill_missing"]["parameters"]}
    assert params["target_cols"]["kind"] == "VAR_POSITIONAL"
    assert params["hierarchy_cols"]["kind"] == "KEYWORD_ONLY"
    assert params["hierarchy_cols"]["default"] is None
    assert params["inplace"]["default"] is False
    assert "median" in params["strategy"]["choices"]
    path, kwargs = api["functions"]["bynat.read_csv"]["parameters"]
    assert path["required"] and "default" not in path
    assert kwargs["kind"] == "VAR_KEYWORD" and not kwargs["required"]


def test_llms_index_points_to_checkout_docs():
    index = (ROOT / "llms.txt").read_text(encoding="utf-8")
    assert index.startswith("# bynat\n\n> ")
    targets = re.findall(r"^- \[[^\]]+\]\(([^)]+)\)", index, re.MULTILINE)
    assert "docs/agent-api.json" in targets
    assert ".agents/skills/bynat-cleaning/SKILL.md" in targets
    for target in targets:
        path, _, anchor = target.partition("#")
        document = ROOT / path
        assert document.is_file(), target
        if anchor:
            headings = re.findall(
                r"^#+ (.+)$", document.read_text(encoding="utf-8"), re.MULTILINE
            )
            assert anchor in {
                heading.lower().replace(" ", "-") for heading in headings
            }, target
