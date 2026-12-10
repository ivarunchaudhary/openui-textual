"""Pure aggregation, filtering, and math functions."""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import cmp_to_key
from unicodedata import normalize

from .operators import binary, number, string
from .values import MISSING, Value

_AGGREGATES = {"Count", "Sum", "Avg", "Min", "Max", "First", "Last"}
_MATH = {"Round", "Abs", "Floor", "Ceil"}
SUPPORTED = _AGGREGATES | _MATH | {"Filter", "Sort"}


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
    if name == "Sort":
        if not isinstance(value, tuple):
            return value
        field = string(args[1]) if len(args) > 1 else ""

        def compare(left: Value, right: Value) -> int:
            lhs, rhs = _field(left, field), _field(right, field)
            if all(
                isinstance(item, (str, int, float)) and not isinstance(item, bool)
                for item in (lhs, rhs)
            ):
                try:
                    a, b = float(string(lhs)), float(string(rhs))
                    if not math.isnan(a) and not math.isnan(b):
                        return (a > b) - (a < b)
                except ValueError:
                    pass
            a_key, b_key = _collation_key(lhs), _collation_key(rhs)
            return (a_key > b_key) - (a_key < b_key)

        return tuple(
            sorted(items, key=cmp_to_key(compare), reverse=len(args) > 2 and args[2] == "desc")
        )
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


def _collation_key(value: Value) -> tuple[str, str, tuple[bool, ...]]:
    text = "" if value is None else string(value)
    normalized = normalize("NFD", text.casefold())
    return (
        "".join(char for char in normalized if not "\u0300" <= char <= "\u036f"),
        normalized,
        tuple(char.isupper() for char in text),
    )
