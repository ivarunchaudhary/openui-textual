"""Host an agent's streamed OpenUI Lang response in a terminal."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from importlib.resources import files

from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Footer, Static

from .view import OpenUIView, Tool


def default_system_prompt() -> str:
    return files("openui_textual").joinpath("specs").joinpath("system-prompt.txt").read_text(
        encoding="utf-8"
    )


class AgentApp(App[None]):
    """Call the agent with the bundled system prompt and render its text deltas."""

    BINDINGS = [("ctrl+q", "quit", "Quit")]

    def __init__(
        self,
        agent: Callable[[str], AsyncIterator[str]],
        *,
        tool_provider: Mapping[str, Tool] | None = None,
    ) -> None:
        super().__init__()
        self._agent = agent
        self._view = OpenUIView(tool_provider=tool_provider)
        self._status = Static("Waiting for the agent…", markup=False)

    def compose(self) -> ComposeResult:
        yield self._status
        with VerticalScroll():
            yield self._view
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._render_answer())

    async def _render_answer(self) -> None:
        try:
            async for chunk in self._agent(default_system_prompt()):
                if chunk:
                    self._status.display = False
                    await self._view.feed(chunk)
        except Exception as error:
            self._status.update(f"Agent stream failed: {error}")
            self._status.display = True
            return
        await self._view.end_stream()
        if self._status.display:
            self._status.update("The agent returned an empty response.")
