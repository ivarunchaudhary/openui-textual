"""Merge completed patches and serialize OpenUI programs or rendered trees."""

from __future__ import annotations

import json
import math

from .ast import Binary, Binding, Call, Conditional, Expression, Member, Object, Reference, Unary
from .evaluator import references
from .library import Library
from .parser import ParseResult, parse
from .values import MISSING, Action, BoundValue, Node, Value


def merge_program(previous: ParseResult, patch: ParseResult) -> ParseResult:
    statements = dict(previous.statements)
    for name, expr in patch.statements.items():
        if expr is None:
            statements.pop(name, None)
        else:
            statements[name] = expr
    if "root" in statements:
        keep: set[str] = set()
        pending = ["root"]
        pending.extend(
            name
            for name, expr in statements.items()
            if name.startswith("$") or isinstance(expr, Call) and expr.name in {"Query", "Mutation"}
        )
        while pending:
            name = pending.pop()
            if name not in keep:
                keep.add(name)
                pending.extend(references(statements.get(name)))
        statements = {name: expr for name, expr in statements.items() if name in keep}
    return ParseResult(statements, patch.errors, patch.incomplete)


def merge_statements(previous: str, patch: str) -> ParseResult:
    return merge_program(parse(previous), parse(patch))


def expression_source(expr: Expression) -> str:
    match expr:
        case Reference(name):
            return name
        case Binding(name, initial):
            return f"{name} = {expression_source(initial)}"
        case Call(name, args):
            return f"{name}({', '.join(map(expression_source, args))})"
        case tuple():
            return "[" + ", ".join(map(expression_source, expr)) + "]"
        case Object(entries):
            return (
                "{"
                + ", ".join(
                    f"{json.dumps(key)}: {expression_source(value)}" for key, value in entries
                )
                + "}"
            )
        case Member(target, key, indexed):
            return (
                f"({expression_source(target)})[{expression_source(key)}]"
                if indexed
                else (f"({expression_source(target)}).{key}")
            )
        case Binary(op, lhs, rhs):
            return f"({expression_source(lhs)} {op} {expression_source(rhs)})"
        case Unary(op, operand):
            return f"({op}{expression_source(operand)})"
        case Conditional(test, yes, no):
            return (
                f"({expression_source(test)} ? {expression_source(yes)} : {expression_source(no)})"
            )
        case _:
            return (
                "null" if isinstance(expr, float) and not math.isfinite(expr) else json.dumps(expr)
            )


def serialize_program(program: ParseResult) -> str:
    return "\n".join(
        f"{name} = {expression_source(expr)}" for name, expr in program.statements.items()
    )


def serialize_tree(root: Node, library: Library, state: dict[str, Value] | None = None) -> str:
    names: dict[str, str] = {}
    components: dict[str, Expression] = {}

    def expression(value: Value, *, entry: bool = False) -> Expression:
        if isinstance(value, Node):
            if not entry and value.key and value.key in names:
                return Reference(names[value.key])
            args = [
                expression(value.props.get(prop.name))
                for prop in library.components[value.name].props
            ]
            while (
                args
                and args[-1] is None
                and not library.components[value.name].props[len(args) - 1].required
            ):
                args.pop()
            component = Call(value.name, tuple(args))
            if entry or not value.key or "/" in value.key:
                return component
            name = f"component{len(components) + 1}"
            names[value.key] = name
            components[name] = component
            return Reference(name)
        if isinstance(value, BoundValue):
            return Reference(value.name)
        if isinstance(value, Action):
            return Call(
                "Action", (tuple(Call("@" + step.name, step.expressions) for step in value.steps),)
            )
        if isinstance(value, tuple):
            return tuple(expression(item) for item in value if item is not MISSING)
        if isinstance(value, dict):
            return Object(
                tuple((key, expression(item)) for key, item in value.items() if item is not MISSING)
            )
        return None if value is MISSING else value

    entry = expression(root, entry=True)
    statements = {"root": entry, **components}
    statements.update({name: expression(value) for name, value in (state or {}).items()})
    return serialize_program(ParseResult(statements, ()))
