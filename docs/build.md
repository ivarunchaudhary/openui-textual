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
widget. Replay currently reparses the accumulated source on each chunk.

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

## 5. Continue implementation

1. Cache completed statements and evaluate the pending tail against them.
   Extend streaming tests to verify reconciliation when a late fence changes
   the prepared program and replace slot-based identity for dynamic children.
2. Add runtime bindings, native interactive widgets, action plans, and
   the reactive runtime. Keep effects in the host and add interaction tests.
3. Implement editing and round-trip serialization. Expand the program
   runner to cover the outstanding cases.
4. Build live chat and the submission demo after the offline replay and
   conformance checks are stable.

See [open questions](../OPEN_QUESTIONS.md) for decisions that still need
verification.
