"""Embed OpenUIView in a Textual host with an explicit provider."""

from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import VerticalScroll

from openui_textual import OpenUIView
from openui_textual.demo import TicketDesk


class TicketsApp(App[None]):
    BINDINGS = [("ctrl+q", "quit", "Quit")]

    def __init__(self) -> None:
        super().__init__()
        desk = TicketDesk()
        self.view = OpenUIView(
            tool_provider={"list_tickets": desk.list_tickets, "create_ticket": desk.create_ticket}
        )

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield self.view

    async def on_mount(self) -> None:
        program = Path(__file__).with_name("tickets.oui").read_text(encoding="utf-8")
        await self.view.feed(program)
        await self.view.end_stream()


if __name__ == "__main__":
    TicketsApp().run()
