"""Contract: the validation package's public export surface."""

import pandas as pd
import pytest

import bynat.validation as validation
from bynat.validation import ValidationError

pytestmark = pytest.mark.unit


def test_validation_error_is_exported_from_the_package() -> None:
    assert "ValidationError" in validation.__all__
    assert validation.ValidationError is ValidationError
    assert ValidationError.__module__ == "bynat.validation.results"
    assert issubclass(ValidationError, ValueError)


def test_compile_schema_stays_private() -> None:
    assert "compile_schema" not in validation.__all__
    assert not hasattr(validation, "compile_schema")


def test_raise_if_failed_raises_the_exact_public_class() -> None:
    report = validation.validate(
        pd.DataFrame({"id": [1, 1]}),
        [validation.RequiredColumns("id"), validation.Unique("id")],
    )
    assert report.passed is False

    with pytest.raises(ValidationError) as excinfo:
        report.raise_if_failed()

    error = excinfo.value
    assert type(error) is ValidationError
    assert error.report is report
    assert str(error) == str(report)


def test_raise_if_failed_returns_the_report_when_it_passes() -> None:
    report = validation.validate(
        pd.DataFrame({"id": [1]}),
        [validation.RequiredColumns("id")],
    )

    assert report.raise_if_failed() is report
