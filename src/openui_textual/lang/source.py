"""Extract a program from OpenUI response text."""

from __future__ import annotations

import re

from .messages import read_message

_STATEMENT = re.compile(r"^\s*\$?[A-Za-z_][A-Za-z0-9_]*\s*=(?!=)")
_FENCE = re.compile(r"^\s*```([\w-]*)[ \t]*(.*)$")
_STRING_OR_COMMENT = re.compile(r"""\\"|\\\\|["']|//|#""")


def _starts_program(lines: list[str]) -> bool:
    first = next(
        (line for line in lines if line.strip() and not line.lstrip().startswith(("#", "//"))), ""
    )
    return bool(_STATEMENT.match(first))


def _quote_after(line: str, quote: str | None) -> str | None:
    for match in _STRING_OR_COMMENT.finditer(line):
        mark = match[0]
        if quote is not None:
            if mark == quote and not (
                mark == "'" and line[match.start() - 1 : match.start()] == "\\"
            ):
                quote = None
        elif mark in {"//", "#"}:
            break
        elif mark in {'"', "'"}:
            quote = mark
    return quote


def prepare(source: str, *, partial: bool = False) -> str:
    """Select fenced or bare source from the response's active content."""
    blocks: list[list[str]] = []
    outside: list[str] = []
    block: list[str] | None = None
    script = False
    quote: str | None = None
    for line in read_message(source, partial=partial).content.split("\n"):
        candidate = _FENCE.match(line) if quote != '"' else None
        if candidate and "```" not in candidate[2]:
            if block is not None:
                block = None
                script = False
            else:
                block = []
                tag, code = candidate.groups()
                script = tag == "openui-js"
                if not script:
                    blocks.append(block)
                    if code:
                        block.append(code)
                        quote = _quote_after(code, None)
                    continue
            quote = None
        elif block is not None:
            if not script:
                block.append(line)
                quote = _quote_after(line, quote)
        else:
            outside.append(line)
            if quote is not None or _STATEMENT.match(line):
                quote = _quote_after(line, quote)
    if any(_starts_program(lines) for lines in blocks):
        return "\n".join("\n".join(lines) for lines in blocks)
    if any(_STATEMENT.match(line) for line in outside):
        return "\n".join(outside)
    return "\n".join("\n".join(lines) for lines in blocks) if blocks else "\n".join(outside)
