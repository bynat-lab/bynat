"""Column-first schema shorthand for declarative DataFrame validation.

A schema maps a column label to one or more rules without constructing rule
objects. The compiler normalizes the documented grammar into the existing
immutable rule classes in a deterministic order, so a schema report equals the
report from the equivalent explicit rule list.

This module is private implementation; :func:`compile_schema` is used by the
validation core and is not re-exported from the public package API.
"""

from __future__ import annotations

import difflib
from collections.abc import Callable, Collection, Mapping
from typing import Any, cast, get_args

from ._internal import normalize_column_label
from ._types import (
    AllowedValue,
    ColumnLabel,
    DTypeKind,
    NumericBound,
    RuleArgs,
    RuleKey,
    RuleSpec,
    Schema,
)
from .rules import (
    AllowedValues,
    Custom,
    DType,
    Matches,
    NotNull,
    NumericRange,
    RequiredColumns,
    Rule,
    Unique,
)

__all__ = ["compile_schema"]
_VALID_KEYS: tuple[RuleKey, ...] = get_args(RuleKey)

_SequenceTypes = (list, tuple)


def compile_schema(schema: Schema) -> list[Rule]:
    """Compile a column-first schema into rule objects.

    A schema maps each column label to a rule key (``"unique"``), a mapping of
    rule keys to arguments (``{"range": (18, 99)}``), or a list mixing those
    forms. Rules are emitted in schema column order and, within a column, in the
    order written, so the resulting rule order is deterministic. The returned
    rules are the existing immutable rule classes; composite ``Unique`` keys
    are not expressible in the shorthand and must use the class directly.

    Args:
        schema: A mapping of column labels to rule specifications. Each value
            is a rule key, a mapping of rule keys to arguments, or a list of
            those forms. Labels may be strings or integers; NumPy integer keys
            are normalized to plain ints.

    Returns:
        The compiled rules in deterministic order.

    Raises:
        TypeError: If ``schema`` is not a mapping, a column label is not a
            supported string/integer, a specification has an unsupported type,
            or a rule argument has an unsupported type.
        ValueError: If ``schema`` or a column has no rules, a rule key is
            unknown, a composite key is used, or the class rejects the
            arguments.

    Example:
        ``compile_schema({"id": ["required", "unique"], "age": {"range": (18, 99)}})``
        returns ``RequiredColumns("id")``, ``Unique("id")``, and
        ``NumericRange("age", minimum=18, maximum=99)`` in that order.
    """
    if not isinstance(schema, Mapping):
        raise TypeError(
            "schema must be a mapping from column labels to rule specifications"
        )
    if not schema:
        raise ValueError("rules must contain at least one rule")

    rules: list[Rule] = []
    for column, spec in schema.items():
        rules.extend(_compile_column(normalize_column_label(column), spec))
    return rules


def _compile_column(column: ColumnLabel, spec: RuleSpec) -> list[Rule]:
    """Compile one column's specification into its ordered rules.

    Args:
        column: The target column label.
        spec: A rule key, a mapping of rule keys to arguments, or a list of
            those forms.

    Returns:
        The compiled rules for the column in specification order.

    Raises:
        TypeError: If ``spec`` or an item has an unsupported type.
        ValueError: If ``spec`` contains no rules or a rule key is unknown.
    """
    if isinstance(spec, str):
        return [_compile_rule(column, spec, None)]
    if isinstance(spec, Mapping):
        if not spec:
            raise ValueError(
                f"Column {column!r} has no rules; each column needs at least one rule."
            )
        return [_compile_rule(column, key, cast(RuleArgs, args)) for key, args in spec.items()]
    if isinstance(spec, _SequenceTypes):
        if not spec:
            raise ValueError(
                f"Column {column!r} has no rules; each column needs at least one rule."
            )
        rules: list[Rule] = []
        for item in spec:
            if isinstance(item, str):
                rules.append(_compile_rule(column, item, None))
            elif isinstance(item, Mapping):
                if not item:
                    raise ValueError(
                        f"Column {column!r} has no rules; each column needs at least one rule."
                    )
                rules.extend(
                    _compile_rule(column, key, cast(RuleArgs, args))
                    for key, args in item.items()
                )
            else:
                raise TypeError(
                    f"Invalid rule specification for column {column!r}: expected a "
                    "rule key string, a mapping of rule keys to arguments, or a "
                    f"list of those; got {type(item).__name__}."
                )
        return rules
    raise TypeError(
        f"Invalid rule specification for column {column!r}: expected a rule key "
        "string, a mapping of rule keys to arguments, or a list of those; got "
        f"{type(spec).__name__}."
    )


def _compile_rule(column: ColumnLabel, key: str, args: RuleArgs) -> Rule:
    """Compile one rule key and its arguments for a column.

    Args:
        column: The target column label.
        key: The rule key; must be one of the supported shorthand keys.
        args: The rule arguments, or ``None`` when the key takes none.

    Returns:
        The configured rule instance.

    Raises:
        TypeError: If ``key`` is not a string or an argument type is not
            supported by the shorthand.
        ValueError: If ``key`` is unknown, a composite key is used, or the
            arguments are invalid for the rule.
        AssertionError: If the key check is bypassed; unreachable in normal
            use.
    """
    if not isinstance(key, str):
        raise TypeError(
            f"Rule keys must be strings, got {type(key).__name__} for column "
            f"{column!r}."
        )
    if key not in _VALID_KEYS:
        suggestion = difflib.get_close_matches(key, _VALID_KEYS, n=1, cutoff=0.6)
        message = f"Unknown rule {key!r} for column {column!r}."
        if suggestion:
            message += f" Did you mean {suggestion[0]!r}?"
        message += f"\nValid rule keys: {', '.join(_VALID_KEYS)}."
        raise ValueError(message)

    if key == "required":
        if args is None or args is True:
            return RequiredColumns(column)
        raise TypeError(
            f"Invalid arguments for rule 'required' on column {column!r}: "
            f"expected nothing or True, got {type(args).__name__}."
        )
    if key == "not_null":
        if args is None or args is True:
            return NotNull(column)
        raise TypeError(
            f"Invalid arguments for rule 'not_null' on column {column!r}: "
            f"expected nothing or True, got {type(args).__name__}."
        )
    if key == "unique":
        return _compile_unique(column, args)
    if key == "range":
        return _compile_range(column, args)
    if key == "allowed":
        return _compile_allowed(column, args)
    if key == "matches":
        return _compile_matches(column, args)
    if key == "dtype":
        return _compile_dtype(column, args)
    if key == "custom":
        return _compile_custom(column, args)
    # Unreachable: the key check above rejects every other value.
    raise AssertionError(f"unhandled rule key: {key!r}")


def _compile_unique(column: ColumnLabel, args: RuleArgs) -> Rule:
    """Compile a ``"unique"`` shorthand entry into a :class:`Unique` rule.

    Args:
        column: The target column label.
        args: ``None``, ``True``, or a mapping of ``Unique`` keyword options.

    Returns:
        The constructed :class:`Unique` rule.

    Raises:
        TypeError: If ``args`` is not ``None``, ``True``, or a mapping.
        ValueError: If ``args`` is a list/tuple (composite keys) or invalid
            for ``Unique``.
    """
    if args is None or args is True:
        return Unique(column)
    if isinstance(args, Mapping):
        options = cast(dict[str, Any], dict(args))
        return _build(column, "unique", lambda: Unique(column, **options))
    if isinstance(args, (list, tuple)):
        raise ValueError(
            f"Composite keys are not supported in schema shorthand for column "
            f"{column!r}; use Unique({list(args)!r}) explicitly."
        )
    raise TypeError(
        f"Invalid arguments for rule 'unique' on column {column!r}: expected "
        f"nothing, True, or a mapping of Unique arguments, got "
        f"{type(args).__name__}."
    )


def _compile_range(column: ColumnLabel, args: RuleArgs) -> Rule:
    """Compile a ``"range"`` shorthand entry into a :class:`NumericRange` rule.

    Args:
        column: The target column label.
        args: A ``(minimum, maximum)`` 2-tuple or a mapping of
            ``NumericRange`` keyword options.

    Returns:
        The constructed :class:`NumericRange` rule.

    Raises:
        TypeError: If ``args`` is not a 2-tuple or mapping, or ``NumericRange``
            rejects the argument types.
        ValueError: If ``NumericRange`` rejects the bound values.
    """
    if isinstance(args, Mapping):
        options = cast(dict[str, Any], dict(args))
        return _build(
            column,
            "range",
            lambda: NumericRange(column, **options),
        )
    if isinstance(args, tuple) and len(args) == 2:
        minimum, maximum = cast(
            tuple[NumericBound | None, NumericBound | None], args
        )
        return _build(
            column,
            "range",
            lambda: NumericRange(column, minimum=minimum, maximum=maximum),
        )
    raise TypeError(
        f"Invalid arguments for rule 'range' on column {column!r}: expected "
        f"a (min, max) tuple or a mapping of NumericRange arguments, got "
        f"{type(args).__name__}."
    )


def _compile_allowed(column: ColumnLabel, args: RuleArgs) -> Rule:
    """Compile an ``"allowed"`` shorthand entry into an :class:`AllowedValues` rule.

    Args:
        column: The target column label.
        args: A collection of allowed values or a mapping with a ``"values"``
            entry and optional ``AllowedValues`` keyword options.

    Returns:
        The constructed :class:`AllowedValues` rule.

    Raises:
        TypeError: If ``args`` has an unsupported type or ``AllowedValues``
            rejects the argument types.
        ValueError: If a mapping lacks ``"values"`` or ``AllowedValues`` rejects
            the values.
    """
    if isinstance(args, Mapping):
        if "values" not in args:
            raise ValueError(
                f"Invalid arguments for rule 'allowed' on column {column!r}: "
                "expected a 'values' entry or a list/tuple/set of values."
            )
        values = cast(Collection[AllowedValue], args["values"])
        options = cast(
            "dict[str, Any]",
            {name: value for name, value in args.items() if name != "values"},
        )
        return _build(
            column,
            "allowed",
            lambda: AllowedValues(column, values, **options),
        )
    if isinstance(args, (list, tuple, set, frozenset)):
        values = cast(Collection[AllowedValue], args)
        return _build(column, "allowed", lambda: AllowedValues(column, values))
    raise TypeError(
        f"Invalid arguments for rule 'allowed' on column {column!r}: expected "
        f"a list/tuple/set of values or a mapping with a 'values' entry, got "
        f"{type(args).__name__}."
    )


def _compile_matches(column: ColumnLabel, args: RuleArgs) -> Rule:
    """Compile a ``"matches"`` shorthand entry into a :class:`Matches` rule.

    Args:
        column: The target column label.
        args: A regex pattern string or a mapping with a ``"pattern"`` entry
            and optional ``Matches`` keyword options.

    Returns:
        The constructed :class:`Matches` rule.

    Raises:
        TypeError: If ``args`` has an unsupported type or ``Matches`` rejects
            the argument types.
        ValueError: If a mapping lacks ``"pattern"`` or ``Matches`` rejects
            the pattern.
    """
    if isinstance(args, str):
        return _build(column, "matches", lambda: Matches(column, args))
    if isinstance(args, Mapping):
        options = cast(dict[str, Any], dict(args))
        pattern = cast(str, options.pop("pattern", None))
        if pattern is None:
            raise ValueError(
                f"Invalid arguments for rule 'matches' on column {column!r}: "
                "expected a pattern string or a mapping with a 'pattern' entry."
            )
        return _build(
            column,
            "matches",
            lambda: Matches(column, pattern, **options),
        )
    raise TypeError(
        f"Invalid arguments for rule 'matches' on column {column!r}: expected "
        f"a pattern string or a mapping with a 'pattern' entry, got "
        f"{type(args).__name__}."
    )


def _compile_dtype(column: ColumnLabel, args: RuleArgs) -> Rule:
    """Compile a ``"dtype"`` shorthand entry into a :class:`DType` rule.

    Args:
        column: The target column label.
        args: A dtype kind string or a mapping with a ``"kind"`` entry and
            optional ``DType`` keyword options.

    Returns:
        The constructed :class:`DType` rule.

    Raises:
        TypeError: If ``args`` has an unsupported type or ``DType`` rejects the
            argument types.
        ValueError: If a mapping lacks ``"kind"`` or ``DType`` rejects the
            kind.
    """
    if isinstance(args, str):
        return _build(column, "dtype", lambda: DType(column, cast(DTypeKind, args)))
    if isinstance(args, Mapping):
        options = cast(dict[str, Any], dict(args))
        kind = cast(str | None, options.pop("kind", None))
        if kind is None:
            raise ValueError(
                f"Invalid arguments for rule 'dtype' on column {column!r}: "
                "expected a kind string or a mapping with a 'kind' entry."
            )
        return _build(
            column,
            "dtype",
            lambda: DType(column, cast(DTypeKind, kind), **options),
        )
    raise TypeError(
        f"Invalid arguments for rule 'dtype' on column {column!r}: expected "
        f"a kind string or a mapping with a 'kind' entry, got "
        f"{type(args).__name__}."
    )


def _compile_custom(column: ColumnLabel, args: RuleArgs) -> Rule:
    """Compile a ``"custom"`` shorthand entry into a :class:`Custom` rule.

    Args:
        column: The target column label.
        args: A predicate callable or a mapping with a ``"func"`` entry and
            optional ``Custom`` keyword options.

    Returns:
        The constructed :class:`Custom` rule.

    Raises:
        TypeError: If ``args`` has an unsupported type or ``Custom`` rejects the
            argument types.
        ValueError: If a mapping lacks ``"func"`` or ``Custom`` rejects the
            options.
    """
    custom_options: dict[str, Any] = {}
    if callable(args):
        func = args
    elif isinstance(args, Mapping):
        custom_options = dict(args)
        func = custom_options.pop("func", None)
        # The schema column is always the rule's target column.
        custom_options.pop("columns", None)
        if func is None:
            raise ValueError(
                f"Invalid arguments for rule 'custom' on column {column!r}: "
                "expected a callable or a mapping with a 'func' entry."
            )
    else:
        raise TypeError(
            f"Invalid arguments for rule 'custom' on column {column!r}: "
            f"expected a callable or a mapping with a 'func' entry, got "
            f"{type(args).__name__}."
        )
    return _build(column, "custom", lambda: Custom(column, func, **custom_options))


def _build(column: ColumnLabel, key: str, factory: Callable[[], Rule]) -> Rule:
    """Build a rule and prefix class-validation errors with column context.

    Args:
        column: The target column label.
        key: The rule key, used in the error message.
        factory: Callable that constructs the rule.

    Returns:
        The constructed rule.

    Raises:
        TypeError: If the factory raises ``TypeError`` after being wrapped.
        ValueError: If the factory raises ``ValueError`` after being wrapped.
    """
    try:
        return factory()
    except (TypeError, ValueError) as exc:
        raise type(exc)(
            f"Invalid arguments for rule {key!r} on column {column!r}: {exc}"
        ) from exc
