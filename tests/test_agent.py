import asyncio
from collections.abc import AsyncIterator

from textual.widgets import Select, Static

from openui_textual import AgentApp


def test_agent_renders_before_completion_and_accepts_input() -> None:
    async def run() -> None:
        partial = asyncio.Event()
        finish = asyncio.Event()

        async def answer(prompt: str) -> AsyncIterator[str]:
            assert "TextContent" in prompt
            yield 'root = Stack([heading, choice, value])\nheading = TextContent("Channel")\n'
            partial.set()
            await finish.wait()
            yield '$channel = "beta"\n'
            yield (
                'choice = Select("channel", [SelectItem("beta", "Beta"), '
                'SelectItem("stable", "Stable")], null, null, $channel)\n'
            )
            yield 'value = TextContent("Selected: " + $channel)\n'

        app = AgentApp(answer)
        async with app.run_test() as pilot:
            await asyncio.wait_for(partial.wait(), timeout=3)
            assert str(app.query_one(".openui-headline", Static).render()) == "Channel"
            finish.set()
            await app.workers.wait_for_complete()
            app.query_one(Select).value = "stable"
            await pilot.pause()
            assert "Selected: stable" in [str(widget.render()) for widget in app.query(Static)]

    asyncio.run(run())
