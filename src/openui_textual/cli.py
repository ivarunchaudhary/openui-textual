"""Offline replay and syntax checking commands."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Footer, Static

from .lang.evaluator import analyze, summarize
from .lang.library import Library
from .lang.parser import parse
from .ui.view import OpenUIView


class ReplayApp(App[None]):
    CSS = """
    Screen { background: $surface; }
    #replay-status { height: 1; color: $text-muted; margin: 1 2 0 2; }
    VerticalScroll { padding: 1 2; }
    OpenUIView { height: auto; }
    """
    BINDINGS = [("q", "quit", "Quit")]

    def __init__(self, program: str, cps: int, library: Library | None = None) -> None:
        super().__init__()
        self._program = program
        self._cps = cps
        self._view = OpenUIView(library)
        self._status = Static("Streaming…", id="replay-status")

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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="openui-textual")
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", help="Stream a recorded OpenUI Lang program")
    replay.add_argument("file", type=Path)
    replay.add_argument("--cps", type=_positive_int, default=60)
    check = commands.add_parser("check", help="Check a program against a LibrarySpec")
    check.add_argument("file", type=Path)
    check.add_argument("--library", type=Path, help="Read a custom LibrarySpec JSON file")
    check.add_argument("--json", action="store_true", help="Print the evaluation as JSON")
    replay.add_argument("--library", type=Path, help="Read a custom LibrarySpec JSON file")
    args = parser.parse_args(argv)
    try:
        program = args.file.read_text(encoding="utf-8")
        library = Library.from_spec_file(args.library) if args.library else Library.default()
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.command == "replay":
        ReplayApp(program, args.cps, library).run()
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
