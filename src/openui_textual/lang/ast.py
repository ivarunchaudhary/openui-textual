"""OpenUI expressions, with ordered arguments and entries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union


@dataclass(frozen=True)
class Reference:
    name: str


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple[Expression, ...]


@dataclass(frozen=True)
class Object:
    entries: tuple[tuple[str, Expression], ...]


@dataclass(frozen=True)
class Member:
    target: Expression
    key: Expression
    indexed: bool


@dataclass(frozen=True)
class Binary:
    op: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class Unary:
    op: str
    operand: Expression


@dataclass(frozen=True)
class Conditional:
    condition: Expression
    then: Expression
    otherwise: Expression


@dataclass(frozen=True)
class Binding:
    name: str
    initial: Expression


Expression = Union[
    str,
    int,
    float,
    bool,
    None,
    Reference,
    Call,
    Object,
    Member,
    Binary,
    Unary,
    Conditional,
    Binding,
    "tuple[Expression, ...]",
]
