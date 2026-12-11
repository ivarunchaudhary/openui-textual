"""Textual chat shell around the streaming view."""

from __future__ import annotations

import asyncio
import json
from time import monotonic

import httpx
from textual import on
from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.timer import Timer
from textual.widgets import Footer, Input, Static

from openui_textual.lang import Event
from openui_textual.lang.editing import serialize_program
from openui_textual.lang.library import Library
from openui_textual.llm.codex import codex_completion
from openui_textual.llm.openai_compat import ChatError, ChatMessage, stream_completion

from .agent import default_system_prompt
from .view import OpenUIView


class ChatApp(App[None]):
    CSS = """
    Screen { background: $surface; }
    #chat-status { height: auto; color: $text-muted; padding: 0 2; }
    #chat-prompt { margin: 0 2; }
    VerticalScroll { padding: 1 2; }
    """
    BINDINGS = [("ctrl+q", "quit", "Quit")]

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        library: Library,
        *,
        codex: bool = False,
        prompt: str | None = None,
        inspect_program: bool = False,
    ) -> None:
        super().__init__()
        self._base_url = base_url
        self._codex = codex
        self._model = model
        self._api_key = api_key
        system = prompt if prompt is not None else default_system_prompt()
        self._messages: list[ChatMessage] = [{"role": "system", "content": system}]
        self._view = OpenUIView(library, on_action=self._event, inspect_program=inspect_program)
        self._prompt = Input(
            placeholder="Ask for a dashboard, or use /edit to update it", id="chat-prompt"
        )
        self._status = Static(("Codex" if codex else model), markup=False, id="chat-status")
        self._caption = Static(markup=False, id="chat-caption")
        self._busy = False
        self._progress_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield self._status
        with VerticalScroll():
            yield self._caption
            yield self._view
        yield self._prompt
        yield Footer()

    @on(Input.Submitted, "#chat-prompt")
    def _submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if text == "/edit":
            self._status.update("Describe the change after /edit, then press Enter.")
            self._prompt.value = "/edit "
            self._prompt.cursor_position = len(self._prompt.value)
            return
        if text and not self._busy:
            self._prompt.clear()
            self._start(text.removeprefix("/edit ").strip(), patch=text.startswith("/edit "))

    def _event(self, event: Event) -> None:
        if event.type == "open_url":
            self._status.update(str(event.params.get("url", "")))
        if event.type == "continue_conversation" and not self._busy:
            payload = json.dumps(event.as_dict(), ensure_ascii=False)
            self._start(event.message, patch=False, context=payload)

    def _start(self, message: str, *, patch: bool, context: str = "") -> None:
        self._busy = True
        self._prompt.disabled = True
        self._caption.update(message)
        if self._codex:
            self._show_progress("Waiting for Codex")
        self.run_worker(self._answer(message, patch, context), exit_on_error=False)

    def _show_progress(self, label: str) -> None:
        self._stop_progress()
        started = monotonic()

        def tick() -> None:
            elapsed = monotonic() - started
            frame = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[int(elapsed * 8) % 10]
            self._status.update(f"{frame} {label} · {int(elapsed)}s")

        tick()
        self._progress_timer = self.set_interval(1 / 8, tick)

    def _stop_progress(self) -> None:
        if self._progress_timer is not None:
            self._progress_timer.stop()
            self._progress_timer = None

    async def _answer(self, message: str, patch: bool, context: str) -> None:
        previous = list(self._messages)
        if patch and self._view.runtime.program.statements:
            current = serialize_program(self._view.runtime.program)
            message = f"Update the program. Return changed statements only.\n{message}\n\n{current}"
        else:
            patch = False
        if context:
            message += f"\n\nInteraction data:\n{context}"
        self._messages.append({"role": "user", "content": message})
        if not self._codex:
            self._status.update("Generating…")
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10)) as client:
                response = await self._stream(client, patch)
                self._messages.append({"role": "assistant", "content": response})
                status = "Ready"
                tree, errors = self._view.runtime.tree()
                errors = tuple(issue for issue in errors if not issue.severity)
                if errors and tree is not None:
                    diagnostic = json.dumps([issue.as_dict() for issue in errors])
                    self._messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Repair the OpenUI program with changed statements only."
                                f"\n{diagnostic}"
                            ),
                        }
                    )
                    if self._codex:
                        self._show_progress("Waiting for Codex to repair the UI")
                    try:
                        response = await self._stream(client, patch=True)
                    except ChatError as error:
                        self._messages.pop()
                        status = f"Repair failed · {error}"
                    else:
                        self._messages.append({"role": "assistant", "content": response})
                if tree is None:
                    self._caption.update(response)
                self._status.update(status)
        except ChatError as error:
            self._messages = previous
            self._status.update(str(error))
        finally:
            self._stop_progress()
            self._busy = False
            self._prompt.disabled = False
            self._prompt.focus()

    async def _stream(self, client: httpx.AsyncClient, patch: bool) -> str:
        chunks: list[str] = []
        pending: list[str] = []
        finished = asyncio.Event()
        updated = asyncio.Event()

        async def receive() -> None:
            try:
                stream = (
                    codex_completion(self._messages, self._model)
                    if self._codex
                    else stream_completion(
                        client,
                        base_url=self._base_url,
                        model=self._model,
                        messages=self._messages,
                        api_key=self._api_key,
                    )
                )
                async for chunk in stream:
                    chunks.append(chunk)
                    pending.append(chunk)
                    updated.set()
            finally:
                finished.set()
                updated.set()

        reader = asyncio.create_task(receive())
        try:
            while not finished.is_set() or pending:
                await updated.wait()
                if not finished.is_set():
                    await asyncio.sleep(1 / 30)
                updated.clear()
                if pending:
                    batch = "".join(pending)
                    pending.clear()
                    if self._codex:
                        self._stop_progress()
                        self._status.update("Rendering the UI…")
                    await self._view.feed(batch, patch=patch)
            await reader
        except ChatError:
            await self._view.abort_stream()
            raise
        finally:
            if not reader.done():
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
        if chunks:
            await self._view.end_stream()
        else:
            raise ChatError("Endpoint returned no visible content")
        return "".join(chunks)
