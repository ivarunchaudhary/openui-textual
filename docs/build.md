# Build notes

## 1. Foundation

- Set up a Hatchling package, typed source layout, and CI for Python 3.10–3.13.
- Installed the official OpenUI skill locally under `.agents/skills/openui`
  from `thesysdev/skills` at `e900a62473992e070c5e6c5696ee7e2e4c5522eb`.
  From a new checkout, install it with
  `npx skills add thesysdev/skills --skill openui`.
- Pinned the spec and fixtures to OpenUI commit
  `cb7413a67678fe60e15bc679c38d7d163f701c7b`. See the
  [fixture guide](fixtures.md) for the suite layout and comparison rules.

## 2. Library assets

`src/openui_textual/specs/openui-library.spec.json` and `prompts/system-prompt.txt` come
from the same `openuiLibrary` export. Run these commands from the
checkout root to regenerate them in an isolated temporary directory.

```sh
export_dir=$(mktemp -d)
npm install --prefix "$export_dir" --no-audit --no-fund \
  @openuidev/cli@0.6.4 @openuidev/react-ui@0.20.3
cat > "$export_dir/library.mjs" <<'JS'
export { openuiLibrary } from "@openuidev/react-ui/genui-lib";
JS
"$export_dir/node_modules/.bin/openui" --no-telemetry generate \
  "$export_dir/library.mjs" --export openuiLibrary --no-interactive \
  --out "$export_dir/system-prompt.txt"
cp "$export_dir/system-prompt.txt" prompts/system-prompt.txt
cp prompts/system-prompt.txt src/openui_textual/specs/system-prompt.txt
cp "$export_dir/system-prompt.spec.json" src/openui_textual/specs/openui-library.spec.json
```

The Python package runs without Node. The default LibrarySpec lives inside
the Python package so installed wheels can load it directly.

## 3. Static replay

Run `openui-textual replay examples/dashboard.oui --cps 60` after the
[development install](../README.md#develop-locally).
The evaluator omits unresolved children, and Textual updates mounted
children by source slot and component type. Tests cover partial strings,
forward references, insertion order, and the identity of an existing
widget. At this stage replay reparsed the accumulated source on each chunk.

### Verification

Run `ruff check .`, `mypy src tests`, and `python -m pytest` in the
development environment. Use `python -m build` or `uv build`
to produce the source distribution and wheel under `dist/`. Test the
wheel by installing it into a fresh virtual environment and running
`openui-textual check examples/dashboard.oui` from the checkout.

## 4. Parser and LibrarySpec validation

- `lang/source.py` extracts fenced and bare programs. The parser builds an
  AST for calls, literals, arrays, objects, member access, indexing, operators,
  bindings, and ternaries. It closes unfinished strings and brackets at the
  end of the buffer and protects completed definitions during streaming.
- `lang/library.py` loads property order and required fields. The evaluator
  resolves references, applies state defaults, runs basic aggregation,
  filtering and math, and maps positional arguments to validated props.
  Diagnostics carry codes, statement names, and property paths. Textual
  reads named props from the same evaluated tree as the checker.
- Run `openui-textual check examples/dashboard.oui --json` to inspect the
  tree and diagnostics. Pass `--library tests/fixtures/openui-1.0/library.json`
  when checking fixture programs.
- The tests compare expected program output for 36 cases and exercise every
  character prefix of all 58 program inputs. Round-trip serialization,
  runtime bindings, action plans, custom functions, `@Sort`, `@Each`, and
  query execution remain follow-up work.
- The 102 tests and strict mypy pass on Python 3.10 and 3.13. The wheel
  includes the default schema and runs `check` in an isolated environment.

## 5. Streaming and the reactive runtime

- `lang/stream.py` caches completed statements and reparses the pending tail.
  It resets the cache when fenced source replaces the previously parsed prefix.
- `lang/runtime.py` owns program state, form state, query results, and action
  plans. It emits `Fetch`, `Wake`, and `Event` effects. Hosts call `complete`
  or `wake` to resume execution. Failed mutations stop their action plans and
  superseded requests cannot overwrite current query values.
- `lang/editing.py` merges a completed patch, retains reachable definitions,
  and serializes programs or evaluated trees. Python functions can be registered
  by name alongside their LibrarySpec parameters and return schema.
- Run `uv run pytest tests/test_conformance.py tests/test_runtime.py` to verify
  prefix equivalence, all pinned fixtures, dependency cycles, timers, and stale
  results.

## 6. Native Textual interactions and demos

- `OpenUIView` updates widgets by statement identity and component path.
  A row produced by `@Each` can use its record's `id` to preserve identity
  across reordering. Bound controls update in place, even when other widgets
  arrive or queries refresh.
- The offline ticket demo ships a selectable queue, a table and chart, and a
  form that calls an in-memory mutation and reloads the table. Settings shows
  reactive text and reset. Dashboard shows streaming cards, table, and chart.
- `uv run pytest tests/test_replay.py tests/test_ui_snapshots.py` exercises
  native interactions and compares mid-stream and final snapshots. Update
  snapshots for deliberate UI changes with `uv run pytest --snapshot-update
  tests/test_ui_snapshots.py`.

## 7. Live chat and distribution

- The chat command sends the bundled OpenUI system prompt to an
  OpenAI-compatible chat-completions endpoint. It coalesces deltas at about
  30 updates per second, preserves the previous program if a stream fails,
  and can send validation diagnostics for one repair attempt.
- Wheels include the paired prompt and schema, the Textual stylesheet, and
  all three offline programs. From a clean environment, install the wheel
  and run `openui-textual check dashboard` and `openui-textual check tickets`.
- The completed suite passes 152 tests and strict mypy on Python 3.10–3.13.
  That includes 59 program and validation cases, 12 interaction cases, and
  six Textual snapshots.
- Follow the [release notes](release.md) for the local artifacts and the
  external verification still needed before submitting.

## 8. Renderer and protocol completion

- The inspector keeps the parsed program, evaluated tree, state, orphan
  statements, and diagnostics visible during streaming. It places the panel
  below the renderer on narrow terminals.
- Pending tools show a loading indicator. Tool diagnostics include the
  tool name and distinguish queries from mutations. Diagnostic callbacks
  clear at the start of a stream and publish changes when it finishes.
- A failed widget reports a render error and lets siblings remain usable.
  Custom factories keep the previous widget when a replacement fails.
- Native styles cover card variants, callout and tag tones, text sizes, and
  explicit gaps and alignment. Charts support grouped and stacked bars and
  step lines.
- `lang/messages.py` reads and writes stored response envelopes. The parser
  selects the last content section and excludes context and unknown sections.
  Run `uv run pytest tests/test_messages.py tests/test_replay.py` for coverage.
- Verified live chat with a loopback llama.cpp server running Qwen2.5-0.5B-Instruct
  Q4_K_M. The bundled prompt produced a native Textual widget before the endpoint
  finished streaming. This check uses a real model. Automated tests still use
  local fixtures and a mocked transport.

## 9. Dashboard overview and replay GIFs

- The dashboard uses `OverviewCardBlock` for its three metrics. The cards
  share a row on wide terminals and stack as the terminal narrows. Inline
  metrics show signed trends, and the Services table renders `Tag` labels.
- `tests/test_replay.py` checks the table labels, the trend text, and widget
  identity across a resize. The dashboard snapshots show the new cards
  mid-stream and after replay completes.
- The [release notes](release.md#local-verification) include the command to
  regenerate both GIFs from the bundled replays.
