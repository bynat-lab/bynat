"""Contract tests for accessor docstrings against accessor and shared signatures."""
from __future__ import annotations

import inspect
import re
from typing import Any

import pytest

from bynat._accessors import BynatAccessor

pytestmark = pytest.mark.integration

SECTION_HEADINGS = {'Returns:', 'Raises:', 'Notes:', 'Example:', 'Examples:', 'Attributes:'}

ANALYTICS_METHODS = frozenset({
    'get_categorical_distribution', 'get_numerical_aggregation', 'get_time_series',
    'get_kpi_value', 'get_bins',
})


def _args_entries(doc: str) -> dict[str, str]:
    lines = inspect.cleandoc(doc).splitlines()
    starts = [index for index, line in enumerate(lines) if line.strip() == 'Args:']
    assert len(starts) == 1, 'Args section must appear exactly once'
    entries: dict[str, str] = {}
    current = None
    for line in lines[starts[0] + 1:]:
        if not line.strip():
            continue
        if line.strip() in SECTION_HEADINGS:
            break
        indent = len(line) - len(line.lstrip())
        match = re.match(r'^(\*{0,2}\w+)(?:\s*\([^)]*\))?\s*:\s*(.*)$', line.strip())
        if indent == 4 and match:
            current = match.group(1).lstrip('*')
            entries[current] = match.group(2)
        elif current is not None and indent > 4:
            entries[current] += ' ' + line.strip()
        else:
            break
    return entries


def _returns_text(doc: str) -> str:
    lines = inspect.cleandoc(doc).splitlines()
    for index, line in enumerate(lines):
        if line.strip() == 'Returns:':
            return ' '.join(item.strip() for item in lines[index + 1:]
                            if item.strip() and item.strip() not in SECTION_HEADINGS)
    return ''


def _wrapped_methods() -> list[tuple[str, Any]]:
    return [
        (name, member) for name, member in vars(BynatAccessor).items()
        if not name.startswith('_') and callable(member) and hasattr(member, '__wrapped__')
    ]


def test_accessor_docstrings_match_accessor_signatures() -> None:
    failures = []
    for name, member in _wrapped_methods():
        doc = inspect.getdoc(member) or ''
        if not doc.strip():
            failures.append(f'{name}: empty docstring')
            continue
        documented = list(_args_entries(doc))
        parameters = [
            parameter.lstrip('*') for parameter in inspect.signature(member).parameters
            if parameter != 'self'
        ]
        if documented != parameters:
            failures.append(f'{name}: Args {documented} != signature {parameters}')
        if ('inplace' in parameters) != ('inplace' in documented):
            failures.append(f'{name}: inplace documentation mismatch')
        for hidden in ('df', 'cache_manager'):
            if hidden in documented:
                failures.append(f'{name}: hidden parameter {hidden} documented')
        if 'inplace' in parameters:
            returns = _returns_text(doc)
            if 'inplace' not in returns or 'None' not in returns:
                failures.append(f'{name}: Returns omits inplace/None contract')
    assert not failures, '; '.join(failures)


def test_accessor_and_shared_docstrings_keep_shared_descriptions() -> None:
    failures = []
    shared_only = {'df', 'cache_manager', 'inplace'}
    for name, member in _wrapped_methods():
        if name in ANALYTICS_METHODS:
            continue  # accessor-owned docs are checked by the next test
        accessor_doc = inspect.getdoc(member) or ''
        shared_doc = inspect.getdoc(member.__wrapped__) or ''
        if accessor_doc.splitlines()[0] != shared_doc.splitlines()[0]:
            failures.append(f'{name}: summary line drifted')
        accessor_args = _args_entries(accessor_doc)
        shared_args = _args_entries(shared_doc)
        for parameter in set(accessor_args) & set(shared_args) - shared_only:
            if accessor_args[parameter] != shared_args[parameter]:
                failures.append(f'{name}: description of {parameter} drifted')
    assert not failures, '; '.join(failures)

def test_analytics_accessor_docstrings_are_accessor_owned() -> None:
    """The five analytics methods document ``df.bynat``, not the core function."""
    for name in ANALYTICS_METHODS:
        accessor_doc = inspect.getdoc(getattr(BynatAccessor, name)) or ''
        assert accessor_doc.strip(), name
        assert list(_args_entries(accessor_doc)), name
        assert 'inplace' not in _args_entries(accessor_doc), name
