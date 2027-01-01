"""Tests for the install-command contract of the lazy optional-import helper."""

import os
import re
import tomllib
from pathlib import Path

import pytest

from bynat.cleaning._internal import optional

ROOT = Path(
    os.environ.get("BYNAT_VERIFY_SOURCE_ROOT", str(Path(__file__).resolve().parents[2]))
).resolve()
PYPROJECT = ROOT / "pyproject.toml"
EXTRAS = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]
DISTRIBUTIONS = {
    distribution: extra
    for extra, requirements in EXTRAS.items()
    if extra not in {"dev", "all"}
    for requirement in requirements
    for distribution in [
        re.split(r"[<>=!~;\s\[]", requirement, maxsplit=1)[0].strip().lower()
    ]
}


def test_every_lazy_distribution_maps_to_exactly_one_declared_extra():
    expected = {
        "babel": "currency",
        "sqlalchemy": "sql",
        "deep-translator": "translation",
        "geopy": "geocoding",
        "langdetect": "translation",
        "mcp": "mcp",
        "pyahocorasick": "categorization",
        "pycountry": "currency",
        "spacy": "nlp",
        "yfinance": "currency",
    }
    assert DISTRIBUTIONS == expected


@pytest.mark.parametrize("distribution", sorted(DISTRIBUTIONS))
def test_import_optional_message_names_the_exact_install_command(monkeypatch, distribution):
    def _missing(_name):
        raise ImportError("no module")

    monkeypatch.setattr(optional.importlib, "import_module", _missing)

    with pytest.raises(ImportError) as excinfo:
        optional.import_optional("unavailable_module", distribution, "Feature")

    message = str(excinfo.value)
    assert f"Feature requires the optional '{distribution}' dependency." in message
    assert f"pip install 'bynat[{DISTRIBUTIONS[distribution]}]'" in message
    assert isinstance(excinfo.value.__cause__, ImportError)
