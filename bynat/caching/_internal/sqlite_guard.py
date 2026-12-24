"""Guarded standard-library ``sqlite3`` import for the caching layer.

The caching layer imports this module eagerly, so a Python build without
``sqlite3`` fails at ``import bynat`` time with one actionable error instead of
three different ``ModuleNotFoundError`` messages.
"""

SQLITE3_UNAVAILABLE_MESSAGE = (
    "bynat requires a Python build that includes the standard-library sqlite3 "
    "module (used by the caching layer). Use a Python distribution that ships "
    "sqlite3 (for example the official python.org build, conda, or a system "
    "Python with libsqlite3 available when it was compiled)."
)

__all__ = ["SQLITE3_UNAVAILABLE_MESSAGE", "sqlite3"]

try:
    import sqlite3
except ImportError as exc:
    raise ImportError(SQLITE3_UNAVAILABLE_MESSAGE) from exc
