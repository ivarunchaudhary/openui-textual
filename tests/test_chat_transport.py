import asyncio
import json

import httpx
import pytest

from openui_textual.llm.openai_compat import ChatError, stream_completion


def test_chat_transport_sends_prompt_and_streams_content() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test"
        assert json.loads(request.content) == {
            "model": "fixture-model",
            "messages": [{"role": "user", "content": "Show a dashboard"}],
            "stream": True,
        }
        return httpx.Response(
            200,
            text=(
                ": keep-alive\n\n"
                'data: {"choices":[{"delta":{"content":"root = "}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"Stack([])"}}]}\n\n'
                "data: [DONE]\n\n"
            ),
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            stream = stream_completion(
                client,
                base_url="https://example.test/v1",
                model="fixture-model",
                api_key="test",
                messages=[{"role": "user", "content": "Show a dashboard"}],
            )
            assert [chunk async for chunk in stream] == ["root = ", "Stack([])"]

    asyncio.run(run())


def test_chat_transport_reports_a_truncated_stream() -> None:
    async def run() -> None:
        transport = httpx.MockTransport(
            lambda _: httpx.Response(
                200, text='data: {"choices":[{"delta":{"content":"root = "}}]}\n\n'
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            stream = stream_completion(
                client, base_url="https://example.test/v1", model="test", messages=[]
            )
            assert await anext(stream) == "root = "
            with pytest.raises(ChatError, match="before the response finished"):
                await anext(stream)

    asyncio.run(run())


def test_chat_repairs_renderable_program_and_keeps_it_on_next_transport_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from collections.abc import AsyncIterator, Sequence

    from textual.widgets import Input, Static

    from openui_textual import Library
    from openui_textual.llm.openai_compat import ChatMessage
    from openui_textual.ui.chat import ChatApp

    requests: list[list[ChatMessage]] = []

    async def fake_stream(
        client: httpx.AsyncClient,
        *,
        base_url: str,
        model: str,
        api_key: str,
        messages: Sequence[ChatMessage],
    ) -> AsyncIterator[str]:
        requests.append(list(messages))
        if len(requests) == 1:
            yield 'root = Stack([text])\ntext = Bogus("Hello")'
        elif len(requests) == 2:
            assert "unknown-component" in messages[-1]["content"]
            yield 'text = TextContent("Hello")'
        else:
            raise ChatError("Endpoint unavailable")

    async def run() -> None:
        app = ChatApp("https://example.test/v1", "fake", "", Library.default())
        async with app.run_test() as pilot:
            prompt = app.query_one("#chat-prompt", Input)
            prompt.focus()
            await pilot.press(*"show", "enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert str(app.query_one(".openui-headline", Static).render()) == "Hello"
            await pilot.press(*"again", "enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert str(app.query_one("#chat-status", Static).render()) == "Endpoint unavailable"
            assert str(app.query_one(".openui-headline", Static).render()) == "Hello"
        assert len(requests) == 3

    monkeypatch.setattr("openui_textual.ui.chat.stream_completion", fake_stream)
    asyncio.run(run())
