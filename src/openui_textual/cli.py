"""Offline replay and syntax checking commands."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Mapping, Sequence
from importlib.resources import files
from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Footer, Static

from .demo import TicketDesk
from .lang.evaluator import analyze, summarize
from .lang.library import Library
from .lang.parser import parse
from .ui.chat import ChatApp
from .ui.view import OpenUIView, Tool


class ReplayApp(App[None]):
    CSS = """
    Screen { background: $surface; }
    #replay-status { height: 1; color: $text-muted; margin: 1 2 0 2; }
    VerticalScroll { padding: 1 2; }
    OpenUIView { height: auto; }
    """
    BINDINGS = [("q", "quit", "Quit"), ("ctrl+q", "quit", "Quit"), ("f6", "theme", "Theme")]

    def __init__(
        self,
        program: str,
        cps: int,
        library: Library | None = None,
        *,
        tool_provider: Mapping[str, Tool] | None = None,
        inspect_program: bool = False,
    ) -> None:
        super().__init__()
        self._program = program
        self._cps = cps
        self._view = OpenUIView(
            library, tool_provider=tool_provider, inspect_program=inspect_program
        )
        self._status = Static("Streaming…", id="replay-status")

    def action_theme(self) -> None:
        self.theme = "textual-light" if self.theme == "textual-dark" else "textual-dark"

    def compose(self) -> ComposeResult:
        yield self._status
        with VerticalScroll():
            yield self._view
        yield Footer()

    def on_mount(self) -> None:
        self.run_worker(self._replay())

    async def _replay(self) -> None:
        chunk_size = max(1, self._cps // 30)
        for offset in range(0, len(self._program), chunk_size):
            chunk = self._program[offset : offset + chunk_size]
            await self._view.feed(chunk)
            await asyncio.sleep(len(chunk) / self._cps)
        await self._view.end_stream()
        self._status.update("Replay complete")


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


_EXAMPLES = {"dashboard", "settings", "tickets"}


def _read_program(file: str) -> str:
    if file in _EXAMPLES:
        name = file + ".oui"
        packaged = files("openui_textual").joinpath("examples").joinpath(name)
        if packaged.is_file():
            return packaged.read_text(encoding="utf-8")
        return (Path(__file__).resolve().parents[2] / "examples" / name).read_text(encoding="utf-8")
    return Path(file).read_text(encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="openui-textual")
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", help="Stream a recorded OpenUI Lang program")
    replay.add_argument(
        "file", help="Path to a program or a bundled dashboard, tickets, or settings demo"
    )
    replay.add_argument(
        "--inspect", action="store_true", help="Show current state, tree and diagnostics"
    )
    replay.add_argument(
        "--demo-tools", action="store_true", help="Enable the offline ticket demo tools"
    )
    replay.add_argument("--cps", type=_positive_int, default=60)
    check = commands.add_parser("check", help="Check a program against a LibrarySpec")
    check.add_argument("file")
    check.add_argument("--library", type=Path, help="Read a custom LibrarySpec JSON file")
    check.add_argument("--json", action="store_true", help="Print the evaluation as JSON")
    replay.add_argument("--library", type=Path, help="Read a custom LibrarySpec JSON file")
    chat = commands.add_parser("chat", help="Stream a model response into the terminal")
    chat.add_argument(
        "--base-url", default=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    )
    chat.add_argument("--codex", action="store_true", help="Use your signed-in Codex CLI")
    chat.add_argument("--model")
    chat.add_argument("--library", type=Path, help="Read a custom LibrarySpec JSON file")
    chat.add_argument("--prompt", type=Path, help="Use a system prompt paired with the library")
    chat.add_argument(
        "--inspect", action="store_true", help="Show current state, tree and diagnostics"
    )
    args = parser.parse_args(argv)
    if args.command == "chat":
        model = args.model or ("" if args.codex else os.getenv("OPENAI_MODEL", ""))
        if not model and not args.codex:
            parser.error("chat requires --model or OPENAI_MODEL")
        if args.library and not args.prompt:
            parser.error("chat requires --prompt when using --library")
        try:
            library = Library.from_spec_file(args.library) if args.library else Library.default()
            prompt = args.prompt.read_text(encoding="utf-8") if args.prompt else None
        except (OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
        ChatApp(
            args.base_url,
            model,
            os.getenv("OPENAI_API_KEY", ""),
            library,
            codex=args.codex,
            prompt=prompt,
            inspect_program=args.inspect,
        ).run()
        return 0
    try:
        program = _read_program(args.file)
        library = Library.from_spec_file(args.library) if args.library else Library.default()
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.command == "replay":
        tools: dict[str, Tool] = {}
        if args.demo_tools or args.file == "tickets":
            desk = TicketDesk()
            tools = {"list_tickets": desk.list_tickets, "create_ticket": desk.create_ticket}
        ReplayApp(
            program, args.cps, library, tool_provider=tools, inspect_program=args.inspect
        ).run()
        return 0
    parsed = parse(program)
    result = analyze(parsed, library)
    valid = not any(error.severity != "warning" for error in result.errors)
    if args.json:
        print(json.dumps(summarize(parsed, result), indent=2))
    else:
        for issue in result.errors:
            print(json.dumps(issue.as_dict()), file=sys.stderr)
        if valid:
            print("Program passed validation")
    return 0 if valid else 1
