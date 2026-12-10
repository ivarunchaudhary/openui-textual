"""Stream OpenUI Lang into native Textual widgets."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .lang.library import Library

if TYPE_CHECKING:
    from .ui.view import OpenUIView

__all__ = ["Library", "OpenUIView"]


def __getattr__(name: str) -> type[OpenUIView]:
    if name == "OpenUIView":
        from .ui.view import OpenUIView

        return OpenUIView
    raise AttributeError(name)
