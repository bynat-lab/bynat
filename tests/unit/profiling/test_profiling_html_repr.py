"""Tests for the HTML representation of profiling report models."""

import pandas as pd

from bynat.profiling import profile


def test_report_models_return_html_strings():
    report = profile(pd.DataFrame({"name": ["Ada", None], "score": [1, 2]}))

    for model in (report.dataset, report.columns["name"], report):
        html = model._repr_html_()
        assert isinstance(html, str)
        assert "<table" in html


def test_report_html_contains_key_fields():
    report = profile(pd.DataFrame({"name": ["Ada", None]}))
    html = report._repr_html_()

    assert "row_count" in html
    assert "missing_count" in html
    assert "name" in html
    assert "dtype" in html


def test_report_html_escapes_a_script_column_name():
    name = "<script>alert(1)</script>"
    report = profile(pd.DataFrame({name: ["x"]}))
    html = report._repr_html_()

    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>" not in html


def test_report_html_truncates_many_columns():
    frame = pd.DataFrame({f"col_{index}": [index] for index in range(60)})
    html = profile(frame)._repr_html_()

    assert "col_49" in html
    assert "col_50" not in html
    assert "... 10 more columns" in html


def test_report_html_has_no_javascript():
    html = profile(pd.DataFrame({"name": ["Ada"]}))._repr_html_()
    lowered = html.lower()

    assert "<script" not in lowered
    assert "onclick" not in lowered
