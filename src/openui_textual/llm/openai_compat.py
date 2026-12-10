"""Stream content deltas from an OpenAI-compatible chat completions endpoint."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import TypedDict

import httpx


class ChatMessage(TypedDict):
    role: str
    content: str


class ChatError(Exception):
    """The endpoint could not produce a complete response."""


async def stream_completion(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    model: str,
    messages: Sequence[ChatMessage],
    api_key: str = "",
) -> AsyncIterator[str]:
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with client.stream(
            "POST",
            url,
            headers=headers,
            json={"model": model, "messages": list(messages), "stream": True},
        ) as response:
            response.raise_for_status()
            data: list[str] = []
            async for line in response.aiter_lines():
                if line.startswith("data:"):
                    data.append(line[5:].removeprefix(" "))
                elif not line and data:
                    payload = "\n".join(data)
                    data.clear()
                    if payload.strip() == "[DONE]":
                        return
                    chunk, finished = _delta(payload)
                    if chunk:
                        yield chunk
                    if finished:
                        return
            if data:
                payload = "\n".join(data)
                if payload.strip() == "[DONE]":
                    return
                chunk, finished = _delta(payload)
                if chunk:
                    yield chunk
                if finished:
                    return
    except httpx.HTTPStatusError as error:
        raise ChatError(f"Endpoint returned HTTP {error.response.status_code}") from error
    except httpx.HTTPError as error:
        raise ChatError(f"Endpoint connection failed ({type(error).__name__})") from error
    raise ChatError("Endpoint closed before the response finished")


def _delta(raw: str) -> tuple[str, bool]:
    try:
        event = json.loads(raw)
        if event.get("error"):
            raise ChatError("Endpoint returned a stream error")
        choices = event.get("choices", [])
        if not choices:
            return "", False
        choice = choices[0]
        finish = choice.get("finish_reason")
        if finish not in {None, "stop"}:
            raise ChatError(f"Generation ended with {finish}")
        content = choice.get("delta", {}).get("content")
        return (content if isinstance(content, str) else ""), finish == "stop"
    except (ValueError, TypeError, AttributeError, KeyError) as error:
        raise ChatError("Endpoint sent a malformed stream event") from error
