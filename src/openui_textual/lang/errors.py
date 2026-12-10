"""Diagnostics shared by the engine and its hosts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class OpenUIError:
    code: str
    message: str
    source: Literal["parser", "runtime", "query", "mutation"] = "parser"
    statement_id: str | None = None
    component: str | None = None
    path: str | None = None
    hint: str | None = None
    severity: Literal["warning"] | None = None
    tool_name: str | None = None

    def as_dict(self) -> dict[str, str]:
        fields = {
            "source": self.source,
            "code": self.code,
            "message": self.message,
            "statementId": self.statement_id,
            "component": self.component,
            "path": self.path,
            "hint": self.hint,
            "severity": self.severity,
            "toolName": self.tool_name,
        }
        return {key: value for key, value in fields.items() if value is not None}
