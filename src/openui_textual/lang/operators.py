"""Pure expression operators used by the evaluator."""

from __future__ import annotations

import math
import re

from .values import MISSING, Value

_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_RADIX = re.compile(r"0(?:[xX][0-9A-Fa-f]+|[oO][0-7]+|[bB][01]+)")


def truthy(value: Value) -> bool:
    if isinstance(value, (tuple, dict)):
        return True
    if isinstance(value, float) and math.isnan(value):
        return False
    return value is not MISSING and bool(value)


def _parse_number(value: str) -> int | float | None:
    text = value.strip()
    if not text:
        return 0
    if _RADIX.fullmatch(text):
        return int(text, 0)
    if _DECIMAL.fullmatch(text) or text in {"Infinity", "+Infinity", "-Infinity"}:
        return float(text)
    return None


def number(value: Value) -> int | float:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        result = _parse_number(value)
        return 0 if result is None else result
    return 0


def string(value: Value) -> str:
    if value is None or value is MISSING:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, tuple):
        return ",".join(string(item) for item in value if item is not MISSING)
    if not isinstance(value, (str, int, float)):
        return "[object Object]"
    if isinstance(value, float):
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value.is_integer() and abs(value) < 1e21:
            return str(int(value))
    return str(value)


def equal(left: Value, right: Value) -> bool:
    if left is MISSING or left is None:
        return right is MISSING or right is None
    if right is MISSING or right is None:
        return False
    if isinstance(left, bool):
        return equal(int(left), right)
    if isinstance(right, bool):
        return equal(left, int(right))
    if isinstance(left, (str, int, float)) and isinstance(right, (str, int, float)):
        if isinstance(left, str) == isinstance(right, str):
            return left == right
        if isinstance(left, str):
            return _parse_number(left) == right
        if isinstance(right, str):
            return left == _parse_number(right)
    if isinstance(left, (str, int, float)):
        return equal(left, string(right))
    if isinstance(right, (str, int, float)):
        return equal(string(left), right)
    return left is right


def binary(op: str, left: Value, right: Value) -> Value:
    if op in {"==", "!="}:
        return equal(left, right) == (op == "==")
    if op == "+" and (isinstance(left, str) or isinstance(right, str)):
        return string(left) + string(right)
    a, b = number(left), number(right)
    match op:
        case "+":
            return a + b
        case "-":
            return a - b
        case "*":
            return a * b
        case "/":
            return a / b if b else 0
        case "%":
            return math.fmod(a, b) if b else 0
        case ">":
            return a > b
        case "<":
            return a < b
        case ">=":
            return a >= b
        case "<=":
            return a <= b
    raise ValueError(f"Unknown operator {op}")
