import asyncio
from collections.abc import AsyncIterator

from openui_textual import AgentApp


async def answer(system_prompt: str) -> AsyncIterator[str]:
    # Pass system_prompt to your agent and yield its text deltas.
    yield 'root = Stack([heading, body])\nheading = CardHeader("Deployment")\n'
    await asyncio.sleep(0.8)
    yield 'body = Callout("success", "Ready", "Two releases passed checks.")\n'

if __name__ == "__main__":
    AgentApp(answer).run()
