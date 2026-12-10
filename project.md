# AGENTS.md — openui-textual

> A pure-Python streaming renderer for OpenUI Lang, built on Textual.
> Entry for the **Burn The Chat — OpenUI Buildathon**, **Renderer track**.
> Entries close **Dec 20, 2026**. Every decision below serves that deadline.

---

## 0. Read this first (for AI coding agents)

You are building a production-quality open-source library under a hard deadline.
Judges score three things, each from 1 to 5:

1. **Spec coverage**: how much of OpenUI Lang we implement correctly.
2. **Streaming quality**: the UI must build itself smoothly while the model is still writing.
3. **The code**: clean, typed, tested, installable.

**Working rules**
- **The spec is the source of truth.** Never invent language behaviour. When unsure, read
  `spec/language.md` and the conformance fixtures in the OpenUI repo (see §2) and follow them exactly.
- Write tests before or alongside every language feature. A feature isn't done until its fixtures pass.
- The core language package (`openui_textual/lang`) must **never import Textual**. It is UI-agnostic.
- Python **3.10+**, full type hints, `ruff` + `mypy --strict` clean, `pytest` for tests.
- No network calls in tests. Use recorded streams and fake tool providers.
- Commit small and often, with clear messages. The public commit history shows judges the work is ours.
- If a task is ambiguous, write the question in `OPEN_QUESTIONS.md` and continue with the most
  spec-faithful choice. Don't stall.

---

## 1. Hackathon rules we must satisfy

| Requirement | How we meet it |
|---|---|
| Renderer must target a stack OpenUI doesn't render in yet | Python has only *backend* integrations on openui.com/docs/integrations. No Python UI renderer exists. **Eligibility must be confirmed in the OpenUI Discord before heavy work. If refused, the fallback is a Godot renderer.** |
| Reads OpenUI Lang and draws native UI | Parse → evaluate → native Textual widgets. No webviews, no HTML. |
| Renders while the answer streams | Incremental parsing on every chunk, with stable widget identity (§6). |
| Others can install it and run the example | `pip install openui-textual` plus `openui-textual replay examples/dashboard.oui`, which works with **no API key**. |
| Submission | Name + one-liner, track, repo link, ~1-minute demo video, **install steps**. |
| Entry only counts after a public post | Post on X **and** LinkedIn tagging **@openuidev** with the repo link. The organizers verify it. |
| Original work | Built from scratch during the event. Ports of MIT reference code keep attribution (§10). |

---

## 2. Sources of truth (read before coding)

**OpenUI repo (MIT):** https://github.com/thesysdev/openui
- `spec/language.md`: the **authoritative language spec** (OpenUI Lang 1.1).
- `spec/prompt.md`: **section 2 defines the LibrarySpec JSON format.** Our renderer loads a library from that JSON, the same file OpenUI's JS tooling uses.
- `spec/fixtures/1.0/`: the **conformance suite**. The Rust port reports it as 59 program cases
  (grammar, streaming, evaluation, state, actions, errors, entry, editing, form validation)
  plus 12 interaction cases (clicks and typing replayed on a running page).
  **Inspect the fixture format first, then build the runner (§8).**
- `packages/lang-core/`: the TypeScript reference implementation (parser, runtime, prompt generation).

**Docs (openui.com/docs/openui-lang/...):** `syntax`, `renderer`, `reactive-state`, `functions`,
`actions`, `queries-mutations`, `incremental-editing`, `message-protocol`, `interactivity`.

**Reference port, for architecture ideas only:** https://github.com/wenod/openui-lang
(Rust, MIT, passes the full conformance suite). Its design is worth mirroring:
a stream parser produces a program, a runtime evaluates it into a plain component tree,
and the runtime **never acts by itself**. It returns *effects* (`Fetch`, `Wake`, `Event`) and the host carries them out.

**Also check:** https://github.com/AD1TYA03/genui (a Python package that validates OpenUI Lang).
See whether any of its parsing is reusable or instructive. If you reuse code, keep its license.

---

## 3. Product definition

### What we ship
1. **`openui_textual.lang`**: a pure-Python OpenUI Lang engine (lexer, streaming parser,
   evaluator, reactive runtime, queries/mutations, actions, edit merge, structured errors).
   It has no UI dependency, so it is reusable by Qt, Tk, or servers in the future.
2. **`openui_textual.ui`**: a Textual renderer that maps library components to native Textual widgets
   and patches the widget tree as the stream arrives.
3. **CLI** `openui-textual`:
   - `replay <file.oui> [--cps 60]` streams a saved program character by character. It is deterministic,
     needs no API key, and is the judges' default way to try it.
   - `chat --base-url ... --model ...` is a live chat against any OpenAI-compatible endpoint, where every
     assistant reply renders as UI.
   - `check <file.oui>` parses and validates a program and prints structured errors.
   - `--inspect` flag: a side panel showing the parse tree, `$state`, and errors, live.
4. **Examples**: `dashboard.oui`, `tickets.oui` (Query + Mutation + form), `settings.oui` (reactive state),
   and a Python example wiring real tools.

### Public API (target)
```python
from openui_textual import Library, OpenUIView

lib = Library.from_spec_file("openui-library.spec.json")

view = OpenUIView(
    library=lib,
    tool_provider={                      # handles Query()/Mutation()
        "list_tickets": list_tickets,    # sync or async callables: (args: dict) -> Any
        "create_ticket": create_ticket,
    },
    on_action=handle_action,             # continue_conversation, open_url, custom actions
    on_error=handle_errors,              # list[OpenUIError]; [] when resolved
)

# inside a Textual App:
await view.feed(chunk)      # call per streamed chunk
await view.end_stream()     # queries start, final validation runs
```
Core engine, usable without Textual:
```python
from openui_textual.lang import Stream, Runtime

stream = Stream()
rt = Runtime(lib)
rt.set_program(stream.push(chunk, is_last=False, library=lib))
tree, problems = rt.tree()
for effect in rt.stream_ended():
    ...  # Fetch(id, tool, args) / Wake(at_ms) / Event(type, params, ...)
```

---

## 4. Repository layout

```
openui-textual/
├── AGENTS.md / CLAUDE.md
├── README.md
├── LICENSE                       # MIT
├── LICENSE-openui                # attribution if any code or fixtures are ported/vendored
├── pyproject.toml                # hatchling; deps: textual, textual-plotext, httpx
├── src/openui_textual/
│   ├── __init__.py
│   ├── lang/
│   │   ├── lexer.py              # tokens: idents, $vars, @calls, strings, numbers, punctuation, fences
│   │   ├── ast.py                # dataclasses for statements and expressions
│   │   ├── parser.py             # full-program parser
│   │   ├── stream.py             # incremental parser: valid program after every chunk
│   │   ├── library.py            # LibrarySpec JSON loader + positional-arg mapping + validation
│   │   ├── evaluator.py          # expressions, refs, member pluck, ternary, operators, builtins
│   │   ├── builtins.py           # @Count @Sum @Avg @Min @Max @First @Last @Filter @Sort @Round @Abs @Floor @Ceil @Each
│   │   ├── runtime.py            # $state, forms, actions, queries, mutations, effects
│   │   ├── merge.py              # merge_statements(previous, patch)
│   │   ├── message.py            # (stretch) build/parse stored messages
│   │   └── errors.py             # OpenUIError + error codes (§5.9)
│   ├── ui/
│   │   ├── view.py               # OpenUIView widget: owns Stream + Runtime, diffs and patches the DOM
│   │   ├── registry.py           # component name -> widget factory
│   │   ├── components/           # one module per component family
│   │   ├── fallback.py           # unknown component: labelled box, still renders children
│   │   ├── inspector.py          # --inspect panel
│   │   └── theme.tcss
│   ├── llm/openai_compat.py      # streaming chat-completions client (httpx, SSE)
│   └── cli.py
├── prompts/system-prompt.txt     # generated from the OpenUI library (§7)
├── specs/openui-library.spec.json
├── examples/*.oui, examples/tools_demo.py
└── tests/
    ├── fixtures/openui-1.0/      # vendored unchanged from spec/fixtures/1.0 (keep their LICENSE)
    ├── test_conformance.py       # data-driven runner over all fixtures
    ├── test_stream_prefixes.py   # every prefix of every fixture parses; final == whole parse
    ├── test_runtime.py
    └── test_ui_snapshots.py      # pytest-textual-snapshot
```
Before publishing, check that the PyPI name `openui-textual` is free. If it isn't, pick another and update everything.

---

## 5. Language reference (summary — `spec/language.md` wins any conflict)

### 5.1 Program shape
- Line-oriented: `identifier = Expression`, one statement per line.
- `root` is the entry point. Without it, the first statement that calls the library's root component is used,
  and a `no-root` *warning* is emitted.
- Arguments are **positional**, ordered by the library schema's key order. Trailing optional arguments may be omitted.
- **Forward references are allowed.**
- 1.1 "fences": in inline mode the parser reads code from ` ```openui-lang ` fences and treats everything else as text.

### 5.2 Expression types
Component call `Name(a, b)`, string `"x"`, number `42` / `3.14` / `-1`, `true`/`false`, `null`,
array `[a, b]`, object `{key: value}`, reference `ident`, state variable `$var`,
function call `@Fn(...)`, action `@Set(...)` etc., member access `a.b.c`, ternary `cond ? x : y`,
binary operators including `+` (string concatenation and numbers) and `==`. Confirm the full operator set and precedence in the spec.

**Member access on arrays plucks:** `data.rows.title` returns the `title` field of every row.

### 5.3 Reactive state
- Declared with `$name = default`.
- Passing `$var` to an input's `value` prop creates **two-way binding**.
- When `$var` changes, the runtime must: update bound inputs, re-fetch every `Query` whose args use it,
  re-evaluate every expression that reads it, and re-render the components whose props changed.
- Conditional UI: `help = $show ? Callout(...) : null`.
- `$variables` are always kept during edit merges.

### 5.4 Actions
| Action | Behaviour |
|---|---|
| `@ToAssistant(message, context?)` | Emits a `continue_conversation` event; `context` is passed unchanged in `params.context` (`{}` if absent). |
| `@OpenUrl(url)` | Emits an `open_url` event with `params.url`. |
| `@Set($var, value)` | Sets state; `value` is evaluated **when the action runs**. |
| `@Reset($a, $b, ...)` | Restores declared defaults. |
| `@Run(ref)` | Runs a Mutation or re-fetches a Query. **A failed mutation stops the remaining actions.** |
| `@Name(...)` | A custom action from the library: emits an event with `type: "Name"` and params mapped positionally with defaults. Any invalid argument makes it a no-op. |

- `Action([a, b, c])` runs steps in order and can be its own statement.
- The runtime executes `@Set`, `@Reset`, and `@Run` itself. Everything else becomes an event for the host.
- Event shape: `{type, humanFriendlyMessage, params, formState, formName}`.
- A button with no action triggers `continue_conversation` with its label.

### 5.5 Queries and mutations
- `Query(tool, args, default, refreshSeconds?)`: the UI renders `default` until the tool returns.
  An optional 4th argument sets auto-refresh. Re-fetches when `$vars` in `args` change.
- `Mutation(tool, args)`: **never runs on load**. Only runs through `@Run`.
- Results expose `.status` (`"success"`, `"error"`, …) and `.error`.
- Query/Mutation used inline (not as a top-level statement) is an `inline-reserved` error.
- The tool provider is a dict of sync/async callables. Optional stretch: an MCP client adapter.
- Queries start once the stream ends.

### 5.6 Built-in functions
Aggregation: `@Count @Sum @Avg @Min @Max @First @Last`.
Filter/sort: `@Filter(array, field, op, value)` with ops `== != > < >= <= contains`, and `@Sort(array, field, "asc"|"desc")`.
Math: `@Round(n, decimals?) @Abs @Floor @Ceil` (lists are handled element by element).
Iteration: `@Each(array, "t", Template(t.field))`.
- Built-ins **coerce** their arguments rather than validate (`@Sum(["1", 2])` gives `3`).
- An unknown `@Name` raises `unknown-function` and evaluates to `null`; the rest of the statement still renders.
- Custom functions: allow Python callables registered on the Library (pure, synchronous).

### 5.7 Streaming behaviour
- Re-parse as chunks arrive. **Every chunk must yield a valid page**, and the final result must equal a one-shot parse.
- Forward references resolve when their statements arrive.
- **Unresolved references and invalid components are dropped from arrays** (no null holes).
- Track orphaned statements (defined but unreachable) for the inspector.

### 5.8 Incremental editing (`merge.py`)
Same name: replace. New name: add. Not in patch: keep. Child no longer reachable from root: drop.
`$variables`: always keep. `name = null`: delete. **Merge only after the patch stream ends.**

### 5.9 Error codes (match exactly)
Parser: `unknown-component`, `missing-required`, `null-required`, `type-mismatch`, `excess-args`
(extras dropped, still renders), `inline-reserved`, `unknown-function`, `no-root`, `parse-failed`, `parse-exception`.
Query/mutation: `tool-not-found`, `tool-error`, `mcp-error`. Runtime: `runtime-error`, `render-error`.
Each error has `source`, `code`, `message`, optional `statementId`, `hint`, and `severity` (`"warning"` doesn't stop rendering).
Errors must be LLM-friendly so a host can send them back for self-correction.

---

## 6. Renderer design (Textual)

### 6.1 Streaming without flicker (critical for judging)
- `OpenUIView` holds the previous evaluated tree. On every chunk:
  parse incrementally → evaluate → **diff by stable key** (statement id + path) → patch only changed widgets.
- Never rebuild the whole DOM per chunk. Mount new nodes, update props in place, remove dropped nodes.
- Batch updates at roughly 30 fps (coalesce chunks within ~33 ms) so fast models don't thrash the UI.
- Show a subtle "streaming" indicator while `is_streaming` is true, and a spinner for loading queries.
- Input focus and typed text must survive re-renders.

### 6.2 Component mapping
Generate the authoritative component list from the library spec JSON (§7). Initial mapping for the default `openuiLibrary`:

| OpenUI component | Textual implementation |
|---|---|
| `Stack(children, direction?, gap?, align?, justify?, wrap?)` | `Vertical` / `Horizontal` container with gap/alignment via styles |
| `Card(children, variant?, direction?, …)` | Container with a border and padding; variants map to CSS classes |
| `CardHeader(title, subtitle?)` | Bold `Label` plus a dim subtitle (or the card's `border_title`) |
| `TextContent(text, size?)` | `Static`, sizes such as `"small"` / `"large-heavy"` mapped to classes |
| `Form(name, buttons, fields?)` | Container owning field state and validation; supplies `formName` and `formState` |
| `FormControl(label, input, hint?)` | Label + input + hint + validation message |
| `Input(name, placeholder?, type?, rules?, value?)` | `Input` (`type="email"` etc. drive validators; `rules` such as `required` and `email`) |
| `Select(name, items, placeholder?, rules?, value?, size?)` + `SelectItem(value, label)` | `Select` |
| `Button(label, action?, variant?, type?, size?)` / `Buttons(buttons, direction?)` | `Button` with variants mapped to primary/default/error |
| `Tabs(items)` + `TabItem(value, trigger, content)` | `TabbedContent` + `TabPane` |
| `Table(columns)` + `Col(label, data, type?)` | `DataTable` (columns are parallel arrays) |
| `BarChart`, `LineChart`, `PieChart` + `Series(name, values)` | `textual-plotext` plots. Pie may need a bar or legend approximation; document it. |
| `Callout(variant, title, body)` | Bordered `Static` with variant colour |
| `Tag(text, variant?, size?)` | Small styled `Label` |
| Anything unmapped | `fallback.py`: labelled box with the component name, children still rendered, plus a warning |

Each widget factory receives evaluated props, a `render_node()` for children, a state binder for
`$var`-bound values, and `trigger_action(label, form_name, plan)`.

### 6.3 Theming
Ship a polished dark default in `theme.tcss` (it's what the demo shows), with light-mode support.

---

## 7. Library spec and system prompt

- Don't reimplement prompt generation in Python. It isn't required for a renderer, and the Rust port skips it too.
- Use the official CLI to export the default library's **LibrarySpec JSON** and **system prompt**,
  then commit both under `specs/` and `prompts/`. Check `npx @openuidev/cli@latest --help` for the exact commands
  (the CLI generates system prompts or JSON schema from a library definition).
- Result: the **same backend prompt that drives the web renderers drives ours**. Say this in the README.

---

## 8. Testing strategy

1. **Conformance runner** (`test_conformance.py`): load every case in `tests/fixtures/openui-1.0`
   and assert our output matches. Program cases cover parse, evaluate, and errors. Interaction cases replay clicks and typing.
   Streaming cases must pass both chunk by chunk and as a single parse.
   **Goal: 100% of program cases and 100% of interaction cases. Put a live badge in the README.**
2. **Prefix property test**: cut every fixture program at every character; each prefix must parse without
   raising, and the final state must equal the whole parse.
3. **Runtime unit tests**: state propagation, `@Run` chain stopping on mutation failure, query refresh, merge rules.
4. **UI snapshot tests** with `pytest-textual-snapshot` for each example at mid-stream and final state.
5. **CI**: GitHub Actions running ruff, mypy, and pytest on Python 3.10–3.13.

---

## 9. Build plan (Dec 10 → Dec 20)

Every day ends with green CI and a pushed commit.

| Day | Goal | Done when |
|---|---|---|
| **Dec 10 (tonight)** | Setup | Repo public, pyproject, CI skeleton, fixtures vendored, spec JSON + system prompt exported, fixture format documented in `docs/fixtures.md` |
| **Dec 11** | Lexer + full parser + AST + library arg mapping | Grammar fixtures pass |
| **Dec 12** | Streaming parser + evaluator + builtins + entry/root rules + parser errors | Streaming, evaluation, entry, and error fixtures pass; prefix property test green |
| **Dec 13** | Textual renderer v1: Stack, Card, Text, Buttons, Table, Callout, Tag + diff/patch engine + `replay` CLI | `openui-textual replay examples/dashboard.oui` streams smoothly with no flicker |
| **Dec 14** | Runtime: `$state`, bindings, `@Set`/`@Reset`, conditionals, Form/Input/Select/validation, events | State, action, and form-validation fixtures pass; interaction fixtures mostly pass |
| **Dec 15** | Query/Mutation + tool provider + refresh + status/error + charts + Tabs | Tickets example works end to end with fake tools |
| **Dec 16** | Incremental edit merge, fences/inline mode, custom actions and functions, inspector panel | **All conformance fixtures pass** |
| **Dec 17** | Live `chat` command with an OpenAI-compatible endpoint, `on_error` self-correction loop, visual polish | A real model's reply renders live in the terminal |
| **Dec 18** | Package + README + docs + publish to PyPI; record the demo | `pip install openui-textual && openui-textual replay ...` works in a fresh virtualenv |
| **Dec 19** | **Submit** + post on X and LinkedIn tagging @openuidev | Entry visible on the leaderboard |
| **Dec 20** | Buffer only. Bug fixes. No new features. | — |

**Cut list if behind (drop in this order):** MCP adapter → message protocol → inspector panel → pie chart → custom functions.
**Never cut:** streaming quality, conformance runner, the `replay` command, install steps.

---

## 10. Licensing and attribution
- Our code: MIT.
- Fixtures vendored unchanged from `thesysdev/openui` keep their license file.
- If logic is ported from `@openuidev/lang-core` (MIT, Copyright Thesys Inc.), include `LICENSE-openui` and
  say so in the README. Prefer writing our own implementation from the spec. "The code" is judged.

---

## 11. README outline (judges read this first)
1. One-line pitch: *"Generative UI for Python. Stream OpenUI Lang from any model straight into native terminal UI. No JavaScript."*
2. GIF of a dashboard building itself as it streams.
3. Install + 30-second quick start (`replay` first, then `chat`).
4. Conformance badge: "Passes X/59 program and X/12 interaction cases of the OpenUI Lang 1.0 suite."
5. Supported features matrix (state, actions, queries, mutations, edits, functions, streaming).
6. Component mapping table + how to register custom components.
7. Python API example with real tools.
8. Architecture diagram: Stream → Runtime → Effects → Textual.
9. Limitations (honest).
10. Credits: OpenUI / Thesys, built for Burn The Chat.

---

## 12. Demo video (~60 seconds)
1. **0–8s:** a typical AI chat answer as a wall of text in the terminal. "This is how AI answers today."
2. **8–25s:** the same question; a dashboard *builds itself* live as tokens stream (cards, table, chart).
3. **25–40s:** interact. Change a Select, and the heading and chart update instantly with no model call ($state + Query).
4. **40–50s:** submit a form and the table refreshes (Mutation → `@Run` chain).
5. **50–60s:** `pip install openui-textual` plus the conformance badge. "Native generative UI for every Python agent."

---

## 13. Open questions (resolve early)
- [ ] Discord confirmation that a Python/Textual renderer is eligible (a TS terminal renderer for the pi agent exists).
- [ ] Exact fixture file format in `spec/fixtures/1.0`.
- [ ] Exact CLI commands to export the LibrarySpec JSON and system prompt.
- [ ] Endpoint and model for the live demo (OpenUI free models, or Nebius Token Factory credits via an OpenAI-compatible API).
- [ ] PyPI name availability.
- [ ] `textual-plotext` compatibility with the current Textual version.