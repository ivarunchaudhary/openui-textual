"""Validation and value extraction for interactive fields."""

from __future__ import annotations

import math
import re
from urllib.parse import urlsplit

from .operators import number, string, truthy
from .values import MISSING, BoundValue, Value

_NUMERIC = re.compile(r"^[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)")


def field_value(value: Value) -> Value:
    return value.value if isinstance(value, BoundValue) else value


def validate_field(value: Value, rules: dict[str, Value]) -> str | None:
    """Return the first failing rule, in the order declared by the caller."""
    value = field_value(value)
    empty = value is None or value is MISSING or value in ("", (), {})
    for rule, constraint in rules.items():
        if rule == "required":
            if empty and truthy(constraint):
                return rule
        elif not empty and not _passes(rule, value, constraint):
            return rule
    return None


def _passes(rule: str, value: Value, constraint: Value) -> bool:
    text = string(value)
    match rule:
        case "email":
            return not truthy(constraint) or bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", text))
        case "url":
            if not truthy(constraint):
                return True
            try:
                url = urlsplit(text)
                return bool(url.scheme and url.hostname and not any(c.isspace() for c in text))
            except ValueError:
                return False
        case "numeric":
            return not truthy(constraint) or (
                not isinstance(value, bool)
                and (
                    (isinstance(value, (int, float)) and not math.isnan(value))
                    or (isinstance(value, str) and bool(_NUMERIC.match(value.lstrip())))
                )
            )
        case "minLength":
            return len(text.encode("utf-16-le", errors="surrogatepass")) // 2 >= number(constraint)
        case "maxLength":
            return len(text.encode("utf-16-le", errors="surrogatepass")) // 2 <= number(constraint)
        case "min":
            return number(value) >= number(constraint)
        case "max":
            return number(value) <= number(constraint)
        case "pattern":
            try:
                return re.search(string(constraint), text) is not None
            except re.error:
                return False
        case _:
            return True
