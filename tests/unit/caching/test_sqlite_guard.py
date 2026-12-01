"""Tests for the single guarded standard-library sqlite3 import."""

import subprocess
import sys
from pathlib import Path

from bynat.caching._internal.sqlite_guard import SQLITE3_UNAVAILABLE_MESSAGE

ROOT = Path(__file__).resolve().parents[3]

SCRIPT = """
import sys, importlib.abc
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'sqlite3' or fullname.startswith('sqlite3.'):
            raise ModuleNotFoundError("No module named 'sqlite3' (simulated)")
sys.meta_path.insert(0, Block())
import bynat
"""


def test_normal_import_uses_the_standard_library_module():
    import sqlite3

    from bynat.caching._internal.sqlite_guard import sqlite3 as guarded

    assert guarded is sqlite3
    assert hasattr(guarded, "connect")


def test_missing_sqlite3_fails_at_import_bynat_with_a_clear_message():
    completed = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=str(ROOT), capture_output=True, text=True,
    )

    assert completed.returncode != 0
    assert "ImportError: " + SQLITE3_UNAVAILABLE_MESSAGE in completed.stderr
