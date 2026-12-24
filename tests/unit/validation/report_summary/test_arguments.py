import pandas as pd
import pytest

from bynat.validation import NotNull, validate

pytestmark = pytest.mark.unit


@pytest.fixture
def failing_report():
    return validate(pd.DataFrame({"bad": [None]}), [NotNull("bad")])


@pytest.mark.parametrize("value", [0, -1, 2.5, "5", True, False, None])
def test_summary_rejects_invalid_max_rows(failing_report, value):
    with pytest.raises(ValueError):
        failing_report.summary(max_rows=value)


@pytest.mark.parametrize("value", [1, 0, "yes", "", None, 1.0])
def test_summary_rejects_non_bool_show_passed(failing_report, value):
    with pytest.raises(TypeError):
        failing_report.summary(show_passed=value)


def test_summary_accepts_valid_arguments(failing_report):
    assert failing_report.summary(show_passed=False, max_rows=5) == failing_report.summary()
    assert failing_report.summary(show_passed=True, max_rows=1) == failing_report.summary(
        show_passed=True, max_rows=1
    )
