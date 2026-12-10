"""Cache parsed statements while keeping the unfinished source editable."""

from __future__ import annotations

from .ast import Expression
from .library import Library
from .parser import ParseResult, parse_prepared
from .source import prepare


class Stream:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._source = ""
        self._prefix = ""
        self._statements: dict[str, Expression] = {}

    def push(
        self, chunk: str, *, is_last: bool = False, library: Library | None = None
    ) -> ParseResult:
        self._source += chunk
        prepared = prepare(self._source, partial=not is_last)
        if not prepared.startswith(self._prefix):
            self._prefix = ""
            self._statements.clear()
        tail = prepared[len(self._prefix) :]
        result, end, stable = parse_prepared(tail, partial=not is_last, completed=self._statements)
        self._prefix += tail[:end]
        self._statements = stable
        if is_last:
            self.reset()
        return result
