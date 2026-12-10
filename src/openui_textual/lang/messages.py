"""Read and write stored OpenUI response envelopes."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode

_PREFIX = "]]>openui:"
_CONTENT_PREFIX = _PREFIX + "content"
_MARKER = re.compile(r"\]\]>openui:([a-z]+)(?:\?(.*))?\Z")
_CONTENT = re.compile(r"\]\]>openui:content(?=\?|$)")
_NO_CONTEXT = object()


@dataclass(frozen=True)
class StoredMessage:
    content: str
    context: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    ended: bool = False


def read_message(source: str, *, partial: bool = False) -> StoredMessage:
    last_line = source.rpartition("\n")[2]
    cutoff = last_line.rfind("]]>")
    pending_content = partial and cutoff >= 0 and _CONTENT_PREFIX.startswith(last_line[cutoff:])
    if _PREFIX not in source and not (
        pending_content or (partial and last_line and _PREFIX.startswith(last_line))
    ):
        return StoredMessage(source)

    lines = source.replace("\r\n", "\n").split("\n")
    content: list[str] = []
    context: list[str] | None = None
    section: list[str] | None = content
    attributes: dict[str, str] = {}
    ended = False
    for index, line in enumerate(lines):
        embedded = _CONTENT.search(line)
        trailing = partial and index == len(lines) - 1
        if trailing and line and (line.startswith(_PREFIX) or _PREFIX.startswith(line)):
            break
        if trailing and (embedded is not None or pending_content):
            position = embedded.start() if embedded is not None else cutoff
            if position and section is not None:
                section.append(line[:position])
            break
        marker = _MARKER.fullmatch(line[embedded.start() :] if embedded is not None else line)
        if marker is None:
            if section is not None:
                section.append(line)
            continue
        kind, encoded = marker.groups()
        if kind == "content":
            content = []
            context = None
            section = content
            attributes = dict(parse_qsl(encoded or "", keep_blank_values=True))
            ended = False
        elif kind == "context":
            context = []
            section = context
        elif kind == "end":
            ended = True
        else:
            section = None
    return StoredMessage(
        "\n".join(content), "\n".join(context) if context is not None else None, attributes, ended
    )


def write_message(
    content: str,
    *,
    library: str | None = None,
    context: object = _NO_CONTEXT,
    ended: bool = False,
) -> str:
    marker = _PREFIX + "content"
    if library is not None:
        marker += "?" + urlencode({"library": library})
    lines = [marker, content]
    if context is not _NO_CONTEXT:
        lines.extend(
            (_PREFIX + "context", json.dumps(context, ensure_ascii=False, allow_nan=False))
        )
    if ended:
        lines.append(_PREFIX + "end")
    return "\n".join(lines)
