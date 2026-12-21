"""Unit tests for optional native-extension loading and fallback behavior."""

import importlib
import logging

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


def test_missing_native_extension_falls_back_silently(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="bynat._internal.native_kernels"):
        try:
            _reload_with_error(
                monkeypatch,
                ModuleNotFoundError(
                    "No module named 'bynat._internal._native_ext'",
                    name="bynat._internal._native_ext",
                ),
            )
            assert native_kernels.NATIVE_AVAILABLE is False
            assert native_kernels.native_numeric_stats.__name__ == "native_numeric_stats"
            assert not caplog.records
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
            _reload_with_error(monkeypatch, exc)
            assert native_kernels.NATIVE_AVAILABLE is False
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
