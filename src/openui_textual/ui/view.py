"""Textual widget for progressively rendering static OpenUI programs."""

from __future__ import annotations

from textual.containers import Vertical
from textual.widgets import Static

from openui_textual.lang.evaluator import Node, evaluate
from openui_textual.lang.parser import parse


def _text(node: Node, index: int) -> str:
    value = node.args[index] if index < len(node.args) else None
    return value if isinstance(value, str) else ""


class _Component(Vertical):
    DEFAULT_CSS = """
    _Component { height: auto; }
    _Component.card {
        border: round $accent;
        padding: 1 2;
        margin-bottom: 1;
    }
    _Component .headline { text-style: bold; }
    _Component .subtitle { color: $text-muted; }
    """

    def __init__(self, name: str) -> None:
        super().__init__(classes="card" if name == "Card" else None)
        self.component_name = name
        self._title = Static(markup=False, classes="headline")
        self._subtitle = Static(markup=False, classes="subtitle")
        self._components: dict[int, _Component] = {}
        self._rendered: Node | None = None

    async def update_node(self, node: Node) -> None:
        if node == self._rendered:
            return
        if node.name in {"Stack", "Card"}:
            direction_index = 1 if node.name == "Stack" else 2
            self.styles.layout = (
                "horizontal" if _text(node, direction_index) == "row" else "vertical"
            )
            await self.reconcile(node.children)
        else:
            await self._update_text(node)
        self._rendered = node

    async def _update_text(self, node: Node) -> None:
        if not self._title.is_mounted:
            await self.mount(self._title)
        caption = _text(node, 0) if node.name in {"CardHeader", "TextContent"} else f"[{node.name}]"
        self._title.update(caption)
        if node.name == "CardHeader":
            if not self._subtitle.is_mounted:
                await self.mount(self._subtitle)
            subtitle = _text(node, 1)
            self._subtitle.update(subtitle)
            self._subtitle.display = bool(subtitle)

    async def reconcile(self, children: tuple[tuple[int, Node], ...]) -> None:
        wanted = {index: node.name for index, node in children}
        for index, existing in tuple(self._components.items()):
            if wanted.get(index) != existing.component_name:
                await existing.remove()
                del self._components[index]
        for position, (index, node) in enumerate(children):
            widget = self._components.get(index)
            if widget is None:
                widget = _Component(node.name)
                self._components[index] = widget
                if position < len(self.children):
                    await self.mount(widget, before=position)
                else:
                    await self.mount(widget)
            await widget.update_node(node)


class OpenUIView(Vertical):
    """Feed model chunks on the Textual event loop after mounting the view."""

    def __init__(self) -> None:
        super().__init__()
        self._source = ""
        self._surface = _Component("Stack")

    async def on_mount(self) -> None:
        await self.mount(self._surface)

    async def feed(self, chunk: str) -> None:
        self._source += chunk
        await self._render_program(partial=True)

    async def end_stream(self) -> None:
        await self._render_program(partial=False)
        self._source = ""

    async def _render_program(self, *, partial: bool) -> None:
        node = evaluate(parse(self._source, partial=partial).statements)
        await self._surface.reconcile(((0, node),) if node is not None else ())
