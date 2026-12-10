"""Resolve static OpenUI statements into renderer-independent nodes."""

from __future__ import annotations

from dataclasses import dataclass

from .parser import Call, Expression, Reference


@dataclass(frozen=True)
class Node:
    name: str
    args: tuple[Expression, ...]
    children: tuple[tuple[int, Node], ...]


def evaluate(statements: dict[str, Expression], root_component: str = "Stack") -> Node | None:
    entry = statements.get("root")
    if "root" not in statements:
        entry = next(
            (
                value
                for value in statements.values()
                if isinstance(value, Call) and value.name == root_component
            ),
            None,
        )
    return _node(entry, statements, frozenset({"root"}))


def _resolve(
    value: Expression,
    statements: dict[str, Expression],
    visited: frozenset[str],
) -> tuple[Expression, frozenset[str]]:
    while isinstance(value, Reference):
        if value.name in visited:
            return None, visited
        visited = visited | {value.name}
        value = statements.get(value.name)
    return value, visited


def _node(
    value: Expression,
    statements: dict[str, Expression],
    visited: frozenset[str],
) -> Node | None:
    value, visited = _resolve(value, statements, visited)
    if not isinstance(value, Call):
        return None
    args = tuple(_resolve(arg, statements, visited)[0] for arg in value.args)
    children: list[tuple[int, Node]] = []
    if value.args and value.name in {"Stack", "Card"}:
        items, child_path = _resolve(value.args[0], statements, visited)
        if isinstance(items, tuple):
            for index, item in enumerate(items):
                child = _node(item, statements, child_path)
                if child is not None:
                    children.append((index, child))
    return Node(value.name, args, tuple(children))
