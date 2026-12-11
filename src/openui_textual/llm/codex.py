"""Generate an OpenUI program with the user's signed-in Codex CLI."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from tempfile import TemporaryDirectory

from .openai_compat import ChatError, ChatMessage


async def codex_completion(messages: Sequence[ChatMessage], model: str) -> AsyncIterator[str]:
    command = [
        "codex",
        "exec",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--color",
        "never",
    ]
    if model:
        command.extend(["--model", model])
    request = (
        "Generate the next assistant response to this OpenUI conversation. "
        "Return only the requested OpenUI Lang statements. Do not use tools.\n"
        + json.dumps(messages, ensure_ascii=False)
    )
    with TemporaryDirectory() as directory:
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                "-",
                cwd=directory,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as error:
            raise ChatError(f"Cannot start Codex CLI: {error}") from error
        try:
            output, diagnostics = await process.communicate(request.encode())
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    if process.returncode:
        lines = diagnostics.decode(errors="replace").strip().splitlines()
        detail = lines[-1][:300] if lines else f"exit code {process.returncode}"
        raise ChatError(f"Codex failed · {detail}")
    yield output.decode(errors="replace").strip()
