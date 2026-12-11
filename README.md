# OpenUI Textual

Stream OpenUI Lang from an AI model into native Python terminal widgets.

**OpenUI Lang 1.0 fixtures · 59/59 program and validation cases · 12/12 interaction cases.** The conformance tests run in CI. [Fixture guide](docs/fixtures.md)

![Dashboard streaming metric cards and switching from traffic to service health](docs/media/dashboard.gif)

[Watch the buildathon demo](docs/media/buildathon-demo.mp4).

## Quick start

Requires Python 3.10 or later. Install from a checkout of this repository.

```sh
python -m pip install .
openui-textual replay dashboard
openui-textual replay settings
openui-textual replay tickets
```

All three examples work offline. In **dashboard**, watch the production metrics stream in, then switch between **Traffic** and **Services**. In **settings**, edit the form to see reactive values and reset them. In **tickets**, use the queue selector to reload the table, switch to the priority chart, or enter a title and press **Create ticket** to run a mutation and refresh the queue. The example uses an in-memory ticket store. Press **F6** to change the replay theme and **Ctrl+Q** to quit. Pass `--inspect` to see the parsed program, evaluated tree, state, unresolved references, orphan statements, and diagnostics.

![Ticket desk switching queues, showing a priority chart, and refreshing the table after creating a ticket](docs/media/tickets.gif)

```sh
openui-textual check examples/dashboard.oui --json
openui-textual replay examples/tickets.oui --demo-tools --cps 120
```

`check` reports the evaluated tree, diagnostics, unresolved references, and orphan statements. Both commands accept `--library PATH` for a custom LibrarySpec.

## Use your own agent

Pass an async iterator of OpenUI Lang text chunks to the terminal through an
agent callback. The callback receives the bundled system prompt. For example,
with an existing agent that exposes a streaming method, adapt its call like this.

```python
from openui_textual import AgentApp

async def answer(system_prompt):
    async for text in agent.stream_text("Show the release queue", system_prompt=system_prompt):
        yield text

AgentApp(answer).run()
```

Here `agent.stream_text` stands for your SDK's streaming call. Yield the new
text from each event. Pass Python tool handlers with `tool_provider={...}`
when the generated UI needs application data. In an existing asyncio program,
use `await AgentApp(answer).run_async()`.

Run `python examples/agent.py` for an offline example with a working selector.

## Live chat

With the Codex CLI installed and signed in, run `openui-textual chat --codex`.
Type a request and press Enter. The app renders the completed Codex answer and
supports follow-up requests and `/edit`. Codex uses its own sign-in and model
selection. This mode requires network access for hosted models.

```sh
openui-textual chat --base-url https://api.openai.com/v1 --model YOUR_MODEL
```

Set `OPENAI_API_KEY` in the environment for endpoints that require authentication. The command uses the bundled, officially generated system prompt and paired LibrarySpec, the same prompt and schema format used by OpenUI's web tooling. Provide both `--library` and `--prompt` for a custom pairing. Prefix a message with `/edit ` to update the current UI. Chat can make one repair request for a renderable response with validation errors.

## Embed in a Textual app

```python
from openui_textual import OpenUIView

async def list_tickets(args):
    return {"rows": [{"id": "T-1", "status": args["status"]}]}

view = OpenUIView(tool_provider={"list_tickets": list_tickets})

# After mounting the view in a Textual app
# await view.feed(chunk)
# await view.end_stream()
```

See [the complete Textual host example](examples/tools_demo.py). Providers can be synchronous or asynchronous. The host supplies callbacks for action events and diagnostics and can register component factories by LibrarySpec component name. Use `Library.from_spec_file(path)` to load a different schema.

```text
Model or file → Stream → Runtime → component tree → Textual
                            ↕                          │
                      tool/event host ←──── input and actions
```

| Feature | Implementation |
| --- | --- |
| Streaming | Cached statement parsing, pending recovery, keyed widget updates |
| Reactivity | State, two-way input and select bindings, field validation, action plans |
| Tools | Query dependencies and timed refresh, mutations, stale-result rejection |
| Editing and functions | Completed patches, tree serialization, built-ins and registered Python callables |
| Stored responses | `openui_textual.lang.messages` reads and writes OpenUI message envelopes. Replay and validation use the latest content section. |
| Widget coverage | Stack, Card, CardHeader, InlineHeader, OverviewCardBlock with inline metrics, TextContent, Callout, TextCallout, Tag, RadioGroup (dropdown), CheckBoxGroup (multi-select list), Form, FormControl, Input, Select, Button, Buttons, Tabs, Table with text and tag labels, grouped and stacked BarChart, LineChart with step support, and PieChart as a horizontal bar chart |

Components outside the native mapping appear in a labeled container with any renderable children. Stack and Card support explicit gaps and start, center, and end alignment. Browser flex wrapping, distributed alignment, and natural line interpolation are outside the terminal mapping. Locale sorting uses Unicode collation keys, so ordering can differ from ECMAScript for some scripts. The core returns action events to the host. The chat command displays URL events and handles conversation events.

## Develop locally

```sh
uv sync --extra dev
uv run ruff check .
uv run mypy src tests examples
uv run pytest
uv build
```

See [build notes](docs/build.md) for implementation checkpoints and [release notes](docs/release.md) for the demo and packaging handoff. The upstream OpenUI fixtures and generated library assets are provided under the [OpenUI MIT license](LICENSE-openui). The Python renderer was built for Burn The Chat.
