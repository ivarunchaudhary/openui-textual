"""Native Textual components, keyed DOM reconciliation, and effect delivery."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from importlib.resources import files

from rich.table import Table
from rich.text import Text
from textual import on
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.events import Resize
from textual.widget import Widget
from textual.widgets import (
    Button,
    DataTable,
    Input,
    LoadingIndicator,
    Select,
    SelectionList,
    Static,
    TabbedContent,
    TabPane,
)
from textual_plotext import PlotextPlot

from openui_textual.lang import Effect, Event, Fetch, Runtime, Stream, Wake
from openui_textual.lang.editing import expression_source, merge_program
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

_CONTAINERS = {"Card", "Stack", "Form", "FormControl", "Buttons", "OverviewCardItem"}
_TEXT = {
    "CardHeader": "title",
    "InlineHeader": "heading",
    "TextCallout": "title",
    "TextContent": "text",
    "Text": "value",
    "IconText": "title",
    "ImageText": "title",
    "MetricIndicatorInline": "value",
    "Callout": "title",
    "Tag": "text",
}
_CHARTS = {"BarChart", "LineChart", "PieChart"}
_CONTROLS = {"Button", "Input", "Select", "RadioGroup", "CheckBoxGroup"}
_NATIVE = _CONTAINERS | _TEXT.keys() | _CHARTS | _CONTROLS | {
    "Table",
    "Tabs",
    "EntityList",
    "OverviewCardBlock",
}
_TONES = {
    "info": "openui-info",
    "warning": "openui-warning",
    "error": "openui-danger",
    "danger": "openui-danger",
    "success": "openui-success",
    "neutral": "openui-neutral",
}
_GAPS = {"none": 0, "xs": 1, "s": 1, "m": 2, "l": 3, "xl": 4, "2xl": 5}
_SERIES_COLORS = ((0, 130, 200), (60, 180, 75), (230, 25, 75), (245, 130, 48), (145, 30, 180))


def _items(value: Value) -> tuple[Value, ...]:
    return value if isinstance(value, tuple) else ()


def _text(value: Value) -> str:
    return "" if value is None or value is MISSING else string(value)


def _component_label(node: Node) -> str:
    prop = _TEXT.get(node.name)
    if prop is None:
        return f"[{node.name}]"
    value = node.props.get(prop)
    if node.name == "Text" and prop not in node.props:
        value = node.props.get("text")
    if node.name == "MetricIndicatorInline":
        trend = node.props.get("trend")
        change = ""
        if isinstance(trend, dict):
            direction, percent = trend.get("direction"), trend.get("value")
            if direction in ("up", "down") and isinstance(percent, (int, float)):
                sign = "+" if direction == "up" else "-"
                change = f"{sign}{_text(abs(percent))}%"
        return "  ".join(filter(None, (_text(value), change, _text(node.props.get("subtext")))))
    return _text(value)


def _table_cell(value: Value) -> Text:
    if isinstance(value, Node):
        return Text(_component_label(value), style="bold" if value.name == "Tag" else "")
    return Text(_text(value))


def _entity_list(node: Node) -> Table:
    table = Table.grid(expand=True, padding=(0, 1))
    table.add_column(ratio=1)
    table.add_column(ratio=1, justify="right")

    def add_row(row: Value, style: str = "") -> None:
        if isinstance(row, dict):
            table.add_row(Text(_text(row.get("left"))), Text(_text(row.get("right"))), style=style)

    compact = node.props.get("size") == "small"
    if not compact:
        add_row(node.props.get("header"), "bold")
    for row in _items(node.props.get("rows")):
        add_row(row)
    if not compact:
        add_row(node.props.get("footer"), "bold")
    return table


def _option_label(item: Node) -> str:
    label = _text(item.props.get("label"))
    description = _text(item.props.get("description"))
    return f"{label} — {description}" if description else label


class _OpenUIComponent(Vertical):
    def __init__(self, name: str, view: OpenUIView) -> None:
        super().__init__(classes=f"openui-{name.lower()}")
        self.component_name = name
        self.view = view
        self.node: Node | None = None
        self.failure: OpenUIError | None = None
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
        if node.name in _CONTROLS:
            await self._update_control(node)
            return
        if node.name in self.view.factories:
            if changed:
                replacement = self.view.factories[node.name](node)
                if self._primary is not None:
                    await self._primary.remove()
                self._primary = replacement
                await self._mount_control(replacement)
            return
        if node.name == "EntityList":
            if changed:
                if self._primary is None:
                    self._primary = Static()
                    await self._mount_control(self._primary)
                assert isinstance(self._primary, Static)
                self._primary.update(_entity_list(node))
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
        if node.name == "OverviewCardBlock":
            await self.reconcile(tuple(nested_nodes(node.props.get("items"))), self._scope)
            self._layout_overview(self.size.width)
            return
        if node.name in _CONTAINERS:
            if node.name == "Card":
                self.set_class(node.props.get("variant") == "clear", "openui-card-clear")
                self.set_class(node.props.get("variant") == "sunk", "openui-card-sunk")
            direction = "row" if node.name == "Buttons" else "column"
            row = node.props.get("direction", direction) == "row"
            self.styles.layout = "horizontal" if row else "vertical"
            self.set_class(row, "openui-row")
            if node.name == "FormControl":
                await self._mount_control(self._caption)
                self._caption.update(_text(node.props.get("label")))
            children = node.props
            if node.name == "Form" and "fields" in children:
                children = {"fields": children["fields"], "buttons": children.get("buttons")}
            await self.reconcile(tuple(nested_nodes(children)), self._scope)
            if node.name in {"Stack", "Card"}:
                self._update_layout(node, row)
            if node.name == "FormControl":
                await self._mount_control(self._secondary)
                self._secondary.update(_text(node.props.get("hint")))
            return
        await self._mount_control(self._caption)
        prop = _TEXT.get(node.name)
        self._caption.update(_component_label(node))
        if node.name == "TextContent":
            size = _text(node.props.get("size"))
            self._caption.set_class(size.startswith("small"), "openui-text-small")
            self._caption.set_class(size.startswith("large"), "openui-text-large")
        if node.name == "TextCallout":
            self.add_class("openui-callout")
        if node.name in {"Tag", "Callout", "TextCallout"}:
            variant = _TONES.get(_text(node.props.get("variant")))
            for tone in set(_TONES.values()):
                self.set_class(tone == variant, tone)
        if node.name in {
            "CardHeader",
            "InlineHeader",
            "Callout",
            "TextCallout",
            "IconText",
            "ImageText",
            "Text",
        }:
            subtitle = _text(
                node.props.get("subtitle")
                or node.props.get("description")
                or node.props.get("subtext")
            )
            if subtitle or self._secondary.is_mounted:
                await self._mount_control(self._secondary)
                self._secondary.update(subtitle)
                self._secondary.display = bool(subtitle)
        if prop is None:
            await self.reconcile(tuple(nested_nodes(node.props)), self._scope)

    def on_resize(self, event: Resize) -> None:
        if self.component_name == "OverviewCardBlock":
            self._layout_overview(event.size.width)

    def _layout_overview(self, width: int) -> None:
        row = len(self.children) > 1 and width >= 22 * len(self.children)
        self.styles.layout = "horizontal" if row else "vertical"
        self.set_class(row, "openui-row")

    def _update_layout(self, node: Node, row: bool) -> None:
        align = node.props.get("align")
        justify = node.props.get("justify")
        horizontal, vertical = (justify, align) if row else (align, justify)
        self.styles.align_horizontal = (
            "center" if horizontal == "center" else "right" if horizontal == "end" else "left"
        )
        self.styles.align_vertical = (
            "middle" if vertical == "center" else "bottom" if vertical == "end" else "top"
        )
        gap = _GAPS.get(_text(node.props.get("gap")))
        for index, child in enumerate(self.children):
            if gap is None or index == len(self.children) - 1:
                child.styles.clear_rule("margin")
            else:
                child.styles.margin = (0, gap, 0, 0) if row else (0, 0, gap, 0)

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
        field = self.view.runtime.input_value(node, self._scope)
        value = _text(field)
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
        elif node.name == "CheckBoxGroup":
            await self._checkboxes(node, field)
        else:
            options = tuple(
                dict(
                    (_text(item.props.get("value")), _option_label(item))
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

    async def _checkboxes(self, node: Node, field: Value) -> None:
        options = tuple(
            dict(
                (_text(item.props.get("name")), _option_label(item))
                for item in nested_nodes(node.props.get("items"))
            ).items()
        )
        if self._primary is None:
            self._primary = SelectionList[str]()
            await self._mount_control(self._primary)
        assert isinstance(self._primary, SelectionList)
        control = self._primary
        with control.prevent(SelectionList.SelectedChanged):
            if options != self._options:
                highlighted = (
                    self._options[control.highlighted][0]
                    if control.highlighted is not None
                    else None
                )
                control.clear_options()
                control.add_options([(Text(label), key) for key, label in options])
                if options:
                    control.highlighted = next(
                        (i for i, (key, _) in enumerate(options) if key == highlighted), 0
                    )
                self._options = options
            for key, _ in options:
                if isinstance(field, dict) and field.get(key) is True:
                    control.select(key)
                else:
                    control.deselect(key)
        control.styles.height = max(1, min(len(options), 10)) + 2

    @on(SelectionList.SelectedChanged)
    async def _checked(self, event: SelectionList.SelectedChanged[str]) -> None:
        if self.node is not None and event.selection_list is self._primary:
            event.stop()
            checked = set(event.selection_list.selected)
            await self.view.type(self.node.key, {key: key in checked for key, _ in self._options})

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
                *(_table_cell(col[index]) if index < len(col) else Text() for col in data)
            )
        self._primary.styles.height = self._primary.row_count + 1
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
                plot.bar(
                    labels[: len(values)],
                    values[: len(labels)],
                    orientation="horizontal",
                    color=_SERIES_COLORS[0],
                )
        else:
            datasets = []
            for item in nested_nodes(node.props.get("series")):
                values = series(item.props.get("values"))
                if values:
                    label = _text(item.props.get("category") or item.props.get("name"))
                    datasets.append((label, values))
            colors = [_SERIES_COLORS[index % len(_SERIES_COLORS)] for index in range(len(datasets))]
            if node.name == "BarChart" and datasets:
                names, values_by_series = zip(*datasets)
                count = max(map(len, values_by_series))
                categories = [*labels[:count], *map(str, range(len(labels) + 1, count + 1))]
                bars = [values + [0.0] * (count - len(values)) for values in values_by_series]
                # Textual Plotext's stubs say label, but Plotext takes a list of labels.
                stacked = node.props.get("variant") == "stacked"
                if stacked or len(bars) > 1:
                    draw_bars = plot.stacked_bar if stacked else plot.multiple_bar
                    draw_bars(  # type: ignore[call-arg]
                        categories,
                        bars,
                        labels=list(names),
                        color=colors,  # type: ignore[arg-type]
                    )
                else:
                    plot.bar(categories, bars[0], label=names[0], color=colors[0])
            elif datasets:
                for (label, values), color in zip(datasets, colors):
                    if node.props.get("variant") == "step":
                        steps = [(1, values[0])]
                        for index, (before, after) in enumerate(zip(values, values[1:]), 2):
                            steps.extend(((index, before), (index, after)))
                        x, y = zip(*steps)
                        plot.plot(list(x), list(y), label=label, color=color)
                    else:
                        plot.plot(values, label=label, color=color)
                shown = labels[: max(len(values) for _, values in datasets)]
                if shown:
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
            if (
                desired is None
                or existing.component_name != desired.name
                or (existing.failure is not None and existing.node != desired)
            ):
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
            if widget.failure is None:
                previous_node = widget.node
                try:
                    await widget.update_node(node, scope)
                except Exception as exc:
                    widget.failure = OpenUIError(
                        "render-error",
                        f"Could not render {node.name}: {exc}",
                        "runtime",
                        node.key.split("/", 1)[0],
                        component=node.name,
                    )
                    if previous_node is None:
                        await widget.remove_children()
                        await widget.mount(
                            Static(f"[{node.name}]", markup=False, classes="openui-error")
                        )
                    widget.disabled = True
            if widget.failure is not None:
                self.view._render_errors.append(widget.failure)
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
        self._status_line = Horizontal(self._status, classes="openui-status-line")
        self._loading: LoadingIndicator | None = None
        self._inspector = Static(markup=False, classes="openui-inspector")
        self._render_errors: list[OpenUIError] = []
        self._previous_errors: tuple[OpenUIError, ...] = ()
        self._patch = False
        self._new_stream = False
        self._has_chunk = False
        self._before_stream: Runtime | None = None

    async def on_mount(self) -> None:
        self._status_line.display = False
        if self._inspect:
            self.add_class("openui-inspecting")
            panel = VerticalScroll(self._inspector, classes="openui-inspector-panel")
            panel.border_title = "OpenUI Inspector"
            await self.mount(
                Vertical(self._status_line, self._surface, classes="openui-content"),
                panel,
            )
        else:
            await self.mount(self._status_line, self._surface)

    def on_resize(self, event: Resize) -> None:
        if self._inspect:
            self.set_class(event.size.width < 70, "openui-inspector-narrow")

    async def feed(self, chunk: str, *, patch: bool = False) -> None:
        async with self._lock:
            if not self._has_chunk:
                self._report_errors(())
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
        self._render_errors.clear()
        await self._surface.reconcile((node,) if node is not None else ())
        status = (
            "Streaming…"
            if self.runtime.streaming
            else "Loading tools…"
            if self.runtime.loading
            else ""
        )
        self._status.update(status)
        self._status_line.display = bool(status)
        if not self.runtime.streaming and self.runtime.loading:
            if self._loading is None:
                self._loading = LoadingIndicator(classes="openui-loading")
                await self._status_line.mount(self._loading)
        elif self._loading is not None:
            await self._loading.remove()
            self._loading = None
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
                and item.name
                not in {"Col", "Series", "SelectItem", "TabItem", "RadioItem", "CheckBoxItem"}
            )
        )
        errors = tuple(dict.fromkeys((*result.errors, *self._render_errors, *warnings)))
        if self._inspect:
            summary = summarize(self.runtime.program, result)
            summary.update(self.runtime.query_status)
            summary["errors"] = [error.as_dict() for error in errors]
            summary["program"] = {
                name: expression_source(expr)
                for name, expr in self.runtime.program.statements.items()
            }
            self._inspector.update(json.dumps(summary, indent=2, ensure_ascii=False))
        if not self.runtime.streaming:
            self._report_errors(errors)

    def _report_errors(self, errors: tuple[OpenUIError, ...]) -> None:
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
        hint = None
        value: object = None
        if tool is None:
            names = ", ".join(sorted(self.tool_provider)) or "none"
            error = f"Tool {effect.tool!r} not found"
            hint = f"Available tools: {names}"
        else:
            try:
                if inspect.iscoroutinefunction(tool):
                    value = await tool(effect.args)
                else:
                    value = await asyncio.to_thread(tool, effect.args)
                    if inspect.isawaitable(value):
                        value = await value
            except Exception as exc:
                error = str(exc) or type(exc).__name__
        async with self._lock:
            if runtime is self.runtime:
                self._apply(
                    runtime.complete(effect.id, value, error=error, missing=tool is None, hint=hint)
                )
                await self._render_program()

    async def _wake(self, effect: Wake, runtime: Runtime) -> None:
        await asyncio.sleep(effect.after_seconds)
        async with self._lock:
            if runtime is self.runtime:
                self._apply(runtime.wake(effect))
                await self._render_program()
