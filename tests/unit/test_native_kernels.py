"""Unit tests for optional native-extension loading and fallback behavior."""

import importlib
import logging
import warnings
from collections.abc import Iterator
from pathlib import Path

import pytest

from bynat._internal import native_kernels


def _reload_with_error(
    monkeypatch: pytest.MonkeyPatch,
    exc: BaseException,
) -> None:
    real_import = importlib.import_module

    def _raise(name: str, package: str | None = None) -> object:
        if name == "bynat._internal._native_ext":
            raise exc
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _raise)
    importlib.reload(native_kernels)


def _patch_native_binary_glob(
    monkeypatch: pytest.MonkeyPatch,
    present: bool,
) -> None:
    real_glob = Path.glob

    def _fake_glob(self: Path, pattern: str) -> Iterator[Path]:
        if pattern.startswith("_native_ext"):
            return iter([self / "_native_ext.cp314-win_amd64.pyd"]) if present else iter([])
        return real_glob(self, pattern)

    monkeypatch.setattr(Path, "glob", _fake_glob)


def test_missing_native_extension_falls_back_silently(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="bynat._internal.native_kernels"):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            try:
                _patch_native_binary_glob(monkeypatch, present=False)
                _reload_with_error(
                    monkeypatch,
                    ModuleNotFoundError(
                        "No module named 'bynat._internal._native_ext'",
                        name="bynat._internal._native_ext",
                    ),
                )
                assert native_kernels.NATIVE_AVAILABLE is False
                assert native_kernels.NATIVE_LOAD_STATUS == "unavailable"
                assert native_kernels.NATIVE_LOAD_ERROR is None
                assert native_kernels.native_numeric_stats.__name__ == "native_numeric_stats"
                assert not caplog.records
                assert not caught
            finally:
                monkeypatch.undo()
                importlib.reload(native_kernels)


def test_present_binary_with_module_not_found_reports_failed(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="bynat._internal.native_kernels"):
        try:
            _patch_native_binary_glob(monkeypatch, present=True)
            with pytest.warns(RuntimeWarning, match="falling back to pure-Python implementation"):
                _reload_with_error(
                    monkeypatch,
                    ModuleNotFoundError(
                        "No module named 'bynat._internal._native_ext'",
                        name="bynat._internal._native_ext",
                    ),
                )
            assert native_kernels.NATIVE_AVAILABLE is False
            assert native_kernels.NATIVE_LOAD_STATUS == "failed"
            assert native_kernels.NATIVE_LOAD_ERROR is not None
            assert any(
                "falling back to pure-Python implementation" in rec.getMessage()
                for rec in caplog.records
            )
        finally:
            monkeypatch.undo()
            importlib.reload(native_kernels)


@pytest.mark.parametrize(
    "exc",
    [
        ModuleNotFoundError("No module named 'missing_dll_dep'", name="missing_dll_dep"),
        ImportError("DLL load failed while importing _native_ext"),
        OSError("broken shared library"),
    ],
)
def test_broken_native_extension_warns_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    exc: BaseException,
) -> None:
    with caplog.at_level(logging.WARNING, logger="bynat._internal.native_kernels"):
        try:
            with pytest.warns(RuntimeWarning, match="falling back to pure-Python implementation"):
                _reload_with_error(monkeypatch, exc)
            assert native_kernels.NATIVE_AVAILABLE is False
            assert native_kernels.NATIVE_LOAD_STATUS == "failed"
            assert native_kernels.NATIVE_LOAD_ERROR == str(exc)
            assert any(
                "falling back to pure-Python implementation" in rec.getMessage()
                for rec in caplog.records
            )
        finally:
            monkeypatch.undo()
            importlib.reload(native_kernels)


def test_unexpected_error_during_native_load_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    try:
        with pytest.raises(RuntimeError, match="unexpected failure"):
            _reload_with_error(monkeypatch, RuntimeError("unexpected failure"))
    finally:
        monkeypatch.undo()
        importlib.reload(native_kernels)
