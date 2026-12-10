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
            second = app.query_one(Static)
            assert str(second.render()) == "sec"
            await app.view.feed('ond")\nfirst = TextContent("first")\n')
            widgets = list(app.query(Static))
            assert [str(widget.render()) for widget in widgets] == ["first", "second"]
            assert widgets[1] is second
            await app.view.end_stream()
            assert list(app.query(Static))[1] is second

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
