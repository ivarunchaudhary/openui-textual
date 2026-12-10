"""Tokenize OpenUI Lang source without depending on a renderer."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

_NAME = re.compile(r"[$@]?[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]*)?")
_OPERATORS = {"==", "!=", ">=", "<=", "&&", "||"}
_PUNCTUATION = frozenset("=><+-*/%&|!?:.,()[]{}")
_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\"}
_JSON_ESCAPES = {**_ESCAPES, "r": "\r", "b": "\b", "f": "\f", "/": "/", '"': '"'}
_UNICODE_ESCAPE = re.compile(r"\\u[0-9a-fA-F]{4}(?:\\u[0-9a-fA-F]{4})?")


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int
    closed: bool = True


def _string(source: str, start: int) -> Token:
    quote = source[start]
    escapes = _JSON_ESCAPES if quote == '"' else {**_ESCAPES, "'": "'"}
    index = start + 1
    decoded: list[str] = []
    while index < len(source):
        char = source[index]
        if char == quote:
            return Token("string", "".join(decoded), start, index + 1)
        if char != "\\":
            decoded.append(char)
            index += 1
            continue
        if index + 1 == len(source):
            decoded.append("\\")
            break
        unicode_escape = _UNICODE_ESCAPE.match(source, index) if quote == '"' else None
        if unicode_escape:
            decoded.append(json.loads('"' + unicode_escape[0] + '"'))
            index = unicode_escape.end()
            continue
        escaped = source[index + 1]
        decoded.append(escapes.get(escaped, "\\" + escaped))
        index += 2
    return Token("string", "".join(decoded), start, len(source), closed=False)


def tokenize(source: str) -> tuple[Token, ...]:
    """Return tokens with character offsets. Preserve newlines for statement splitting."""
    tokens: list[Token] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char == "#" or source.startswith("//", index):
            newline = source.find("\n", index)
            index = len(source) if newline == -1 else newline
            continue
        if char in "\"'":
            token = _string(source, index)
        else:
            previous_is_value = bool(tokens) and (
                tokens[-1].kind in {"name", "number", "string", ")", "]"}
            )
            match = _NAME.match(source, index)
            number = _NUMBER.match(source, index) if char != "-" or not previous_is_value else None
            pair = source[index : index + 2]
            if match:
                token = Token("name", match[0], index, match.end())
            elif number:
                token = Token("number", number[0], index, number.end())
            elif pair in _OPERATORS:
                token = Token(pair, pair, index, index + 2)
            elif char in _PUNCTUATION or char == "\n":
                kind = {"&": "&&", "|": "||", "\n": "newline"}.get(char, char)
                token = Token(kind, char, index, index + 1)
            else:
                index += 1
                continue
        tokens.append(token)
        index = token.end
    tokens.append(Token("eof", "", len(source), len(source)))
    return tuple(tokens)
