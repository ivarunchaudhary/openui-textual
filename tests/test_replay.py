import asyncio
from pathlib import Path

from textual.app import App, ComposeResult
from textual.widgets import Static

from openui_textual.cli import ReplayApp
from openui_textual.ui.view import OpenUIView


class _TestApp(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.view = OpenUIView()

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


def test_recorded_dashboard_finishes_replay() -> None:
    program = Path(__file__).parents[1] / "examples" / "dashboard.oui"

    async def run() -> None:
        app = ReplayApp(program.read_text(encoding="utf-8"), cps=12_000)
        async with app.run_test():
            await app.workers.wait_for_complete()
            captions = [str(widget.render()) for widget in app.query(Static)]
            assert "Replay complete" in captions
            assert "Service dashboard" in captions
            assert "Three deployments completed. All services are healthy." in captions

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
