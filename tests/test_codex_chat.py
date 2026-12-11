import asyncio
import os
from pathlib import Path

import pytest

from openui_textual.llm.codex import codex_completion
from openui_textual.llm.openai_compat import ChatError


def test_codex_reads_history_and_returns_final_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "codex"
    executable.write_text(
        "#!/bin/sh\n"
        'case "$*" in *"--model demo -"*) ;; *) exit 1 ;; esac\n'
        'grep -q "release channel" || exit 2\n'
        """echo 'root = TextContent("Ready")'\n"""
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    async def run() -> None:
        stream = codex_completion([{"role": "user", "content": "release channel"}], "demo")
        assert [chunk async for chunk in stream] == ['root = TextContent("Ready")']

    asyncio.run(run())


def test_codex_missing_cli_reports_chat_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    async def run() -> None:
        with pytest.raises(ChatError, match="Cannot start Codex CLI"):
            await anext(codex_completion([], ""))

    asyncio.run(run())


def test_codex_progress_while_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    from collections.abc import AsyncIterator, Sequence

    from textual.widgets import Input, Static

    from openui_textual import Library
    from openui_textual.llm.openai_compat import ChatMessage
    from openui_textual.ui.chat import ChatApp

    async def run() -> None:
        reply = asyncio.Event()

        async def delayed(messages: Sequence[ChatMessage], model: str) -> AsyncIterator[str]:
            await reply.wait()
            yield 'root = TextContent("Done")'

        monkeypatch.setattr("openui_textual.ui.chat.codex_completion", delayed)
        app = ChatApp("", "", "", Library.default(), codex=True)
        async with app.run_test() as pilot:
            prompt = app.query_one("#chat-prompt", Input)
            prompt.focus()
            prompt.value = "show a checklist"
            await pilot.press("enter")
            status = app.query_one("#chat-status", Static)
            first = str(status.render())
            assert "Waiting for Codex" in first
            await pilot.pause(0.3)
            assert str(status.render()) != first
            reply.set()
            await app.workers.wait_for_complete()
            await pilot.pause(0.2)
            assert str(status.render()) == "Ready"

    asyncio.run(run())
