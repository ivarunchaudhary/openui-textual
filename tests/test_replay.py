import asyncio
import json
from pathlib import Path

from textual.app import App, ComposeResult
from textual.widgets import LoadingIndicator, Static

from openui_textual.cli import ReplayApp
from openui_textual.lang.errors import OpenUIError
from openui_textual.lang.values import Node, Value
from openui_textual.ui.view import OpenUIView


class _TestApp(App[None]):
    def __init__(self, view: OpenUIView | None = None) -> None:
        super().__init__()
        self.view = view if view is not None else OpenUIView()

    def compose(self) -> ComposeResult:
        yield self.view


def test_forward_reference_mounts_without_recreating_visible_text() -> None:
    async def run() -> None:
        app = _TestApp()
        async with app.run_test():
            await app.view.feed('root = Stack([first, second])\nsecond = TextContent("sec')
            second = app.query_one(".openui-headline", Static)
            assert str(second.render()) == "sec"
            await app.view.feed('ond")\nfirst = TextContent("first")\n')
            widgets = list(app.query(".openui-headline").results(Static))
            assert [str(widget.render()) for widget in widgets] == ["first", "second"]
            assert widgets[1] is second
            await app.view.end_stream()
            assert list(app.query(".openui-headline").results(Static))[1] is second

    asyncio.run(run())


def test_dashboard_overview_and_table_status_components_render() -> None:
    from textual.widgets import DataTable

    async def run() -> None:
        reports: list[tuple[OpenUIError, ...]] = []
        app = _TestApp(OpenUIView(on_error=reports.append))
        async with app.run_test(size=(100, 30)) as pilot:
            await app.view.feed(
                'root = Stack([overview, services], "column", "xs")\n'
                'overview = OverviewCardBlock([traffic, errors])\n'
                'traffic = OverviewCardItem("traffic", '
                'Text("text", "Traffic", "Requests per minute"), '
                'MetricIndicatorInline("1,480", "vs baseline", {direction: "up", value: 12}))\n'
                'errors = OverviewCardItem("errors", Text("text", "Error rate"), '
                'MetricIndicatorInline("0.08%", null, {direction: "down", value: 2}))\n'
            )
            await pilot.pause()
            cards = list(app.query(".openui-overviewcarditem"))
            assert len(cards) == 2
            assert cards[0].region.y == cards[1].region.y
            assert cards[0].region.x < cards[1].region.x
            labels = [str(label.render()) for label in app.query(Static)]
            assert "Traffic" in labels
            assert "Requests per minute" in labels
            assert "1,480  +12%  vs baseline" in labels
            assert "0.08%  -2%" in labels

            await app.view.feed(
                'services = Table([Col("Service", ["API", "Payments"]), '
                'Col("Status", [Tag("Healthy", null, null, "success"), '
                'Tag("Degraded", null, null, "warning")]), Col("P95", [118])])\n'
            )
            await app.view.end_stream()
            table = app.query_one(DataTable)
            assert [cell.plain for cell in table.get_row_at(0)] == ["API", "Healthy", "118"]
            assert [cell.plain for cell in table.get_row_at(1)] == ["Payments", "Degraded", ""]
            assert not any(report for report in reports)

            await pilot.resize_terminal(40, 30)
            await pilot.pause()
            assert list(app.query(".openui-overviewcarditem")) == cards
            assert cards[0].region.y < cards[1].region.y

    asyncio.run(run())


def test_inspector_tracks_program_state_and_orphans_while_streaming() -> None:
    async def run() -> None:
        app = _TestApp(OpenUIView(inspect_program=True))
        async with app.run_test(size=(100, 30)) as pilot:
            await app.view.feed(
                '$name = "Ada"\nroot = Stack([greeting])\n'
                'greeting = TextContent("Hello " + $name)\n'
                'unused = TextContent("Hidden")\n'
            )
            await pilot.pause()
            inspector = app.query_one(".openui-inspector", Static)
            panel = app.query_one(".openui-inspector-panel")
            content = app.query_one(".openui-content")
            summary = json.loads(str(inspector.render()))
            assert summary["program"]["greeting"] == 'TextContent(("Hello " + $name))'
            assert summary["state"]["$name"] == "Ada"
            assert summary["orphans"] == ["unused"]
            assert panel.region.x > content.region.x
            await pilot.resize_terminal(60, 24)
            await pilot.pause()
            assert panel.region.y > content.region.y
            await app.view.end_stream()

    asyncio.run(run())


def test_widget_failure_keeps_siblings_and_reports_recovery() -> None:
    def factory(node: Node) -> Static:
        title = str(node.props["title"])
        if title == "Broken":
            raise RuntimeError("custom renderer failed")
        return Static(title)

    async def run() -> None:
        reports: list[tuple[OpenUIError, ...]] = []
        view = OpenUIView(factories={"CardHeader": factory}, on_error=reports.append)
        app = _TestApp(view)
        async with app.run_test():
            await view.feed(
                'root = Stack([header, TextContent("Still visible")])\n'
                'header = CardHeader("Broken")\n'
            )
            assert reports == []
            await view.end_stream()
            assert reports[-1][0].code == "render-error"
            assert reports[-1][0].statement_id == "header"
            assert str(app.query_one(".openui-headline", Static).render()) == "Still visible"
            await view.feed('header = CardHeader("Recovered")', patch=True)
            await view.end_stream()
            assert len(reports) == 2
            assert all(not report for report in reports[1:])
            assert any(str(widget.render()) == "Recovered" for widget in app.query(Static))
            await view.feed('header = CardHeader("Broken")', patch=True)
            await view.end_stream()
            assert len(reports) == 3
            assert reports[-1][0].code == "render-error"
            assert any(str(widget.render()) == "Recovered" for widget in app.query(Static))

    asyncio.run(run())


def test_query_spinner_and_missing_tool_diagnostic() -> None:
    async def run() -> None:
        release = asyncio.Event()

        async def list_tickets(args: dict[str, Value]) -> object:
            await release.wait()
            return {"rows": []}

        reports: list[tuple[OpenUIError, ...]] = []
        view = OpenUIView(tool_provider={"list_tickets": list_tickets}, on_error=reports.append)
        app = _TestApp(view)
        async with app.run_test():
            await view.feed(
                'root = Stack([TextContent("Tickets")])\n'
                'tickets = Query("list_tickets", {}, {rows: []})\n'
                'missing = Query("List_Tickets", {}, {rows: []})\n'
            )
            assert not app.query(LoadingIndicator)
            await view.end_stream()
            assert app.query_one(LoadingIndicator).display
            release.set()
            await app.workers.wait_for_complete()
            assert not app.query(LoadingIndicator)
            issue = reports[-1][0].as_dict()
            assert issue["code"] == "tool-not-found"
            assert issue["source"] == "query"
            assert issue["toolName"] == "List_Tickets"
            assert issue["hint"] == "Available tools: list_tickets"

    asyncio.run(run())


def test_multiple_bar_series_and_step_lines_render() -> None:
    from textual_plotext import PlotextPlot

    async def run() -> None:
        app = _TestApp()
        async with app.run_test(size=(96, 48)) as pilot:
            await app.view.feed(
                "root = Stack([grouped, stacked, stepped])\n"
                'grouped = BarChart(["A", "B"], [first, second])\n'
                'stacked = BarChart(["A", "B"], [first, second], "stacked")\n'
                'stepped = LineChart(["A", "B"], [first, second], "step")\n'
                'first = Series("First", [2, 1])\n'
                'second = Series("Second", [1])\n'
            )
            await app.view.end_stream()
            await pilot.pause()
            plots = list(app.query(PlotextPlot))
            assert len(plots) == 3
            for plot in plots:
                assert "First" in plot.plt.build()

    asyncio.run(run())


def test_layout_variants_update_on_the_same_widgets() -> None:
    async def run() -> None:
        app = _TestApp()
        async with app.run_test():
            await app.view.feed(
                'root = Stack([first, second], "row", "l", "end")\n'
                'first = Card([TextContent("First")], "sunk")\n'
                'second = Card([TextContent("Second")], "clear")\n'
            )
            await app.view.end_stream()
            stack = app.query_one(".openui-stack")
            first, second = stack.children
            assert stack.styles.align_vertical == "bottom"
            assert first.styles.margin.right == 3
            assert first.has_class("openui-card-sunk")
            assert second.has_class("openui-card-clear")
            await app.view.feed('root = Stack([first, second], "column", "xs")', patch=True)
            await app.view.end_stream()
            assert stack.children[0] is first
            assert first.styles.margin.right == 0
            assert first.styles.margin.bottom == 1

    asyncio.run(run())


def test_recorded_dashboard_finishes_replay() -> None:
    from textual.widgets import DataTable, TabbedContent, TabPane
    from textual_plotext import PlotextPlot

    program = Path(__file__).parents[1] / "examples" / "dashboard.oui"

    async def run() -> None:
        app = ReplayApp(program.read_text(encoding="utf-8"), cps=12_000)
        async with app.run_test(size=(80, 28)) as pilot:
            await app.workers.wait_for_complete()
            captions = [str(widget.render()) for widget in app.query(Static)]
            assert "Replay complete" in captions
            assert "Service dashboard" in captions
            assert {"99.98%", "28,412  +12%  vs prior day", "42 ms  -8%  vs prior day"}.issubset(
                captions
            )
            assert "All services healthy" in captions
            tabs = app.query_one(TabbedContent)
            assert tabs.active_pane is not None
            assert tabs.active_pane.query_one(PlotextPlot).size.width > 0
            services_tab = next(pane for pane in tabs.query(TabPane) if pane.query(DataTable))
            assert services_tab.id is not None
            await pilot.click(tabs.get_tab(services_tab.id))
            await pilot.pause()
            assert tabs.active_pane is services_tab
            table = services_tab.query_one(DataTable)
            assert table.row_count == 3
            assert [cell.plain for cell in table.get_row_at(0)] == ["API", "Healthy", "42 ms"]

    asyncio.run(run())


def test_ticket_demo_filters_and_submits_native_controls() -> None:
    from textual.widgets import Button, DataTable, Input, Select, TabbedContent, TabPane
    from textual_plotext import PlotextPlot

    from openui_textual.demo import TicketDesk

    async def wait_for_tools(app: App[None]) -> None:
        while app.workers:
            await app.workers.wait_for_complete()

    async def run() -> None:
        app = _TestApp()
        desk = TicketDesk()
        app.view.tool_provider = {
            "list_tickets": desk.list_tickets,
            "create_ticket": desk.create_ticket,
        }
        source = Path(__file__).parents[1] / "examples" / "tickets.oui"
        async with app.run_test(size=(96, 33)) as pilot:
            await app.view.feed(source.read_text(encoding="utf-8"))
            await app.view.end_stream()
            await wait_for_tools(app)
            table = app.query_one(DataTable)
            assert table.row_count == 2
            dropdown = app.query_one(Select)
            dropdown.value = "closed"
            await pilot.pause()
            await wait_for_tools(app)
            assert table.row_count == 1
            assert table.get_row_at(0)[0].plain == "T-103"
            dropdown.value = "open"
            await pilot.pause()
            await wait_for_tools(app)

            button = app.query_one(Button)
            button.press()
            await pilot.pause()
            assert app.query_one(".openui-error", Static).display
            assert table.row_count == 2

            title = app.query_one(Input)
            title.focus()
            await pilot.press(*"broken")
            assert title.value == "broken"
            assert app.focused is title
            button.press()
            await pilot.pause()
            await wait_for_tools(app)
            assert table.row_count == 3
            assert table.get_row_at(2)[1].plain == "broken"
            assert title.value == ""
            assert app.query_one(Input) is title

            tabs = app.query_one(TabbedContent)
            chart_id = next(tab.id for tab in tabs.query("TabPane") if tab.id != tabs.active)
            assert chart_id is not None
            tabs.active = chart_id
            await pilot.pause()
            pane = tabs.query_one(f"#{chart_id}", TabPane)
            assert pane.display
            assert pane.query_one(PlotextPlot).size.width > 0

    asyncio.run(run())


def test_generated_release_checklist_updates_summary() -> None:
    from textual.widgets import Select, SelectionList

    async def run() -> None:
        app = _TestApp()
        async with app.run_test() as pilot:
            await app.view.feed(
                '$channel = "stable"\n$checks = {tests: false}\n'
                'root = Card([InlineHeader("Release checklist", "Choose tasks"), radio, '
                'checks, summary, TextCallout("info", $channel, '
                '$checks.tests ? "Tested" : "Pending")])\n'
                'summary = EntityList([{left: "Channel", right: $channel}, '
                '{left: "Tests", right: $checks.tests ? "Enabled" : "Disabled"}])\n'
                'radio = RadioGroup("channel", [RadioItem("Stable", "", "stable"), '
                'RadioItem("Beta", "", "beta")], null, null, $channel)\n'
                'checks = CheckBoxGroup("checks", [CheckBoxItem("Run tests", "", "tests")], '
                'null, $checks)\n'
            )
            await app.view.end_stream()
            await pilot.pause()
            assert str(app.query_one(".openui-inlineheader .openui-headline", Static).render()) == (
                "Release checklist"
            )
            def summary_text() -> str:
                from rich.console import Console

                console = Console(width=40)
                with console.capture() as capture:
                    console.print(app.query_one(".openui-entitylist Static", Static).content)
                return " ".join(capture.get().split())

            assert summary_text() == "Channel stable Tests Disabled"
            radio = app.query_one(Select)
            radio.value = "beta"
            await pilot.pause()
            assert summary_text() == "Channel beta Tests Disabled"
            checklist = app.query_one(SelectionList)
            checklist.focus()
            await pilot.press("space")
            await pilot.pause()
            captions = [str(widget.render()) for widget in app.query(Static)]
            assert summary_text() == "Channel beta Tests Enabled"
            assert "beta" in captions and "Tested" in captions
            assert not any(c.startswith("[CheckBox") or c.startswith("[Radio") for c in captions)

    asyncio.run(run())
