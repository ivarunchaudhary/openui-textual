"""Values produced by the evaluator and consumed by renderers."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Union


class Absent(Enum):
    """A value to omit from arrays and component slots."""

    VALUE = 0


MISSING = Absent.VALUE


@dataclass(frozen=True)
class Node:
    name: str
    props: dict[str, Value]

    @property
    def children(self) -> tuple[tuple[int, Node], ...]:
        values = self.props.get("children")
        if not isinstance(values, tuple):
            return ()
        return tuple(
            (index, child) for index, child in enumerate(values) if isinstance(child, Node)
        )


Value = Union[str, int, float, bool, None, Node, Absent, "tuple[Value, ...]", "dict[str, Value]"]


def to_data(value: Value) -> object:
    """Convert a tree or a value to its fixture representation."""
    if isinstance(value, Node):
        return {"type": value.name, "props": to_data(value.props)}
    if isinstance(value, tuple):
        return [to_data(item) for item in value if item is not MISSING]
    if isinstance(value, dict):
        return {key: to_data(item) for key, item in value.items() if item is not MISSING}
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if value is not MISSING else None
