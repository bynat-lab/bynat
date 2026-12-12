"""bynat: reusable pandas cleaning and enrichment utilities.

Importing `bynat` registers the `df.bynat` DataFrame accessor.
"""
import logging

from . import _accessors as _accessor_registration
from . import analytics, caching, cleaning, profiling, validation
from .cleaning.io import read_csv, read_json

__all__ = [
    "cleaning",
    "caching",
    "analytics",
    "profiling",
    "validation",
    "read_csv",
    "read_json",
]

logging.getLogger("bynat").addHandler(logging.NullHandler())
