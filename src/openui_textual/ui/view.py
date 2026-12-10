"""Native Textual components, keyed DOM reconciliation, and effect delivery."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from importlib.resources import files

from rich.text import Text
from textual import on
from textual.containers import Vertical
from textual.content import Content
from textual.widget import Widget
from textual.widgets import Button, DataTable, Input, Select, Static, TabbedContent, TabPane
from textual_plotext import PlotextPlot

from openui_textual.lang import Effect, Event, Fetch, Runtime, Stream, Wake
from openui_textual.lang.editing import merge_program
from openui_textual.lang.errors import OpenUIError
from openui_textual.lang.evaluator import Function, summarize
from openui_textual.lang.library import Library
from openui_textual.lang.operators import number, string
from openui_textual.lang.runtime import nested_nodes, walk
from openui_textual.lang.values import MISSING, Node, Value

Tool = Callable[[dict[str, Value]], object]
ActionHandler = Callable[[Event], Awaitable[None] | None]
ErrorHandler = Callable[[tuple[OpenUIError, ...]], Awaitable[None] | None]
Factory = Callable[[Node], Widget]

_CONTAINERS = {"Card", "Stack", "Form", "FormControl", "Buttons"}
_TEXT = {
    "CardHeader": "title",
    "TextContent": "text",
    "Text": "text",
    "Callout": "title",
    "Tag": "text",
}
_CHARTS = {"BarChart", "LineChart", "PieChart"}
_NATIVE = _CONTAINERS | _TEXT.keys() | _CHARTS | {"Button", "Input", "Select", "Table", "Tabs"}


def _items(value: Value) -> tuple[Value, ...]:
    return value if isinstance(value, tuple) else ()


def _text(value: Value) -> str:
    return "" if value is None or value is MISSING else string(value)


class _OpenUIComponent(Vertical):
    def __init__(self, name: str, view: OpenUIView) -> None:
        super().__init__(classes=f"openui-{name.lower()}")
        self.component_name = name
        self.view = view
        self.node: Node | None = None
        self._primary: Widget | None = None
        self._caption = Static(markup=False, classes="openui-headline")
        self._secondary = Static(markup=False, classes="openui-secondary")
        self._error = Static(markup=False, classes="openui-error")
        self._components: dict[tuple[str, int], _OpenUIComponent] = {}
        self._options: tuple[tuple[str, str], ...] = ()
        self._panes: dict[str, tuple[TabPane, _OpenUIComponent]] = {}
        self._scope: str | None = None

    async def _mount_control(self, widget: Widget) -> None:
        if not widget.is_mounted:
            await self.mount(widget)

    async def update_node(self, node: Node, scope: str | None = None) -> None:
        changed = node != self.node
        self.node = node
        self._scope = _text(node.props.get("name")) if node.name == "Form" else scope
        if node.name in {"Button", "Input", "Select"}:
            await self._update_control(node)
            return
        if node.name in self.view.factories:
            if changed:
                if self._primary is not None:
                    await self._primary.remove()
                self._primary = self.view.factories[node.name](node)
                await self._mount_control(self._primary)
            return
        if node.name == "Table":
            if changed:
                await self._table(node)
            return
        if node.name in _CHARTS:
            if changed:
                await self._chart(node)
            return
        if node.name == "Tabs":
            await self._tabs(node)
            return
        if node.name in _CONTAINERS:
            row = node.props.get("direction") == "row"
            self.styles.layout = "horizontal" if row else "vertical"
            self.set_class(row, "openui-row")
            if node.name == "FormControl":
                await self._mount_control(self._caption)
                self._caption.update(_text(node.props.get("label")))
            children = node.props
            if node.name == "Form" and "fields" in children:
                children = {"fields": children["fields"], "buttons": children.get("buttons")}
            await self.reconcile(tuple(nested_nodes(children)), self._scope)
            if node.name == "FormControl":
                await self._mount_control(self._secondary)
                self._secondary.update(_text(node.props.get("hint")))
            return
        await self._mount_control(self._caption)
        prop = _TEXT.get(node.name)
        self._caption.update(_text(node.props.get(prop)) if prop else f"[{node.name}]")
        if node.name in {"CardHeader", "Callout"}:
            subtitle = _text(node.props.get("subtitle") or node.props.get("description"))
            if subtitle or self._secondary.is_mounted:
                await self._mount_control(self._secondary)
                self._secondary.update(subtitle)
                self._secondary.display = bool(subtitle)
        if prop is None:
            await self.reconcile(tuple(nested_nodes(node.props)), self._scope)

    async def _update_control(self, node: Node) -> None:
        props = node.props
        if node.name == "Button":
            label = _text(props.get("label")) or "Continue"
            variants = {"primary": "primary", "secondary": "default", "destructive": "error"}
            variant = variants.get(_text(props.get("type") or props.get("variant")), "default")
            if self._primary is None:
                self._primary = Button(Text(label), disabled=self.view.runtime.streaming)
                await self._mount_control(self._primary)
            if isinstance(self._primary, Button):
                self._primary.label = Text(label)
                self._primary.variant = variant
                self._primary.disabled = self.view.runtime.streaming
            return
        value = _text(self.view.runtime.input_value(node, self._scope))
        placeholder = _text(props.get("placeholder"))
        if node.name == "Input":
            if self._primary is None:
                self._primary = Input(select_on_focus=False)
                await self._mount_control(self._primary)
            assert isinstance(self._primary, Input)
            self._primary.placeholder = placeholder
            self._primary.password = props.get("type") == "password"
            with self._primary.prevent(Input.Changed):
                if self._primary.value != value:
                    self._primary.value = value
        else:
            options = tuple(
                dict(
                    (_text(item.props.get("value")), _text(item.props.get("label")))
                    for item in nested_nodes(props.get("items"))
                ).items()
            )
            if self._primary is None:
                self._primary = Select[str]([], prompt=placeholder or "Select")
                await self._mount_control(self._primary)
            assert isinstance(self._primary, Select)
            with self._primary.prevent(Select.Changed):
                if options != self._options:
                    self._primary.set_options((Text(label), key) for key, label in options)
                    self._options = options
                self._primary.value = value if value in dict(options) else Select.NULL
        error = self.view.runtime.field_errors.get((self._scope, _text(props.get("name"))))
        if error or self._error.is_mounted:
            await self._mount_control(self._error)
            self._error.update(f"Check {error}" if error else "")
            self._error.display = bool(error)

    async def _table(self, node: Node) -> None:
        if self._primary is None:
            self._primary = DataTable[Text](zebra_stripes=True, cursor_type="row")
            await self._mount_control(self._primary)
        assert isinstance(self._primary, DataTable)
        row = self._primary.cursor_row
        self._primary.clear(columns=True)
        columns = list(nested_nodes(node.props.get("columns")))
        self._primary.add_columns(*(Text(_text(col.props.get("label"))) for col in columns))
        data = [_items(col.props.get("data")) for col in columns]
        for index in range(max(map(len, data), default=0)):
            self._primary.add_row(
                *(Text(_text(col[index])) if index < len(col) else Text() for col in data)
            )
        if data and self._primary.row_count:
            self._primary.move_cursor(row=min(row, self._primary.row_count - 1))

    async def _chart(self, node: Node) -> None:
        if self._primary is None:
            self._primary = PlotextPlot()
            await self._mount_control(self._primary)
        assert isinstance(self._primary, PlotextPlot)
        plot = self._primary.plt
        plot.clear_data()
        labels = [_text(item) for item in _items(node.props.get("labels"))]

        def series(value: Value) -> list[float]:
            return [float(number(item)) for item in _items(value)]

        if node.name == "PieChart":
            values = series(node.props.get("values"))
            if labels and values:
                plot.bar(labels[: len(values)], values[: len(labels)], orientation="horizontal")
        else:
            for item in nested_nodes(node.props.get("series")):
                values = series(item.props.get("values"))
                if values:
                    label = _text(item.props.get("category") or item.props.get("name"))
                    if node.name == "BarChart" and len(labels) >= len(values):
                        plot.bar(labels[: len(values)], values, label=label)
                    else:
                        plot.plot(values, label=label)
                        if labels:
                            shown = labels[: len(values)]
                            plot.xticks(list(range(1, len(shown) + 1)), shown)
        plot.xlabel(_text(node.props.get("xLabel")))
        plot.ylabel(_text(node.props.get("yLabel")))
        self._primary.refresh()

    async def _tabs(self, node: Node) -> None:
        if self._primary is None:
            self._primary = TabbedContent()
            await self._mount_control(self._primary)
        assert isinstance(self._primary, TabbedContent)
        items = {
            _text(item.props.get("value")): item for item in nested_nodes(node.props.get("items"))
        }
        for key, (pane, _) in tuple(self._panes.items()):
            if key not in items and pane.id:
                await self._primary.remove_pane(pane.id)
                del self._panes[key]
        for key, item in items.items():
            if key not in self._panes:
                surface = _OpenUIComponent("", self.view)
                pane = TabPane(Content(_text(item.props.get("trigger"))), surface)
                self._panes[key] = (pane, surface)
                await self._primary.add_pane(pane)
            pane, surface = self._panes[key]
            if pane.id:
                self._primary.get_tab(pane.id).label = Content(_text(item.props.get("trigger")))
            await surface.reconcile(tuple(nested_nodes(item.props.get("content"))), self._scope)

    async def reconcile(self, children: tuple[Node, ...], scope: str | None = None) -> None:
        counts: Counter[str] = Counter()
        wanted: dict[tuple[str, int], Node] = {}
        for node in children:
            wanted[(node.key, counts[node.key])] = node
            counts[node.key] += 1
        for key, existing in tuple(self._components.items()):
            desired = wanted.get(key)
            if desired is None or existing.component_name != desired.name:
                await existing.remove()
                del self._components[key]
        previous: _OpenUIComponent | None = None
        for key, node in wanted.items():
            widget = self._components.get(key)
            if widget is None:
                widget = _OpenUIComponent(node.name, self.view)
                self._components[key] = widget
                if previous is not None:
                    await self.mount(widget, after=previous)
                elif self._caption.is_mounted:
                    await self.mount(widget, after=self._caption)
                elif self.children:
                    await self.mount(widget, before=0)
                else:
                    await self.mount(widget)
            else:
                anchor = previous or (self._caption if self._caption.is_mounted else None)
                index = self.children.index(anchor) + 1 if anchor is not None else 0
                if self.children[index] is not widget:
                    self.move_child(widget, before=self.children[index])
            await widget.update_node(node, scope)
            previous = widget

    @on(Button.Pressed)
    async def _pressed(self, event: Button.Pressed) -> None:
        if self.node is not None and event.button is self._primary:
            event.stop()
            await self.view.click(self.node.key)

    @on(Input.Changed)
    async def _typed(self, event: Input.Changed) -> None:
        if self.node is not None and event.input is self._primary:
            event.stop()
            if event.value == event.input.value:
                await self.view.type(self.node.key, event.value)

    @on(Select.Changed)
    async def _selected(self, event: Select.Changed) -> None:
        if self.node is not None and event.select is self._primary:
            event.stop()
            if event.value == event.select.value:
                await self.view.type(
                    self.node.key, event.value if isinstance(event.value, str) else None
                )


class OpenUIView(Vertical):
    """Feed chunks after mounting. Providers and event callbacks belong to the host."""

    DEFAULT_CSS = (
        files("openui_textual").joinpath("ui").joinpath("theme.tcss").read_text(encoding="utf-8")
    )

    def __init__(
        self,
        library: Library | None = None,
        *,
        tool_provider: Mapping[str, Tool] | None = None,
        functions: Mapping[str, Function] | None = None,
        on_action: ActionHandler | None = None,
        on_error: ErrorHandler | None = None,
        inspect_program: bool = False,
        factories: Mapping[str, Factory] | None = None,
    ) -> None:
        super().__init__()
        self.library = library or Library.default()
        self.tool_provider = dict(tool_provider or {})
        self.functions = dict(functions or {})
        self.runtime = Runtime(self.library, functions=self.functions)
        self.factories = dict(factories or {})
        self._on_action = on_action
        self._on_error = on_error
        self._inspect = inspect_program
        self._stream = Stream()
        self._lock = asyncio.Lock()
        self._surface = _OpenUIComponent("", self)
        self._status = Static(markup=False, classes="openui-status")
        self._inspector = Static(markup=False, classes="openui-inspector")
        self._previous_errors: tuple[OpenUIError, ...] = ()
        self._patch = False
        self._new_stream = False
        self._has_chunk = False
        self._before_stream: Runtime | None = None

    async def on_mount(self) -> None:
        if self._inspect:
            await self.mount(self._inspector)
        await self.mount(self._status, self._surface)
        self._status.display = False

    async def feed(self, chunk: str, *, patch: bool = False) -> None:
        async with self._lock:
            if not self._has_chunk:
                self._patch = patch
                self._before_stream = self.runtime if self._new_stream else None
                self._has_chunk = True
            if self._new_stream and not self._patch:
                self.runtime = Runtime(self.library, functions=self.functions)
            self._new_stream = False
            result = self._stream.push(chunk)
            if not self._patch:
                self.runtime.set_program(result)
            else:
                self.runtime.streaming = True
            await self._render_program()

    async def end_stream(self) -> None:
        async with self._lock:
            program = self._stream.push("", is_last=True)
            if self._patch:
                program = merge_program(self.runtime.program, program)
            self.runtime.set_program(program, partial=False)
            self._new_stream = True
            self._has_chunk = False
            self._before_stream = None
            self._apply(self.runtime.stream_ended())
            await self._render_program()

    async def abort_stream(self) -> None:
        async with self._lock:
            if not self._has_chunk:
                return
            self._stream.reset()
            if self._before_stream is not None:
                self.runtime = self._before_stream
            elif not self._patch:
                self.runtime = Runtime(self.library, functions=self.functions)
            self.runtime.streaming = False
            self._before_stream = None
            self._new_stream = True
            self._has_chunk = False
            await self._render_program()

    async def click(self, key: str) -> None:
        async with self._lock:
            self._apply(self.runtime.click(key))
            await self._render_program()

    async def type(self, key: str, value: Value) -> None:
        async with self._lock:
            self._apply(self.runtime.type(key, value))
            await self._render_program()

    async def _render_program(self) -> None:
        result = self.runtime.evaluate()
        node = result.root
        await self._surface.reconcile((node,) if node is not None else ())
        status = (
            "Streaming…"
            if self.runtime.streaming
            else "Loading tools…"
            if self.runtime.loading
            else ""
        )
        self._status.update(status)
        self._status.display = bool(status)
        warnings = tuple(
            dict.fromkeys(
                OpenUIError(
                    "render-fallback",
                    f"Displaying {item.name} with a generic container",
                    "runtime",
                    item.key.split("/", 1)[0],
                    severity="warning",
                )
                for item, _ in (walk(node) if node is not None else ())
                if item.name not in _NATIVE
                and item.name not in self.factories
                and item.name not in {"Col", "Series", "SelectItem", "TabItem"}
            )
        )
        errors = (*result.errors, *warnings)
        if self._inspect:
            summary = summarize(self.runtime.program, result)
            summary.update(self.runtime.query_status)
            summary["errors"] = [error.as_dict() for error in errors]
            self._inspector.update(json.dumps(summary, indent=2, ensure_ascii=False))
        if errors != self._previous_errors:
            self._previous_errors = errors
            if self._on_error is not None:
                callback = self._on_error(errors)
                if callback is not None:
                    self.run_worker(callback, exit_on_error=False)

    def _apply(self, effects: tuple[Effect, ...]) -> None:
        for effect in effects:
            if isinstance(effect, Fetch):
                self.run_worker(self._fetch(effect, self.runtime), exit_on_error=False)
            elif isinstance(effect, Wake):
                self.run_worker(self._wake(effect, self.runtime), exit_on_error=False)
            elif self._on_action is not None:
                callback = self._on_action(effect)
                if callback is not None:
                    self.run_worker(callback, exit_on_error=False)

    async def _fetch(self, effect: Fetch, runtime: Runtime) -> None:
        tool = self.tool_provider.get(effect.tool)
        error = None
        value: object = None
        if tool is None:
            names = ", ".join(sorted(self.tool_provider)) or "none"
            error = f"Tool {effect.tool!r} not found. Available tools: {names}"
        else:
            try:
                if inspect.iscoroutinefunction(tool):
                    value = await tool(effect.args)
                else:
                    value = await asyncio.to_thread(tool, effect.args)
                    if inspect.isawaitable(value):
                        value = await value
            except Exception as exc:
                error = str(exc)
        async with self._lock:
            if runtime is self.runtime:
                self._apply(runtime.complete(effect.id, value, error=error, missing=tool is None))
                await self._render_program()

    async def _wake(self, effect: Wake, runtime: Runtime) -> None:
        await asyncio.sleep(effect.after_seconds)
        async with self._lock:
            if runtime is self.runtime:
                self._apply(runtime.wake(effect))
                await self._render_program()
