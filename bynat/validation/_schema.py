"""Column-first schema shorthand for declarative DataFrame validation.

A schema maps a column name to one or more rules without constructing rule
objects. The compiler normalizes the documented grammar into the existing
immutable rule classes in a deterministic order, so a schema report equals the
report from the equivalent explicit rule list.

This module is private implementation; :func:`compile_schema` is used by the
validation core and is not re-exported from the public package API.
"""

from __future__ import annotations

import difflib
from collections.abc import Callable, Collection, Mapping
from typing import Any, Literal, TypeAlias, cast

from .rules import (
    AllowedValue,
    AllowedValues,
    Custom,
    DType,
    DTypeKind,
    Matches,
    NotNull,
    NumericBound,
    NumericRange,
    RequiredColumns,
    Rule,
    Unique,
)

__all__ = ["SchemaRuleKey", "compile_schema"]

SchemaRuleKey = Literal[
    "required",
    "not_null",
    "unique",
    "range",
    "allowed",
    "matches",
    "dtype",
    "custom",
]

# A schema value is a rule key, a mapping of rule keys to arguments, or a
# list mixing those forms. Arguments are intentionally permissive only where
# the runtime accepts them (custom predicates and option mappings); the fixed
# rule keys and collection shapes are typed precisely.
SchemaArgs: TypeAlias = (
    None
    | bool
    | str
    | NumericBound
    | tuple[NumericBound, NumericBound]
    | tuple[AllowedValue, ...]
    | list[AllowedValue]
    | set[AllowedValue]
    | frozenset[AllowedValue]
    | Mapping[str, "SchemaArgs"]
    | Callable[..., object]
)
SchemaSpec: TypeAlias = (
    SchemaRuleKey
    | Mapping[SchemaRuleKey, SchemaArgs]
    | list[SchemaRuleKey | Mapping[SchemaRuleKey, SchemaArgs]]
    | tuple[SchemaRuleKey | Mapping[SchemaRuleKey, SchemaArgs], ...]
)
_VALID_KEYS: tuple[str, ...] = (
    "required",
    "not_null",
    "unique",
    "range",
    "allowed",
    "matches",
    "dtype",
    "custom",
)

_SequenceTypes = (list, tuple)


def compile_schema(schema: Mapping[str, SchemaSpec]) -> list[Rule]:
    """Compile a column-first schema into rule objects.

    A schema maps each column to a rule key (``"unique"``), a mapping of rule
    keys to arguments (``{"range": (18, 99)}``), or a list mixing those forms.
    Rules are emitted in schema column order and, within a column, in the order
    written, so the resulting rule order is deterministic. The returned rules
    are the existing immutable rule classes; composite ``Unique`` keys are not
    expressible in the shorthand and must use the class directly.

    Args:
        schema: A mapping of column names to rule specifications. Each value
            is a rule key, a mapping of rule keys to arguments, or a list of
            those forms.

    Returns:
        The compiled rules in deterministic order.

    Raises:
        TypeError: If ``schema`` is not a mapping, a column name is not a
            string, a specification has an unsupported type, or a rule
            argument has an unsupported type.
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
            "schema must be a mapping from column names to rule specifications"
        )
    if not schema:
        raise ValueError("rules must contain at least one rule")

    rules: list[Rule] = []
    for column, spec in schema.items():
        if not isinstance(column, str):
            raise TypeError(
                f"schema column names must be strings, got {type(column).__name__}"
            )
        rules.extend(_compile_column(column, spec))
    return rules


def _compile_column(column: str, spec: SchemaSpec) -> list[Rule]:
    """Compile one column's specification into its ordered rules.

    Args:
        column: The target column name.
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
        return [_compile_rule(column, key, args) for key, args in spec.items()]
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
                    _compile_rule(column, key, args) for key, args in item.items()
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


def _compile_rule(column: str, key: str, args: SchemaArgs) -> Rule:
    """Compile one rule key and its arguments for a column.

    Args:
        column: The target column name.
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
        if args is None or args is True:
            return Unique(column)
        if isinstance(args, Mapping):
            options = cast(dict[str, Any], dict(args))
            return _build(column, key, lambda: Unique(column, **options))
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
    if key == "range":
        if isinstance(args, Mapping):
            options = cast(dict[str, Any], dict(args))
            return _build(
                column,
                key,
                lambda: NumericRange(column, **options),
            )
        if isinstance(args, tuple) and len(args) == 2:
            minimum, maximum = cast(tuple[NumericBound, NumericBound], args)
            return _build(
                column,
                key,
                lambda: NumericRange(column, minimum=minimum, maximum=maximum),
            )
        raise TypeError(
            f"Invalid arguments for rule 'range' on column {column!r}: expected "
            f"a (min, max) tuple or a mapping of NumericRange arguments, got "
            f"{type(args).__name__}."
        )
    if key == "allowed":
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
                key,
                lambda: AllowedValues(column, values, **options),
            )
        if isinstance(args, (list, tuple, set, frozenset)):
            values = cast(Collection[AllowedValue], args)
            return _build(column, key, lambda: AllowedValues(column, values))
        raise TypeError(
            f"Invalid arguments for rule 'allowed' on column {column!r}: expected "
            f"a list/tuple/set of values or a mapping with a 'values' entry, got "
            f"{type(args).__name__}."
        )
    if key == "matches":
        if isinstance(args, str):
            return _build(column, key, lambda: Matches(column, args))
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
                key,
                lambda: Matches(column, pattern, **options),
            )
        raise TypeError(
            f"Invalid arguments for rule 'matches' on column {column!r}: expected "
            f"a pattern string or a mapping with a 'pattern' entry, got "
            f"{type(args).__name__}."
        )
    if key == "dtype":
        if isinstance(args, str):
            return _build(column, key, lambda: DType(column, cast(DTypeKind, args)))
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
                key,
                lambda: DType(column, cast(DTypeKind, kind), **options),
            )
        raise TypeError(
            f"Invalid arguments for rule 'dtype' on column {column!r}: expected "
            f"a kind string or a mapping with a 'kind' entry, got "
            f"{type(args).__name__}."
        )
    if key == "custom":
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
        return _build(column, key, lambda: Custom(column, func, **custom_options))
    # Unreachable: the key check above rejects every other value.
    raise AssertionError(f"unhandled rule key: {key!r}")


def _build(column: str, key: str, factory: Callable[[], Rule]) -> Rule:
    """Build a rule and prefix class-validation errors with column context.

    Args:
        column: The target column name.
        key: The rule key, used in the error message.
        factory: Callable that constructs the rule.

    Returns:
        The constructed rule.

    Raises:
        TypeError: If the factory raises ``TypeError`` after being wrapped.
        ValueError: If the factory raises ``ValueError`` after being wrapped.
    """

    def contextualized() -> Rule:
        """Build the rule, prefixing construction errors with column context.

        Returns:
            The constructed rule.

        Raises:
            TypeError: If the factory raises ``TypeError``.
            ValueError: If the factory raises ``ValueError``.
        """
        try:
            return factory()
        except (TypeError, ValueError) as exc:
            raise type(exc)(
                f"Invalid arguments for rule {key!r} on column {column!r}: {exc}"
            ) from exc

    return contextualized()
