"""Parse the static component and reference subset of OpenUI Lang."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union

from .lexer import Token, tokenize


@dataclass(frozen=True)
class Reference:
    name: str


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple[Expression, ...]


Expression = Union[str, int, float, bool, None, Reference, Call, "tuple[Expression, ...]"]


@dataclass(frozen=True)
class ParseResult:
    statements: dict[str, Expression]
    errors: tuple[str, ...]


class _Parser:
    def __init__(self, tokens: tuple[Token, ...], partial: bool) -> None:
        self.tokens = tokens
        self.index = 0
        self.partial = partial

    @property
    def current(self) -> Token:
        return self.tokens[self.index]

    def accept(self, kind: str) -> bool:
        if self.current.kind != kind:
            return False
        self.index += 1
        return True

    def items(self, close: str) -> tuple[Expression, ...]:
        values: list[Expression] = []
        while True:
            if self.accept("newline") or self.accept(","):
                continue
            if self.accept(close) or (self.partial and self.current.kind == "eof"):
                return tuple(values)
            values.append(self.expression())

    def expression(self) -> Expression:
        token = self.current
        if self.accept("string"):
            if not token.closed and not self.partial:
                raise ValueError("Unclosed string")
            return token.text
        if self.accept("number"):
            try:
                return int(token.text)
            except ValueError:
                return float(token.text)
        if self.accept("["):
            return self.items("]")
        if self.accept("name"):
            literals = {"true": True, "false": False, "null": None}
            if token.text in literals:
                return literals[token.text]
            if token.text[0].isupper() and self.accept("("):
                return Call(token.text, self.items(")"))
            return Reference(token.text)
        raise ValueError("Expected a value")


def parse(source: str, *, partial: bool = False) -> ParseResult:
    parser = _Parser(tokenize(source), partial)
    statements: dict[str, Expression] = {}
    errors: list[str] = []
    while parser.current.kind != "eof":
        if parser.accept("newline"):
            continue
        start = parser.current
        if parser.accept("name") and not start.text.startswith("@") and parser.accept("="):
            try:
                value = parser.expression()
                if parser.current.kind not in {"newline", "eof"}:
                    raise ValueError("Unsupported expression")
                statements[start.text] = value
            except (ValueError, RecursionError) as error:
                errors.append(f"{start.text}: {error}")
        while parser.current.kind not in {"newline", "eof"}:
            parser.index += 1
    return ParseResult(statements, tuple(errors))
