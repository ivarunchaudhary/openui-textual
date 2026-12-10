"""Pure aggregation, filtering, and math functions."""

from __future__ import annotations

import math
from collections.abc import Callable

from .operators import binary, number, string
from .values import MISSING, Value

_AGGREGATES = {"Count", "Sum", "Avg", "Min", "Max", "First", "Last"}
_MATH = {"Round", "Abs", "Floor", "Ceil"}
SUPPORTED = _AGGREGATES | _MATH | {"Filter"}


def _field(value: Value, path: str) -> Value:
    for key in path.split(".") if path else ():
        if isinstance(value, dict):
            value = value.get(key)
        else:
            return None
    return value


def _matches(value: Value, op: str, target: Value) -> bool:
    if op == "contains":
        return string(target) in string(value)
    if op in {"==", "!=", ">", "<", ">=", "<="}:
        return binary(op, value, target) is True
    return False


def _map_math(value: Value, function: Callable[[int | float], int | float]) -> Value:
    if isinstance(value, tuple):
        return tuple(_map_math(item, function) for item in value if item is not MISSING)
    numeric = number(value)
    return numeric if not math.isfinite(numeric) else function(numeric)


def run(name: str, args: tuple[Value, ...]) -> Value:
    value = args[0] if args else None
    items = tuple(item for item in value if item is not MISSING) if isinstance(value, tuple) else ()
    if name == "Count":
        return len(items)
    if name == "First":
        return items[0] if items else None
    if name == "Last":
        return items[-1] if items else None
    if name == "Filter":
        field = string(args[1]) if len(args) > 1 else ""
        op = string(args[2]) or "==" if len(args) > 2 else "=="
        target = args[3] if len(args) > 3 else None
        return tuple(item for item in items if _matches(_field(item, field), op, target))
    if name in _MATH:
        if name == "Round":
            digits = number(args[1]) if len(args) > 1 else 0
            scale = 10.0**digits
            return _map_math(value, lambda item: math.floor(item * scale + 0.5) / scale)
        functions: dict[str, Callable[[int | float], int | float]] = {
            "Abs": abs,
            "Floor": math.floor,
            "Ceil": math.ceil,
        }
        return _map_math(value, functions[name])
    numbers = tuple(number(item) for item in items)
    if name == "Sum":
        return sum(numbers)
    if name == "Avg":
        return sum(numbers) / len(numbers) if numbers else 0
    if name == "Min":
        return min(numbers, default=0)
    if name == "Max":
        return max(numbers, default=0)
    raise ValueError(f"Unsupported built-in {name}")
