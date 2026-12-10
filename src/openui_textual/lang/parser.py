"""Parse OpenUI statements and expressions with prefix recovery."""

from __future__ import annotations

from dataclasses import dataclass

from .ast import Binary, Binding, Call, Conditional, Expression, Member, Object, Reference, Unary
from .errors import OpenUIError
from .lexer import Token, tokenize
from .source import prepare

_PRECEDENCE = {
    "||": 1,
    "&&": 2,
    "==": 3,
    "!=": 3,
    ">": 4,
    ">=": 4,
    "<": 4,
    "<=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
    "%": 6,
}
_LITERAL = {"true": True, "false": False, "null": None}
_CLOSE = {"(": ")", "[": "]", "{": "}"}
_CLOSERS = frozenset(_CLOSE.values())


@dataclass(frozen=True)
class ParseResult:
    statements: dict[str, Expression]
    errors: tuple[OpenUIError, ...]
    incomplete: bool = False


def _balanced_tokens(source: str) -> tuple[Token, ...]:
    tokens = tokenize(source)
    output: list[Token] = []
    stack: list[str] = []
    for token in tokens[:-1]:
        if token.kind in _CLOSE:
            stack.append(_CLOSE[token.kind])
        elif token.kind in _CLOSERS:
            if not stack or stack[-1] != token.kind:
                continue
            stack.pop()
        if token.kind != "newline" or not stack:
            output.append(token)
    end = tokens[-1]
    output.extend(Token(kind, kind, end.start, end.end, False) for kind in reversed(stack))
    output.append(end)
    return tuple(output)


class _Parser:
    def __init__(self, tokens: tuple[Token, ...]) -> None:
        self.tokens = tokens
        self.index = 0

    @property
    def current(self) -> Token:
        return self.tokens[self.index]

    def accept(self, kind: str) -> bool:
        if self.current.kind != kind:
            return False
        self.index += 1
        return True

    def require(self, kind: str) -> None:
        if not self.accept(kind):
            raise ValueError(f"Expected {kind}")

    def skip_newlines(self) -> None:
        while self.accept("newline"):
            pass

    def sequence(self, close: str) -> tuple[Expression, ...]:
        values: list[Expression] = []
        while not self.accept(close):
            if not self.accept(","):
                values.append(self.expression())
        return tuple(values)

    def key(self) -> str:
        token = self.current
        if token.kind in {"eof", "newline", ":", ")", "]", "}"}:
            raise ValueError("Expected a key")
        self.index += 1
        if token.kind in {"name", "string", "number"}:
            return token.text.removeprefix("$") if token.kind == "name" else token.text
        return "?"

    def primary(self) -> Expression:
        token = self.current
        if self.accept("string"):
            return token.text
        if self.accept("number"):
            try:
                return int(token.text)
            except ValueError:
                return float(token.text)
        if self.accept("["):
            return self.sequence("]")
        if self.accept("{"):
            entries: list[tuple[str, Expression]] = []
            while not self.accept("}"):
                if not self.accept(","):
                    key = self.key()
                    self.require(":")
                    entries.append((key, self.expression()))
            return Object(tuple(entries))
        if self.accept("("):
            value = self.expression()
            self.require(")")
            return value
        if self.accept("name"):
            name = token.text
            if name in _LITERAL:
                return _LITERAL[name]
            if self.accept("("):
                args = self.sequence(")")
                if name[0].isupper() or name.startswith("@"):
                    return Call(name, args)
            if name.startswith("$") and self.accept("="):
                return Binding(name, self.expression())
            return Reference(name)
        raise ValueError("Expected a value")

    def operand(self) -> Expression:
        token = self.current
        if self.accept("!") or self.accept("-"):
            return Unary(token.kind, self.operand())
        value = self.primary()
        while True:
            if self.accept("."):
                value = Member(value, self.key(), indexed=False)
            elif self.accept("["):
                value = Member(value, self.expression(), indexed=True)
                self.require("]")
            else:
                return value

    def expression(self, minimum: int = 0) -> Expression:
        value = self.operand()
        while (precedence := _PRECEDENCE.get(self.current.kind, -1)) >= minimum:
            op = self.current.kind
            self.index += 1
            value = Binary(op, value, self.expression(precedence + 1))
        if minimum == 0:
            boundary = self.index
            self.skip_newlines()
            if self.accept("?"):
                self.skip_newlines()
                then = self.expression()
                self.skip_newlines()
                self.require(":")
                self.skip_newlines()
                return Conditional(value, then, self.expression())
            self.index = boundary
        return value


def parse(source: str, *, partial: bool = False) -> ParseResult:
    return parse_prepared(prepare(source, partial=partial), partial=partial)[0]


def parse_prepared(
    prepared: str,
    *,
    partial: bool,
    completed: dict[str, Expression] | None = None,
) -> tuple[ParseResult, int, dict[str, Expression]]:
    parser = _Parser(_balanced_tokens(prepared))
    statements = dict(completed or {})
    stable = dict(statements)
    end = 0
    incomplete = False
    while parser.current.kind != "eof":
        if parser.accept("newline"):
            continue
        start = parser.current
        parsed_value: tuple[str, Expression] | None = None
        if (
            parser.accept("name")
            and not start.text.startswith("@")
            and start.text not in _LITERAL
            and parser.accept("=")
        ):
            boundary = parser.index
            try:
                value = parser.expression()
                needs_closing = any(
                    not token.closed for token in parser.tokens[boundary : parser.index]
                )
                incomplete |= needs_closing
                if not (partial and needs_closing and start.text in statements):
                    statements[start.text] = value
                if not needs_closing:
                    parsed_value = (start.text, value)
            except ValueError:
                incomplete |= parser.current.kind == "eof"
            except RecursionError:
                return (
                    ParseResult(
                        {}, (OpenUIError("parse-exception", "Expression nesting too deep"),)
                    ),
                    0,
                    stable,
                )
        while parser.current.kind not in {"newline", "eof"}:
            parser.index += 1
        if parser.current.kind == "newline":
            next_index = parser.index + 1
            while parser.tokens[next_index].kind == "newline":
                next_index += 1
            following = parser.tokens[next_index]
            # A slash at the end of a chunk may become a comment opener.
            provisional_comment = following.kind == "/" and following.end == len(prepared)
            if (
                (stable or parsed_value is not None)
                and following.kind not in {"?", "eof"}
                and not provisional_comment
            ):
                end = parser.current.end
                if parsed_value is not None:
                    stable[parsed_value[0]] = parsed_value[1]
    errors: tuple[OpenUIError, ...] = ()
    if not partial and not statements and tokenize(prepared)[0].kind != "eof":
        errors = (OpenUIError("parse-failed", "No OpenUI statements could be parsed"),)
    return ParseResult(statements, errors, incomplete), end, stable
