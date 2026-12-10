"""Contract tests for literal docstrings on public class methods."""
from __future__ import annotations

import inspect
import re
from typing import Any

import pytest

from bynat.cleaning import BaseData

pytestmark = pytest.mark.integration

FIXED_METHODS = (
    'melt_transform_pivot', 'extract_keywords', 'split_list_objects',
    'impute_by_language', 'translate_conditional_column',
    'translate_categorical_column', 'fill_missing_coordinates',
    'convert_to_usd', 'handle_outliers', 'drop_outliers', 'fill_missing',
    'fill_missing_from', 'categorize_by_reference', 'truncate_after_substring',
    'drop_by_substring', 'drop_CLASS_columns', 'rename_by_substring',
    'rename_all_DOTS', 'reorder_columns', 'move_column', 'align_lat_lng',
    'extract_entities_nlp', 'profile', 'validate',
)
SECTIONS = {'Returns:', 'Raises:', 'Notes:', 'Example:', 'Examples:', 'Attributes:'}


def _args(doc: str) -> list[str]:
    lines = inspect.cleandoc(doc).splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == 'Args:']
    assert len(starts) == 1, 'Args section must appear exactly once'
    names = []
    for line in lines[starts[0] + 1:]:
        if not line.strip():
            continue
        if line.strip() in SECTIONS:
            break
        indent = len(line) - len(line.lstrip())
        match = re.match(r'^(\*{0,2}\w+)(?:\s*\([^)]*\))?\s*:', line.strip())
        if indent == 4 and match:
            names.append(match.group(1).lstrip('*'))
    return names


def _method(name: str) -> Any:
    member = vars(BaseData).get(name)
    if member is None:
        raise AssertionError(f'BaseData.{name} not found')
    return member


def test_fixed_methods_document_exactly_their_signature_parameters() -> None:
    failures = []
    for name in FIXED_METHODS:
        method = _method(name)
        doc = inspect.getdoc(method) or ''
        documented = _args(doc)
        parameters = [
            parameter.lstrip('*') for parameter in inspect.signature(method).parameters
            if parameter != 'self'
        ]
        if sorted(documented) != sorted(parameters):
            failures.append(f'{name}: documented names {sorted(documented)} != signature {sorted(parameters)}')
        if 'df' in documented:
            failures.append(f'{name}: documents a df parameter the method does not have')
    assert not failures, '; '.join(failures)


def test_fixed_methods_do_not_use_standalone_function_wording() -> None:
    failures = [
        name for name in FIXED_METHODS
        if 'standalone function never modifies' in (inspect.getdoc(_method(name)) or '').lower()
    ]
    assert not failures, f'standalone-function wording on methods: {failures}'


def test_fixed_inplace_methods_keep_two_mode_returns_contract() -> None:
    failures = []
    for name in FIXED_METHODS:
        method = _method(name)
        if 'inplace' not in inspect.signature(method).parameters:
            continue
        doc = inspect.getdoc(method) or ''
        if 'inplace' not in doc.lower() or 'none' not in doc.lower():
            failures.append(name)
    assert not failures, f'incomplete inplace contract: {failures}'
