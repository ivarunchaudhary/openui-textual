# OpenUI Textual

OpenUI Textual is a Python library and CLI that turns streamed [OpenUI Lang](https://github.com/thesysdev/openui/blob/cb7413a67678fe60e15bc679c38d7d163f701c7b/spec/language.md) into interactive terminal interfaces. A model describes a screen as a program. The renderer builds it as text arrives, and Textual widgets let the user switch tabs, change filters, and submit forms. The same renderer can replay a saved program, display a live model response, or run inside your own Textual app.

![A service dashboard streams into the terminal, then switches from a traffic chart to a service health table](docs/media/dashboard.gif)

[Watch Codex build and edit a dashboard](docs/media/codex-dashboard-demo.mp4) · [Watch the offline demo](docs/media/buildathon-demo.mp4) · [Embed it in Python](#use-it-from-python)

## Quick start

Install the [first alpha release on PyPI](https://pypi.org/project/openui-textual/0.1.0a1/) with Python 3.10 or later. The three bundled demos run offline and need no API key.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install openui-textual==0.1.0a1
openui-textual replay dashboard
```

| Demo | Try it |
| --- | --- |
| [Service dashboard](examples/dashboard.oui) | Run `openui-textual replay dashboard`. Watch the metric cards and trends appear, then switch between **Traffic** and **Services**. |
| [Notification settings](examples/settings.oui) | Run `openui-textual replay settings`. Change the channel to update the status text, then select **Reset preferences**. |
| [Support desk](examples/tickets.oui) | Run `openui-textual replay tickets`. Switch between open and closed tickets to reload the queue, open **Priority mix** to see the chart, then return to **Open tickets** and create a ticket. The new row appears when the queue refreshes. The ticket store lives in memory for that session. |

Press **F6** to toggle the replay theme and **Ctrl+Q** to quit. Replay defaults to 60 characters per second. Add `--cps 120` to speed it up.

![The support desk switches queues, shows a priority chart, and adds a ticket to the table after submitting the form](docs/media/tickets.gif)

## Write, replay, and check a program

An OpenUI Lang program assigns names to components and values. The renderer starts at `root`. For example, save this as `hello.oui`. The header can appear as soon as its statement arrives.

```text
root = Stack([heading, body])
heading = CardHeader("Deployment status")
body = TextContent("All services are healthy.")
```

```sh
openui-textual check hello.oui --json
openui-textual replay hello.oui --inspect
openui-textual replay examples/tickets.oui --demo-tools
```

- `check` validates against the component library. With `--json` it prints the evaluated tree, state, unresolved references, orphan statements, and diagnostics. Validation errors produce a nonzero exit code.
- `replay --inspect` shows the program, tree, state, query status, and diagnostics as they change. The inspector moves below the rendered UI on narrow terminals.
- The bundled `tickets` alias registers its local tools automatically. Use `--demo-tools` when replaying the ticket program by file path.
- Both commands accept `--library PATH` to load a custom LibrarySpec. They accept plain OpenUI Lang and stored OpenUI response envelopes, using the latest content section in an envelope.

## Generate a UI in live chat

| Backend | Command | What you see |
| --- | --- | --- |
| OpenAI-compatible Chat Completions | `openui-textual chat --model YOUR_MODEL_ID` | Widgets render as the endpoint streams text. |
| Signed-in Codex CLI | `openui-textual chat --codex` | A progress indicator runs while Codex generates the answer. The UI renders when the answer is complete. |

The OpenAI-compatible transport defaults to `https://api.openai.com/v1`. Set `OPENAI_API_KEY` in your environment for endpoints that require authentication. Use `--base-url` or `OPENAI_BASE_URL` to point to another hosted or local server, and `--model` or `OPENAI_MODEL` to select its model. Codex needs the `codex` executable on your PATH and uses that CLI's sign-in and model configuration. You can override its model with `--model`.

Try asking for a release dashboard with a summary, a bar chart, and a services table. Then enter `/edit Add a latency metric` to patch the current program. Chat uses the bundled [system prompt](src/openui_textual/specs/system-prompt.txt) and [LibrarySpec](src/openui_textual/specs/openui-library.spec.json) generated from the same upstream component library. For a custom pairing, supply both `--library PATH` and `--prompt PATH`. Add `--inspect` to see diagnostics while generating. Chat can make one repair request when the response renders with validation errors.

## Use it from Python

### Render a response from your agent

`AgentApp` calls your async generator with the bundled system prompt. Pass it to your agent and yield the new text from each streaming event. This complete example replays two chunks locally.

```python
import asyncio
from collections.abc import AsyncIterator

from openui_textual import AgentApp


async def answer(system_prompt: str) -> AsyncIterator[str]:
    # In a live integration, send system_prompt to the model.
    yield 'root = Stack([heading, body])\nheading = CardHeader("Release queue")\n'
    await asyncio.sleep(0.5)
    yield 'body = TextContent("Two releases are ready.")\n'


if __name__ == "__main__":
    AgentApp(answer).run()
```

Use `await AgentApp(answer).run_async()` from an existing asyncio program. For a working two-way bound selector, run `python examples/agent.py`. Pass `tool_provider={...}` to connect the UI to application data.

### Embed the renderer in a Textual app

Mount an `OpenUIView`, feed each text chunk with `await view.feed(chunk)`, and finish with `await view.end_stream()`. Pass `patch=True` to `feed` when streaming edits to the current program. A completed patch can add, replace, or delete statements while retaining runtime state.

This tool setup connects the UI to the in-memory ticket store used by the [complete Textual host](examples/tools_demo.py).

```python
from openui_textual import OpenUIView
from openui_textual.demo import TicketDesk

desk = TicketDesk()
view = OpenUIView(tool_provider={
    "list_tickets": desk.list_tickets,
    "create_ticket": desk.create_ticket,
})
```

Run `python examples/tools_demo.py` to see the full interaction:

1. The queue selector changes `$status`, which reruns the `list_tickets` query. The table and chart read from its result.
2. The form checks the title before submission. Its action runs `create_ticket`, refreshes `list_tickets`, and clears the title.

Tool handlers receive a dictionary of arguments and can be synchronous or asynchronous. The host can also supply `on_action` and `on_error` callbacks, register expression functions with `functions`, and map component names to Textual widget factories with `factories`. Load a custom schema with `Library.from_spec_file(path)`.

## What the renderer supports

| Area | Behavior |
| --- | --- |
| Streaming | Recovers partial statements and forward references. Updates widgets by stable identity so controls keep their focus and typed values across unrelated updates. |
| State and actions | Reactive state, two-way input and selection bindings, scoped forms, field validation, and ordered action plans. Actions can update state, run tools, or emit an event to the host. |
| Queries and mutations | Queries rerun when dependencies change, support timed refreshes, and discard stale results. The view shows when tools are loading. |
| Expressions and edits | Built-in functions, custom Python functions, program serialization, and patches applied when the stream completes. |
| Stored responses | Reads and writes OpenUI response envelopes. The parser selects the latest content section and skips context and unknown sections. |

| Area | Terminal widgets |
| --- | --- |
| Layout and navigation | `Stack`, `Card`, `Tabs`, `OverviewCardBlock`, and `OverviewCardItem`. Overview cards stack vertically as space narrows. |
| Text and status | `CardHeader`, `InlineHeader`, `TextContent`, `Text`, `IconText`, `ImageText`, `Callout`, `TextCallout`, `Tag`, and `MetricIndicatorInline`. Icon and image labels appear as text. |
| Forms | `Form`, `FormControl`, `Input`, `Select`, `RadioGroup` as a dropdown, `CheckBoxGroup` as a multi-select list, `Button`, and `Buttons`. |
| Data | `Table` with text and tag cells, `EntityList` as a two-column summary, grouped and stacked `BarChart`, `LineChart` with step mode, and `PieChart` as horizontal bars. |

Components without a dedicated widget or a registered factory use a labeled container and render any supported children inside it. Stack and Card use a single row or column with explicit gaps and start, center, or end alignment. Line charts use straight or stepped segments, and locale sorting can differ from JavaScript for some scripts. In CLI chat, URL actions display the link and conversation actions start a follow-up. Application tool handlers are configured through the Python API.

## How it fits together

```mermaid
flowchart LR
    Source["Model, agent, or saved program"] --> Stream["Stream parser"]
    Stream --> Runtime["Language runtime"]
    Library["LibrarySpec"] --> Runtime
    Runtime -->|Component tree| View["OpenUIView"]
    View -->|Input and actions| Runtime
    Runtime -->|Tool requests, timers, and events| Host["Python host"]
    Host -->|Tool results and timer callbacks| Runtime
```

- [`lang/`](src/openui_textual/lang) parses, evaluates, validates, and reacts to input without importing Textual. The runtime describes side effects for the host to execute.
- [`ui/`](src/openui_textual/ui) reconciles the component tree into Textual widgets. The CLI, agent wrapper, and embedding API share this renderer.
- [`llm/`](src/openui_textual/llm) adapts OpenAI-compatible text streams and completed Codex responses. [`cli.py`](src/openui_textual/cli.py) exposes replay, validation, and chat.

## Verification and development

The pinned OpenUI Lang 1.0 suite passes **58 program cases, one standalone validation case, and all 12 interaction files**. Tests also check stream prefixes and compare final streamed programs with one-shot parsing. The three offline demos have mid-stream and completed Textual snapshots. CI runs lint, type checks, tests, and the package build on Python 3.10 through 3.13. See the [fixture guide](docs/fixtures.md) and [CI workflow](.github/workflows/ci.yml).

To install from a source checkout, run `python -m pip install .`. To set up the development tools and run the checks, use the following commands.

```sh
uv sync --locked --extra dev
uv run --no-sync ruff check .
uv run --no-sync mypy src tests examples
uv run --no-sync python -m pytest
uv run --no-sync python -m build
```

Read the [build notes](docs/build.md) for implementation checkpoints and how to regenerate the bundled assets. The [release guide](docs/release.md) covers demo capture and wheel installation checks.

## License and credits

OpenUI Textual was built for Burn The Chat and is released under the [MIT license](LICENSE). The language, fixtures, and generated library assets come from Thesys's [OpenUI project](https://github.com/thesysdev/openui) under its [MIT license](LICENSE-openui).
