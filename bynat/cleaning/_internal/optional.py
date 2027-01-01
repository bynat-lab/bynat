"""Helpers for optional dependencies that are imported only when used."""

import importlib
from types import ModuleType

__all__ = ["import_optional", "try_import"]

# Derived from [project.optional-dependencies] in pyproject.toml. Every
# distribution appears in exactly one extra; keep this mapping in sync with
# that table if an extra is added or a dependency is moved.
_DISTRIBUTION_TO_EXTRA = {
    "Babel": "currency",
    "SQLAlchemy": "sql",
    "deep-translator": "translation",
    "geopy": "geocoding",
    "langdetect": "translation",
    "mcp": "mcp",
    "pyahocorasick": "categorization",
    "pycountry": "currency",
    "spacy": "nlp",
    "yfinance": "currency",
}
_EXTRA_BY_NORMALIZED_DISTRIBUTION = {
    distribution.lower(): extra for distribution, extra in _DISTRIBUTION_TO_EXTRA.items()
}


def import_optional(module_name: str, distribution: str, feature: str) -> ModuleType:
    """Import a feature dependency only when the feature is used.

    Args:
        module_name (str): Importable module to load.
        distribution (str): pip distribution name used in the error message.
        feature (str): Feature name used in the error message.

    Returns:
        ModuleType: The imported module.

    Raises:
        ImportError: If the module cannot be imported. The message names the
            missing optional distribution, the feature that needs it, and the
            exact ``pip install 'bynat[extra]'`` command for that distribution,
            and chains the original import error.
    """
    try:
        return importlib.import_module(module_name)
    except ImportError as exc:
        extra = _EXTRA_BY_NORMALIZED_DISTRIBUTION.get(distribution.lower())
        install = f" Install it with: pip install 'bynat[{extra}]'" if extra else ""
        raise ImportError(
            f"{feature} requires the optional '{distribution}' dependency.{install}"
        ) from exc


def try_import(module_name: str) -> ModuleType | None:
    """Import an optional module, or return None when it is not installed.

    Args:
        module_name (str): Importable module to load.

    Returns:
        ModuleType | None: The imported module, or None when it cannot be
        imported.
    """
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None
