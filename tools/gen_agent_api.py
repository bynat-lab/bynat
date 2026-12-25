"""Generate docs/agent-api.json from this checkout with python -m tools.gen_agent_api."""

import argparse
import inspect
import json
import tomllib
from pathlib import Path
from typing import Literal, get_args, get_origin

import pandas as pd

import bynat
from bynat.cleaning import enrich, io

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/agent-api.json"


def parameter_info(param: inspect.Parameter) -> dict:
    has_default = param.default is not param.empty
    data = {
        "name": param.name,
        "kind": param.kind.name,
        "required": not has_default
        and param.kind not in (param.VAR_POSITIONAL, param.VAR_KEYWORD),
    }
    if has_default:
        data["default"] = param.default
    if get_origin(param.annotation) is Literal:
        data["choices"] = get_args(param.annotation)
    return data


def describe(member, kind: str) -> dict:
    summary = (inspect.getdoc(member) or "").split("\n\n", 1)[0]
    entry: dict[str, object] = {"kind": kind, "summary": " ".join(summary.split())}
    if kind != "property":
        entry["parameters"] = [
            parameter_info(p) for p in inspect.signature(member).parameters.values()
        ]
    return entry


def build_reference() -> dict:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    modules = (
        bynat,
        bynat.analytics,
        bynat.caching,
        bynat.cleaning,
        enrich,
        io,
        bynat.profiling,
        bynat.validation,
    )
    accessor = pd.DataFrame().bynat
    members = {}
    for name, member in sorted(vars(type(accessor)).items()):
        if name.startswith("_"):
            continue
        if isinstance(member, property):
            members[name] = describe(member, "property")
        elif callable(member):
            members[name] = describe(getattr(accessor, name), "method")
    return {
        "schema_version": 1,
        "source": "checkout",
        "project_version": project["version"],
        "requires_python": project["requires-python"],
        "exports": {module.__name__: sorted(module.__all__) for module in modules},
        "functions": {
            f"{module.__name__}.{name}": describe(func, "function")
            for module in modules
            for name in sorted(module.__all__)
            if inspect.isfunction(func := getattr(module, name))
        },
        "accessor": members,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Fail if the tracked JSON is stale."
    )
    args = parser.parse_args()
    content = (
        json.dumps(build_reference(), ensure_ascii=False, indent=2, allow_nan=False)
        + "\n"
    )
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
            print("Regenerate docs/agent-api.json with python -m tools.gen_agent_api")
            return 1
    else:
        OUTPUT.write_text(content, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
