from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

import pytest
from textual.app import App, ComposeResult
from textual.pilot import Pilot

from openui_textual import OpenUIView
from openui_textual.demo import TicketDesk
from openui_textual.ui.view import Tool


class Snapshot(Protocol):
    def __call__(
        self,
        app: App[None],
        *,
        terminal_size: tuple[int, int],
        run_before: Callable[[Pilot[None]], Awaitable[None]],
    ) -> bool: ...


class SnapshotApp(App[None]):
    def __init__(self) -> None:
        super().__init__()
        desk = TicketDesk()
        tools: dict[str, Tool] = {
            "list_tickets": desk.list_tickets,
            "create_ticket": desk.create_ticket,
        }
        self.view = OpenUIView(tool_provider=tools)

    def compose(self) -> ComposeResult:
        yield self.view


@pytest.mark.parametrize("phase", ["midstream", "finished"])
@pytest.mark.parametrize("example", ["dashboard", "settings", "tickets"])
def test_example_snapshot(
    snap_compare: Snapshot, monkeypatch: pytest.MonkeyPatch, phase: str, example: str
) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "xterm-256color")
    app = SnapshotApp()
    source = Path(__file__).parents[1] / "examples" / f"{example}.oui"
    program = source.read_text(encoding="utf-8")

    async def render(pilot: Pilot[None]) -> None:
        if phase == "midstream":
            await app.view.feed(program[: len(program) // 2])
        else:
            await app.view.feed(program)
            await app.view.end_stream()
            while app.workers:
                await app.workers.wait_for_complete()
        await pilot.pause()

    # Give the finished dashboard room for both the plot and the complete table.
    size = (92, 32) if example == "dashboard" and phase == "finished" else (92, 28)
    assert snap_compare(app, terminal_size=size, run_before=render)
