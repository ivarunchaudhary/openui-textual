"""Run an offline agent stream using the same interface as a model provider."""

import asyncio
from collections.abc import AsyncIterator

from openui_textual import AgentApp


async def answer(system_prompt: str) -> AsyncIterator[str]:
    # A live agent would send system_prompt to its model and yield text deltas.
    yield 'root = Stack([heading, selector, current])\nheading = CardHeader("Release channel")\n'
    await asyncio.sleep(0.5)
    yield '$channel = "stable"\n'
    yield (
        'selector = Select("channel", [SelectItem("stable", "Stable"), '
        'SelectItem("beta", "Beta")], null, null, $channel)\n'
    )
    yield 'current = TextContent("Selected: " + $channel)\n'


if __name__ == "__main__":
    AgentApp(answer).run()
