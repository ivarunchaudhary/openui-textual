"""Stream OpenUI Lang into native Textual widgets."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .lang.library import Library

if TYPE_CHECKING:
    from .ui.agent import AgentApp
    from .ui.view import OpenUIView

__all__ = ["AgentApp", "Library", "OpenUIView"]


def __getattr__(name: str) -> type[OpenUIView] | type[AgentApp]:
    if name == "AgentApp":
        from .ui.agent import AgentApp

        return AgentApp
    if name == "OpenUIView":
        from .ui.view import OpenUIView

        return OpenUIView
    raise AttributeError(name)
